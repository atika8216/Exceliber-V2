"""
Automatic table detection using GridGulp and heuristic-based detection.

GridGulp detects multiple tables on a single sheet, handles merged cells,
hierarchical headers, and non-standard layouts.
"""

import logging
import uuid
from collections import Counter, deque
from typing import TYPE_CHECKING, Optional

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

from server.models.job import DetectedTable

if TYPE_CHECKING:
    from server.services.workbook_cache import WorkbookCache

logger = logging.getLogger(__name__)


_DETECTOR_WEIGHTS = {
    "gridgulp": 0.8,
    "formatting-aware": 0.7,
    "heuristic": 0.4,
}

_ENSEMBLE_IOU_THRESHOLD = 0.5
_ENSEMBLE_INCLUSION_THRESHOLD = 0.3


def _compute_table_iou(t1: DetectedTable, t2: DetectedTable) -> float:
    """Compute IoU overlap between two DetectedTable regions."""
    from openpyxl.utils import range_boundaries

    if not t1.location or not t2.location:
        return 0.0
    try:
        c1_min, r1_min, c1_max, r1_max = range_boundaries(t1.location)
        c2_min, r2_min, c2_max, r2_max = range_boundaries(t2.location)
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


def _ensemble_merge(all_tables: list[tuple[DetectedTable, float]]) -> list[DetectedTable]:
    """Merge results from multiple detectors using IoU-weighted voting.

    Each tuple is (table, weight). Overlapping tables (IoU > threshold) are
    merged, keeping the highest-weighted boundary. Non-overlapping tables are
    included if their weighted confidence exceeds the inclusion threshold.
    """
    if not all_tables:
        return []

    all_tables.sort(key=lambda x: x[1] * (x[0].confidence or 0.5), reverse=True)

    merged: list[DetectedTable] = []
    used: set[int] = set()

    for i, (t_i, w_i) in enumerate(all_tables):
        if i in used:
            continue

        cluster = [(t_i, w_i)]
        used.add(i)

        for j in range(i + 1, len(all_tables)):
            if j in used:
                continue
            t_j, w_j = all_tables[j]
            if t_i.sheet_name != t_j.sheet_name:
                continue
            iou = _compute_table_iou(t_i, t_j)
            if iou >= _ENSEMBLE_IOU_THRESHOLD:
                cluster.append((t_j, w_j))
                used.add(j)

        best_t, best_w = max(cluster, key=lambda x: x[1] * (x[0].confidence or 0.5))
        combined_conf = sum(w * (t.confidence or 0.5) for t, w in cluster) / sum(w for _, w in cluster)
        best_t.confidence = min(1.0, combined_conf)

        sources = set()
        for t, _ in cluster:
            dm = getattr(t, "detection_method", "unknown")
            if dm:
                sources.add(dm)
        if len(sources) > 1:
            best_t.detection_method = "ensemble:" + "+".join(sorted(sources))

        if best_t.confidence >= _ENSEMBLE_INCLUSION_THRESHOLD:
            merged.append(best_t)

    return merged


_GRIDGULP_CONFIDENCE_GATE = 0.85
_MAX_TABLES_PER_SHEET = 20


