"""Batch processing, pattern library, and benchmark API routes.

All batch endpoints are gated by the `enterprise_mode` toggle.
Pattern list and benchmark history endpoints are also gated.
"""

import asyncio
import logging
import os
import tempfile
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Query
from fastapi.responses import StreamingResponse

from server.config import get_setting
from server.services import activity_log
from server.services.batch_processor import (
    create_batch,
    get_batch_files,
    get_batch_status,
    process_batch,
    retry_file,
)
from server.services.pattern_library import list_patterns, save_pattern
from tests.benchmarks.run_benchmark import get_benchmark_history, run_benchmark

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/batch", tags=["batch"])


def _require_enterprise() -> None:
    """Raise 404 if enterprise_mode is disabled."""
    if not get_setting("enterprise_mode", False):
        raise HTTPException(status_code=404, detail="Enterprise mode is not enabled")


# ---------------------------------------------------------------------------
# Batch endpoints
# ---------------------------------------------------------------------------

@router.post("/create")
async def batch_create(
    files: list[UploadFile] = File(...),
    template_id: Optional[str] = Query(None),
):
    """Upload multiple files and create a batch job."""
    _require_enterprise()

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    tmp_dir = tempfile.mkdtemp(prefix="exceliber_batch_")
    file_paths: list[str] = []

    for f in files:
        safe_name = f.filename or f"upload_{uuid.uuid4().hex[:8]}.xlsx"
        dest = os.path.join(tmp_dir, safe_name)
        content = await f.read()
        with open(dest, "wb") as out:
            out.write(content)
        file_paths.append(dest)

    batch = await create_batch(file_paths, user_email=None, template_id=template_id)

    asyncio.create_task(process_batch(batch.id))

    return {
        "data": batch.model_dump(mode="json"),
        "metadata": {"file_count": len(file_paths)},
    }


@router.get("/{batch_id}/status")
async def batch_status(batch_id: str):
    """Get batch progress summary."""
    _require_enterprise()
    batch = await get_batch_status(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    return {"data": batch.model_dump(mode="json")}


@router.get("/{batch_id}/files")
async def batch_files(batch_id: str):
    """Get per-file status within a batch."""
    _require_enterprise()
    files = await get_batch_files(batch_id)
    return {"data": [f.model_dump(mode="json") for f in files]}


@router.post("/{batch_id}/retry/{file_id}")
async def batch_retry(batch_id: str, file_id: str):
    """Retry a failed file."""
    _require_enterprise()
    await retry_file(batch_id, file_id)
    return {"status": "ok", "message": f"Retrying file {file_id}"}


@router.get("/{batch_id}/activity")
async def batch_activity(batch_id: str):
    """SSE stream of batch activity events."""
    _require_enterprise()
    return StreamingResponse(
        activity_log.subscribe(batch_id), media_type="text/event-stream",
    )


# ---------------------------------------------------------------------------
# Pattern endpoints
# ---------------------------------------------------------------------------

@router.get("/patterns")
async def patterns_list():
    """List all saved patterns."""
    _require_enterprise()
    patterns = await list_patterns()
    return {"data": [p.model_dump(mode="json") for p in patterns]}


@router.post("/patterns")
async def pattern_create(
    fingerprint: str,
    name: str,
    transform_code: Optional[str] = None,
    expected_columns: Optional[str] = None,
    description: Optional[str] = None,
):
    """Save a new pattern."""
    _require_enterprise()
    cols = expected_columns.split(",") if expected_columns else None
    pattern = await save_pattern(
        fingerprint=fingerprint,
        name=name,
        transform_code=transform_code,
        expected_columns=cols,
        description=description,
    )
    return {"data": pattern.model_dump(mode="json")}


# ---------------------------------------------------------------------------
# Benchmark endpoints
# ---------------------------------------------------------------------------

@router.get("/benchmarks")
async def benchmarks_history(limit: int = Query(50, ge=1, le=500)):
    """Return recent benchmark results."""
    _require_enterprise()
    results = await get_benchmark_history(limit)
    return {"data": results}


@router.post("/benchmarks/run")
async def benchmarks_run():
    """Trigger a new benchmark run."""
    _require_enterprise()
    results = await run_benchmark()
    return {
        "data": [
            {
                "template_name": r.get("template_name"),
                "detection_f1": r.get("detection_f1"),
                "normalization_accuracy": r.get("normalization_accuracy"),
                "data_loss_score": r.get("data_loss_score"),
                "aggregate_score": r.get("aggregate_score"),
            }
            for r in results
        ],
        "metadata": {"template_count": len(results)},
    }
