"""
LlamaSheets-style cell feature extraction for spreadsheet understanding.

Extracts 30+ features per cell using openpyxl with read_only=False, data_only=True
to access Cell objects with formatting (font, fill, border, alignment).
"""

import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING, Optional

import openpyxl
from openpyxl.utils import get_column_letter

if TYPE_CHECKING:
    from server.services.workbook_cache import WorkbookCache

logger = logging.getLogger(__name__)

# Border style weight mapping (thin=1, medium=2, thick=3)
BORDER_STYLE_SCORES = {
    "thin": 1,
    "medium": 2,
    "thick": 3,
    "mediumDashDot": 2,
    "mediumDashDotDot": 2,
    "mediumDashed": 2,
    "slantDashDot": 2,
    "double": 3,
    "hair": 0,
    "dotted": 0,
    "dashed": 0,
    "dashDot": 0,
    "dashDotDot": 0,
}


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


def _get_border_style_score(cell) -> int:
    """Score 0-3 based on border thickness."""
    if not cell.border:
        return 0
    score = 0
    for side in (cell.border.left, cell.border.right, cell.border.top, cell.border.bottom):
        if side and side.style:
            score = max(score, BORDER_STYLE_SCORES.get(side.style, 1))
    return min(3, score)


def _has_border(cell) -> bool:
    """Check if cell has any border."""
    if not cell.border:
        return False
    for side in (cell.border.left, cell.border.right, cell.border.top, cell.border.bottom):
        if side and side.style:
            return True
    return False


def _color_to_rgb(color) -> Optional[str]:
    """Convert openpyxl color to RGB hex string."""
    if color is None:
        return None
    if hasattr(color, "rgb") and color.rgb:
        s = str(color.rgb)
        if s.startswith("FF"):
            return "#" + s[2:].lower()
        return "#" + s.lower() if len(s) >= 6 else None
    if isinstance(color, str) and len(color) >= 6:
        return "#" + color.lstrip("#").lower()[:6]
    return None


def _infer_data_type(value, number_format: Optional[str]) -> str:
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
            if "%" in nf or "percent" in nf:
                return "number"  # is_percentage handled separately
            if "$" in nf or "currency" in nf or "[$" in nf:
                return "number"  # is_currency handled separately
        return "number"
    if isinstance(value, datetime):
        return "date"
    if isinstance(value, str):
        return "text"
    return "text"


def _number_format_category(number_format: Optional[str]) -> str:
    """Categorize number format: General, Currency, Date, Percentage, etc."""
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


def _is_date_like(value, number_format: Optional[str]) -> bool:
    """Check if value or format suggests date."""
    if isinstance(value, datetime):
        return True
    if number_format:
        nf = str(number_format).lower()
        if "d" in nf or "y" in nf or "m" in nf or "h" in nf or "s" in nf:
            return True
    return False


def _is_percentage(number_format: Optional[str]) -> bool:
    """Check if number format is percentage."""
    if not number_format:
        return False
    return "%" in str(number_format) or "percent" in str(number_format).lower()


def _is_currency(number_format: Optional[str]) -> bool:
    """Check if number format is currency."""
    if not number_format:
        return False
    nf = str(number_format)
    return "$" in nf or "currency" in nf.lower() or "[$" in nf


def _has_special_chars(value) -> bool:
    """Check if text has special/non-alphanumeric chars beyond basic punctuation."""
    if not isinstance(value, str):
        return False
    return bool(re.search(r"[^\w\s.,\-/]", value))


def _has_formatting(cell) -> bool:
    """Check if cell has any formatting (font, fill, border, alignment)."""
    if cell.font and (cell.font.bold or cell.font.italic or (cell.font.size and cell.font.size != 11) or cell.font.color):
        return True
    if cell.fill and cell.fill.fill_type and cell.fill.start_color and str(cell.fill.start_color).upper() not in ("00000000", "FFFFFFFF", "None"):
        return True
    if _has_border(cell):
        return True
    if cell.alignment and (cell.alignment.horizontal != "general" or cell.alignment.vertical != "bottom" or cell.alignment.wrap_text):
        return True
    return False


def _cell_value_str(value, max_len: int = 100) -> Optional[str]:
    """Convert cell value to string, truncated."""
    if value is None:
        return None
    if isinstance(value, datetime):
        s = value.isoformat()
    else:
        s = str(value).strip()
    if not s:
        return None
    return s[:max_len] if len(s) > max_len else s


