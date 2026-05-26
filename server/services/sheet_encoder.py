"""
SpreadsheetLLM-inspired compact text encoding for LLM consumption.

Targets < 4K tokens. Encodes sheet structure (SKEL), number formats (FMT),
and hints (EMPTY_ROWS, MERGE).

When the ``enhanced_detection_v2`` toggle is ON, ``encode_sheet_auto()``
uses the compressed encoding with enriched v2 cell features automatically.
"""

import logging
import re
from collections import Counter
from datetime import date, datetime
from typing import TYPE_CHECKING, Optional

import openpyxl
from openpyxl.utils import get_column_letter, column_index_from_string

from server.services.cell_features import extract_cell_features

if TYPE_CHECKING:
    from server.services.workbook_cache import WorkbookCache

logger = logging.getLogger(__name__)


def _load_sheet_grid(
    file_path: str,
    sheet_name: str,
    max_rows: int,
    max_cols: int,
    wb_cache: "WorkbookCache | None" = None,
):
    """Load sheet as grid of values and merged info. Uses read_only=False for styling."""
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
        ws = wb[sheet_name]
    total_rows = ws.max_row or 0
    total_cols = ws.max_column or 0

    merged_top_left: dict[tuple[int, int], str] = {}
    for mr in ws.merged_cells.ranges:
        tl = (mr.min_row, mr.min_col)
        range_str = f"{get_column_letter(mr.min_col)}{mr.min_row}:{get_column_letter(mr.max_col)}{mr.max_row}"
        merged_top_left[tl] = range_str
        for r in range(mr.min_row, mr.max_row + 1):
            for c in range(mr.min_col, mr.max_col + 1):
                if (r, c) != tl:
                    merged_top_left[(r, c)] = range_str

    rows_to_load = min(total_rows, max_rows)
    cols_to_load = min(total_cols, max_cols)

    grid: list[list[tuple[object, dict]]] = []
    for r in range(1, rows_to_load + 1):
        row_data = []
        for c in range(1, cols_to_load + 1):
            cell = ws.cell(row=r, column=c)
            val = cell.value
            info: dict = {}
            if cell.font:
                info["bold"] = cell.font.bold
                info["size"] = cell.font.size or 11
            if cell.border:
                has_b = any(
                    getattr(cell.border, s) and getattr(getattr(cell.border, s), "style", None)
                    for s in ("left", "right", "top", "bottom")
                )
                info["border"] = has_b
            if (r, c) in merged_top_left:
                info["merge_range"] = merged_top_left[(r, c)]
            info["number_format"] = cell.number_format
            row_data.append((val, info))
        grid.append(row_data)

    if not wb_cache:
        wb.close()
    return grid, total_rows, total_cols


def _grid_from_cell_features(cell_features: list[dict]) -> tuple[list[list[tuple[object, dict]]], int, int]:
    """Build grid and dimensions from cell_features."""
    if not cell_features:
        return [], 0, 0
    max_row = max(f["row"] for f in cell_features)
    max_col = max(f["col"] for f in cell_features)
    grid = [[(None, {}) for _ in range(max_col)] for _ in range(max_row)]
    for f in cell_features:
        r, c = f["row"], f["col"]
        val = f.get("cell_value")
        if val is None and f.get("data_type") != "empty":
            val = ""
        info = {
            "bold": f.get("font_bold", False),
            "size": f.get("font_size", 11),
            "border": f.get("has_border", False),
            "merge_range": f.get("merge_range"),
            "number_format": f.get("number_format_category", "General"),
        }
        grid[r - 1][c - 1] = (val, info)
    return grid, max_row, max_col


def _classify_row(
    row_idx: int,
    row_data: list[tuple[object, dict]],
    total_rows: int,
    total_cols: int,
) -> str:
    """Classify row as TITLE, HDR, DATA, or EMPTY."""
    values = [v for v, _ in row_data]
    infos = [i for _, i in row_data]

    is_all_empty = all(
        v is None or (isinstance(v, str) and str(v).strip() == "")
        for v in values
    )
    if is_all_empty:
        return "EMPTY"

    # TITLE: merged spanning 3+ cols, or large font (>14pt), or bold + first 3 rows
    for _, info in row_data:
        merge_range = info.get("merge_range")
        if merge_range:
            try:
                parts = str(merge_range).split(":")
                if len(parts) == 2:
                    c1 = parts[0][0] if parts[0][0].isalpha() else parts[0][:1]
                    c2 = parts[1][0] if parts[1][0].isalpha() else parts[1][:1]
                    c1_letter = "".join(c for c in parts[0] if c.isalpha())
                    c2_letter = "".join(c for c in parts[1] if c.isalpha())
                    if c1_letter and c2_letter:
                        span = column_index_from_string(c2_letter) - column_index_from_string(c1_letter) + 1
                        if span >= 3:
                            return "TITLE"
            except Exception:
                pass
        if info.get("size", 11) and info.get("size", 11) > 14:
            return "TITLE"
        if info.get("bold") and row_idx == 1:
            return "TITLE"

    # HDR: bold + has_border, or (bold or border) AND 80%+ cells are non-null short strings
    bold_count = sum(1 for _, i in row_data if i.get("bold"))
    border_count = sum(1 for _, i in row_data if i.get("border"))
    if bold_count > 0 and border_count > 0:
        return "HDR"

    non_empty = [v for v in values if v is not None and (not isinstance(v, str) or str(v).strip())]
    short_strings = [
        v for v in non_empty
        if isinstance(v, str) and len(str(v).strip()) <= 50
    ]
    has_formatting = bold_count > 0 or border_count > 0
    if has_formatting and len(row_data) > 0 and len(short_strings) / len(row_data) >= 0.8:
        return "HDR"

    return "DATA"


def _format_cell_value(val) -> str:
    """Format cell value for display."""
    if val is None:
        return ""
    if isinstance(val, float) and val == int(val):
        return str(int(val))
    return str(val).strip()[:80]


def _parse_merge_span(merge_range: Optional[str]) -> Optional[int]:
    """Parse merge range like 'A1:D1' to get column span."""
    if not merge_range:
        return None
    try:
        parts = str(merge_range).split(":")
        if len(parts) == 2:
            c1 = "".join(c for c in parts[0] if c.isalpha())
            c2 = "".join(c for c in parts[1] if c.isalpha())
            if c1 and c2:
                return column_index_from_string(c2) - column_index_from_string(c1) + 1
    except Exception:
        pass
    return None


def _is_merge_top_left(merge_range: Optional[str], row_idx: int, col_idx: int) -> bool:
    """Check if (row_idx, col_idx) is the top-left of the merge range."""
    if not merge_range:
        return False
    try:
        parts = str(merge_range).split(":")
        if len(parts) == 2:
            start = parts[0]
            r_str = "".join(c for c in start if c.isdigit())
            c_str = "".join(c for c in start if c.isalpha())
            if r_str and c_str:
                mr_row = int(r_str)
                mr_col = column_index_from_string(c_str)
                return row_idx == mr_row and col_idx == mr_col
    except Exception:
        pass
    return False


def _row_to_display(row_data: list[tuple[object, dict]], row_idx: int = 1) -> str:
    """Convert row to pipe-separated display string. Collapse merged cells."""
    parts = []
    col_idx = 1
    while col_idx <= len(row_data):
        cell_idx = col_idx - 1
        val, info = row_data[cell_idx]
        merge_range = info.get("merge_range")
        span = _parse_merge_span(merge_range) if merge_range else None
        is_tl = _is_merge_top_left(merge_range, row_idx, col_idx)
        if span and span > 1 and is_tl:
            parts.append(_format_cell_value(val))
            col_idx += span
        elif span and span > 1 and not is_tl:
            col_idx += 1
        else:
            parts.append(_format_cell_value(val))
            col_idx += 1
    return " | ".join(parts)


def encode_sheet(
    file_path: str,
    sheet_name: str,
    cell_features: Optional[list[dict]] = None,
    max_rows: int = 200,
    max_cols: int = 50,
    wb_cache: "WorkbookCache | None" = None,
) -> str:
    """Encode sheet into compact text for LLM consumption."""
    if cell_features is None:
        cell_features = extract_cell_features(
            file_path, sheet_name, max_rows, max_cols, wb_cache=wb_cache
        )

    grid, total_rows, total_cols = _grid_from_cell_features(cell_features)
    if not grid:
        grid, total_rows, total_cols = _load_sheet_grid(
            file_path, sheet_name, max_rows, max_cols, wb_cache=wb_cache
        )

    if not grid:
        return f"[SHEET: {sheet_name} | 0 rows x 0 cols]\n# SKEL\n(empty)"

    # Build merged ranges for hints (from cell_features or load file)
    merge_hints: list[str] = []
    if cell_features:
        seen: set[str] = set()
        for f in cell_features:
            mr = f.get("merge_range")
            if mr and mr not in seen:
                seen.add(mr)
                merge_hints.append(mr)
    else:
        if wb_cache:
            ws = wb_cache.get_sheet(sheet_name)
        else:
            wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
            ws = wb[sheet_name]
        for mr in ws.merged_cells.ranges:
            merge_hints.append(f"{get_column_letter(mr.min_col)}{mr.min_row}:{get_column_letter(mr.max_col)}{mr.max_row}")
        if not wb_cache:
            wb.close()

    # Classify rows
    row_types: list[str] = []
    for r, row_data in enumerate(grid):
        row_types.append(_classify_row(r + 1, row_data, total_rows, total_cols))

    # Collect number formats
    fmt_set: dict[str, int] = {}
    for row_data in grid:
        for _, info in row_data:
            nf = info.get("number_format") or "General"
            nf_str = str(nf)
            if nf_str and nf_str != "General":
                fmt_set[nf_str] = fmt_set.get(nf_str, 0) + 1
    fmt_list = [f"F{i}: {k}" for i, k in enumerate(sorted(fmt_set.keys(), key=lambda x: -fmt_set[x]))]

    # Build SKEL with collapsing
    lines: list[str] = []
    lines.append(f"[SHEET: {sheet_name} | {total_rows} rows x {total_cols} cols]")
    lines.append("")
    lines.append("# SKEL")

    empty_rows: list[int] = []
    i = 0
    while i < len(grid):
        rtype = row_types[i]
        row_num = i + 1

        if rtype == "EMPTY":
            empty_rows.append(row_num)
            j = i
            while j < len(grid) and row_types[j] == "EMPTY":
                j += 1
            if j - i > 1:
                lines.append(f"R{row_num}-R{j}: [EMPTY x{j - i}]")
            else:
                lines.append(f"R{row_num}: [EMPTY]")
            i = j
            continue

        if rtype == "TITLE":
            row_data = grid[i]
            merge_info = ""
            for _, info in row_data:
                if info.get("merge_range"):
                    merge_info = f",merged:{info['merge_range']}"
                    break
            bold_info = ",bold" if any(info.get("bold") for _, info in row_data) else ""
            disp = _row_to_display(row_data, row_num).strip()
            lines.append(f"R{row_num}: [TITLE{bold_info}{merge_info}] \"{disp}\"")
            i += 1
            continue

        if rtype == "HDR":
            row_data = grid[i]
            bold_info = ",bold" if any(info.get("bold") for _, info in row_data) else ""
            border_info = ",border" if any(info.get("border") for _, info in row_data) else ""
            disp = _row_to_display(row_data, row_num)
            lines.append(f"R{row_num}: [HDR{bold_info}{border_info}] {disp}")
            i += 1
            continue

        # DATA
        j = i
        while j < len(grid) and row_types[j] == "DATA":
            j += 1
        data_run_len = j - i

        show_full = min(3, data_run_len)
        for k in range(show_full):
            row_data = grid[i + k]
            disp = _row_to_display(row_data, i + k + 1)
            lines.append(f"R{i + k + 1}: [DATA] {disp}")

        if data_run_len > show_full:
            lines.append(f"R{i + show_full + 1}-R{j}: [DATA x{data_run_len - show_full}]")
            step = 20
            sampled = list(range(i + show_full + step, j, step))[:5]
            for idx in sampled:
                row_data = grid[idx]
                disp = _row_to_display(row_data, idx + 1)
                lines.append(f"R{idx + 1}: [DATA] {disp}")

        i = j

    lines.append("")
    lines.append("# FMT")
    if fmt_list:
        for line in fmt_list:
            lines.append(line)
    else:
        lines.append("F0: General")

    lines.append("")
    lines.append("# HINTS")
    if empty_rows:
        lines.append(f"EMPTY_ROWS: {', '.join(map(str, empty_rows[:50]))}" + (" ..." if len(empty_rows) > 50 else ""))
    for m in merge_hints[:20]:
        lines.append(f"MERGE: {m}")

    return "\n".join(lines)


def encode_sheet_sampled(
    file_path: str,
    sheet_name: str,
    dense_rows: int = 30,
    sample_interval: int = 10,
    max_cols: int = 60,
    cell_features: Optional[list[dict]] = None,
    wb_cache: "WorkbookCache | None" = None,
) -> str:
    """Sampled full-sheet encoding for structure analysis.

    Includes rows 1-dense_rows verbatim, then every sample_interval-th row,
    plus rows adjacent to empty rows (section boundaries). Stays within
    ~4K tokens while covering the full sheet structure.
    """
    if cell_features:
        grid, total_rows, total_cols = _grid_from_cell_features(cell_features)
    else:
        grid, total_rows, total_cols = _load_sheet_grid(
            file_path, sheet_name, max_rows=2000, max_cols=max_cols, wb_cache=wb_cache
        )

    if not grid:
        return f"SHEET: {sheet_name} (empty)"

    # Determine which rows to include
    row_classifications: list[str] = []
    for idx, row_data in enumerate(grid):
        row_classifications.append(_classify_row(idx + 1, row_data, total_rows, total_cols))

    included_rows: set[int] = set()
    # Dense: rows 1..dense_rows
    for i in range(min(dense_rows, len(grid))):
        included_rows.add(i)
    # Sampled: every sample_interval-th row after dense
    for i in range(dense_rows, len(grid), sample_interval):
        included_rows.add(i)
    # Boundary context: always include rows adjacent to EMPTY rows
    for i, cls in enumerate(row_classifications):
        if cls == "EMPTY":
            included_rows.add(i)
            if i > 0:
                included_rows.add(i - 1)
            if i + 1 < len(grid):
                included_rows.add(i + 1)
            if i + 2 < len(grid):
                included_rows.add(i + 2)

    # Build encoded output
    parts: list[str] = []
    parts.append(
        f"SHEET: {sheet_name} ({total_rows}r x {total_cols}c) SAMPLED: "
        f"{len(included_rows)}/{len(grid)} rows"
    )
    parts.append("")

    sorted_rows = sorted(included_rows)
    prev_idx = -1
    for idx in sorted_rows:
        if idx >= len(grid):
            continue

        # Mark gaps
        if prev_idx >= 0 and idx - prev_idx > 1:
            parts.append(f"  ... ({idx - prev_idx - 1} rows omitted) ...")

        row_data = grid[idx]
        cls = row_classifications[idx]
        row_num = idx + 1

        if cls == "EMPTY":
            parts.append(f"R{row_num}: [EMPTY_ROW]")
            prev_idx = idx
            continue

        # Check if this row looks like a section header (single non-null text value)
        values = [v for v, _ in row_data]
        non_null = [(i, v) for i, v in enumerate(values) if v is not None and str(v).strip()]

        if len(non_null) == 1 and isinstance(non_null[0][1], str) and len(str(non_null[0][1])) < 40:
            ci = non_null[0][0]
            col_letter = get_column_letter(ci + 1)
            parts.append(f"R{row_num}: [SECTION col={col_letter}] {non_null[0][1]}")
        else:
            # Build compact row representation
            cells: list[str] = []
            for ci, (val, info) in enumerate(row_data):
                if val is None or (isinstance(val, str) and not str(val).strip()):
                    continue
                col_letter = get_column_letter(ci + 1)
                fv = _format_cell_value(val)
                if not fv:
                    continue
                prefix = ""
                if info.get("bold"):
                    prefix = "*"
                cells.append(f"{col_letter}:{prefix}{fv}")

            tag = f"[{cls}]" if cls in ("TITLE", "HDR") else ""
            parts.append(f"R{row_num}: {tag} {' | '.join(cells[:30])}")

        prev_idx = idx

    return "\n".join(parts)


