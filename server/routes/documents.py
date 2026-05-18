"""Document Intelligence (Flow C — BETA) API routes.

All endpoints are gated by the ``beta_required`` dependency: the runtime
admin setting ``document_intelligence_beta`` must be true. The router itself
is only registered when the env var ``EXCELIBER_DOC_INTEL_ENABLED`` is set,
so when off these routes return 404 (route not registered).
"""

import asyncio
import json
import logging
import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from server.config import UPLOAD_DIR
from server.models.document import (
    DocumentJob,
    DocumentJobStatus,
    IngestRequest,
)
from server.routes.settings import _read_all_settings
from server.services import activity_log, document_extractor

logger = logging.getLogger(__name__)


async def beta_required():
    """Reject requests when the runtime BETA flag is off.

    The env var gate runs in app.py: when off, the router is never registered
    and this dependency is never reached.
    """
    settings = await _read_all_settings()
    if not settings.get("document_intelligence_beta", False):
        raise HTTPException(
            status_code=403,
            detail="Document Intelligence (Beta) is not enabled for this workspace. "
                   "Enable it in Admin > Feature Flags.",
        )


router = APIRouter(
    prefix="/documents",
    tags=["documents"],
    dependencies=[Depends(beta_required)],
)


@router.post("/upload", response_model=DocumentJob)
async def upload(
    file: UploadFile = File(...),
    warehouse_id: str = Form(...),
    target_catalog: str = Form(...),
    target_schema: str = Form(...),
    inbox_volume: str = Form(...),
    target_table: str = Form("exceliber_documents"),
    chunk_table: str = Form("exceliber_document_chunks"),
    write_chunks: bool = Form(True),
    prompt_override: Optional[str] = Form(None),
    endpoint: Optional[str] = Form(None),
):
    """Upload an Excel form and kick off the extraction pipeline in background."""
    if not file.filename:
        raise HTTPException(400, "No filename provided")
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("xlsx", "xlsm", "xls"):
        raise HTTPException(400, f"Unsupported file type: .{ext}. Use .xlsx/.xlsm/.xls.")

    try:
        req = IngestRequest(
            warehouse_id=warehouse_id,
            target_catalog=target_catalog,
            target_schema=target_schema,
            target_table=target_table,
            chunk_table=chunk_table,
            inbox_volume=inbox_volume,
            write_chunks=write_chunks,
            prompt_override=prompt_override or None,
            endpoint=endpoint or None,
        )
    except ValidationError as e:
        raise HTTPException(400, f"Invalid ingest request: {e}") from e

    job = await document_extractor.create_job(file.filename, req)

    # Save the file to disk so the background task can read it.
    file_path = os.path.join(UPLOAD_DIR, f"docintel_{job.id}_{file.filename}")
    try:
        contents = await file.read()
        with open(file_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(500, f"Failed to save upload: {e}") from e

    logger.info("doc-intel job %s created (%d bytes)", job.id, len(contents))

    # Fire and forget background extraction.
    asyncio.create_task(document_extractor.process_document_job(job, file_path))

    return job


@router.get("/", response_model=list[DocumentJob])
async def list_recent(limit: int = 50):
    """List recent Document Intelligence jobs (in-memory; resets on restart)."""
    return document_extractor.list_jobs(limit=limit)


@router.get("/{job_id}", response_model=DocumentJob)
async def get_job(job_id: str):
    """Return current state of a document-intelligence job (poll target for UI)."""
    job = document_extractor.get_job(job_id)
    if job is None:
        raise HTTPException(404, f"Document job {job_id} not found")
    return job


@router.post("/{job_id}/load")
async def load(job_id: str, override: Optional[IngestRequest] = None):
    """Write the previewed extraction result to the configured Delta tables."""
    job = document_extractor.get_job(job_id)
    if job is None:
        raise HTTPException(404, f"Document job {job_id} not found")
    if job.status != DocumentJobStatus.READY_FOR_PREVIEW:
        raise HTTPException(
            409,
            f"Job in state {job.status.value}; can only load from 'ready_for_preview'",
        )

    try:
        await document_extractor.load_to_delta(job, override_req=override)
    except Exception as e:
        raise HTTPException(500, f"Delta write failed: {e}") from e

    return {"status": "ok", "job_id": job_id, "delta_status": job.status.value}


@router.get("/{job_id}/activity")
async def activity(job_id: str):
    """SSE stream of activity events for this job."""
    return StreamingResponse(
        activity_log.subscribe(job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Telemetry — surfaces beta metrics in Admin > Benchmarks
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/_telemetry/summary")
async def telemetry_summary():
    """Aggregate metrics across all Document Intelligence jobs in this process.

    Returned shape:
        {
          "total": int,
          "by_status": { "completed": N, "failed": N, ... },
          "extraction_status": { "ok": N, "partial": N, "error": N },
          "avg_latency_ms": float,
          "p95_latency_ms": int,
          "models_used": { "<endpoint>": N }
        }

    Intentionally process-local (BETA). Once persisted to Lakebase in
    graduation we'll switch to a SQL aggregation.
    """
    jobs = document_extractor.list_jobs(limit=10_000)
    total = len(jobs)
    by_status: dict[str, int] = {}
    extraction_status: dict[str, int] = {}
    models_used: dict[str, int] = {}
    latencies: list[int] = []

    for j in jobs:
        by_status[j.status.value] = by_status.get(j.status.value, 0) + 1
        if j.result:
            extraction_status[j.result.extraction_status] = (
                extraction_status.get(j.result.extraction_status, 0) + 1
            )
            if j.result.latency_ms > 0:
                latencies.append(j.result.latency_ms)
            if j.result.model_used:
                models_used[j.result.model_used] = models_used.get(j.result.model_used, 0) + 1

    avg = sum(latencies) / len(latencies) if latencies else 0
    p95 = 0
    if latencies:
        sorted_lat = sorted(latencies)
        idx = max(0, int(0.95 * (len(sorted_lat) - 1)))
        p95 = sorted_lat[idx]

    return {
        "total": total,
        "by_status": by_status,
        "extraction_status": extraction_status,
        "avg_latency_ms": round(avg, 1),
        "p95_latency_ms": p95,
        "models_used": models_used,
    }