def extract_cell_features(
    file_path: str,
    sheet_name: str,
    max_rows: int = 200,
    max_cols: int = 50,
    wb_cache: "WorkbookCache | None" = None,
) -> list[dict]:
    """Extract compact feature dict per non-empty cell. Skip cells that are empty AND have no formatting."""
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
            if is_empty and not _has_formatting(cell):
                continue

            coord = cell.coordinate
            nf = cell.number_format

            cell_val_str = _cell_value_str(value)
            data_type = _infer_data_type(value, nf)

            feat = {
                "row": row_idx,
                "col": col_idx,
                "coord": coord,
                "is_first_row": row_idx == 1,
                "is_first_col": col_idx == 1,
                "is_last_row": row_idx == total_rows,
                "is_last_col": col_idx == total_cols,
                "relative_row": (row_idx - 1) / max(1, total_rows - 1) if total_rows > 1 else 0.0,
                "relative_col": (col_idx - 1) / max(1, total_cols - 1) if total_cols > 1 else 0.0,
                "font_bold": cell.font.bold if cell.font else False,
                "font_italic": cell.font.italic if cell.font else False,
                "font_size": cell.font.size if cell.font and cell.font.size else 11,
                "font_color_rgb": _color_to_rgb(cell.font.color) if cell.font and cell.font.color else None,
                "bg_color_rgb": _color_to_rgb(cell.fill.start_color) if cell.fill and cell.fill.start_color else None,
                "has_border": _has_border(cell),
                "border_style_score": _get_border_style_score(cell),
                "is_merged_cell": (row_idx, col_idx) in merged_map,
                "merge_range": merge_range_map.get((row_idx, col_idx)),
                "horizontal_alignment": cell.alignment.horizontal if cell.alignment else "general",
                "vertical_alignment": cell.alignment.vertical if cell.alignment else "bottom",
                "text_wrap": cell.alignment.wrap_text if cell.alignment else False,
                "data_type": data_type,
                "is_date_like": _is_date_like(value, nf),
                "is_percentage": _is_percentage(nf),
                "is_currency": _is_currency(nf),
                "number_format_category": _number_format_category(nf),
                "text_length": len(str(value)) if value is not None else 0,
                "has_special_chars": _has_special_chars(value) if value else False,
                "cell_value": cell_val_str,
                "raw_type": type(value).__name__ if value is not None else "NoneType",
            }
            features.append(feat)

    if not wb_cache:
        wb.close()
    return features


def _simple_data_type_light(value, number_format: Optional[str]) -> str:
    """Map cell to empty | text | number | date for lightweight extraction."""
    dt = _infer_data_type(value, number_format)
    if dt == "bool":
        return "text"
    if dt in ("empty", "text", "number", "date"):
        return dt
    return "text"


def extract_cell_features_light(
    file_path: str,
    sheet_name: str,
    max_rows: int = 500,
    max_cols: int = 50,
    wb_cache: "WorkbookCache | None" = None,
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
            cell_val_str = _cell_value_str(value, max_len=50)
            data_type = _simple_data_type_light(value, nf)

            features.append(
                {
                    "row": row_idx,
                    "col": col_idx,
                    "font_bold": bool(cell.font.bold) if cell.font else False,
                    "has_border": _has_border(cell),
                    "is_merged_cell": (row_idx, col_idx) in merged_map,
                    "merge_range": merge_range_map.get((row_idx, col_idx)),
                    "bg_color_rgb": _color_to_rgb(cell.fill.start_color)
                    if cell.fill and cell.fill.start_color
                    else None,
                    "cell_value": cell_val_str,
                    "data_type": data_type,
                }
            )

    if wb is not None:
        wb.close()
    return features


def extract_cell_features_auto(
    file_path: str,
    sheet_name: str,
    max_rows: int = 200,
    max_cols: int = 50,
    wb_cache: "WorkbookCache | None" = None,
) -> list[dict]:
    """Toggle-aware feature extraction: v2 (40+ features) when enhanced_detection_v2 is ON, else v1."""
    from server.config import get_setting

    if get_setting("enhanced_detection_v2", False):
        from lib.excel.cell_features import extract_cell_features_v2
        logger.debug("Using enhanced cell features v2 for '%s'", sheet_name)
        return extract_cell_features_v2(file_path, sheet_name, max_rows, max_cols, wb_cache)
    return extract_cell_features(file_path, sheet_name, max_rows, max_cols, wb_cache)