# --- SheetCompressor (structural anchors + inverse index + column type aggregation) ---

_SAMPLE_INTERVAL_ROWS = 50


def _cell_value_kind(val: object, info: dict) -> str:
    """Coarse value kind for row-pattern comparison and column typing."""
    if val is None or (isinstance(val, str) and str(val).strip() == ""):
        return "empty"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, (datetime, date)):
        return "date"
    nf = str(info.get("number_format") or "")
    lnf = nf.lower()
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if any(x in lnf for x in ("%", "percent")):
            return "pct"
        if "$" in nf or "currency" in lnf:
            return "currency"
        if any(x in lnf for x in ("d", "y", "m")) and "@" not in lnf:
            return "date"
        return "number"
    if isinstance(val, str):
        return "text"
    return "text"


def _row_kind_pattern(row_data: list[tuple[object, dict]]) -> tuple[str, ...]:
    return tuple(_cell_value_kind(v, i) for v, i in row_data)


def _find_structural_anchors(
    grid: list[list[tuple[object, dict]]],
    row_types: list[str],
) -> list[int]:
    """Identify anchor row indices: headers, section breaks, format transitions, first/last data rows."""
    n = len(grid)
    anchors: set[int] = set()

    for i in range(n):
        rt = row_types[i]
        if rt == "TITLE":
            anchors.add(i)
        elif rt == "HDR":
            anchors.add(i)
        elif rt == "EMPTY":
            anchors.add(i)
        elif rt == "DATA":
            prev_t = row_types[i - 1] if i > 0 else "START"
            if prev_t in ("HDR", "TITLE", "EMPTY", "START"):
                anchors.add(i)
            nxt_t = row_types[i + 1] if i + 1 < n else "END"
            if nxt_t in ("EMPTY", "TITLE", "HDR", "END"):
                anchors.add(i)
            if i > 0 and row_types[i - 1] == "DATA":
                if _row_kind_pattern(grid[i]) != _row_kind_pattern(grid[i - 1]):
                    anchors.add(i)
                    anchors.add(i - 1)
            if (i + 1) % _SAMPLE_INTERVAL_ROWS == 0:
                anchors.add(i)

    return sorted(anchors)


def _column_ranges_from_sorted_rows(rows: list[int], col_letter: str) -> list[str]:
    """Merge consecutive 1-based row numbers into A1-style column ranges."""
    if not rows:
        return []
    rows = sorted(set(rows))
    out: list[str] = []
    start = prev = rows[0]
    for x in rows[1:]:
        if x == prev + 1:
            prev = x
        else:
            out.append(f"{col_letter}{start}:{col_letter}{prev}" if start != prev else f"{col_letter}{start}")
            start = prev = x
    out.append(f"{col_letter}{start}:{col_letter}{prev}" if start != prev else f"{col_letter}{start}")
    return out


def _format_inv_value(val: object) -> str:
    s = _format_cell_value(val) if val is not None else ""
    return s.replace('"', "'")[:120]


def _build_inverse_index(
    grid: list[list[tuple[object, dict]]],
    col_count: int,
    anchor_rows: set[int],
    row_types: list[str],
) -> dict[int, dict[str, list[str]]]:
    """For each column, map repeated values to cell address ranges (non-anchor DATA rows only)."""
    result: dict[int, dict[str, list[str]]] = {}

    for c in range(col_count):
        by_val: dict[str, list[int]] = {}
        for r in range(len(grid)):
            if row_types[r] != "DATA":
                continue
            if r in anchor_rows:
                continue
            row = grid[r]
            if c >= len(row):
                continue
            val, _ = row[c]
            if val is None or (isinstance(val, str) and str(val).strip() == ""):
                continue
            key = _format_inv_value(val)
            if not key:
                continue
            by_val.setdefault(key, []).append(r + 1)

        col_map: dict[str, list[str]] = {}
        col_letter = get_column_letter(c + 1)
        for key, row_nums in by_val.items():
            if len(row_nums) < 3:
                continue
            col_map[key] = _column_ranges_from_sorted_rows(row_nums, col_letter)

        if col_map:
            result[c] = col_map

    return result


