"""Spreadsheet heuristic helpers: border components, section headers, region splitting.

These are detector-agnostic building blocks extracted from the formatting-aware
and heuristic table detectors.  They operate on lightweight cell-feature grids
(dict keyed by (row, col)) or raw row lists.
"""

from collections import Counter, deque
from typing import Optional

from openpyxl.utils import column_index_from_string


def build_light_grid(
    light_features: list[dict],
) -> tuple[dict[tuple[int, int], dict], int, int]:
    """Index light cell features by (row, col) and return (grid, max_row, max_col)."""
    if not light_features:
        return {}, 0, 0
    max_r = max(f["row"] for f in light_features)
    max_c = max(f["col"] for f in light_features)
    grid: dict[tuple[int, int], dict] = {}
    for f in light_features:
        grid[(f["row"], f["col"])] = f
    return grid, max_r, max_c


def border_components_bboxes(
    grid: dict[tuple[int, int], dict],
) -> list[tuple[int, int, int, int]]:
    """4-connected components on bordered cells; return each bbox as (min_r, max_r, min_c, max_c)."""
    border_cells = {(r, c) for (r, c), f in grid.items() if f.get("has_border")}
    if not border_cells:
        return []
    visited: set[tuple[int, int]] = set()
    bboxes: list[tuple[int, int, int, int]] = []
    for start in border_cells:
        if start in visited:
            continue
        q: deque[tuple[int, int]] = deque([start])
        visited.add(start)
        comp: set[tuple[int, int]] = set()
        while q:
            r, c = q.popleft()
            comp.add((r, c))
            for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                nr, nc = r + dr, c + dc
                n = (nr, nc)
                if n in border_cells and n not in visited:
                    visited.add(n)
                    q.append(n)
        rs = [r for r, _ in comp]
        cs = [c for _, c in comp]
        bboxes.append((min(rs), max(rs), min(cs), max(cs)))
    return bboxes


def _merge_col_span(merge_range: Optional[str]) -> int:
    if not merge_range or ":" not in str(merge_range):
        return 1
    try:
        parts = str(merge_range).split(":")
        c1 = "".join(c for c in parts[0] if c.isalpha())
        c2 = "".join(c for c in parts[1] if c.isalpha())
        if c1 and c2:
            return column_index_from_string(c2) - column_index_from_string(c1) + 1
    except Exception:
        pass
    return 1


def _is_merge_top_left(merge_range: Optional[str], row: int, col: int) -> bool:
    if not merge_range or ":" not in str(merge_range):
        return False
    try:
        parts = str(merge_range).split(":")
        start = parts[0]
        r_str = "".join(x for x in start if x.isdigit())
        c_str = "".join(x for x in start if x.isalpha())
        if r_str and c_str:
            return int(r_str) == row and column_index_from_string(c_str) == col
    except Exception:
        return False
    return False


def section_header_rows(
    grid: dict[tuple[int, int], dict],
    min_r: int,
    max_r: int,
    min_c: int,
    max_c: int,
) -> set[int]:
    """Rows that are section titles: single text cell, bold, merged across 3+ columns."""
    section: set[int] = set()
    for r in range(min_r, max_r + 1):
        non_empty: list[tuple[int, dict]] = []
        for c in range(min_c, max_c + 1):
            f = grid.get((r, c))
            if f and f.get("cell_value"):
                non_empty.append((c, f))
        if len(non_empty) != 1:
            continue
        _, f = non_empty[0]
        if f.get("font_bold") and _merge_col_span(f.get("merge_range")) >= 3:
            section.add(r)
    return section


