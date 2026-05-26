"""
Render sheet regions as styled HTML tables for vision model consumption.

Preserves font, color, and border from openpyxl. Includes helpers for
deciding when to use vision detection and merging text/vision results.
"""

import io
import json
import logging
import re
import uuid
from typing import TYPE_CHECKING, Optional

import openpyxl

if TYPE_CHECKING:
    from server.services.workbook_cache import WorkbookCache

try:
    from PIL import Image, ImageDraw, ImageFont

    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False
    Image = ImageDraw = ImageFont = None  # type: ignore[misc, assignment]
from openpyxl.utils import get_column_letter

from lib.excel.renderer import map_values_to_coordinates

logger = logging.getLogger(__name__)

_CORNER_KEYS = ("top_left", "top_right", "bottom_left", "bottom_right")


def _color_to_hex(color) -> Optional[str]:
    """Convert openpyxl color to hex string for CSS."""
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


def _format_cell_value(val) -> str:
    """Format cell value for HTML display (escape basic HTML)."""
    if val is None:
        return ""
    s = str(val)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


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

    # Build merged cell map: (r,c) -> (min_r, min_c, max_r, max_c) for top-left only
    merged_ranges: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    for mr in ws.merged_cells.ranges:
        merged_ranges[(mr.min_row, mr.min_col)] = (mr.min_row, mr.min_col, mr.max_row, mr.max_col)

    # Track which cells are covered by a merge (not top-left)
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
                    hex_color = _color_to_hex(cell.font.color)
                    if hex_color:
                        styles.append(f"color: {hex_color}")

            if cell.fill and cell.fill.fill_type and cell.fill.start_color:
                hex_color = _color_to_hex(cell.fill.start_color)
                if hex_color and str(cell.fill.start_color).upper() not in ("00000000", "FFFFFFFF", "None"):
                    styles.append(f"background-color: {hex_color}")

            if cell.alignment:
                if cell.alignment.horizontal and cell.alignment.horizontal != "general":
                    styles.append(f"text-align: {cell.alignment.horizontal}")
                if cell.alignment.vertical and cell.alignment.vertical != "bottom":
                    styles.append(f"vertical-align: {cell.alignment.vertical}")

            border_style = "1px solid #333"
            if cell.border:
                sides = []
                for side_name, side in [("left", cell.border.left), ("right", cell.border.right),
                                        ("top", cell.border.top), ("bottom", cell.border.bottom)]:
                    if side and side.style:
                        color = _color_to_hex(side.color) if side.color else "#333"
                        sides.append(f"border-{side_name}: 1px solid {color}")
                if sides:
                    styles.extend(sides)

            if cell.border and not any(side and side.style for side in [cell.border.left, cell.border.right, cell.border.top, cell.border.bottom]):
                styles.append("border: 1px solid #ccc")

            col_span = 1
            row_span = 1
            if (r, c) in merged_ranges:
                min_r, min_c, max_r, max_c = merged_ranges[(r, c)]
                col_span = max_c - min_c + 1
                row_span = max_r - min_r + 1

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


