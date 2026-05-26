"""Consolidated Excel style utilities: colors, borders, merges, and geometry.

De-duplicates helpers that existed across cell_features, sheet_renderer,
table_detector, sheet_encoder, and complexity_scorer.
"""

from typing import Optional

from openpyxl.utils import range_boundaries

BORDER_STYLE_SCORES: dict[str, int] = {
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


def color_to_hex(color) -> Optional[str]:
    """Convert an openpyxl color object to a '#rrggbb' hex string."""
    if color is None:
        return None
    if hasattr(color, "rgb") and color.rgb:
        s = str(color.rgb)
        if s.startswith("FF") and len(s) == 8:
            return "#" + s[2:].lower()
        return "#" + s.lower() if len(s) >= 6 else None
    if isinstance(color, str) and len(color) >= 6:
        return "#" + color.lstrip("#").lower()[:6]
    return None


def hex_to_rgb(hex_color: Optional[str]) -> Optional[tuple[int, int, int]]:
    """Convert '#rrggbb' hex string to (r, g, b) tuple."""
    if not hex_color:
        return None
    h = hex_color.lstrip("#")
    if len(h) < 6:
        return None
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return None


def border_style_score(cell) -> int:
    """Score 0-3 based on maximum border thickness of any side."""
    if not cell.border:
        return 0
    score = 0
    for side in (cell.border.left, cell.border.right, cell.border.top, cell.border.bottom):
        if side and side.style:
            score = max(score, BORDER_STYLE_SCORES.get(side.style, 1))
    return min(3, score)


def has_border(cell) -> bool:
    """Check if cell has any border with a style."""
    if not cell.border:
        return False
    for side in (cell.border.left, cell.border.right, cell.border.top, cell.border.bottom):
        if side and side.style:
            return True
    return False


def has_formatting(cell) -> bool:
    """Check if cell has any visible formatting (font, fill, border, alignment)."""
    if cell.font and (
        cell.font.bold
        or cell.font.italic
        or (cell.font.size and cell.font.size != 11)
        or cell.font.color
    ):
        return True
    if (
        cell.fill
        and cell.fill.fill_type
        and cell.fill.start_color
        and str(cell.fill.start_color).upper() not in ("00000000", "FFFFFFFF", "None")
    ):
        return True
    if has_border(cell):
        return True
    if cell.alignment and (
        cell.alignment.horizontal != "general"
        or cell.alignment.vertical != "bottom"
        or cell.alignment.wrap_text
    ):
        return True
    return False


def merge_col_span(merge_range: str) -> int:
    """Return the column span of a merge range like 'A1:D1' -> 4."""
    parts = merge_range.split(":")
    if len(parts) != 2:
        return 1
    try:
        min_col, _, max_col, _ = range_boundaries(merge_range)
        return max_col - min_col + 1
    except Exception:
        return 1


def is_merge_top_left(merge_range: str, row: int, col: int) -> bool:
    """Check if (row, col) is the top-left cell of the given merge range."""
    try:
        min_col, min_row, _, _ = range_boundaries(merge_range)
        return row == min_row and col == min_col
    except Exception:
        return False


def parse_location(loc: str) -> tuple[int, int, int, int]:
    """Parse a cell range string to (min_row, min_col, max_row, max_col)."""
    min_col, min_row, max_col, max_row = range_boundaries(loc)
    return (min_row, min_col, max_row, max_col)


def compute_iou(box1: dict, box2: dict) -> float:
    """Compute Intersection over Union for two bounding boxes.

    Each box is a dict with keys: min_row, min_col, max_row, max_col.
    """
    r1_min, c1_min = box1["min_row"], box1["min_col"]
    r1_max, c1_max = box1["max_row"], box1["max_col"]
    r2_min, c2_min = box2["min_row"], box2["min_col"]
    r2_max, c2_max = box2["max_row"], box2["max_col"]

    inter_r_min = max(r1_min, r2_min)
    inter_c_min = max(c1_min, c2_min)
    inter_r_max = min(r1_max, r2_max)
    inter_c_max = min(c1_max, c2_max)

    if inter_r_max < inter_r_min or inter_c_max < inter_c_min:
        return 0.0

    inter_area = (inter_r_max - inter_r_min + 1) * (inter_c_max - inter_c_min + 1)
    area1 = (r1_max - r1_min + 1) * (c1_max - c1_min + 1)
    area2 = (r2_max - r2_min + 1) * (c2_max - c2_min + 1)
    union_area = area1 + area2 - inter_area

    return inter_area / union_area if union_area > 0 else 0.0
