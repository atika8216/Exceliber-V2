"""Sheet rendering: HTML tables and PNG images with preserved formatting."""

import io
from typing import Optional

import openpyxl

from lib.excel.style_utils import color_to_hex, hex_to_rgb, parse_location

try:
    from PIL import Image, ImageDraw, ImageFont
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False
    Image = ImageDraw = ImageFont = None  # type: ignore[misc, assignment]


def _format_cell_value(val) -> str:
    """Format cell value for HTML display (escape basic HTML)."""
    if val is None:
        return ""
    s = str(val)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def map_values_to_coordinates(
    grid: list[list[tuple[object, dict]]],
    target_values: list[str],
) -> list[tuple[int, int]]:
    """Map display text to first matching (row, col) in the grid, 0-based. Missing -> (-1, -1)."""
    results: list[tuple[int, int]] = []
    for target in target_values:
        tgt_norm = _format_cell_value(target).strip().lower()
        found: tuple[int, int] = (-1, -1)
        for ri, row in enumerate(grid):
            for ci, (val, _) in enumerate(row):
                if _format_cell_value(val).strip().lower() == tgt_norm:
                    found = (ri, ci)
                    break
            if found != (-1, -1):
                break
        results.append(found)
    return results


def render_sheet_to_html(
    file_path: str,
    sheet_name: str,
    max_rows: int = 80,
    max_cols: int = 30,
) -> str:
    """Build styled HTML table preserving font/color/border from openpyxl."""
    wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
    ws = wb[sheet_name]

    total_rows = ws.max_row or 0
    total_cols = ws.max_column or 0
    if total_rows == 0 or total_cols == 0:
        wb.close()
        return "<table></table>"

    rows_to_render = min(total_rows, max_rows)
    cols_to_render = min(total_cols, max_cols)

    merged_ranges: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    for mr in ws.merged_cells.ranges:
        merged_ranges[(mr.min_row, mr.min_col)] = (mr.min_row, mr.min_col, mr.max_row, mr.max_col)

    covered: set[tuple[int, int]] = set()
    for (r, c), (min_r, min_c, max_r, max_c) in merged_ranges.items():
        for rr in range(min_r, max_r + 1):
            for cc in range(min_c, max_c + 1):
                if (rr, cc) != (r, c):
                    covered.add((rr, cc))

    html_parts = [
        '<table style="border-collapse: collapse; font-family: sans-serif; font-size: 12px;">'
    ]

    for r in range(1, rows_to_render + 1):
        html_parts.append("<tr>")
        for c in range(1, cols_to_render + 1):
            if (r, c) in covered:
                continue

            cell = ws.cell(row=r, column=c)
            val = cell.value
            styles: list[str] = []

            if cell.font:
                if cell.font.bold:
                    styles.append("font-weight: bold")
                if cell.font.size:
                    styles.append(f"font-size: {cell.font.size}pt")
                if cell.font.color:
                    hc = color_to_hex(cell.font.color)
                    if hc:
                        styles.append(f"color: {hc}")

            if cell.fill and cell.fill.fill_type and cell.fill.start_color:
                hc = color_to_hex(cell.fill.start_color)
                if hc and str(cell.fill.start_color).upper() not in ("00000000", "FFFFFFFF", "None"):
                    styles.append(f"background-color: {hc}")

            if cell.alignment:
                if cell.alignment.horizontal and cell.alignment.horizontal != "general":
                    styles.append(f"text-align: {cell.alignment.horizontal}")
                if cell.alignment.vertical and cell.alignment.vertical != "bottom":
                    styles.append(f"vertical-align: {cell.alignment.vertical}")

            if cell.border:
                sides = []
                for side_name, side in [("left", cell.border.left), ("right", cell.border.right),
                                        ("top", cell.border.top), ("bottom", cell.border.bottom)]:
                    if side and side.style:
                        sc = color_to_hex(side.color) if side.color else "#333"
                        sides.append(f"border-{side_name}: 1px solid {sc}")
                if sides:
                    styles.extend(sides)

            if cell.border and not any(side and side.style for side in [cell.border.left, cell.border.right, cell.border.top, cell.border.bottom]):
                styles.append("border: 1px solid #ccc")

            col_span = 1
            row_span = 1
            if (r, c) in merged_ranges:
                _, _, max_r, max_c = merged_ranges[(r, c)]
                col_span = max_c - c + 1
                row_span = max_r - r + 1

            style_str = "; ".join(styles) if styles else ""
            td_attrs = []
            if col_span > 1:
                td_attrs.append(f'colspan="{col_span}"')
            if row_span > 1:
                td_attrs.append(f'rowspan="{row_span}"')
            if style_str:
                td_attrs.append(f'style="{style_str} padding: 4px 8px; border: 1px solid #ccc;"')
            else:
                td_attrs.append('style="padding: 4px 8px; border: 1px solid #ccc;"')

            html_parts.append(f"<td {' '.join(td_attrs)}>{_format_cell_value(val)}</td>")

        html_parts.append("</tr>")

    html_parts.append("</table>")
    wb.close()
    return "\n".join(html_parts)