def detect_tables(
    file_path: str,
    sheet_name: str,
    wb_cache: "WorkbookCache | None" = None,
) -> list[DetectedTable]:
    """Detect table regions with confidence-gated ensemble detection.

    If GridGulp returns high-confidence results, skips the expensive
    formatting-aware and heuristic detectors entirely. Otherwise falls
    through to the full ensemble for robustness.
    """
    import time as _time

    t0 = _time.monotonic()
    all_results: list[tuple[DetectedTable, float]] = []
    gg_tables: list[DetectedTable] = []

    # GridGulp detector
    try:
        t_gg = _time.monotonic()
        gg_tables = _detect_with_gridgulp(file_path, sheet_name, wb_cache)
        gg_ms = (_time.monotonic() - t_gg) * 1000
        for t in gg_tables:
            all_results.append((t, _DETECTOR_WEIGHTS["gridgulp"]))
        if gg_tables:
            avg_conf = sum(t.confidence for t in gg_tables) / len(gg_tables)
            logger.info(
                "GridGulp detected %d tables in '%s' (%.0fms, avg_conf=%.2f)",
                len(gg_tables), sheet_name, gg_ms, avg_conf,
            )

            if avg_conf >= _GRIDGULP_CONFIDENCE_GATE:
                tables = _deduplicate_tables(gg_tables)
                if len(tables) > _MAX_TABLES_PER_SHEET:
                    tables.sort(key=lambda t: t.confidence, reverse=True)
                    tables = tables[:_MAX_TABLES_PER_SHEET]
                logger.info(
                    "High-confidence gate (%.2f >= %.2f): skipping ensemble for '%s' — %d table(s) in %.0fms",
                    avg_conf, _GRIDGULP_CONFIDENCE_GATE, sheet_name,
                    len(tables), (_time.monotonic() - t0) * 1000,
                )
                return tables
    except ImportError:
        logger.debug("GridGulp not available")
    except Exception as e:
        logger.warning("GridGulp detection failed: %s", e)

    # Formatting-aware detector (only reached when GridGulp is absent or low-confidence)
    try:
        from server.services.cell_features import extract_cell_features_light

        t_fmt = _time.monotonic()
        light_features = extract_cell_features_light(file_path, sheet_name, wb_cache=wb_cache)
        if light_features:
            fmt_tables = _detect_formatting_aware(file_path, sheet_name, light_features, wb_cache)
            for t in fmt_tables:
                all_results.append((t, _DETECTOR_WEIGHTS["formatting-aware"]))
            if fmt_tables:
                logger.info(
                    "Formatting-aware detected %d tables in '%s' (%.0fms)",
                    len(fmt_tables), sheet_name, (_time.monotonic() - t_fmt) * 1000,
                )
    except Exception as e:
        logger.warning("Formatting-aware detection failed: %s", e)

    # Heuristic detector (always runs as baseline)
    try:
        t_heur = _time.monotonic()
        heur_tables = _detect_heuristic(file_path, sheet_name, wb_cache)
        for t in heur_tables:
            all_results.append((t, _DETECTOR_WEIGHTS["heuristic"]))
        if heur_tables:
            logger.info(
                "Heuristic detected %d tables in '%s' (%.0fms)",
                len(heur_tables), sheet_name, (_time.monotonic() - t_heur) * 1000,
            )
    except Exception as e:
        logger.warning("Heuristic detection failed: %s", e)

    if not all_results:
        return []

    tables = _ensemble_merge(all_results)
    tables = _deduplicate_tables(tables)

    if len(tables) > _MAX_TABLES_PER_SHEET:
        tables.sort(key=lambda t: t.confidence, reverse=True)
        tables = tables[:_MAX_TABLES_PER_SHEET]

    total_ms = (_time.monotonic() - t0) * 1000
    logger.info("Ensemble merged to %d table(s) in '%s' (%.0fms total)", len(tables), sheet_name, total_ms)
    return tables


def _deduplicate_tables(tables: list[DetectedTable]) -> list[DetectedTable]:
    """Remove tables with identical (sheet_name, location) keeping the first occurrence."""
    seen: set[str] = set()
    unique: list[DetectedTable] = []
    for t in tables:
        key = f"{t.sheet_name}|{t.location}"
        if key in seen:
            logger.debug("Dropping duplicate table at %s in '%s'", t.location, t.sheet_name)
            continue
        seen.add(key)
        unique.append(t)
    return unique


def _merge_col_span(merge_range: Optional[str]) -> int:
    """Column span from merge range 'A1:D1'."""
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


def _build_light_grid(
    light_features: list[dict],
) -> tuple[dict[tuple[int, int], dict], int, int]:
    if not light_features:
        return {}, 0, 0
    max_r = max(f["row"] for f in light_features)
    max_c = max(f["col"] for f in light_features)
    grid: dict[tuple[int, int], dict] = {}
    for f in light_features:
        grid[(f["row"], f["col"])] = f
    return grid, max_r, max_c


def _border_components_bboxes(grid: dict[tuple[int, int], dict]) -> list[tuple[int, int, int, int]]:
    """4-connected components on cells with has_border; return each bbox."""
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


def _section_header_rows(grid: dict[tuple[int, int], dict], min_r: int, max_r: int, min_c: int, max_c: int) -> set[int]:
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


def _color_break_rows(grid: dict[tuple[int, int], dict], min_r: int, max_r: int, min_c: int, max_c: int) -> set[int]:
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


