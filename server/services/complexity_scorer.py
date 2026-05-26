"""Sheet complexity scoring for intelligent model routing.

Scores each sheet 0.0 (trivial) to 1.0 (very complex) based on structural
signals. Used by the model router to skip LLM for trivial sheets and route
simple sheets to cheaper models.
"""

import logging
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from server.models.job import DetectedTable, SheetInfo

logger = logging.getLogger(__name__)

# Thresholds
TRIVIAL_MAX_ROWS = 20
TRIVIAL_MAX_COLS = 10
SIMPLE_MAX_ROWS = 100
COMPLEX_MERGE_COUNT = 5
COMPLEX_TABLE_COUNT = 2
MULTI_TABLE_INDICATOR_GAP_COUNT = 2


def score_sheet_complexity(
    sheet_name: str,
    row_count: int,
    col_count: int,
    detected_tables: list,
    merge_count: int = 0,
    max_merge_span: int = 0,
    empty_row_gap_count: int = 0,
    multi_row_header: bool = False,
) -> float:
    """Score a sheet's complexity from 0.0 (trivial) to 1.0 (very complex).

    Signals considered:
    - Sheet dimensions (row_count, col_count)
    - Number and nature of detected tables
    - Merge count and maximum merge span
    - Empty row gaps (indicates multi-table layouts)
    - Multi-row header presence
    """
    score = 0.0

    # Dimension scoring (0.0 - 0.25)
    if row_count <= TRIVIAL_MAX_ROWS and col_count <= TRIVIAL_MAX_COLS:
        score += 0.0
    elif row_count <= SIMPLE_MAX_ROWS:
        score += 0.1
    elif row_count <= 500:
        score += 0.2
    else:
        score += 0.25

    # Table count scoring (0.0 - 0.25)
    n_tables = len(detected_tables)
    if n_tables <= 1:
        score += 0.0
    elif n_tables == COMPLEX_TABLE_COUNT:
        score += 0.15
    else:
        score += 0.25

    # Merge complexity (0.0 - 0.2)
    if merge_count == 0:
        score += 0.0
    elif merge_count < COMPLEX_MERGE_COUNT:
        score += 0.1
    else:
        score += 0.2

    if max_merge_span >= 5:
        score += 0.05

    # Empty row gaps indicate multi-table (0.0 - 0.15)
    if empty_row_gap_count >= MULTI_TABLE_INDICATOR_GAP_COUNT:
        score += 0.15
    elif empty_row_gap_count == 1:
        score += 0.05

    # Multi-row header (0.0 - 0.1)
    if multi_row_header:
        score += 0.1

    return min(1.0, max(0.0, score))


def extract_complexity_signals(
    sheet_name: str,
    row_count: int,
    col_count: int,
    detected_tables: list,
    light_features: Optional[list[dict]] = None,
) -> dict:
    """Extract complexity signals from sheet info and detected tables.

    Returns a dict with all signals needed by score_sheet_complexity.
    """
    merge_count = 0
    max_merge_span = 0
    empty_row_gap_count = 0
    multi_row_header = False

    if light_features:
        seen_merges: set[str] = set()
        for f in light_features:
            mr = f.get("merge_range")
            if mr and mr not in seen_merges:
                seen_merges.add(mr)
                merge_count += 1
                span = _parse_merge_col_span(mr)
                if span > max_merge_span:
                    max_merge_span = span

        prev_row = 0
        gaps = 0
        has_value_rows: set[int] = set()
        for f in light_features:
            if f.get("cell_value") is not None:
                has_value_rows.add(f["row"])
        sorted_rows = sorted(has_value_rows)
        for i in range(1, len(sorted_rows)):
            if sorted_rows[i] - sorted_rows[i - 1] > 1:
                gaps += 1
        empty_row_gap_count = gaps

    for table in detected_tables:
        hri = getattr(table, "header_row_index", None)
        loc = getattr(table, "location", "")
        if hri and loc:
            try:
                from openpyxl.utils import range_boundaries

                min_col, min_row, max_col, max_row = range_boundaries(loc)
                if hri > min_row:
                    multi_row_header = True
            except Exception:
                pass

    return {
        "merge_count": merge_count,
        "max_merge_span": max_merge_span,
        "empty_row_gap_count": empty_row_gap_count,
        "multi_row_header": multi_row_header,
    }


def _parse_merge_col_span(merge_range: str) -> int:
    """Parse merge range like 'A1:D1' to get column span."""
    if not merge_range or ":" not in merge_range:
        return 1
    try:
        from openpyxl.utils import column_index_from_string

        parts = merge_range.split(":")
        c1 = "".join(c for c in parts[0] if c.isalpha())
        c2 = "".join(c for c in parts[1] if c.isalpha())
        if c1 and c2:
            return column_index_from_string(c2) - column_index_from_string(c1) + 1
    except Exception:
        pass
    return 1
