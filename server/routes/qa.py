"""Spreadsheet Q&A API — gated behind the ``spreadsheet_qa`` toggle."""

import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from server.config import get_setting
from server.models.qa import QARequest, QAResponse
from server.services.job_store import job_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/qa", tags=["qa"])


def _require_qa_enabled() -> None:
    if not get_setting("spreadsheet_qa", False):
        raise HTTPException(status_code=404, detail="Spreadsheet Q&A is not enabled")


@router.post("/{job_id}/ask", response_model=QAResponse)
async def ask_question(job_id: str, body: QARequest) -> QAResponse:
    """Ask a natural-language question about a parsed workbook."""
    _require_qa_enabled()

    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    if not job.sheets:
        raise HTTPException(status_code=400, detail="No sheets parsed yet — run Smart Parse first")

    from server.services.qa_agent import run_qa_agent

    response = await run_qa_agent(
        question=body.question,
        job=job,
        model=body.model,
        sheet_name=body.sheet_name,
        table_name=body.table_name,
        job_id=job_id,
    )
    return response


@router.get("/{job_id}/stream")
async def stream_qa_events(job_id: str):
    """SSE stream for real-time agent progress updates."""
    _require_qa_enabled()

    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    from server.services import activity_log

    return StreamingResponse(
        activity_log.subscribe(job_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
