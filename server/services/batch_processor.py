"""Batch processing: Lakebase-backed multi-file orchestrator with pattern integration.

Supersedes the original simple parallel executor.  Each batch is tracked in
`batch_jobs` / `batch_files` tables.  Per-file processing uses a semaphore
for bounded concurrency, fingerprints the workbook for pattern reuse, and
logs failed files for retry (dead-letter queue pattern).

In demo mode (no Lakebase), an in-memory dict is used so the full batch
flow works locally.
"""

import asyncio
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from server.db import db
from server.models.batch import BatchFile, BatchJob
from server.models.job import Job, JobStatus
from server.services import activity_log
from server.services.pattern_library import (
    compute_fingerprint,
    find_matching_pattern,
    save_pattern,
    update_pattern_stats,
)

logger = logging.getLogger(__name__)

MAX_CONCURRENCY = 3

# In-memory fallback for demo mode
_mem_batches: dict[str, BatchJob] = {}
_mem_files: dict[str, list[BatchFile]] = {}


def _get_job_store():
    """Lazy import to avoid circular dependency with upload routes."""
    from server.routes.upload import get_job_store
    return get_job_store()


# ---------------------------------------------------------------------------
# Batch CRUD helpers
# ---------------------------------------------------------------------------

async def create_batch(
    file_paths: list[str],
    user_email: Optional[str] = None,
    template_id: Optional[str] = None,
) -> BatchJob:
    """Create a new batch_job row and one batch_files row per file."""
    batch_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    batch = BatchJob(
        id=batch_id,
        user_email=user_email,
        status="pending",
        file_count=len(file_paths),
        template_id=template_id,
        created_at=now,
    )

    file_models: list[BatchFile] = []
    for fp in file_paths:
        file_id = str(uuid.uuid4())
        file_models.append(BatchFile(
            id=file_id,
            batch_id=batch_id,
            file_path=fp,
            file_name=os.path.basename(fp),
            status="pending",
        ))

    _mem_batches[batch_id] = batch
    _mem_files[batch_id] = file_models

    if not db.is_demo_mode:
        await db.execute(
            """
            INSERT INTO batch_jobs (id, user_email, status, file_count, completed_count,
                                    failed_count, template_id, created_at)
            VALUES ($1, $2, 'pending', $3, 0, 0, $4, $5)
            """,
            batch_id, user_email, len(file_paths), template_id, now,
        )
        for bf in file_models:
            await db.execute(
                """
                INSERT INTO batch_files (id, batch_id, file_path, file_name, status)
                VALUES ($1, $2, $3, $4, 'pending')
                """,
                bf.id, batch_id, bf.file_path, bf.file_name,
            )

    return batch


async def get_batch_status(batch_id: str) -> Optional[BatchJob]:
    """Fetch batch status from memory (or DB if available)."""
    if batch_id in _mem_batches:
        return _mem_batches[batch_id]

    if db.is_demo_mode:
        return None

    row = await db.fetchrow("SELECT * FROM batch_jobs WHERE id = $1", batch_id)
    if row is None:
        return None
    return BatchJob(
        id=row["id"],
        user_email=row.get("user_email"),
        status=row["status"],
        file_count=row.get("file_count", 0),
        completed_count=row.get("completed_count", 0),
        failed_count=row.get("failed_count", 0),
        template_id=row.get("template_id"),
        created_at=row.get("created_at", datetime.now(timezone.utc)),
        finished_at=row.get("finished_at"),
    )


async def get_batch_files(batch_id: str) -> list[BatchFile]:
    """Return all files for a batch from memory (or DB)."""
    if batch_id in _mem_files:
        return list(_mem_files[batch_id])

    if db.is_demo_mode:
        return []

    rows = await db.fetch(
        "SELECT * FROM batch_files WHERE batch_id = $1 ORDER BY file_name", batch_id,
    )
    return [
        BatchFile(
            id=r["id"],
            batch_id=r["batch_id"],
            file_path=r.get("file_path"),
            file_name=r.get("file_name"),
            status=r["status"],
            job_id=r.get("job_id"),
            fingerprint=r.get("fingerprint"),
            pattern_id=r.get("pattern_id"),
            error_detail=r.get("error_detail"),
            row_count=r.get("row_count"),
            started_at=r.get("started_at"),
            finished_at=r.get("finished_at"),
        )
        for r in rows
    ]


def _update_mem_file(batch_id: str, file_id: str, **kwargs) -> None:
    """Update an in-memory BatchFile by replacing fields."""
    if batch_id not in _mem_files:
        return
    for i, bf in enumerate(_mem_files[batch_id]):
        if bf.id == file_id:
            data = bf.model_dump()
            data.update(kwargs)
            _mem_files[batch_id][i] = BatchFile(**data)
            break


