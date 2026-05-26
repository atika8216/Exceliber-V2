"""Table detection heuristics and sheet complexity scoring."""

from lib.detection.complexity import (
    extract_complexity_signals,
    score_sheet_complexity,
)
from lib.detection.heuristics import (
    border_components_bboxes,
    build_light_grid,
    color_break_rows,
    column_types_consistent,
    contiguous_row_runs,
    detect_header_row,
    formatting_confidence,
    hierarchical_header_pattern,
    region_color_consistent,
    row_has_any_value,
    row_has_header_signal,
    section_header_rows,
    split_into_regions,
)

__all__ = [
    "border_components_bboxes",
    "build_light_grid",
    "color_break_rows",
    "column_types_consistent",
    "contiguous_row_runs",
    "detect_header_row",
    "extract_complexity_signals",
    "formatting_confidence",
    "hierarchical_header_pattern",
    "region_color_consistent",
    "row_has_any_value",
    "row_has_header_signal",
    "score_sheet_complexity",
    "section_header_rows",
    "split_into_regions",
]