def color_break_rows(
    grid: dict[tuple[int, int], dict],
    min_r: int,
    max_r: int,
    min_c: int,
    max_c: int,
) -> set[int]:
    """Rows where background color differs from the same column on the previous row."""
    breaks: set[int] = set()
    prev_bg: dict[int, Optional[str]] = {}
    for r in range(min_r, max_r + 1):
        row_bgs: list[Optional[str]] = []
        for c in range(min_c, max_c + 1):
            f = grid.get((r, c))
            row_bgs.append(f.get("bg_color_rgb") if f else None)
        if r > min_r:
            for c in range(min_c, max_c + 1):
                idx = c - min_c
                cur = row_bgs[idx]
                pr = prev_bg.get(c)
                if cur != pr and (cur is not None or pr is not None):
                    breaks.add(r)
                    break
        for c in range(min_c, max_c + 1):
            prev_bg[c] = row_bgs[c - min_c]
    return breaks


def hierarchical_header_pattern(
    grid: dict[tuple[int, int], dict],
    r: int,
    min_c: int,
    max_c: int,
    max_abs_row: int,
) -> bool:
    """Row r has a merged span; row r+1 has sub-columns under it."""
    if r + 1 > max_abs_row:
        return False
    for c in range(min_c, max_c + 1):
        f = grid.get((r, c))
        if not f or not f.get("merge_range"):
            continue
        if not _is_merge_top_left(f["merge_range"], r, c):
            continue
        span = _merge_col_span(f["merge_range"])
        if span < 2:
            continue
        under = sum(
            1
            for cc in range(c, min(c + span, max_c + 1))
            if (grid.get((r + 1, cc)) or {}).get("cell_value")
        )
        if under >= 2:
            return True
    return False


def row_has_header_signal(
    grid: dict[tuple[int, int], dict],
    r: int,
    min_c: int,
    max_c: int,
) -> bool:
    """Check if row has header-like formatting: >= 50% bold AND >= 50% bordered."""
    cells = [grid.get((r, c)) for c in range(min_c, max_c + 1)]
    non_empty = [f for f in cells if f and f.get("cell_value")]
    if not non_empty:
        return False
    bold_n = sum(1 for f in non_empty if f.get("font_bold"))
    border_n = sum(1 for f in non_empty if f.get("has_border"))
    return bold_n >= len(non_empty) * 0.5 and border_n >= len(non_empty) * 0.5


def region_color_consistent(
    grid: dict[tuple[int, int], dict],
    min_r: int,
    max_r: int,
    min_c: int,
    max_c: int,
) -> bool:
    """Check if >= 80% of colored cells share the same background."""
    colors: list[str] = []
    for r in range(min_r, max_r + 1):
        for c in range(min_c, max_c + 1):
            f = grid.get((r, c))
            if f and f.get("bg_color_rgb"):
                colors.append(f["bg_color_rgb"])
    if len(colors) < 2:
        return True
    top = Counter(colors).most_common(1)[0][1]
    return top / len(colors) >= 0.8


def column_types_consistent(
    grid: dict[tuple[int, int], dict],
    data_rows: list[int],
    min_c: int,
    max_c: int,
) -> bool:
    """Check that each column's dominant data type covers >= 70% of values."""
    if len(data_rows) < 2:
        return False
    checked_any = False
    for c in range(min_c, max_c + 1):
        types = []
        for r in data_rows:
            cell = grid.get((r, c))
            t = cell.get("data_type", "empty") if cell else "empty"
            if t != "empty":
                types.append(t)
        if len(types) < 2:
            continue
        checked_any = True
        dom = Counter(types).most_common(1)[0][0]
        if types.count(dom) / len(types) < 0.7:
            return False
    return checked_any


def contiguous_row_runs(rows: list[int]) -> list[tuple[int, int]]:
    """Group sorted row indices into contiguous (start, end) runs."""
    if not rows:
        return []
    srows = sorted(rows)
    runs: list[tuple[int, int]] = []
    a = srows[0]
    b = srows[0]
    for x in srows[1:]:
        if x == b + 1:
            b = x
        else:
            runs.append((a, b))
            a = x
            b = x
    runs.append((a, b))
    return runs


def row_has_any_value(row) -> bool:
    """Check if row has any non-null, non-empty value."""
    for v in row:
        if v is not None and str(v).strip():
            return True
    return False