def _update_mem_batch(batch_id: str, **kwargs) -> None:
    """Update an in-memory BatchJob by replacing fields."""
    if batch_id not in _mem_batches:
        return
    data = _mem_batches[batch_id].model_dump()
    data.update(kwargs)
    _mem_batches[batch_id] = BatchJob(**data)


# ---------------------------------------------------------------------------
# Per-file processor
# ---------------------------------------------------------------------------

async def _process_single_file(bf: BatchFile, batch_id: str) -> None:
    """Process one file within a batch: fingerprint, pattern lookup, detect, normalize.

    When ``enhanced_detection_v2`` is ON, uses the full LLM-powered detection
    pipeline (same as the parse route) instead of basic heuristic detection.
    """
    from server.config import get_setting
    from server.services.excel_parser import parse_workbook
    from server.services.table_detector import detect_tables
    from server.services.workbook_cache import WorkbookCache

    jobs = _get_job_store()
    now = datetime.now(timezone.utc)

    _update_mem_file(batch_id, bf.id, status="processing", started_at=now)

    if not db.is_demo_mode:
        await db.execute(
            "UPDATE batch_files SET status = 'processing', started_at = $2 WHERE id = $1",
            bf.id, now,
        )
    activity_log.emit(batch_id, f"Processing file: {bf.file_name}")

    job_id = str(uuid.uuid4())
    enhanced = get_setting("enhanced_detection_v2", False)

    try:
        file_path = bf.file_path or ""
        job = Job(
            id=job_id,
            filename=bf.file_name or os.path.basename(file_path),
            mode="smart_parse",
            status=JobStatus.PARSING,
            metadata={"file_path": file_path, "batch_id": batch_id},
        )
        jobs[job_id] = job

        loop = asyncio.get_event_loop()
        wb_cache = WorkbookCache(file_path)

        def _sync_parse():
            sheets = parse_workbook(file_path, wb_cache=wb_cache)
            for sheet in sheets:
                detected = detect_tables(file_path, sheet.name, wb_cache=wb_cache)
                sheet.tables = detected
            return sheets

        sheets = await loop.run_in_executor(None, _sync_parse)

        if enhanced:
            activity_log.emit(batch_id, f"Running Enhanced Detection v2 on {bf.file_name}...")
            try:
                from server.routes.parse import _run_llm_table_detection
                model = get_setting("models.default_model", "databricks-claude-sonnet-4-6")
                await _run_llm_table_detection(file_path, sheets, model, job_id, wb_cache=wb_cache)
                activity_log.emit(batch_id, f"Enhanced detection complete for {bf.file_name}")
            except Exception as enh_err:
                logger.warning("Enhanced detection failed for %s, using heuristic: %s", bf.file_name, enh_err)
                activity_log.emit(batch_id, f"Enhanced detection failed for {bf.file_name}, using heuristic")
        else:
            mode_label = "heuristic"
            total_tables = sum(len(s.tables) for s in sheets)
            activity_log.emit(batch_id, f"Detection ({mode_label}): {total_tables} table(s) in {bf.file_name}")

        wb_cache.close()

        wb_info = {
            "sheet_names": [s.name for s in sheets],
            "headers": [],
            "col_count": max((s.col_count for s in sheets), default=0) if sheets else 0,
            "row_count": sum(s.row_count for s in sheets) if sheets else 0,
            "merge_count": 0,
        }
        if sheets and sheets[0].tables:
            first_table = sheets[0].tables[0]
            if hasattr(first_table, "headers"):
                wb_info["headers"] = first_table.headers or []

        job.sheets = sheets
        job.status = JobStatus.COMPLETED

        fingerprint = compute_fingerprint(wb_info)
        headers = wb_info.get("headers", [])
        pattern_match = await find_matching_pattern(fingerprint, headers)
        pattern_id = pattern_match.pattern_id if pattern_match else None

        if pattern_match:
            await update_pattern_stats(pattern_match.pattern_id, success=True)
            activity_log.emit(batch_id, f"Pattern matched for {bf.file_name} (similarity={pattern_match.similarity})")
        else:
            try:
                cols = headers or []
                await save_pattern(
                    fingerprint=fingerprint,
                    name=f"Auto: {bf.file_name}",
                    expected_columns=cols,
                    description=f"Auto-saved from batch processing of {bf.file_name}",
                )
                activity_log.emit(batch_id, f"New pattern saved for {bf.file_name}")
            except Exception as e:
                logger.warning("Failed to auto-save pattern for %s: %s", bf.file_name, e)

        row_count = sum(s.row_count for s in sheets) if sheets else 0
        finished = datetime.now(timezone.utc)

        _update_mem_file(batch_id, bf.id,
                         status="completed", job_id=job_id, fingerprint=fingerprint,
                         pattern_id=pattern_id, row_count=row_count, finished_at=finished)

        batch = _mem_batches.get(batch_id)
        if batch:
            _update_mem_batch(batch_id, completed_count=batch.completed_count + 1)

        if not db.is_demo_mode:
            await db.execute(
                """
                UPDATE batch_files
                SET status = 'completed', job_id = $2, fingerprint = $3, pattern_id = $4,
                    row_count = $5, finished_at = $6
                WHERE id = $1
                """,
                bf.id, job_id, fingerprint, pattern_id, row_count, finished,
            )
            await db.execute(
                "UPDATE batch_jobs SET completed_count = completed_count + 1 WHERE id = $1",
                batch_id,
            )

        activity_log.emit(batch_id, f"Completed: {bf.file_name} ({row_count} rows)")

    except Exception as exc:
        err_msg = str(exc)[:500]
        finished = datetime.now(timezone.utc)
        logger.warning("Batch file failed %s: %s", bf.file_name, err_msg)

        if job_id in jobs:
            jobs[job_id].status = JobStatus.FAILED
            jobs[job_id].error = err_msg

        _update_mem_file(batch_id, bf.id,
                         status="failed", job_id=job_id, error_detail=err_msg,
                         finished_at=finished)

        batch = _mem_batches.get(batch_id)
        if batch:
            _update_mem_batch(batch_id, failed_count=batch.failed_count + 1)

        if not db.is_demo_mode:
            await db.execute(
                "UPDATE batch_files SET status = 'failed', job_id = $2, error_detail = $3, finished_at = $4 WHERE id = $1",
                bf.id, job_id, err_msg, finished,
            )
            await db.execute(
                "UPDATE batch_jobs SET failed_count = failed_count + 1 WHERE id = $1",
                batch_id,
            )
        activity_log.emit(batch_id, f"Failed: {bf.file_name} — {err_msg}")


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