def _slug_header_label(header: str, col_idx: int) -> str:
    raw = header.strip() or f"col{col_idx}"
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_").lower()
    return slug[:24] if slug else f"c{col_idx}"


def _resolve_headers_and_data_start(
    grid: list[list[tuple[object, dict]]],
    row_types: list[str],
) -> tuple[list[str], int]:
    """First HDR row supplies headers; first DATA row index (1-based) is data_start."""
    for i, rt in enumerate(row_types):
        if rt == "HDR":
            disp = _row_to_display(grid[i], i + 1)
            headers = [p.strip() for p in disp.split("|")]
            for j in range(i + 1, len(grid)):
                if row_types[j] == "DATA":
                    return headers, j + 1
            return headers, min(len(grid) + 1, len(grid) or 1)
    if grid:
        disp = _row_to_display(grid[0], 1)
        headers = [p.strip() for p in disp.split("|")]
        for j in range(1, len(grid)):
            if row_types[j] == "DATA":
                return headers, j + 1
        return headers, 2 if len(grid) >= 2 else 1
    return [], 1


def _aggregate_column_types(
    grid: list[list[tuple[object, dict]]],
    headers: list[str],
    data_start: int,
    row_types: list[str],
) -> str:
    """Encode column type patterns: COLS: A=text(name,max=40) B=currency(USD) ..."""
    if not grid:
        return "COLS:"

    max_cols = len(grid[0])
    parts: list[str] = []

    for c in range(max_cols):
        letter = get_column_letter(c + 1)
        hdr = headers[c] if c < len(headers) else f"col{c + 1}"
        label = _slug_header_label(hdr, c + 1)

        kinds: list[str] = []
        texts: list[str] = []
        nums: list[float] = []
        nf_samples: list[str] = []
        date_fmt_hint = "YYYY-MM-DD"

        for r in range(max(0, data_start - 1), len(grid)):
            if row_types[r] != "DATA":
                continue
            if c >= len(grid[r]):
                continue
            val, info = grid[r][c]
            kinds.append(_cell_value_kind(val, info))
            nf = str(info.get("number_format") or "")
            if nf and nf != "General":
                nf_samples.append(nf)
            k = _cell_value_kind(val, info)
            if k == "text" and val is not None:
                texts.append(str(val).strip())
            if k in ("number", "currency", "pct") and isinstance(val, (int, float)) and not isinstance(val, bool):
                nums.append(float(val))

        if not kinds:
            parts.append(f"{letter}=empty")
            continue

        cnt = Counter(kinds)
        predominant, _ = cnt.most_common(1)[0]

        if predominant == "empty" and len(cnt) > 1:
            predominant = max((k for k in cnt if k != "empty"), key=lambda x: cnt[x], default="empty")

        if predominant == "text":
            max_len = max((len(t) for t in texts), default=0)
            parts.append(f"{letter}=text({label},max={max_len})")
        elif predominant == "date":
            parts.append(f"{letter}=date({date_fmt_hint})")
        elif predominant in ("currency",):
            sym = "USD" if any("$" in x for x in nf_samples) else "num"
            parts.append(f"{letter}=currency({sym})")
        elif predominant == "pct":
            parts.append(f"{letter}=percentage")
        elif predominant == "number":
            if nums:
                lo, hi = min(nums), max(nums)
                parts.append(f"{letter}=number({lo:.2f}-{hi:.2f})")
            else:
                parts.append(f"{letter}=number")
        elif predominant == "bool":
            parts.append(f"{letter}=bool")
        else:
            parts.append(f"{letter}=mixed")

    return "COLS: " + " ".join(parts)