def _hierarchical_header_pattern(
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


def _row_has_header_signal(
    grid: dict[tuple[int, int], dict], r: int, min_c: int, max_c: int,
) -> bool:
    cells = [grid.get((r, c)) for c in range(min_c, max_c + 1)]
    non_empty = [f for f in cells if f and f.get("cell_value")]
    if not non_empty:
        return False
    bold_n = sum(1 for f in non_empty if f.get("font_bold"))
    border_n = sum(1 for f in non_empty if f.get("has_border"))
    return bold_n >= len(non_empty) * 0.5 and border_n >= len(non_empty) * 0.5


def _region_color_consistent(
    grid: dict[tuple[int, int], dict], min_r: int, max_r: int, min_c: int, max_c: int,
) -> bool:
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


def _column_types_consistent(
    grid: dict[tuple[int, int], dict], data_rows: list[int], min_c: int, max_c: int,
) -> bool:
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


def _contiguous_row_runs(rows: list[int]) -> list[tuple[int, int]]:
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


def _formatting_confidence(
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
    conf = 0.3
    hdr_signal = _row_has_header_signal(grid, header_row, min_c, max_c)
    if hdr_signal or hierarchical:
        conf += 0.2
    data_rows = [r for r in range(first_data_row, max_r + 1)]
    if _column_types_consistent(grid, data_rows, min_c, max_c):
        conf += 0.2
    if _region_color_consistent(grid, min_r, max_r, min_c, max_c):
        conf += 0.15
    internal_breaks = [x for x in color_breaks if min_r < x <= max_r]
    if len(internal_breaks) > 4:
        conf -= 0.05
    data_row_count = max(0, max_r - first_data_row + 1)
    if data_row_count > 2:
        conf += 0.15
    return min(1.0, max(0.0, conf))


def _preview_formatting_table(
    file_path: str,
    sheet_name: str,
    header_row: int,
    max_r: int,
    min_c: int,
    max_c: int,
    wb_cache: "WorkbookCache | None",
) -> tuple[list[dict], int, int]:
    from server.services.excel_parser import deduplicate_headers, read_sheet_data

    rows = read_sheet_data(
        file_path,
        sheet_name,
        start_row=header_row,
        end_row=max_r,
        start_col=min_c,
        end_col=max_c,
        wb_cache=wb_cache,
    )
    if not rows or len(rows) < 2:
        return [], 0, 0
    raw_headers = rows[0]
    headers = deduplicate_headers(
        [str(v).strip() if v is not None else f"col_{i}" for i, v in enumerate(raw_headers)]
    )
    data_vals = rows[1:]
    preview_rows: list[dict] = []
    for row in data_vals[:10]:
        preview_rows.append(
            {headers[j]: _safe_str(row[j]) if j < len(row) else None for j in range(len(headers))}
        )
    return preview_rows, len(data_vals), len(headers)


def _detect_formatting_aware(
    file_path: str,
    sheet_name: str,
    light_features: list[dict],
    wb_cache: "WorkbookCache | None" = None,
) -> list[DetectedTable]:
    """Detect tables using formatting signals: borders, bold, colors, merges."""
    grid, max_abs_r, _ = _build_light_grid(light_features)
    if not grid:
        return []

    bboxes = _border_components_bboxes(grid)
    if not bboxes:
        return []

    tables: list[DetectedTable] = []

    for min_r, max_r, min_c, max_c in bboxes:
        section = _section_header_rows(grid, min_r, max_r, min_c, max_c)
        color_breaks = _color_break_rows(grid, min_r, max_r, min_c, max_c)

        body_rows = [r for r in range(min_r, max_r + 1) if r not in section]
        for seg_min_r, seg_max_r in _contiguous_row_runs(body_rows):
            if seg_max_r < seg_min_r:
                continue
            hier = _hierarchical_header_pattern(grid, seg_min_r, min_c, max_c, max_abs_r)
            if hier:
                header_row = seg_min_r + 1
            else:
                header_row = seg_min_r
            first_data_row = header_row + 1
            if first_data_row > seg_max_r:
                continue

            data_row_count = seg_max_r - first_data_row + 1
            if data_row_count < 2:
                continue

            conf = _formatting_confidence(
                grid,
                seg_min_r,
                seg_max_r,
                min_c,
                max_c,
                header_row,
                first_data_row,
                hier,
                color_breaks,
            )
            if conf < 0.3:
                continue

            preview_rows, row_count, col_count = _preview_formatting_table(
                file_path, sheet_name, header_row, seg_max_r, min_c, max_c, wb_cache,
            )
            if row_count < 2 or not preview_rows:
                continue

            start_col_letter = get_column_letter(min_c)
            end_col_letter = get_column_letter(max_c)
            location = f"{start_col_letter}{first_data_row}:{end_col_letter}{seg_max_r}"

            tables.append(
                DetectedTable(
                    region_id=str(uuid.uuid4())[:8],
                    sheet_name=sheet_name,
                    location=location,
                    row_count=row_count,
                    col_count=col_count,
                    preview_rows=preview_rows,
                    confidence=conf,
                    header_row_index=header_row,
                    detection_method="formatting-aware",
                )
            )

    return tables


_gridgulp_cache: dict[str, dict[str, list]] = {}
_gridgulp_cache_lock = __import__("threading").Lock()


def _detect_with_gridgulp(
    file_path: str,
    sheet_name: str,
    wb_cache: "WorkbookCache | None" = None,
) -> list[DetectedTable]:
    """Use GridGulp for automatic table boundary detection.

    GridGulp returns a DetectionResult with .sheets -> .tables hierarchy.
    We cache per file_path as a {sheet_name: [TableInfo...]} dict.
    """
    from gridgulp import GridGulp

    with _gridgulp_cache_lock:
        if file_path not in _gridgulp_cache:
            gg = GridGulp()
            detection_result = gg.detect_tables_sync(file_path)
            sheet_map: dict[str, list] = {}
            for sheet_result in getattr(detection_result, "sheets", []):
                sn = getattr(sheet_result, "name", None) or ""
                sheet_map[sn] = getattr(sheet_result, "tables", [])
            _gridgulp_cache[file_path] = sheet_map

        gg_tables = _gridgulp_cache[file_path].get(sheet_name, [])

    tables = []
    for table_info in gg_tables:
        region_id = str(uuid.uuid4())[:8]
        raw_range = getattr(table_info, "range", None)
        if raw_range is not None and not isinstance(raw_range, str):
            sr = getattr(raw_range, "start_row", 1)
            sc = getattr(raw_range, "start_col", 1)
            er = getattr(raw_range, "end_row", sr)
            ec = getattr(raw_range, "end_col", sc)
            location = f"{get_column_letter(sc + 1)}{sr + 1}:{get_column_letter(ec + 1)}{er + 1}"
        elif isinstance(raw_range, str):
            location = raw_range
        else:
            location = _format_location(table_info)
        gg_conf = getattr(table_info, "confidence", None)
        row_count = getattr(table_info, "row_count", 0) or getattr(table_info, "shape", [0, 0])[0]
        col_count = getattr(table_info, "column_count", 0) or getattr(table_info, "col_count", 0)

        preview: list[dict] = []
        data_preview = getattr(table_info, "data_preview", None)
        if data_preview:
            for row_data in data_preview[:5]:
                if isinstance(row_data, dict):
                    preview.append(row_data)
                elif isinstance(row_data, (list, tuple)):
                    preview.append({f"col_{i}": str(v) if v is not None else "" for i, v in enumerate(row_data)})

        tables.append(DetectedTable(
            region_id=region_id,
            sheet_name=sheet_name,
            location=location if location else "",
            row_count=row_count,
            col_count=col_count,
            confidence=float(gg_conf) if gg_conf is not None else 0.95,
            preview_rows=preview,
            detection_method="gridgulp",
        ))

    return tables


def _detect_heuristic(
    file_path: str,
    sheet_name: str,
    wb_cache: "WorkbookCache | None" = None,
) -> list[DetectedTable]:
    """Fallback heuristic: detect multiple tables by empty row/column gaps, with header detection."""
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
        raw_rows = list(ws.iter_rows(values_only=True))
    else:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb[sheet_name]
        raw_rows = list(ws.iter_rows(values_only=True))
        wb.close()

    if not raw_rows:
        return []

    max_row = len(raw_rows)
    max_col = max((len(r) for r in raw_rows), default=0)

    # Skip fully empty rows at top
    data_start_row = 0
    for i, row in enumerate(raw_rows):
        if _row_has_any_value(row):
            data_start_row = i
            break
    else:
        return []

    # Split into regions by empty row/column gaps
    regions = _split_into_regions(raw_rows, data_start_row, max_col)

    tables = []
    for region in regions:
        start_r, end_r, start_c, end_c = region
        if end_r < start_r or end_c < start_c:
            continue

        header_row_idx = _detect_header_row(raw_rows, start_r, end_r, start_c, end_c)
        header_row = raw_rows[header_row_idx] if header_row_idx is not None else raw_rows[start_r]
        headers = [str(v) if v is not None else f"col_{j}" for j, v in enumerate(header_row) if start_c <= j <= end_c]
        data_start = (header_row_idx + 1) if header_row_idx is not None else (start_r + 1)

        row_count = max(0, end_r - data_start + 1)
        col_count = end_c - start_c + 1

        if row_count <= 0:
            continue

        preview_rows = []
        for i in range(data_start, min(data_start + 10, end_r + 1)):
            row = raw_rows[i]
            preview_rows.append({headers[j - start_c]: _safe_str(row[j]) for j in range(start_c, min(end_c + 1, len(row))) if j - start_c < len(headers)})

        start_col_letter = get_column_letter(start_c + 1)
        end_col_letter = get_column_letter(end_c + 1)
        location = f"{start_col_letter}{data_start + 1}:{end_col_letter}{end_r + 1}"

        tables.append(DetectedTable(
            region_id=str(uuid.uuid4())[:8],
            sheet_name=sheet_name,
            location=location,
            row_count=row_count,
            col_count=col_count,
            preview_rows=preview_rows,
        ))

    if not tables:
        # Fallback: single table, skip empty top rows
        start_col = get_column_letter(1)
        end_col = get_column_letter(min(max_col, 100))
        location = f"{start_col}{data_start_row + 1}:{end_col}{min(max_row, 10000)}"
        preview_rows = []
        for i in range(data_start_row, min(data_start_row + 10, len(raw_rows))):
            preview_rows.append({f"col_{j}": _safe_str(v) for j, v in enumerate(raw_rows[i])})
        tables.append(DetectedTable(
            region_id=str(uuid.uuid4())[:8],
            sheet_name=sheet_name,
            location=location,
            row_count=max_row - data_start_row,
            col_count=max_col,
            preview_rows=preview_rows,
        ))

    return tables


def _row_has_any_value(row: list) -> bool:
    """Check if row has any non-null, non-empty value."""
    for v in row:
        if v is not None and str(v).strip():
            return True
    return False


def _split_into_regions(raw_rows: list, start_row: int, max_col: int) -> list[tuple[int, int, int, int]]:
    """Split sheet into contiguous regions separated by empty rows or columns.

    After collecting raw region bounds, trims columns that were inflated by
    title/label rows (rows with only 1-2 filled cells that span wide due to merges).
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
        has_value = _row_has_any_value(row_extended)

        if has_value:
            non_null_cols = [j for j in range(len(row_extended)) if row_extended[j] is not None and str(row_extended[j]).strip()]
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
                trimmed = _trim_title_inflation(region_start_r, i - 1, region_start_c, region_end_c, row_col_info)
                regions.append(trimmed)
                in_region = False

    if in_region:
        trimmed = _trim_title_inflation(region_start_r, len(raw_rows) - 1, region_start_c, region_end_c, row_col_info)
        regions.append(trimmed)

    return regions


def _trim_title_inflation(
    start_r: int, end_r: int, start_c: int, end_c: int,
    row_col_info: list[tuple[int, list[int]]],
) -> tuple[int, int, int, int]:
    """Trim column extent when title rows with few cells inflate the region width.

    Only considers rows with >= 3 filled cells (likely data/header rows) to
    determine the true column boundaries. Rows with 1-2 cells are assumed
    to be titles/labels.
    """
    data_rows = [(i, cols) for i, cols in row_col_info if len(cols) >= 3]
    if not data_rows:
        return (start_r, end_r, start_c, end_c)

    trimmed_start_c = min(min(cols) for _, cols in data_rows)
    trimmed_end_c = max(max(cols) for _, cols in data_rows)

    return (start_r, end_r, trimmed_start_c, trimmed_end_c)


def _detect_header_row(raw_rows: list, start_r: int, end_r: int, start_c: int, end_c: int) -> Optional[int]:
    """Detect header row: first row with all non-null values in the region (formatting heuristic)."""
    for i in range(start_r, min(start_r + 5, end_r + 1)):
        row = raw_rows[i] if i < len(raw_rows) else []
        cells = [row[j] for j in range(start_c, min(end_c + 1, len(row))) if j < len(row)]
        non_null = sum(1 for c in cells if c is not None and str(c).strip())
        total = end_c - start_c + 1
        if total > 0 and non_null >= total * 0.8:
            return i
    return start_r


def _format_location(table_info) -> str:
    """Format table location as Excel-style range.

    Tries several common attribute names that table-detection libraries use
    before falling back to A1:Z100.
    """
    for attr in ("range", "cell_range", "address", "ref"):
        val = getattr(table_info, attr, None)
        if val:
            return str(val)

    if isinstance(table_info, dict):
        for key in ("range", "cell_range", "address", "ref", "location"):
            if key in table_info and table_info[key]:
                return str(table_info[key])

    start_row = getattr(table_info, "start_row", None) or (table_info.get("start_row") if isinstance(table_info, dict) else None)
    start_col = getattr(table_info, "start_col", None) or (table_info.get("start_col") if isinstance(table_info, dict) else None)
    end_row = getattr(table_info, "end_row", None) or (table_info.get("end_row") if isinstance(table_info, dict) else None)
    end_col = getattr(table_info, "end_col", None) or (table_info.get("end_col") if isinstance(table_info, dict) else None)

    if all(v is not None for v in (start_row, start_col, end_row, end_col)):
        sc = get_column_letter(int(start_col))
        ec = get_column_letter(int(end_col))
        return f"{sc}{start_row}:{ec}{end_row}"

    bbox = getattr(table_info, "bbox", None) or (table_info.get("bbox") if isinstance(table_info, dict) else None)
    if bbox and len(bbox) >= 4:
        sc = get_column_letter(max(1, int(bbox[1])))
        ec = get_column_letter(max(1, int(bbox[3])))
        return f"{sc}{max(1, int(bbox[0]))}:{ec}{max(1, int(bbox[2]))}"

    logger.debug("Could not extract location from GridGulp result (attrs: %s), using fallback", dir(table_info))
    return "A1:Z100"


def _get_preview(
    file_path: str,
    sheet_name: str,
    table_info,
    wb_cache: "WorkbookCache | None" = None,
) -> list[dict]:
    """Extract preview rows for a detected table."""
    from server.services.excel_parser import read_sheet_data
    try:
        rows = read_sheet_data(file_path, sheet_name, end_row=10, wb_cache=wb_cache)
        return [{f"col_{j}": _safe_str(v) for j, v in enumerate(row)} for row in rows]
    except Exception:
        return []


def hydrate_table_preview(
    file_path: str,
    table: DetectedTable,
    max_preview: int = 20,
    wb_cache: "WorkbookCache | None" = None,
) -> None:
    """Regenerate preview_rows, row_count, col_count from the table's location range.

    Uses header_row_index (1-based absolute) when available; otherwise treats
    the first row in the range as the header.
    """
    from server.services.excel_parser import get_cell_range_data, deduplicate_headers
    from openpyxl.utils import range_boundaries

    if not table.location:
        return

    try:
        data = get_cell_range_data(file_path, table.sheet_name, table.location, wb_cache=wb_cache)
    except Exception as exc:
        logger.warning("hydrate_table_preview failed for %s: %s", table.location, exc)
        return

    if not data or len(data) < 2:
        return

    min_col, min_row, max_col, max_row = range_boundaries(table.location)

    header_idx = 0
    if table.header_row_index is not None:
        relative = table.header_row_index - min_row
        if 0 <= relative < len(data):
            header_idx = relative

    raw_headers = data[header_idx]
    headers = deduplicate_headers(
        [str(v).strip() if v is not None else f"col_{i}" for i, v in enumerate(raw_headers)]
    )

    data_rows = data[header_idx + 1:]
    table.row_count = len(data_rows)
    table.col_count = len(headers)

    table.preview_rows = []
    for row in data_rows[:max_preview]:
        row_dict = {}
        for j, h in enumerate(headers):
            row_dict[h] = _safe_str(row[j]) if j < len(row) else None
        table.preview_rows.append(row_dict)


def _safe_str(value) -> Optional[str]:
    if value is None:
        return None
    return str(value)