def _extract_json_array_from_vision_response(text: str) -> Optional[str]:
    """Pull a JSON array substring from an LLM reply (markdown fence or first balanced [...])."""
    stripped = text.strip()
    fence = re.search(r"```(?:json)?\s*(\[[\s\S]*\])\s*```", stripped)
    if fence:
        return fence.group(1)
    start = stripped.find("[")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(stripped)):
        ch = stripped[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return stripped[start : i + 1]
    return None


def decode_vision_boundaries(
    vision_response: str,
    grid: list[list[tuple[object, dict]]],
) -> list[dict]:
    """Parse LLM vision JSON with corner cell labels; return table dicts with location A1 ranges."""
    raw = _extract_json_array_from_vision_response(vision_response)
    if raw is None:
        logger.warning("decode_vision_boundaries: could not extract JSON array from vision response")
        return []
    try:
        tables = json.loads(raw)
    except json.JSONDecodeError as e:
        logger.warning("decode_vision_boundaries: JSON parse failed: %s", e)
        return []
    if not isinstance(tables, list):
        logger.warning("decode_vision_boundaries: expected a JSON array, got %s", type(tables).__name__)
        return []

    out: list[dict] = []
    for idx, tbl in enumerate(tables):
        if not isinstance(tbl, dict):
            logger.warning("decode_vision_boundaries: skipping non-object entry at index %s", idx)
            continue
        corner_texts = [str(tbl.get(k, "") or "").strip() for k in _CORNER_KEYS]
        if not all(corner_texts):
            logger.warning(
                "decode_vision_boundaries: skipping table at index %s — missing corner text",
                idx,
            )
            continue
        coords = map_values_to_coordinates(grid, corner_texts)
        if any(r == -1 and c == -1 for r, c in coords):
            logger.warning(
                "decode_vision_boundaries: skipping table at index %s — corner not found in grid",
                idx,
            )
            continue
        rows = [r for r, _ in coords]
        cols = [c for _, c in coords]
        min_r, max_r = min(rows), max(rows)
        min_c, max_c = min(cols), max(cols)
        loc = (
            f"{get_column_letter(min_c + 1)}{min_r + 1}:"
            f"{get_column_letter(max_c + 1)}{max_r + 1}"
        )
        suggested = tbl.get("table_name")
        if suggested is not None:
            s = str(suggested).strip()
            suggested = s if s else None
        conf_raw = tbl.get("confidence", 0.75)
        try:
            confidence = float(conf_raw)
        except (TypeError, ValueError):
            confidence = 0.75
        classification = tbl.get("classification", "table")
        if not isinstance(classification, str):
            classification = str(classification) if classification is not None else "table"
        out.append(
            {
                "location": loc,
                "confidence": confidence,
                "suggested_name": suggested,
                "classification": classification,
            }
        )
    return out


def should_use_vision(
    merged_count: int,
    colored_count: int,
    text_tables: list,
    text_confidence: float,
) -> bool:
    """Decide if vision detection would add value."""
    if merged_count >= 3:
        return True
    if colored_count >= 10:
        return True
    if text_confidence < 0.5:
        return True
    if len(text_tables) > 1 and text_confidence < 0.7:
        return True
    return False


def _parse_location(loc: str) -> tuple[int, int, int, int]:
    """Parse 'A1:D10' to (min_row, min_col, max_row, max_col)."""
    if not loc:
        return (0, 0, 0, 0)
    try:
        from openpyxl.utils import range_boundaries
        min_col, min_row, max_col, max_row = range_boundaries(loc)
        return (min_row, min_col, max_row, max_col)
    except Exception:
        return (0, 0, 0, 0)


def _compute_iou(box1: dict, box2: dict) -> float:
    """Compute IoU overlap between two table regions. Expects dict with row/col span or range."""
    def get_bounds(box):
        if isinstance(box, dict):
            if "location" in box:
                return _parse_location(box["location"])
            if "row" in box and "col" in box:
                r, c = box["row"], box["col"]
                rows = box.get("row_count", 1)
                cols = box.get("col_count", 1)
                return (r, c, r + rows - 1, c + cols - 1)
            if "start_row" in box:
                return (box["start_row"], box["start_col"], box["end_row"], box["end_col"])
        else:
            loc = getattr(box, "location", None)
            if loc:
                return _parse_location(loc)
            r = getattr(box, "row", 0)
            c = getattr(box, "col", 0)
            rows = getattr(box, "row_count", 1)
            cols = getattr(box, "col_count", 1)
            return (r, c, r + rows - 1, c + cols - 1)
        return (0, 0, 0, 0)

    r1_min, c1_min, r1_max, c1_max = get_bounds(box1)
    r2_min, c2_min, r2_max, c2_max = get_bounds(box2)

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


def merge_detection_results(
    text_tables: list,
    vision_tables: list,
    overlap_threshold: float = 0.3,
) -> list:
    """Merge text and vision results using IoU overlap + confidence."""
    merged: list[dict] = []
    used_vision: set[int] = set()

    for i, tt in enumerate(text_tables):
        best_overlap = 0.0
        best_vision_idx = -1
        best_vision = None

        for j, vt in enumerate(vision_tables):
            if j in used_vision:
                continue
            tt_box = tt if isinstance(tt, dict) else {"location": getattr(tt, "location", ""), "confidence": getattr(tt, "confidence", 0.5)}
            vt_box = vt if isinstance(vt, dict) else {"location": getattr(vt, "location", ""), "confidence": getattr(vt, "confidence", 0.5)}
            overlap = _compute_iou(tt_box, vt_box)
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


def should_use_vision_for_sheet(
    file_path: str,
    sheet_name: str,
    encoded_sheet: str,
) -> bool:
    """Decide whether to use vision-based table detection (compat for parse flow)."""
    try:
        from server.config import USE_VISION_TABLE_DETECTION

        if not USE_VISION_TABLE_DETECTION:
            return False
        if len(encoded_sheet) > 8000:
            return True
        if "[TITLE]" in encoded_sheet and "[EMPTY]" in encoded_sheet:
            return encoded_sheet.count("[EMPTY]") > 3
        return False
    except Exception:
        return False


def merge_heuristic_with_llm(
    heuristic_tables: list,
    llm_results: list[dict],
    sheet_name: str,
) -> list:
    """Merge heuristic and LLM detection results. Prefer LLM boundaries when confidence is high."""
    from server.models.job import DetectedTable

    if not llm_results:
        for t in heuristic_tables:
            t.detection_method = "heuristic"
        return heuristic_tables

    avg_llm_conf = sum(r.get("confidence", 0) for r in llm_results) / len(llm_results)

    if avg_llm_conf >= 0.5:
        return _llm_preferred_merge(llm_results, heuristic_tables, sheet_name)

    for t in heuristic_tables:
        t.detection_method = "heuristic"
    return heuristic_tables


def _llm_preferred_merge(
    llm_results: list[dict],
    heuristic_tables: list,
    sheet_name: str,
) -> list:
    """Build table list from LLM results, using overlap to carry over heuristic region_ids."""
    from server.models.job import DetectedTable

    used_heuristic: set[str] = set()
    merged: list = []

    for r in llm_results:
        loc_str = r.get("location", "")
        if not loc_str:
            continue
        conf = r.get("confidence", 0)
        if conf < 0.3:
            continue

        llm_bounds = _parse_location(loc_str)
        if llm_bounds == (0, 0, 0, 0):
            continue

        min_r, min_c, max_r, max_c = llm_bounds
        header_row = r.get("header_row")
        data_start = r.get("data_start_row")
        if data_start and header_row:
            rc = max(0, max_r - data_start + 1)
        else:
            rc = max(0, max_r - min_r)
        cc = max(0, max_c - min_c + 1)

        best_ht = _find_best_overlap(llm_bounds, heuristic_tables, used_heuristic)

        if best_ht:
            used_heuristic.add(best_ht.region_id)
            best_ht.location = loc_str
            best_ht.row_count = rc
            best_ht.col_count = cc
            best_ht.confidence = conf
            best_ht.classification = r.get("classification", best_ht.classification)
            best_ht.suggested_name = r.get("suggested_name") or best_ht.suggested_name
            best_ht.header_row_index = header_row
            best_ht.detection_method = "ai-refined"
            merged.append(best_ht)
        else:
            merged.append(
                DetectedTable(
                    region_id=str(uuid.uuid4())[:8],
                    sheet_name=sheet_name,
                    location=loc_str,
                    classification=r.get("classification", "table"),
                    confidence=conf,
                    row_count=rc,
                    col_count=cc,
                    suggested_name=r.get("suggested_name"),
                    header_row_index=header_row,
                    detection_method="ai-refined",
                )
            )

    return merged


def _find_best_overlap(
    llm_bounds: tuple[int, int, int, int],
    heuristic_tables: list,
    used: set[str],
) -> "DetectedTable | None":
    """Find the heuristic table with the best row overlap for an LLM region."""
    best = None
    best_overlap = 0
    l_min_r, l_min_c, l_max_r, l_max_c = llm_bounds

    for ht in heuristic_tables:
        if ht.region_id in used:
            continue
        h_bounds = _parse_location(getattr(ht, "location", ""))
        if h_bounds == (0, 0, 0, 0):
            continue
        h_min_r, h_min_c, h_max_r, h_max_c = h_bounds

        row_overlap = max(0, min(l_max_r, h_max_r) - max(l_min_r, h_min_r) + 1)
        if row_overlap > best_overlap:
            best_overlap = row_overlap
            best = ht

    return best


def _heuristic_is_superset_of_llm(heuristic_table, llm_results: list[dict]) -> bool:
    """Check if a heuristic table is a large fallback range that contains multiple LLM tables."""
    h_bounds = _parse_location(getattr(heuristic_table, "location", ""))
    if h_bounds == (0, 0, 0, 0):
        return False

    contained = 0
    for r in llm_results:
        l_bounds = _parse_location(r.get("location", ""))
        if l_bounds == (0, 0, 0, 0):
            continue
        if (l_bounds[0] >= h_bounds[0] and l_bounds[1] >= h_bounds[1]
                and l_bounds[2] <= h_bounds[2] and l_bounds[3] <= h_bounds[3]):
            contained += 1

    return contained >= 2


def _hex_to_rgb(hex_color: Optional[str]) -> Optional[tuple[int, int, int]]:
    """Convert #RRGGBB to PIL RGB tuple."""
    if not hex_color or len(hex_color) < 7:
        return None
    h = hex_color.lstrip("#")
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return None


def _img_cell_display_value(val) -> str:
    if val is None:
        return ""
    return str(val)


def _img_load_fonts():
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


def _img_text_length(draw: "ImageDraw.ImageDraw", text: str, font) -> float:
    if hasattr(draw, "textlength"):
        return float(draw.textlength(text, font=font))
    bbox = draw.textbbox((0, 0), text, font=font)
    return float(bbox[2] - bbox[0])


def _img_truncate_text(draw: "ImageDraw.ImageDraw", text: str, font, max_inner: float) -> str:
    if max_inner <= 8:
        return ""
    if _img_text_length(draw, text, font) <= max_inner:
        return text
    ell = "..."
    t = text
    while t and _img_text_length(draw, t + ell, font) > max_inner:
        t = t[:-1]
    return t + ell if t else ell


def _img_expand_columns_for_merge(col_widths: list[int], min_c: int, max_c: int, need_total: int) -> None:
    """min_c, max_c are 1-based inclusive. col_widths is 0-based per column."""
    idx_start = min_c - 1
    idx_end = max_c
    current = sum(col_widths[idx_start:idx_end])
    if need_total <= current:
        return
    deficit = need_total - current
    while deficit > 0:
        progressed = False
        for i in range(idx_start, idx_end):
            if col_widths[i] < 200:
                room = 200 - col_widths[i]
                add = min(room, deficit)
                col_widths[i] += add
                deficit -= add
                progressed = True
                if deficit <= 0:
                    return
        if not progressed:
            break


def _img_border_side_explicit(cell, side_name: str) -> bool:
    if not cell.border:
        return False
    side = getattr(cell.border, side_name, None)
    return bool(side and getattr(side, "style", None))


def render_sheet_to_image(
    file_path: str,
    sheet_name: str,
    max_rows: int = 80,
    max_cols: int = 30,
    wb_cache: "WorkbookCache | None" = None,
) -> bytes | None:
    """Render sheet as PNG image for vision model consumption. Returns PNG bytes or None on failure."""
    if not _PIL_AVAILABLE or Image is None or ImageDraw is None:
        logger.warning("Pillow not installed; cannot render sheet to image")
        return None

    regular_font, bold_font = _img_load_fonts()
    if regular_font is None:
        logger.warning("Could not load fonts for sheet image rendering")
        return None

    tmp_img = Image.new("RGB", (4, 4), "white")
    draw_measure = ImageDraw.Draw(tmp_img)

    wb = None
    try:
        if wb_cache:
            ws = wb_cache.get_sheet(sheet_name)
        else:
            wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
            ws = wb[sheet_name]

        total_rows = ws.max_row or 0
        total_cols = ws.max_column or 0
        if total_rows == 0 or total_cols == 0:
            logger.info("Sheet '%s' has no dimensions; skipping image render", sheet_name)
            return None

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

        col_widths = [100] * cols_to_render

        for r in range(1, rows_to_render + 1):
            for c in range(1, cols_to_render + 1):
                if (r, c) in covered:
                    continue
                cell = ws.cell(row=r, column=c)
                text = _img_cell_display_value(cell.value)
                min_r, min_c, max_r, max_c = r, c, r, c
                if (r, c) in merged_ranges:
                    min_r, min_c, max_r, max_c = merged_ranges[(r, c)]
                mc1 = max(1, min_c)
                mc2 = min(cols_to_render, max_c)
                span_cols = mc2 - mc1 + 1
                tw = int(_img_text_length(draw_measure, text, regular_font)) + 8
                need = max(60 * span_cols, min(200 * span_cols, tw))
                if span_cols == 1:
                    idx = c - 1
                    col_widths[idx] = max(col_widths[idx], min(200, max(60, tw)))
                else:
                    _img_expand_columns_for_merge(col_widths, mc1, mc2, need)

        row_heights: list[int] = []
        for r in range(1, rows_to_render + 1):
            tall = r == 1
            if not tall:
                for c in range(1, cols_to_render + 1):
                    if (r, c) in covered:
                        continue
                    cell = ws.cell(row=r, column=c)
                    if cell.font and cell.font.bold:
                        tall = True
                        break
            row_heights.append(32 if tall else 24)

        total_table_w = sum(col_widths)
        target_w = 1200
        scale = min(1.0, target_w / total_table_w) if total_table_w > 0 else 1.0
        col_widths = [max(1, int(w * scale)) for w in col_widths]

        total_w = sum(col_widths)
        total_h = sum(row_heights)

        image = Image.new("RGB", (max(1, total_w), max(1, total_h)), "white")
        draw = ImageDraw.Draw(image)

        x_off = [0]
        for w in col_widths:
            x_off.append(x_off[-1] + w)
        y_off = [0]
        for h in row_heights:
            y_off.append(y_off[-1] + h)

        for r in range(1, rows_to_render + 1):
            for c in range(1, cols_to_render + 1):
                if (r, c) in covered:
                    continue
                cell = ws.cell(row=r, column=c)
                min_r, min_c, max_r, max_c = r, c, r, c
                if (r, c) in merged_ranges:
                    min_r, min_c, max_r, max_c = merged_ranges[(r, c)]
                c1 = max(1, min_c)
                c2 = min(cols_to_render, max_c)
                r1 = max(1, min_r)
                r2 = min(rows_to_render, max_r)
                x0 = x_off[c1 - 1]
                y0 = y_off[r1 - 1]
                x1 = x_off[c2]
                y1 = y_off[r2]

                bg_hex = None
                if cell.fill and cell.fill.fill_type and cell.fill.start_color:
                    bg_hex = _color_to_hex(cell.fill.start_color)
                    if bg_hex and str(cell.fill.start_color).upper() in ("00000000", "FFFFFFFF", "None"):
                        bg_hex = None
                if bg_hex:
                    rgb = _hex_to_rgb(bg_hex)
                    if rgb:
                        draw.rectangle([x0, y0, x1, y1], fill=rgb)

        for r in range(1, rows_to_render + 1):
            for c in range(1, cols_to_render + 1):
                if (r, c) in covered:
                    continue
                cell = ws.cell(row=r, column=c)
                min_r, min_c, max_r, max_c = r, c, r, c
                if (r, c) in merged_ranges:
                    min_r, min_c, max_r, max_c = merged_ranges[(r, c)]
                c1 = max(1, min_c)
                c2 = min(cols_to_render, max_c)
                r1 = max(1, min_r)
                r2 = min(rows_to_render, max_r)
                x0 = x_off[c1 - 1]
                y0 = y_off[r1 - 1]
                x1 = x_off[c2]
                y1 = y_off[r2]

                gray = (204, 204, 204)
                dark = (51, 51, 51)
                thick = 2
                thin = 1

                def draw_hline(y: int, x_a: int, x_b: int, width: int, color: tuple[int, int, int]) -> None:
                    half = max(1, width // 2)
                    draw.rectangle([x_a, y - half, x_b, y + half], fill=color)

                def draw_vline(x: int, y_a: int, y_b: int, width: int, color: tuple[int, int, int]) -> None:
                    half = max(1, width // 2)
                    draw.rectangle([x - half, y_a, x + half, y_b], fill=color)

                if _img_border_side_explicit(cell, "top"):
                    draw_hline(y0, x0, x1, thick, dark)
                else:
                    draw_hline(y0, x0, x1, thin, gray)

                if _img_border_side_explicit(cell, "bottom"):
                    draw_hline(y1, x0, x1, thick, dark)
                else:
                    draw_hline(y1, x0, x1, thin, gray)

                if _img_border_side_explicit(cell, "left"):
                    draw_vline(x0, y0, y1, thick, dark)
                else:
                    draw_vline(x0, y0, y1, thin, gray)

                if _img_border_side_explicit(cell, "right"):
                    draw_vline(x1, y0, y1, thick, dark)
                else:
                    draw_vline(x1, y0, y1, thin, gray)

        for r in range(1, rows_to_render + 1):
            for c in range(1, cols_to_render + 1):
                if (r, c) in covered:
                    continue
                cell = ws.cell(row=r, column=c)
                min_r, min_c, max_r, max_c = r, c, r, c
                if (r, c) in merged_ranges:
                    min_r, min_c, max_r, max_c = merged_ranges[(r, c)]
                c1 = max(1, min_c)
                c2 = min(cols_to_render, max_c)
                r1 = max(1, min_r)
                r2 = min(rows_to_render, max_r)
                x0 = x_off[c1 - 1]
                y0 = y_off[r1 - 1]
                x1 = x_off[c2]
                y1 = y_off[r2]

                text = _img_cell_display_value(cell.value)
                use_bold = bool(cell.font and cell.font.bold)
                font = bold_font if use_bold else regular_font
                pad = 4
                inner_w = (x1 - x0) - 2 * pad
                inner_h = (y1 - y0) - 2 * pad
                if inner_w <= 0 or inner_h <= 0:
                    continue
                display = _img_truncate_text(draw, text, font, float(inner_w))
                fg_hex = _color_to_hex(cell.font.color) if cell.font and cell.font.color else None
                fg = _hex_to_rgb(fg_hex) if fg_hex else (0, 0, 0)
                if fg is None:
                    fg = (0, 0, 0)
                tx, ty = x0 + pad, y0 + pad
                try:
                    if use_bold and font is bold_font and regular_font is bold_font:
                        draw.text((tx + 1, ty), display, fill=fg, font=font)
                    draw.text((tx, ty), display, fill=fg, font=font)
                except OSError:
                    draw.text((tx, ty), display, fill=fg)

        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:
        logger.exception("Failed to render sheet image: %s", e)
        return None
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass
