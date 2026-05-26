import asyncio
import base64
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from server.config import DEFAULT_MODEL
from server.models.job import JobStatus
from server.routes.upload import get_job_store
from server.services import activity_log
from server.services.job_store import job_store
from server.services.cell_features import extract_cell_features
from server.services.excel_parser import parse_workbook, get_sheet_preview, get_cell_range_data, deduplicate_headers as _dedup_headers
from server.services.sheet_encoder import encode_sheet
from server.services.sheet_renderer import merge_heuristic_with_llm, should_use_vision_for_sheet, render_sheet_to_image
from server.services.table_detector import detect_tables, hydrate_table_preview
from server.services.workbook_cache import WorkbookCache
from server.services.llamasheets_client import parse_with_llamasheets

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/parse", tags=["parse"])


async def _empty_coro():
    """Return empty list for no-op AI tasks."""
    return []


def _build_column_info(file_path: str, sheet_name: str, table) -> list[dict]:
    """Build column info for semantic type inference from preview_rows or cell range data."""
    if table.preview_rows:
        headers = list(table.preview_rows[0].keys())
        return [
            {"column": h, "samples": [r.get(h) for r in table.preview_rows[:10]]}
            for h in headers
        ]
    try:
        data = get_cell_range_data(file_path, sheet_name, table.location)
        if data and len(data) > 1:
            headers = [str(v) if v is not None else f"col_{i}" for i, v in enumerate(data[0])]
            return [
                {"column": h, "samples": [row[i] if i < len(row) else None for row in data[1:11]]}
                for i, h in enumerate(headers)
            ]
    except Exception:
        pass
    return []