def _collect_merge_hints_compressed(
    file_path: str,
    sheet_name: str,
    cell_features: Optional[list[dict]],
    wb_cache: "WorkbookCache | None" = None,
) -> list[str]:
    merge_hints: list[str] = []
    if cell_features:
        seen: set[str] = set()
        for f in cell_features:
            mr = f.get("merge_range")
            if mr and mr not in seen:
                seen.add(mr)
                merge_hints.append(mr)
    else:
        if wb_cache:
            ws = wb_cache.get_sheet(sheet_name)
        else:
            wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
            ws = wb[sheet_name]
        for mr in ws.merged_cells.ranges:
            merge_hints.append(
                f"{get_column_letter(mr.min_col)}{mr.min_row}:{get_column_letter(mr.max_col)}{mr.max_row}"
            )
        if not wb_cache:
            wb.close()
    return merge_hints


def _structure_line_for_row(
    grid: list[list[tuple[object, dict]]],
    row_types: list[str],
    i: int,
) -> str:
    row_num = i + 1
    rtype = row_types[i]
    row_data = grid[i]

    if rtype == "EMPTY":
        return f"R{row_num}: [EMPTY]"

    if rtype == "TITLE":
        merge_info = ""
        for _, info in row_data:
            if info.get("merge_range"):
                merge_info = f",merged:{info['merge_range']}"
                break
        bold_info = ",bold" if any(info.get("bold") for _, info in row_data) else ""
        disp = _row_to_display(row_data, row_num).strip()
        return f"R{row_num}: [TITLE{bold_info}{merge_info}] \"{disp}\""

    if rtype == "HDR":
        bold_info = ",bold" if any(info.get("bold") for _, info in row_data) else ""
        border_info = ",border" if any(info.get("border") for _, info in row_data) else ""
        disp = _row_to_display(row_data, row_num)
        return f"R{row_num}: [HDR{bold_info}{border_info}] {disp}"

    disp = _row_to_display(row_data, row_num)
    return f"R{row_num}: [DATA] {disp}"


_MIN_ROWS_FOR_INVERSE_INDEX = 10
_MIN_REPEAT_COUNT_FOR_INVERSE = 5
_MIN_DATA_ROWS_FOR_FORMAT_AGG = 10


