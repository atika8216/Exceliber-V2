"""Per-cell feature extraction: types, formatting, borders, and sampling."""

import hashlib
import re
from datetime import datetime
from typing import Optional

import openpyxl
from openpyxl.utils import get_column_letter

from lib.excel.style_utils import (
    BORDER_STYLE_SCORES,
    border_style_score,
    color_to_hex,
    has_border,
    has_formatting,
)


def sample_rows(total: int, budget: int = 200) -> list[int]:
    """Return 1-based row indices. First 80 + last 40 + stratified middle."""
    if total <= budget:
        return list(range(1, total + 1))

    first_n = min(80, total)
    last_n = min(40, total - first_n)
    middle_budget = budget - first_n - last_n

    rows: list[int] = list(range(1, first_n + 1))

    if middle_budget > 0 and total > first_n + last_n:
        middle_start = first_n + 1
        middle_end = total - last_n
        middle_count = middle_end - middle_start + 1
        if middle_count > 0:
            step = max(1, middle_count // middle_budget)
            for i in range(middle_start, middle_end + 1, step):
                if len(rows) < budget - last_n:
                    rows.append(i)
            rows.sort()

    if last_n > 0:
        for i in range(total - last_n + 1, total + 1):
            rows.append(i)
        rows.sort()

    return rows[:budget]


def infer_data_type(value, number_format: Optional[str]) -> str:
    """Infer data_type: number, text, date, bool, empty."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return "empty"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        if number_format:
            nf = str(number_format).lower()
            if "d" in nf or "y" in nf or "m" in nf or "h" in nf or "s" in nf:
                return "date"
        return "number"
    if isinstance(value, datetime):
        return "date"
    if isinstance(value, str):
        return "text"
    return "text"


def number_format_category(number_format: Optional[str]) -> str:
    """Categorize number format: General, Currency, Date, Percentage, Number."""
    if not number_format:
        return "General"
    nf = str(number_format).lower()
    if "$" in nf or "currency" in nf or "[$" in nf:
        return "Currency"
    if "%" in nf or "percent" in nf:
        return "Percentage"
    if "d" in nf or "y" in nf or "m" in nf or "h" in nf or "s" in nf or "yy" in nf:
        return "Date"
    if "#" in nf or "0" in nf:
        return "Number"
    return "General"


def is_date_like(value, number_format: Optional[str]) -> bool:
    """Check if value or format suggests date."""
    if isinstance(value, datetime):
        return True
    if number_format:
        nf = str(number_format).lower()
        if "d" in nf or "y" in nf or "m" in nf or "h" in nf or "s" in nf:
            return True
    return False


def is_percentage(number_format: Optional[str]) -> bool:
    """Check if number format is percentage."""
    if not number_format:
        return False
    return "%" in str(number_format) or "percent" in str(number_format).lower()


def is_currency(number_format: Optional[str]) -> bool:
    """Check if number format is currency."""
    if not number_format:
        return False
    nf = str(number_format)
    return "$" in nf or "currency" in nf.lower() or "[$" in nf


def has_special_chars(value) -> bool:
    """Check if text has special/non-alphanumeric chars beyond basic punctuation."""
    if not isinstance(value, str):
        return False
    return bool(re.search(r"[^\w\s.,\-/]", value))


def cell_value_str(value, max_len: int = 100) -> Optional[str]:
    """Convert cell value to string, truncated to max_len."""
    if value is None:
        return None
    if isinstance(value, datetime):
        s = value.isoformat()
    else:
        s = str(value).strip()
    if not s:
        return None
    return s[:max_len] if len(s) > max_len else s


def simple_data_type_light(value, number_format: Optional[str]) -> str:
    """Map cell to empty | text | number | date for lightweight extraction."""
    dt = infer_data_type(value, number_format)
    if dt == "bool":
        return "text"
    if dt in ("empty", "text", "number", "date"):
        return dt
    return "text"


def format_cell_value(val) -> str:
    """Format cell value for display."""
    if val is None:
        return ""
    if isinstance(val, float) and val == int(val):
        return str(int(val))
    return str(val).strip()[:80]


def extract_cell_features(
    file_path: str,
    sheet_name: str,
    max_rows: int = 200,
    max_cols: int = 50,
    wb_cache=None,
) -> list[dict]:
    """Extract compact feature dict per non-empty cell."""
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
        ws = wb[sheet_name]

    total_rows = ws.max_row or 0
    total_cols = ws.max_column or 0
    if total_rows == 0 or total_cols == 0:
        if not wb_cache:
            wb.close()
        return []

    rows_to_use = sample_rows(total_rows, max_rows)
    cols_to_use = set(range(1, min(total_cols, max_cols) + 1))

    merged_map: dict[tuple[int, int], bool] = {}
    merge_range_map: dict[tuple[int, int], str] = {}
    for merged_range in ws.merged_cells.ranges:
        range_str = f"{get_column_letter(merged_range.min_col)}{merged_range.min_row}:{get_column_letter(merged_range.max_col)}{merged_range.max_row}"
        for r in range(merged_range.min_row, merged_range.max_row + 1):
            for c in range(merged_range.min_col, merged_range.max_col + 1):
                merged_map[(r, c)] = True
                merge_range_map[(r, c)] = range_str

    features: list[dict] = []
    for row_idx in rows_to_use:
        for col_idx in cols_to_use:
            cell = ws.cell(row=row_idx, column=col_idx)
            value = cell.value

            is_empty = value is None or (isinstance(value, str) and value.strip() == "")
            if is_empty and not has_formatting(cell):
                continue

            nf = cell.number_format
            cell_val_str = cell_value_str(value)
            data_type = infer_data_type(value, nf)

            feat = {
                "row": row_idx,
                "col": col_idx,
                "coord": cell.coordinate,
                "is_first_row": row_idx == 1,
                "is_first_col": col_idx == 1,
                "is_last_row": row_idx == total_rows,
                "is_last_col": col_idx == total_cols,
                "relative_row": (row_idx - 1) / max(1, total_rows - 1) if total_rows > 1 else 0.0,
                "relative_col": (col_idx - 1) / max(1, total_cols - 1) if total_cols > 1 else 0.0,
                "font_bold": cell.font.bold if cell.font else False,
                "font_italic": cell.font.italic if cell.font else False,
                "font_size": cell.font.size if cell.font and cell.font.size else 11,
                "font_color_rgb": color_to_hex(cell.font.color) if cell.font and cell.font.color else None,
                "bg_color_rgb": color_to_hex(cell.fill.start_color) if cell.fill and cell.fill.start_color else None,
                "has_border": has_border(cell),
                "border_style_score": border_style_score(cell),
                "is_merged_cell": (row_idx, col_idx) in merged_map,
                "merge_range": merge_range_map.get((row_idx, col_idx)),
                "horizontal_alignment": cell.alignment.horizontal if cell.alignment else "general",
                "vertical_alignment": cell.alignment.vertical if cell.alignment else "bottom",
                "text_wrap": cell.alignment.wrap_text if cell.alignment else False,
                "data_type": data_type,
                "is_date_like": is_date_like(value, nf),
                "is_percentage": is_percentage(nf),
                "is_currency": is_currency(nf),
                "number_format_category": number_format_category(nf),
                "text_length": len(str(value)) if value is not None else 0,
                "has_special_chars": has_special_chars(value) if value else False,
                "cell_value": cell_val_str,
                "raw_type": type(value).__name__ if value is not None else "NoneType",
            }
            features.append(feat)

    if not wb_cache:
        wb.close()
    return features


def _cell_has_display_content(feat: dict) -> bool:
    """True if cell has non-whitespace display value (matches fill-ratio intent)."""
    cv = feat.get("cell_value")
    if cv is None:
        return False
    return bool(str(cv).strip())


def _neighbor_coord_in_sample(
    row: int,
    col: int,
    rows_set: set[int],
    cols_set: set[int],
) -> bool:
    return row in rows_set and col in cols_set


def _is_neighbor_empty(
    cell_map: dict[tuple[int, int], dict],
    row: int,
    col: int,
    rows_set: set[int],
    cols_set: set[int],
) -> bool:
    if row < 1 or col < 1:
        return True
    if not _neighbor_coord_in_sample(row, col, rows_set, cols_set):
        return True
    key = (row, col)
    if key not in cell_map:
        return True
    return not _cell_has_display_content(cell_map[key])


def _neighbor_type_or_none(
    cell_map: dict[tuple[int, int], dict],
    row: int,
    col: int,
    rows_set: set[int],
    cols_set: set[int],
) -> Optional[str]:
    if row < 1 or col < 1:
        return None
    if not _neighbor_coord_in_sample(row, col, rows_set, cols_set):
        return None
    key = (row, col)
    if key not in cell_map:
        return None
    if not _cell_has_display_content(cell_map[key]):
        return None
    return str(cell_map[key].get("data_type", ""))


def _compute_row_fill_ratios(
    cell_map: dict[tuple[int, int], dict],
    rows_to_use: list[int],
    cols_to_use: set[int],
) -> dict[int, float]:
    """Fraction of cells with display content per row within the sampled column window."""
    ratios: dict[int, float] = {}
    denom = max(1, len(cols_to_use))
    for r in rows_to_use:
        filled = 0
        for c in cols_to_use:
            key = (r, c)
            if key in cell_map and _cell_has_display_content(cell_map[key]):
                filled += 1
        ratios[r] = filled / denom
    return ratios


def _compute_col_fill_ratios(
    cell_map: dict[tuple[int, int], dict],
    rows_to_use: set[int],
    cols_to_use: list[int],
) -> dict[int, float]:
    """Fraction of cells with display content per column within the sampled row window."""
    ratios: dict[int, float] = {}
    denom = max(1, len(rows_to_use))
    for c in cols_to_use:
        filled = 0
        for r in rows_to_use:
            key = (r, c)
            if key in cell_map and _cell_has_display_content(cell_map[key]):
                filled += 1
        ratios[c] = filled / denom
    return ratios


def _compute_col_predominantly_numeric(
    cell_map: dict[tuple[int, int], dict],
    rows_to_use: set[int],
    cols_to_use: set[int],
) -> dict[int, bool]:
    """True if over half of content cells in the column are numeric data_type."""
    out: dict[int, bool] = {}
    for c in cols_to_use:
        content_rows: list[int] = []
        for r in rows_to_use:
            key = (r, c)
            if key in cell_map and _cell_has_display_content(cell_map[key]):
                content_rows.append(r)
        if not content_rows:
            out[c] = False
            continue
        numeric = sum(
            1
            for r in content_rows
            if cell_map[(r, c)].get("data_type") == "number"
        )
        out[c] = (numeric / len(content_rows)) > 0.5
    return out


def _stable_format_group_id(feat: dict) -> int:
    """Stable int grouping cells with identical bold, fill, border, and horizontal alignment."""
    key = (
        bool(feat.get("font_bold")),
        feat.get("bg_color_rgb") or "",
        bool(feat.get("has_border")),
        str(feat.get("horizontal_alignment") or "general"),
    )
    h = hashlib.md5("|".join(str(x) for x in key).encode(), usedforsecurity=False).hexdigest()
    return int(h[:8], 16)


def _is_integer_cell(feat: dict) -> bool:
    if feat.get("raw_type") == "int":
        return True
    if feat.get("data_type") != "number":
        return False
    cv = feat.get("cell_value")
    if cv is None:
        return False
    s = str(cv).strip().replace(",", "")
    try:
        val = float(s)
    except ValueError:
        return False
    return val == int(val)


def _is_float_cell(feat: dict) -> bool:
    if feat.get("raw_type") == "float":
        if _is_integer_cell(feat):
            return False
        return True
    if feat.get("data_type") != "number":
        return False
    cv = feat.get("cell_value")
    if cv is None:
        return False
    s = str(cv).strip().replace(",", "")
    try:
        val = float(s)
    except ValueError:
        return False
    return val != int(val)


def _is_formula_cell(ws, row: int, col: int) -> bool:
    cell = ws.cell(row=row, column=col)
    val = cell.value
    if isinstance(val, str) and val.lstrip().startswith("="):
        return True
    dt = getattr(cell, "data_type", None)
    return dt == "f"


def _is_boolean_cell(feat: dict) -> bool:
    return feat.get("raw_type") == "bool" or feat.get("data_type") == "bool"


def _is_header_like_cell(feat: dict) -> bool:
    row = int(feat.get("row", 0))
    if row > 5:
        return False
    if not feat.get("font_bold"):
        return False
    return feat.get("data_type") != "number"


def _is_total_row_cell(feat: dict) -> bool:
    cv = feat.get("cell_value")
    if cv is None or not isinstance(cv, str):
        return False
    low = cv.lower()
    return any(k in low for k in ("total", "sum", "subtotal"))


def _is_label_cell(feat: dict, col_predominantly_numeric: dict[int, bool]) -> bool:
    c = int(feat.get("col", 0))
    return feat.get("data_type") == "text" and bool(col_predominantly_numeric.get(c, False))


_UNIT_HINT_RE = re.compile(
    r"(%|\$|\bUSD\b|\bEUR\b|\bkg\b|\bMT/year\b|\bMT\b)",
    re.IGNORECASE,
)


def _is_unit_cell(feat: dict) -> bool:
    cv = feat.get("cell_value")
    if cv is None or not isinstance(cv, str):
        return False
    return bool(_UNIT_HINT_RE.search(cv))


def extract_cell_features_v2(
    file_path: str,
    sheet_name: str,
    max_rows: int = 200,
    max_cols: int = 50,
    wb_cache=None,
) -> list[dict]:
    """Like extract_cell_features plus neighbor, density, format cluster, and semantic hints."""
    base = extract_cell_features(file_path, sheet_name, max_rows, max_cols, wb_cache)
    if not base:
        return []

    if wb_cache:
        ws_ref = wb_cache.get_sheet(sheet_name)
        total_rows = ws_ref.max_row or 0
        total_cols = ws_ref.max_column or 0
    else:
        total_rows = 0
        total_cols = 0

    wb_formula = openpyxl.load_workbook(file_path, read_only=False, data_only=False)
    try:
        ws_formula = wb_formula[sheet_name]
        if not wb_cache:
            total_rows = ws_formula.max_row or 0
            total_cols = ws_formula.max_column or 0

        rows_to_use = sample_rows(total_rows, max_rows)
        rows_set = set(rows_to_use)
        cols_to_use_set = set(range(1, min(total_cols, max_cols) + 1))
        cols_to_use_list = sorted(cols_to_use_set)

        cell_map = {(f["row"], f["col"]): f for f in base}

        row_fill = _compute_row_fill_ratios(cell_map, rows_to_use, cols_to_use_set)
        col_fill = _compute_col_fill_ratios(cell_map, rows_set, cols_to_use_list)
        col_pred_num = _compute_col_predominantly_numeric(cell_map, rows_set, cols_to_use_set)

        for feat in base:
            r = int(feat["row"])
            c = int(feat["col"])

            above_empty = _is_neighbor_empty(cell_map, r - 1, c, rows_set, cols_to_use_set)
            below_empty = _is_neighbor_empty(cell_map, r + 1, c, rows_set, cols_to_use_set)
            left_empty = _is_neighbor_empty(cell_map, r, c - 1, rows_set, cols_to_use_set)
            right_empty = _is_neighbor_empty(cell_map, r, c + 1, rows_set, cols_to_use_set)

            above_t = _neighbor_type_or_none(cell_map, r - 1, c, rows_set, cols_to_use_set)
            left_t = _neighbor_type_or_none(cell_map, r, c - 1, rows_set, cols_to_use_set)
            self_dt = str(feat.get("data_type", ""))
            above_differs = above_t is not None and above_t != self_dt
            left_differs = left_t is not None and left_t != self_dt

            feat.update({
                "above_is_empty": above_empty,
                "below_is_empty": below_empty,
                "left_is_empty": left_empty,
                "right_is_empty": right_empty,
                "above_type_differs": above_differs,
                "left_type_differs": left_differs,
                "format_group_id": _stable_format_group_id(feat),
                "is_header_like": _is_header_like_cell(feat),
                "is_integer": _is_integer_cell(feat),
                "is_float": _is_float_cell(feat),
                "is_formula": _is_formula_cell(ws_formula, r, c),
                "is_boolean": _is_boolean_cell(feat),
                "is_total_row": _is_total_row_cell(feat),
                "is_label_cell": _is_label_cell(feat, col_pred_num),
                "is_unit_cell": _is_unit_cell(feat),
                "row_fill_ratio": float(row_fill.get(r, 0.0)),
                "col_fill_ratio": float(col_fill.get(c, 0.0)),
            })
    finally:
        wb_formula.close()

    return base


def extract_cell_features_light(
    file_path: str,
    sheet_name: str,
    max_rows: int = 500,
    max_cols: int = 50,
    wb_cache=None,
) -> list[dict]:
    """Fast extraction of only structural features: bold, border, merge, bg_color."""
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
        wb = None
    else:
        wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
        ws = wb[sheet_name]

    total_rows = ws.max_row or 0
    total_cols = ws.max_column or 0
    if total_rows == 0 or total_cols == 0:
        if wb is not None:
            wb.close()
        return []

    row_limit = min(max_rows, total_rows)
    col_limit = min(max_cols, total_cols)

    merged_map: dict[tuple[int, int], bool] = {}
    merge_range_map: dict[tuple[int, int], str] = {}
    for merged_range in ws.merged_cells.ranges:
        range_str = (
            f"{get_column_letter(merged_range.min_col)}{merged_range.min_row}:"
            f"{get_column_letter(merged_range.max_col)}{merged_range.max_row}"
        )
        for r in range(merged_range.min_row, merged_range.max_row + 1):
            for c in range(merged_range.min_col, merged_range.max_col + 1):
                merged_map[(r, c)] = True
                merge_range_map[(r, c)] = range_str

    features: list[dict] = []
    rows = list(ws.iter_rows(min_row=1, max_row=row_limit, min_col=1, max_col=col_limit))
    for row in rows:
        for cell in row:
            row_idx = cell.row
            col_idx = cell.column
            value = cell.value
            nf = cell.number_format
            cell_val = cell_value_str(value, max_len=50)
            data_type = simple_data_type_light(value, nf)

            features.append({
                "row": row_idx,
                "col": col_idx,
                "font_bold": bool(cell.font.bold) if cell.font else False,
                "has_border": has_border(cell),
                "is_merged_cell": (row_idx, col_idx) in merged_map,
                "merge_range": merge_range_map.get((row_idx, col_idx)),
                "bg_color_rgb": color_to_hex(cell.fill.start_color)
                if cell.fill and cell.fill.start_color
                else None,
                "cell_value": cell_val,
                "data_type": data_type,
            })

    if wb is not None:
        wb.close()
    return features