@router.get("/{job_id}/activity")
async def stream_activity(job_id: str):
    """SSE endpoint streaming real-time AI activity for a job."""
    return StreamingResponse(
        activity_log.subscribe(job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sheet_fingerprint(sheet) -> str:
    """Lightweight structural fingerprint for deduplication.

    Uses col_count and bucketed row_count (±10%) so structurally
    similar sheets with slightly different row counts still group together.
    """
    bucket = round(sheet.row_count / 50) * 50
    return f"{bucket}:{sheet.col_count}"


def _clone_tables_for_sheet(tables: list, target_sheet_name: str) -> list:
    """Deep-clone detected tables, rewriting sheet_name."""
    import copy
    cloned = []
    for t in tables:
        ct = copy.deepcopy(t)
        ct.sheet_name = target_sheet_name
        cloned.append(ct)
    return cloned


@router.post("/{job_id}")
async def parse_excel(job_id: str, use_ai: bool = True, model: str | None = None):
    import time as _time

    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    effective_model = model or getattr(job, "selected_model", None) or DEFAULT_MODEL
    t_start = _time.monotonic()

    wb_cache = WorkbookCache(file_path)
    try:
        wb_cache.open()
        job.status = JobStatus.PARSING
        activity_log.emit(job_id, "Parsing workbook sheets...")
        t_parse = _time.monotonic()
        sheets = parse_workbook(file_path, wb_cache=wb_cache)
        parse_ms = (_time.monotonic() - t_parse) * 1000
        activity_log.emit(job_id, f"Found {len(sheets)} sheet(s) ({parse_ms:.0f}ms)")

        job.status = JobStatus.DETECTING
        t_detect = _time.monotonic()

        # Structural dedup: group sheets by fingerprint, detect one per group
        fingerprints: dict[str, list] = {}
        for s in sheets:
            fp = _sheet_fingerprint(s)
            fingerprints.setdefault(fp, []).append(s)

        has_dupes = any(len(group) > 1 for group in fingerprints.values())
        if has_dupes:
            for fp, group in fingerprints.items():
                leader = group[0]
                siblings = group[1:]
                activity_log.emit(
                    job_id,
                    f"Detecting tables in '{leader.name}' ({leader.row_count}r x {leader.col_count}c)"
                    + (f" — representative for {len(group)} similar sheet(s)" if siblings else ""),
                )
                detected = await asyncio.to_thread(detect_tables, file_path, leader.name, wb_cache)
                leader.tables = detected
                activity_log.emit(
                    job_id,
                    f"Detected {len(detected)} table(s) in '{leader.name}'",
                    "detail",
                )
                for sib in siblings:
                    sib.tables = _clone_tables_for_sheet(detected, sib.name)
                    activity_log.emit(
                        job_id,
                        f"Cloned {len(sib.tables)} table(s) to '{sib.name}' (structural duplicate)",
                        "detail",
                    )
        elif len(sheets) > 1:
            async def _detect_for_sheet(s):
                activity_log.emit(job_id, f"Detecting tables in '{s.name}' ({s.row_count}r x {s.col_count}c)")
                detected = await asyncio.to_thread(detect_tables, file_path, s.name, wb_cache)
                s.tables = detected
                activity_log.emit(job_id, f"Detected {len(detected)} table(s) in '{s.name}'", "detail")
            await asyncio.gather(*[_detect_for_sheet(s) for s in sheets])
        else:
            for sheet in sheets:
                activity_log.emit(job_id, f"Detecting tables in '{sheet.name}' ({sheet.row_count}r x {sheet.col_count}c)")
                detected = detect_tables(file_path, sheet.name, wb_cache=wb_cache)
                sheet.tables = detected
                activity_log.emit(job_id, f"Detected {len(detected)} table(s) in '{sheet.name}'", "detail")

        detect_ms = (_time.monotonic() - t_detect) * 1000
        total_det = sum(len(s.tables) for s in sheets)
        activity_log.emit(job_id, f"Detection complete: {total_det} table(s) across {len(sheets)} sheet(s) ({detect_ms:.0f}ms)")

        if use_ai:
            t_llm = _time.monotonic()
            activity_log.emit(job_id, "Starting LLM-powered table detection...")
            dedup_groups = fingerprints if has_dupes else {}
            await _run_llm_table_detection(
                file_path, sheets, effective_model, job_id,
                wb_cache=wb_cache, dedup_groups=dedup_groups,
            )
            llm_ms = (_time.monotonic() - t_llm) * 1000
            total_tables = sum(len(s.tables) for s in sheets)
            activity_log.emit(
                job_id,
                f"AI table detection complete — {total_tables} table(s) across {len(sheets)} sheet(s) ({llm_ms:.0f}ms)",
            )

        job.sheets = sheets
        job.status = JobStatus.COMPLETED
        await job_store.save(job)
        total_ms = (_time.monotonic() - t_start) * 1000
        activity_log.emit(job_id, f"Parsing complete ({total_ms:.0f}ms total)")
        logger.info("Job %s: parsed %d sheets in %.0fms", job_id, len(sheets), total_ms)

    except Exception as e:
        job.status = JobStatus.FAILED
        job.error = str(e)
        await job_store.save(job)
        activity_log.emit(job_id, f"Parsing failed: {e}", "error")
        logger.error(f"Job {job_id} failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        wb_cache.close()

    return job


async def _run_llm_table_detection(
    file_path: str,
    sheets: list,
    model: str,
    job_id: str = "",
    wb_cache: "WorkbookCache | None" = None,
    dedup_groups: dict[str, list] | None = None,
) -> None:
    """Run LLM-based table detection, skipping siblings in dedup groups."""
    sheets_with_tables = [s for s in sheets if s.tables]
    if not sheets_with_tables:
        return

    sibling_names: set[str] = set()
    if dedup_groups:
        for group in dedup_groups.values():
            if len(group) > 1:
                for sib in group[1:]:
                    sibling_names.add(sib.name)

    leaders = [s for s in sheets_with_tables if s.name not in sibling_names]
    activity_log.emit(
        job_id,
        f"Running LLM detection on {len(leaders)} unique sheet(s)"
        + (f" (skipping {len(sibling_names)} structural duplicates)" if sibling_names else "")
        + "...",
    )
    tasks = [_detect_one_sheet(file_path, s, model, job_id, wb_cache=wb_cache) for s in leaders]
    await asyncio.gather(*tasks, return_exceptions=True)

    if dedup_groups:
        for group in dedup_groups.values():
            if len(group) > 1:
                leader = group[0]
                for sib in group[1:]:
                    sib.tables = _clone_tables_for_sheet(leader.tables, sib.name)
                    activity_log.emit(
                        job_id,
                        f"Cloned LLM results ({len(sib.tables)} table(s)) to '{sib.name}'",
                        "detail",
                    )


async def _detect_one_sheet(
    file_path: str, sheet, model: str, job_id: str, wb_cache: "WorkbookCache | None" = None,
) -> None:
    """Run LLM table detection for a single sheet (called in parallel)."""
    from server.llm import detect_table_boundaries, vision_detect_tables
    from server.services.sheet_encoder import encode_sheet_auto
    from server.services.complexity_scorer import score_sheet_complexity, extract_complexity_signals
    from server.services.model_router import select_model, ModelDecision
    from server.services.llm_cache import get_llm_cache
    from server.services.cell_features import extract_cell_features_auto
    from server.config import get_setting

    heuristic_tables = list(sheet.tables)
    llm_results: list[dict] = []
    enhanced = get_setting("enhanced_detection_v2", False)

    try:
        signals = extract_complexity_signals(
            sheet.name, sheet.row_count, sheet.col_count, heuristic_tables,
        )
        complexity = score_sheet_complexity(
            sheet.name, sheet.row_count, sheet.col_count, heuristic_tables, **signals,
        )
        decision, routed_model = select_model(complexity, user_model=model)

        if decision == ModelDecision.SKIP:
            activity_log.emit(job_id, f"Skipping LLM for '{sheet.name}' (trivial, complexity={complexity:.2f})", "detail")
            for t in heuristic_tables:
                t.detection_method = "heuristic"
            sheet.tables = heuristic_tables
            return

        effective_model = routed_model or model
        mode_label = "v2" if enhanced else "standard"
        activity_log.emit(
            job_id,
            f"Encoding '{sheet.name}' for LLM ({decision}, complexity={complexity:.2f}, mode={mode_label})...",
            "detail",
        )
        features = extract_cell_features_auto(file_path, sheet.name, wb_cache=wb_cache)
        encoded, enc_mode = encode_sheet_auto(file_path, sheet.name, cell_features=features, wb_cache=wb_cache)

        if encoded and "No cell data" not in encoded:
            cache = get_llm_cache()
            cached = cache.get(encoded, effective_model, "detect_table_boundaries")
            if cached is not None:
                llm_results = cached
                activity_log.emit(job_id, f"Cache hit for '{sheet.name}' ({len(llm_results)} region(s))", "detail")
            else:
                activity_log.emit(job_id, f"Calling LLM for table boundaries in '{sheet.name}'...", "detail")
                llm_results = await detect_table_boundaries(encoded, model=effective_model, job_id=job_id)
                cache.put(encoded, effective_model, llm_results, "detect_table_boundaries")
                activity_log.emit(job_id, f"LLM returned {len(llm_results)} region(s) for '{sheet.name}'", "detail")

        if should_use_vision_for_sheet(file_path, sheet.name, encoded):
            try:
                image_bytes = render_sheet_to_image(file_path, sheet.name, wb_cache=wb_cache)
                if image_bytes:
                    image_b64 = base64.b64encode(image_bytes).decode("ascii")
                    cache = get_llm_cache()
                    vcached = cache.get(image_b64[:200], effective_model, "vision_detect_tables")
                    if vcached is not None:
                        llm_results = vcached
                    else:
                        activity_log.emit(job_id, f"Running vision detection on '{sheet.name}'...", "detail")
                        vision_results = await vision_detect_tables(image_b64, sheet.name, model=effective_model)
                        if vision_results:
                            cache.put(image_b64[:200], effective_model, vision_results, "vision_detect_tables")
                            if enhanced:
                                from server.services.sheet_renderer import decode_vision_boundaries
                                from server.services.sheet_encoder import _grid_from_cell_features
                                grid, _, _ = _grid_from_cell_features(features)
                                if grid:
                                    import json as _json
                                    boundary_tables = decode_vision_boundaries(
                                        _json.dumps(vision_results), grid,
                                    )
                                    if boundary_tables:
                                        activity_log.emit(
                                            job_id,
                                            f"Vision boundary decoding found {len(boundary_tables)} table(s) in '{sheet.name}'",
                                            "detail",
                                        )
                                        llm_results = boundary_tables
                                    else:
                                        llm_results = vision_results
                                else:
                                    llm_results = vision_results
                            else:
                                llm_results = vision_results
            except Exception as ve:
                logger.warning("Vision detection skipped: %s", ve)

        sheet.tables = merge_heuristic_with_llm(
            heuristic_tables, llm_results, sheet.name
        )

        detection_tag = "ai-refined-v2" if enhanced else "ai-refined"
        for tbl in sheet.tables:
            if getattr(tbl, "detection_method", None) == "ai-refined":
                tbl.detection_method = detection_tag
            hydrate_table_preview(file_path, tbl, wb_cache=wb_cache)

        activity_log.emit(job_id, f"Merged: {len(sheet.tables)} table(s) in '{sheet.name}' [{enc_mode}]")
    except Exception as e:
        logger.warning("LLM table detection failed for '%s', using heuristic: %s", sheet.name, e)
        activity_log.emit(job_id, f"LLM detection failed for '{sheet.name}', using heuristic", "error")
        for t in heuristic_tables:
            t.detection_method = "heuristic"
        sheet.tables = heuristic_tables


_MAX_ENHANCE_TABLES = 15


@router.post("/{job_id}/enhance")
async def enhance_job(job_id: str, model: str | None = None):
    """Run AI enrichments: workbook summary, semantic types, quality, naming."""
    import time as _time
    import pandas as pd

    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    effective_model = model or getattr(job, "selected_model", None) or DEFAULT_MODEL

    from server.llm import (
        infer_semantic_types,
        name_tables_and_relationships,
        summarize_workbook,
        suggest_cleansing,
    )
    from server.services.data_cleanser import analyze_data_quality, get_column_statistics

    t_start = _time.monotonic()
    wb_cache = WorkbookCache(file_path)
    try:
        wb_cache.open()
        activity_log.emit(job_id, "Starting AI enrichment...")
        sheet_summaries = []
        all_tables_flat: list[tuple] = []

        for sheet in job.sheets:
            sheet_summaries.append({
                "name": sheet.name,
                "row_count": sheet.row_count,
                "col_count": sheet.col_count,
                "table_count": len(sheet.tables),
                "tables": [
                    {"region_id": t.region_id, "location": t.location, "row_count": t.row_count, "col_count": t.col_count}
                    for t in sheet.tables
                ],
            })
            for t in sheet.tables:
                if getattr(t, "classification", "table") == "table":
                    all_tables_flat.append((sheet, t))

        # Cap tables to the top N by confidence to avoid excessive LLM calls
        if len(all_tables_flat) > _MAX_ENHANCE_TABLES:
            all_tables_flat.sort(key=lambda st: getattr(st[1], "confidence", 0), reverse=True)
            skipped = len(all_tables_flat) - _MAX_ENHANCE_TABLES
            all_tables_flat = all_tables_flat[:_MAX_ENHANCE_TABLES]
            activity_log.emit(
                job_id,
                f"Capped to top {_MAX_ENHANCE_TABLES} tables by confidence (skipped {skipped})",
                "detail",
            )

        tables_payload = [
            {"region_id": t.region_id, "sheet_name": s.name, "location": t.location, "row_count": t.row_count, "col_count": t.col_count}
            for s, t in all_tables_flat
        ]

        n_tables = len(all_tables_flat)
        activity_log.emit(job_id, f"Preparing {n_tables} table(s) for semantic analysis...")

        t_prep = _time.monotonic()
        semantic_tasks = []
        cleansing_tasks = []
        table_dfs: dict[str, tuple] = {}

        for sheet, table in all_tables_flat:
            # Single read per table: build both column info and DataFrame
            data = None
            df = None

            if table.preview_rows:
                headers = list(table.preview_rows[0].keys())
                columns = [
                    {"column": h, "samples": [r.get(h) for r in table.preview_rows[:10]]}
                    for h in headers
                ]
            else:
                columns = []
                try:
                    data = get_cell_range_data(file_path, sheet.name, table.location, wb_cache=wb_cache)
                    if data and len(data) > 1:
                        raw_headers = [str(v) if v is not None else f"col_{i}" for i, v in enumerate(data[0])]
                        columns = [
                            {"column": h, "samples": [row[i] if i < len(row) else None for row in data[1:11]]}
                            for i, h in enumerate(raw_headers)
                        ]
                except Exception:
                    pass

            if columns:
                semantic_tasks.append(infer_semantic_types(columns, model=effective_model, job_id=job_id))
            else:
                semantic_tasks.append(_empty_coro())

            try:
                if data is None:
                    data = get_cell_range_data(file_path, sheet.name, table.location, wb_cache=wb_cache)
                if data and len(data) > 1:
                    headers = _dedup_headers([str(v) if v is not None else f"col_{i}" for i, v in enumerate(data[0])])
                    df = pd.DataFrame(data[1:], columns=headers)
                    table_dfs[table.region_id] = (sheet, table, df)
                    col_stats = get_column_statistics(df)
                    sample_data = df.head(10).to_dict("records")
                    cleansing_tasks.append(suggest_cleansing(sample_data, col_stats, model=effective_model, job_id=job_id))
                else:
                    cleansing_tasks.append(_empty_coro())
            except Exception as e:
                logger.warning("Cleansing prep skipped for %s: %s", table.region_id, e)
                cleansing_tasks.append(_empty_coro())

        prep_ms = (_time.monotonic() - t_prep) * 1000
        total_llm = 2 + len(semantic_tasks) + len(cleansing_tasks)
        activity_log.emit(job_id, f"Prep complete ({prep_ms:.0f}ms). Launching {total_llm} LLM call(s)...")

        t_llm = _time.monotonic()
        summary_task = summarize_workbook(sheet_summaries, model=effective_model, job_id=job_id)
        naming_task = name_tables_and_relationships(tables_payload, model=effective_model, job_id=job_id)

        results = await asyncio.gather(
            summary_task,
            naming_task,
            *semantic_tasks,
            *cleansing_tasks,
            return_exceptions=True,
        )

        llm_ms = (_time.monotonic() - t_llm) * 1000
        activity_log.emit(job_id, f"All LLM calls returned ({llm_ms:.0f}ms), processing results...")

        t_post = _time.monotonic()
        summary_res = results[0] if not isinstance(results[0], Exception) else {}
        naming_res = results[1] if not isinstance(results[1], Exception) else []
        n_meta = 2
        n_sem = len(semantic_tasks)
        semantic_results = results[n_meta : n_meta + n_sem]
        cleansing_results = results[n_meta + n_sem :]

        summary_text = summary_res.get("summary", "") or ""
        job.ai_summary = summary_text
        raw_rels = summary_res.get("sheet_relationships", [])
        normalized_rels = [
            {
                "from": r.get("from") or r.get("from_sheet", ""),
                "to": r.get("to") or r.get("to_sheet", ""),
                "type": r.get("type") or r.get("relationship", ""),
            }
            for r in raw_rels
            if isinstance(r, dict)
        ]
        job.ai_insights = {
            "summary": summary_text,
            "purpose": summary_res.get("purpose", ""),
            "sheet_relationships": normalized_rels,
            "extraction_hints": summary_res.get("extraction_hints", []),
        }

        naming_by_id = {n.get("region_id"): n for n in naming_res if isinstance(n, dict)}
        sem_idx = 0
        cleans_idx = 0

        for sheet, table in all_tables_flat:
            if naming_by_id.get(table.region_id):
                n = naming_by_id[table.region_id]
                table.suggested_name = n.get("suggested_name")
                table.description = n.get("description")
                table.related_tables = n.get("related_tables", [])

            if sem_idx < len(semantic_results):
                sem = semantic_results[sem_idx]
                if not isinstance(sem, Exception) and sem:
                    table.semantic_types = sem
                sem_idx += 1

            if cleans_idx < len(cleansing_results):
                cleans = cleansing_results[cleans_idx]
                if not isinstance(cleans, Exception) and cleans:
                    table.quality_issues = cleans
                cleans_idx += 1

            if table.region_id in table_dfs:
                _, _, df = table_dfs[table.region_id]
                issues = analyze_data_quality(df)
                high = sum(1 for i in issues if i.get("severity") == "high")
                med = sum(1 for i in issues if i.get("severity") == "medium")
                low = sum(1 for i in issues if i.get("severity") == "low")
                table.quality_score = max(0.0, 1.0 - (high * 0.3 + med * 0.15 + low * 0.05))

        post_ms = (_time.monotonic() - t_post) * 1000
        total_ms = (_time.monotonic() - t_start) * 1000
        job.enhancement_status = "completed"
        await job_store.save(job)
        activity_log.emit(
            job_id,
            f"Enhancement complete ({total_ms:.0f}ms total: prep {prep_ms:.0f}ms, LLM {llm_ms:.0f}ms, post {post_ms:.0f}ms)",
        )
        activity_log.emit(job_id, "done", "done")

    except Exception as e:
        logger.error("Enhance failed: %s", e)
        job.enhancement_status = "failed"
        await job_store.save(job)
        activity_log.emit(job_id, f"Enhancement failed: {e}", "error")
        activity_log.emit(job_id, "done", "done")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        wb_cache.close()

    return job


@router.get("/{job_id}/sheets")
async def get_sheets(job_id: str):
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"sheets": jobs[job_id].sheets}


@router.get("/{job_id}/tables")
async def get_detected_tables(job_id: str):
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    tables = []
    for sheet in jobs[job_id].sheets:
        for table in sheet.tables:
            tables.append({"sheet": sheet.name, **table.model_dump()})
    return {"tables": tables}


@router.post("/{job_id}/llamasheets")
async def parse_with_llamasheets_endpoint(job_id: str):
    """Parse using LlamaSheets API as alternative engine."""
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    result = await parse_with_llamasheets(file_path)
    if result is None:
        raise HTTPException(
            status_code=503,
            detail="LlamaSheets unavailable (API key not set or service error)",
        )
    return result


@router.get("/{job_id}/tables/{region_id}/preview")
async def get_table_preview(job_id: str, region_id: str, max_rows: int = 20):
    """Return preview data for a specific detected table region."""
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    # Find table by region_id across all sheets
    target_table = None
    target_sheet = None
    for sheet in job.sheets:
        for table in sheet.tables:
            if table.region_id == region_id:
                target_table = table
                target_sheet = sheet.name
                break
        if target_table:
            break

    if not target_table:
        raise HTTPException(status_code=404, detail=f"Table '{region_id}' not found")

    try:
        data = get_cell_range_data(file_path, target_sheet, target_table.location)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read range: {e}")

    if not data or len(data) == 0:
        return {"headers": [], "rows": [], "total_rows": 0, "table_name": target_table.suggested_name, "location": target_table.location}

    # Determine header row
    header_idx = 0
    if target_table.header_row_index is not None and target_table.header_row_index > 0:
        # header_row_index is 1-based absolute row. Convert to relative index in data.
        from openpyxl.utils import range_boundaries
        min_col, min_row, max_col, max_row = range_boundaries(target_table.location)
        relative_idx = target_table.header_row_index - min_row
        if 0 <= relative_idx < len(data):
            header_idx = relative_idx

    # Find a good header row: first row where 50%+ cells are non-null short strings
    def is_header_row(row):
        non_null = [v for v in row if v is not None]
        if len(non_null) < len(row) * 0.5:
            return False
        strings = [v for v in non_null if isinstance(v, str) and len(str(v)) < 50]
        return len(strings) >= len(non_null) * 0.5

    # If auto-detect: scan first few rows for a header
    if header_idx == 0 and not is_header_row(data[0]):
        for i in range(min(5, len(data))):
            if is_header_row(data[i]):
                header_idx = i
                break

    raw_headers = data[header_idx]
    headers = [str(v).strip() if v is not None else f"col_{j}" for j, v in enumerate(raw_headers)]

    # Data rows start after header
    data_rows = data[header_idx + 1:]
    total_data_rows = len(data_rows)
    preview_rows = data_rows[:max_rows]

    rows = []
    for row in preview_rows:
        row_dict = {}
        for j, h in enumerate(headers):
            val = row[j] if j < len(row) else None
            # Serialize to JSON-safe types
            if val is None:
                row_dict[h] = None
            elif isinstance(val, (int, float, bool)):
                row_dict[h] = val
            else:
                row_dict[h] = str(val)
        rows.append(row_dict)

    return {
        "headers": headers,
        "rows": rows,
        "total_rows": total_data_rows,
        "table_name": target_table.suggested_name or f"{target_sheet} · {target_table.location}",
        "location": target_table.location,
        "sheet_name": target_sheet,
    }


@router.post("/{job_id}/normalize")
async def normalize_job(job_id: str, model: str | None = None):
    """Multi-agent AI normalization pipeline.

    Phase 1 — Scout Agents analyse each sheet in parallel (with sequential retry).
    Phase 2 — Pattern Consolidator groups similar sheets, Architect Agent generates code.
    Phase 3 — Worker Agents execute transforms in parallel, Validator checks output.
    """
    from server.models.job import NormalizedTable
    from server.services.structure_analyzer import scout_all_sheets, consolidate_patterns
    from server.services.transform_planner import generate_transform_code
    from server.services.transform_executor import execute_all_sheets, validate_outputs

    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    effective_model = model or getattr(job, "selected_model", None) or DEFAULT_MODEL
    sheet_names = [s.name for s in job.sheets]

    try:
        job.normalization_status = "running"
        job.error = None
        await job_store.save(job)

        # Phase 1: Scout — parallel sheet analysis with sequential retry
        structures = await scout_all_sheets(file_path, sheet_names, model=effective_model, job_id=job_id)

        # Phase 2: Consolidate + Architect
        consolidation = consolidate_patterns(structures)
        groups = consolidation.groups
        skipped_sheets = consolidation.skipped_sheets

        if not groups:
            msg = f"Could not identify structure for any sheet. Skipped: {', '.join(skipped_sheets or sheet_names)}"
            activity_log.emit(job_id, f"Phase 2: {msg}", "error")
            job.normalization_status = "failed"
            job.error = msg
            await job_store.save(job)
            activity_log.emit(job_id, "done", "done")
            return {
                "status": "failed",
                "tables": {},
                "skipped_sheets": skipped_sheets or sheet_names,
                "validation": {"valid": False, "issues": [msg], "sheet_results": {}},
            }

        if skipped_sheets:
            activity_log.emit(job_id, f"Phase 2: skipped {len(skipped_sheets)} sheet(s): {', '.join(skipped_sheets)}")

        activity_log.emit(job_id, f"Phase 2: {len(groups)} unique pattern(s) found, generating code...")

        plans: dict = {}
        for group in groups:
            plans[group.id] = await generate_transform_code(group, file_path, model=effective_model, job_id=job_id)

        # Phase 3: Execute Workers in parallel per pattern group
        activity_log.emit(job_id, "Phase 3: Executing transformations in parallel...")
        all_results: dict = {}
        for group in groups:
            plan = plans[group.id]
            results = await execute_all_sheets(plan.code, file_path, group.sheet_names, job_id=job_id)
            all_results.update(results)

        # Validate
        report = validate_outputs(all_results, plans)

        # Store on job
        job.normalized_tables = {}
        for sheet_name_key, res in all_results.items():
            if res["success"]:
                group_id = ""
                for g in groups:
                    if sheet_name_key in g.sheet_names:
                        group_id = g.id
                        break
                code = plans[group_id].code if group_id in plans else ""
                job.normalized_tables[sheet_name_key] = NormalizedTable(
                    sheet_name=sheet_name_key,
                    columns=res.get("columns", []),
                    row_count=res.get("row_count", 0),
                    preview_rows=res.get("data", []),
                    transform_code=code,
                    pattern_group=group_id,
                )

        job.normalization_status = "completed" if report.valid else "completed_with_issues"
        await job_store.save(job)

        succeeded = sum(1 for r in all_results.values() if r["success"])
        total_rows = sum(r.get("row_count", 0) for r in all_results.values() if r["success"])
        activity_log.emit(job_id, f"Normalization complete: {succeeded}/{len(all_results)} sheets, {total_rows} total rows")
        activity_log.emit(job_id, "done", "done")

        return {
            "status": job.normalization_status,
            "tables": {k: v.model_dump() for k, v in job.normalized_tables.items()},
            "skipped_sheets": skipped_sheets,
            "validation": {
                "valid": report.valid,
                "issues": report.issues,
                "sheet_results": report.sheet_results,
            },
        }

    except Exception as e:
        logger.error("Normalize failed: %s", e, exc_info=True)
        job.normalization_status = "failed"
        job.error = str(e)
        await job_store.save(job)
        activity_log.emit(job_id, f"Normalization failed: {e}", "error")
        activity_log.emit(job_id, "done", "done")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{job_id}/normalized/{sheet_name}/preview")
async def get_normalized_preview(job_id: str, sheet_name: str, max_rows: int = 50):
    """Return preview rows for a normalized sheet."""
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    nt = job.normalized_tables.get(sheet_name)
    if not nt:
        raise HTTPException(status_code=404, detail=f"No normalized data for sheet '{sheet_name}'")

    return {
        "sheet_name": nt.sheet_name,
        "columns": nt.columns,
        "rows": nt.preview_rows[:max_rows],
        "total_rows": nt.row_count,
        "transform_code": nt.transform_code,
        "pattern_group": nt.pattern_group,
    }


@router.post("/{job_id}/normalize/refine")
async def refine_normalize(job_id: str, feedback: str = "", model: str | None = None):
    """Refine normalization code based on user feedback and re-execute."""
    from server.llm import refine_normalization
    from server.models.job import NormalizedTable
    from server.services.transform_executor import execute_all_sheets, validate_outputs

    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    effective_model = model or getattr(job, "selected_model", None) or DEFAULT_MODEL

    if not job.normalized_tables:
        raise HTTPException(status_code=400, detail="No existing normalization to refine")

    first_nt = next(iter(job.normalized_tables.values()))
    old_code = first_nt.transform_code

    try:
        job.normalization_status = "running"
        await job_store.save(job)

        activity_log.emit(job_id, "Refining normalization code based on feedback...")
        new_code = await refine_normalization(
            code=old_code, feedback=feedback, structure=None, model=effective_model
        )

        sheet_names = list(job.normalized_tables.keys())
        activity_log.emit(job_id, f"Re-executing on {len(sheet_names)} sheet(s)...")
        all_results = await execute_all_sheets(new_code, file_path, sheet_names, job_id=job_id)

        report = validate_outputs(all_results, {})

        for sn, res in all_results.items():
            if res["success"]:
                job.normalized_tables[sn] = NormalizedTable(
                    sheet_name=sn,
                    columns=res.get("columns", []),
                    row_count=res.get("row_count", 0),
                    preview_rows=res.get("data", []),
                    transform_code=new_code,
                    pattern_group=job.normalized_tables.get(sn, first_nt).pattern_group,
                )

        job.normalization_status = "completed" if report.valid else "completed_with_issues"
        await job_store.save(job)
        activity_log.emit(job_id, "Refinement complete")
        activity_log.emit(job_id, "done", "done")

        return {
            "status": job.normalization_status,
            "tables": {k: v.model_dump() for k, v in job.normalized_tables.items()},
            "validation": {
                "valid": report.valid,
                "issues": report.issues,
                "sheet_results": report.sheet_results,
            },
        }

    except Exception as e:
        logger.error("Refine failed: %s", e, exc_info=True)
        activity_log.emit(job_id, f"Refinement failed: {e}", "error")
        activity_log.emit(job_id, "done", "done")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{job_id}/preview/{sheet_name}")
async def get_sheet_preview_endpoint(job_id: str, sheet_name: str, max_rows: int = 20):
    """Return preview data for a specific sheet using get_sheet_preview."""
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    sheet_names = [s.name for s in job.sheets] if job.sheets else [s.name for s in parse_workbook(file_path)]
    if sheet_name not in sheet_names:
        raise HTTPException(status_code=404, detail=f"Sheet '{sheet_name}' not found")

    preview = get_sheet_preview(file_path, sheet_name, max_rows=max_rows)
    return preview


@router.get("/cache/stats")
async def get_cache_stats():
    """Return LLM response cache statistics for observability."""
    from server.services.llm_cache import get_llm_cache
    from server.services.model_router import get_routing_stats

    cache = get_llm_cache()
    return {
        "data": {
            "cache": cache.stats(),
            "routing": get_routing_stats(),
        },
        "error": None,
    }