def should_use_vision(
    merged_count: int,
    colored_count: int,
    text_tables: list,
    text_confidence: float,
) -> bool:
    """Decide if vision detection would add value over text-only."""
    if merged_count >= 3:
        return True
    if colored_count >= 10:
        return True
    if text_confidence < 0.5:
        return True
    if len(text_tables) > 1 and text_confidence < 0.7:
        return True
    return False


def merge_detection_results(
    text_tables: list,
    vision_tables: list,
    overlap_threshold: float = 0.3,
) -> list:
    """Merge text and vision detection results using IoU overlap + confidence."""
    merged: list[dict] = []
    used_vision: set[int] = set()

    for tt in text_tables:
        best_overlap = 0.0
        best_vision_idx = -1
        best_vision = None

        for j, vt in enumerate(vision_tables):
            if j in used_vision:
                continue
            tt_box = tt if isinstance(tt, dict) else {"location": getattr(tt, "location", ""), "confidence": getattr(tt, "confidence", 0.5)}
            vt_box = vt if isinstance(vt, dict) else {"location": getattr(vt, "location", ""), "confidence": getattr(vt, "confidence", 0.5)}
            overlap = _compute_iou_for_merge(tt_box, vt_box)
            if overlap >= overlap_threshold and overlap > best_overlap:
                best_overlap = overlap
                best_vision_idx = j
                best_vision = vt

        text_conf = tt.get("confidence", 0.5) if isinstance(tt, dict) else getattr(tt, "confidence", 0.5)
        vision_conf = best_vision.get("confidence", 0.5) if isinstance(best_vision, dict) else getattr(best_vision, "confidence", 0.5) if best_vision else 0.0

        if best_vision is not None:
            combined_conf = (text_conf + vision_conf) / 2 * (1 + best_overlap) / 2
            used_vision.add(best_vision_idx)
            entry = dict(tt) if isinstance(tt, dict) else {"region_id": getattr(tt, "region_id", ""), "location": getattr(tt, "location", ""), "confidence": text_conf}
            entry["confidence"] = min(1.0, combined_conf)
            entry["source"] = "text+vision"
            merged.append(entry)
        else:
            entry = dict(tt) if isinstance(tt, dict) else {"region_id": getattr(tt, "region_id", ""), "location": getattr(tt, "location", ""), "confidence": text_conf}
            entry["source"] = "text"
            merged.append(entry)

    for j, vt in enumerate(vision_tables):
        if j not in used_vision:
            entry = dict(vt) if isinstance(vt, dict) else {"region_id": getattr(vt, "region_id", ""), "location": getattr(vt, "location", ""), "confidence": getattr(vt, "confidence", 0.5)}
            entry["source"] = "vision"
            merged.append(entry)

    return merged


def _compute_iou_for_merge(box1: dict, box2: dict) -> float:
    """IoU between two table regions specified by location strings."""
    loc1 = box1.get("location", "")
    loc2 = box2.get("location", "")
    if not loc1 or not loc2:
        return 0.0
    try:
        r1_min, c1_min, r1_max, c1_max = parse_location(loc1)
        r2_min, c2_min, r2_max, c2_max = parse_location(loc2)
    except Exception:
        return 0.0

    inter_r_min = max(r1_min, r2_min)
    inter_c_min = max(c1_min, c2_min)
    inter_r_max = min(r1_max, r2_max)
    inter_c_max = min(c1_max, c2_max)

    if inter_r_min > inter_r_max or inter_c_min > inter_c_max:
        return 0.0

    inter_area = (inter_r_max - inter_r_min + 1) * (inter_c_max - inter_c_min + 1)
    area1 = (r1_max - r1_min + 1) * (c1_max - c1_min + 1)
    area2 = (r2_max - r2_min + 1) * (c2_max - c2_min + 1)
    union_area = area1 + area2 - inter_area
    return inter_area / union_area if union_area > 0 else 0.0


def img_cell_display_value(val) -> str:
    """Format cell value for image rendering."""
    if val is None:
        return ""
    return str(val)


def img_load_fonts():
    """Return (regular_font, bold_font) for rendering."""
    if not _PIL_AVAILABLE or ImageFont is None:
        return None, None
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/Library/Fonts/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "C:\\Windows\\Fonts\\arial.ttf",
    ]
    bold_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
    ]
    regular = None
    bold = None
    for path in candidates:
        try:
            regular = ImageFont.truetype(path, 12)
            break
        except OSError:
            continue
    for path in bold_candidates:
        try:
            bold = ImageFont.truetype(path, 12)
            break
        except OSError:
            continue
    if regular is None:
        try:
            regular = ImageFont.load_default()
        except OSError:
            return None, None
    if bold is None:
        bold = regular
    return regular, bold


def img_text_length(draw, text: str, font) -> float:
    """Measure text width using Pillow draw object."""
    if hasattr(draw, "textlength"):
        return float(draw.textlength(text, font=font))
    bbox = draw.textbbox((0, 0), text, font=font)
    return float(bbox[2] - bbox[0])


def img_truncate_text(draw, text: str, font, max_inner: float) -> str:
    """Truncate text with ellipsis to fit within max_inner pixels."""
    if max_inner <= 8:
        return ""
    if img_text_length(draw, text, font) <= max_inner:
        return text
    ell = "..."
    t = text
    while t and img_text_length(draw, t + ell, font) > max_inner:
        t = t[:-1]
    return t + ell if t else ell