def split_into_regions(
    raw_rows: list,
    start_row: int,
    max_col: int,
) -> list[tuple[int, int, int, int]]:
    """Split sheet into contiguous (start_r, end_r, start_c, end_c) regions separated by empty rows.

    Trims column extent when title rows with few cells inflate the region width.
    """
    regions = []
    in_region = False
    region_start_r = start_row
    region_start_c = 0
    region_end_c = 0
    row_col_info: list[tuple[int, list[int]]] = []

    for i in range(start_row, len(raw_rows)):
        row = raw_rows[i] if i < len(raw_rows) else []
        row_extended = list(row) + [None] * max(0, max_col - len(row))
        has_value = row_has_any_value(row_extended)

        if has_value:
            non_null_cols = [
                j for j in range(len(row_extended))
                if row_extended[j] is not None and str(row_extended[j]).strip()
            ]
            if non_null_cols:
                min_c, max_c = min(non_null_cols), max(non_null_cols)
                if not in_region:
                    in_region = True
                    region_start_r = i
                    region_start_c = min_c
                    region_end_c = max_c
                    row_col_info = []
                else:
                    region_start_c = min(region_start_c, min_c)
                    region_end_c = max(region_end_c, max_c)
                row_col_info.append((i, non_null_cols))
        else:
            if in_region:
                trimmed = _trim_title_inflation(
                    region_start_r, i - 1, region_start_c, region_end_c, row_col_info
                )
                regions.append(trimmed)
                in_region = False

    if in_region:
        trimmed = _trim_title_inflation(
            region_start_r, len(raw_rows) - 1, region_start_c, region_end_c, row_col_info
        )
        regions.append(trimmed)

    return regions


def _trim_title_inflation(
    start_r: int,
    end_r: int,
    start_c: int,
    end_c: int,
    row_col_info: list[tuple[int, list[int]]],
) -> tuple[int, int, int, int]:
    data_rows = [(i, cols) for i, cols in row_col_info if len(cols) >= 3]
    if not data_rows:
        return (start_r, end_r, start_c, end_c)
    trimmed_start_c = min(min(cols) for _, cols in data_rows)
    trimmed_end_c = max(max(cols) for _, cols in data_rows)
    return (start_r, end_r, trimmed_start_c, trimmed_end_c)


def detect_header_row(
    raw_rows: list,
    start_r: int,
    end_r: int,
    start_c: int,
    end_c: int,
) -> int:
    """First row where >= 80% of cells in the region are non-null (likely header)."""
    for i in range(start_r, min(start_r + 5, end_r + 1)):
        row = raw_rows[i] if i < len(raw_rows) else []
        cells = [row[j] for j in range(start_c, min(end_c + 1, len(row))) if j < len(row)]
        non_null = sum(1 for c in cells if c is not None and str(c).strip())
        total = end_c - start_c + 1
        if total > 0 and non_null >= total * 0.8:
            return i
    return start_r


def formatting_confidence(
    grid: dict[tuple[int, int], dict],
    min_r: int,
    max_r: int,
    min_c: int,
    max_c: int,
    header_row: int,
    first_data_row: int,
    hierarchical: bool,
    color_breaks: set[int],
) -> float:
    """Score table confidence from formatting signals (0.0 - 1.0)."""
    conf = 0.3
    hdr_signal = row_has_header_signal(grid, header_row, min_c, max_c)
    if hdr_signal or hierarchical:
        conf += 0.2
    data_rows = list(range(first_data_row, max_r + 1))
    if column_types_consistent(grid, data_rows, min_c, max_c):
        conf += 0.2
    if region_color_consistent(grid, min_r, max_r, min_c, max_c):
        conf += 0.15
    internal_breaks = [x for x in color_breaks if min_r < x <= max_r]
    if len(internal_breaks) > 4:
        conf -= 0.05
    data_row_count = max(0, max_r - first_data_row + 1)
    if data_row_count > 2:
        conf += 0.15
    return min(1.0, max(0.0, conf))