async def process_batch(batch_id: str) -> BatchJob:
    """Run all pending files in a batch with bounded concurrency."""
    _update_mem_batch(batch_id, status="running")

    if not db.is_demo_mode:
        await db.execute("UPDATE batch_jobs SET status = 'running' WHERE id = $1", batch_id)
    activity_log.emit(batch_id, "Batch processing started")

    files = await get_batch_files(batch_id)
    pending = [f for f in files if f.status == "pending"]

    sem = asyncio.Semaphore(MAX_CONCURRENCY)

    async def _guarded(bf: BatchFile):
        async with sem:
            await _process_single_file(bf, batch_id)

    await asyncio.gather(*[_guarded(bf) for bf in pending], return_exceptions=True)

    batch = await get_batch_status(batch_id)
    now = datetime.now(timezone.utc)

    final_status = "completed"
    if batch and batch.failed_count > 0 and batch.completed_count == 0:
        final_status = "failed"

    _update_mem_batch(batch_id, status=final_status, finished_at=now)

    if not db.is_demo_mode:
        await db.execute(
            "UPDATE batch_jobs SET status = $2, finished_at = $3 WHERE id = $1",
            batch_id, final_status, now,
        )

    activity_log.emit(batch_id, f"Batch finished: {final_status}")
    return await get_batch_status(batch_id) or BatchJob(id=batch_id, status=final_status)


async def retry_file(batch_id: str, file_id: str) -> None:
    """Reset a failed file to pending and re-process it."""
    _update_mem_file(batch_id, file_id, status="pending", error_detail=None,
                     started_at=None, finished_at=None)

    batch = _mem_batches.get(batch_id)
    if batch:
        _update_mem_batch(batch_id, failed_count=max(batch.failed_count - 1, 0))

    if not db.is_demo_mode:
        await db.execute(
            "UPDATE batch_files SET status = 'pending', error_detail = NULL, started_at = NULL, finished_at = NULL WHERE id = $1 AND batch_id = $2",
            file_id, batch_id,
        )
        await db.execute(
            "UPDATE batch_jobs SET failed_count = GREATEST(failed_count - 1, 0) WHERE id = $1",
            batch_id,
        )

    files = await get_batch_files(batch_id)
    target = next((f for f in files if f.id == file_id), None)
    if target:
        await _process_single_file(target, batch_id)

        batch = await get_batch_status(batch_id)
        if batch and batch.failed_count == 0:
            _update_mem_batch(batch_id, status="completed")
            if not db.is_demo_mode:
                await db.execute(
                    "UPDATE batch_jobs SET status = 'completed' WHERE id = $1", batch_id,
                )