def encode_sheet_compressed(
    file_path: str,
    sheet_name: str,
    cell_features: Optional[list[dict]] = None,
    max_rows: int = 500,
    max_cols: int = 60,
    wb_cache: "WorkbookCache | None" = None,
) -> str:
    """SpreadsheetLLM SheetCompressor: adaptive compression via structural anchors,
    conditional inverse index, and conditional format aggregation.

    Adaptive rules to avoid negative compression on small sheets:
    - Inverse index only when >= 10 data rows AND repeated values >= 5
    - Column type aggregation only when >= 10 data rows
    - Small sheets (< 10 rows) get structure-only encoding
    """
    if cell_features is None:
        cell_features = extract_cell_features(file_path, sheet_name, max_rows, max_cols, wb_cache=wb_cache)

    grid, total_rows, total_cols = _grid_from_cell_features(cell_features)
    if not grid:
        grid, total_rows, total_cols = _load_sheet_grid(file_path, sheet_name, max_rows, max_cols, wb_cache=wb_cache)

    if not grid:
        return f"[SHEET: {sheet_name} | 0 rows x 0 cols | COMPRESSED]\n# STRUCTURE\n(empty)"

    row_types: list[str] = []
    for r, row_data in enumerate(grid):
        row_types.append(_classify_row(r + 1, row_data, total_rows, total_cols))

    anchor_list = _find_structural_anchors(grid, row_types)
    anchor_rows = set(anchor_list)

    headers, data_start = _resolve_headers_and_data_start(grid, row_types)
    data_row_count = sum(1 for t in row_types if t == "DATA")

    use_inverse_index = data_row_count >= _MIN_ROWS_FOR_INVERSE_INDEX
    use_format_agg = data_row_count >= _MIN_DATA_ROWS_FOR_FORMAT_AGG

    inverse: dict[int, dict[str, list[str]]] = {}
    if use_inverse_index:
        inverse = _build_inverse_index(grid, len(grid[0]), anchor_rows, row_types)
        inverse = {c: v for c, v in inverse.items() if any(len(ranges) >= 1 for ranges in v.values())}

    merge_hints = _collect_merge_hints_compressed(file_path, sheet_name, cell_features, wb_cache=wb_cache)

    empty_rows_1b = [i + 1 for i, t in enumerate(row_types) if t == "EMPTY"]
    data_row_indices = [i for i, t in enumerate(row_types) if t == "DATA"]
    omitted_data = sum(1 for i in data_row_indices if i not in anchor_rows)

    lines: list[str] = []
    lines.append(f"[SHEET: {sheet_name} | {total_rows} rows x {total_cols} cols | COMPRESSED]")
    lines.append("")
    lines.append("# STRUCTURE")
    for i in anchor_list:
        lines.append(_structure_line_for_row(grid, row_types, i))
    if omitted_data > 0:
        lines.append(f"  ... {omitted_data} homogeneous data rows omitted (anchors shown above) ...")

    if use_format_agg:
        col_types_line = _aggregate_column_types(grid, headers, data_start, row_types)
        lines.append("")
        lines.append("# COLUMN_TYPES")
        lines.append(col_types_line)

    if use_inverse_index and inverse:
        lines.append("")
        lines.append("# INVERSE_INDEX")
        for c in sorted(inverse.keys()):
            col_letter = get_column_letter(c + 1)
            segments: list[str] = []
            for val in sorted(inverse[c].keys()):
                ranges = inverse[c][val]
                seg = " | ".join(ranges)
                segments.append(f'"{val}" -> {seg}')
            lines.append(f"INV_{col_letter}: " + " | ".join(segments))

    lines.append("")
    lines.append("# HINTS")
    if empty_rows_1b:
        lines.append(f"EMPTY_ROWS: {len(empty_rows_1b)}")
    for m in merge_hints[:20]:
        lines.append(f"MERGE: {m}")

    return "\n".join(lines)


def encode_sheet_auto(
    file_path: str,
    sheet_name: str,
    cell_features: Optional[list[dict]] = None,
    max_rows: int = 500,
    max_cols: int = 60,
    wb_cache: "WorkbookCache | None" = None,
) -> tuple[str, str]:
    """Toggle-aware encoding: returns (encoded_text, encoding_mode).

    When ``enhanced_detection_v2`` is ON:
    - Uses v2 cell features (40+) if none were provided
    - Always uses compressed encoding (anchors + inverse index)
    - Returns mode ``"v2_compressed"``

    When OFF:
    - Picks the shorter of compressed vs standard encoding
    - Returns mode ``"compressed"`` or ``"standard"``
    """
    from server.config import get_setting

    enhanced = get_setting("enhanced_detection_v2", False)

    if enhanced:
        if cell_features is None:
            from server.services.cell_features import extract_cell_features_auto
            cell_features = extract_cell_features_auto(file_path, sheet_name, max_rows, max_cols, wb_cache)

        compressed = encode_sheet_compressed(
            file_path, sheet_name, cell_features=cell_features,
            max_rows=max_rows, max_cols=max_cols, wb_cache=wb_cache,
        )
        token_est = len(compressed.split())
        logger.debug("v2 compressed encoding for '%s': ~%d tokens", sheet_name, token_est)
        return compressed, "v2_compressed"

    if cell_features is None:
        cell_features = extract_cell_features(file_path, sheet_name, max_rows, max_cols, wb_cache=wb_cache)

    compressed = encode_sheet_compressed(
        file_path, sheet_name, cell_features=cell_features,
        max_rows=max_rows, max_cols=max_cols, wb_cache=wb_cache,
    )
    standard = encode_sheet(
        file_path, sheet_name, cell_features=cell_features,
        max_rows=min(max_rows, 200), max_cols=max_cols, wb_cache=wb_cache,
    )

    if compressed and "(empty)" not in compressed[:50]:
        if len(compressed.split()) <= len(standard.split()):
            return compressed, "compressed"
    if standard:
        return standard, "standard"
    return compressed or "", "compressed"
