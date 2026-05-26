"""Excel processing: parsing, cell features, rendering, encoding, caching."""

from lib.excel.cell_features import (
    extract_cell_features,
    extract_cell_features_light,
    extract_cell_features_v2,
    infer_data_type,
    sample_rows,
)
from lib.excel.encoder import encode_sheet, encode_sheet_compressed, encode_sheet_sampled
from lib.excel.models import SheetInfo
from lib.excel.parser import (
    get_cell_range_data,
    get_merged_cells,
    parse_workbook,
    read_sheet_data,
    read_sheet_with_merged_cells,
    serialize_value,
)
from lib.excel.renderer import map_values_to_coordinates, render_sheet_to_html, should_use_vision
from lib.excel.style_utils import (
    border_style_score,
    color_to_hex,
    compute_iou,
    has_border,
    has_formatting,
    hex_to_rgb,
    merge_col_span,
    parse_location,
)
from lib.excel.workbook_cache import WorkbookCache

__all__ = [
    "SheetInfo",
    "WorkbookCache",
    "border_style_score",
    "color_to_hex",
    "compute_iou",
    "encode_sheet",
    "encode_sheet_compressed",
    "encode_sheet_sampled",
    "extract_cell_features",
    "extract_cell_features_light",
    "extract_cell_features_v2",
    "get_cell_range_data",
    "get_merged_cells",
    "has_border",
    "has_formatting",
    "hex_to_rgb",
    "infer_data_type",
    "map_values_to_coordinates",
    "merge_col_span",
    "parse_location",
    "parse_workbook",
    "read_sheet_data",
    "read_sheet_with_merged_cells",
    "render_sheet_to_html",
    "sample_rows",
    "serialize_value",
    "should_use_vision",
]
