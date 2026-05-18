"""Orchestrator for Flow C — Document Intelligence (BETA).

Pipeline (per uploaded workbook):
1. Inventory  — walk workbook for images, form controls, comments
2. Render     — produce a PNG of the primary sheet
3. Stage      — upload the PNG to a Unity Catalog Volume folder
4. Extract    — call ai_query with the image + inventory context
5. Preview    — surface the DocumentResult for user review
6. Load       — on user confirm, INSERT into exceliber_documents + chunks

Job state lives in an in-memory store keyed by job_id. The store is
intentionally separate from the main Job store so this BETA feature can
never corrupt the existing flows.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime
from typing import Optional

from lib.vision import (
    ChunkRow as LibChunkRow,
    DescribeResult,
    VisionError,
    build_ai_query_preview,
    describe_image,
    ensure_chunks_table,
    ensure_documents_table,
    insert_chunks,
    insert_document,
    inventory_workbook,
    upload_bytes_to_volume,
)
from lib.vision.models import SheetInventory, WorkbookInventory

from server.config import VISION_MODEL, DOC_INTEL_TIMEOUT_S, get_workspace_client
from server.models.document import (
    ChunkRow,
    DocumentJob,
    DocumentJobStatus,
    DocumentResult,
    IngestRequest,
    ObjectRow,
)
from server.services import activity_log
from server.services.sheet_renderer import render_sheet_to_image

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# In-memory store (BETA — persistence deferred until graduation)
# ─────────────────────────────────────────────────────────────────────────────

_jobs: dict[str, DocumentJob] = {}
_jobs_lock = asyncio.Lock()


def get_job(job_id: str) -> Optional[DocumentJob]:
    return _jobs.get(job_id)


def list_jobs(limit: int = 50) -> list[DocumentJob]:
    return sorted(_jobs.values(), key=lambda j: j.created_at, reverse=True)[:limit]


async def _save(job: DocumentJob) -> None:
    job.updated_at = datetime.utcnow()
    async with _jobs_lock:
        _jobs[job.id] = job


async def _set_status(
    job: DocumentJob,
    status: DocumentJobStatus,
    *,
    result: Optional[DocumentResult] = None,
    error: Optional[str] = None,
) -> None:
    job.status = status
    if result is not None:
        job.result = result
    if error is not None:
        job.error = error
    await _save(job)


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

async def create_job(filename: str, ingest_request: IngestRequest) -> DocumentJob:
    """Create a new document-intelligence job and persist initial state."""
    job = DocumentJob(
        id=str(uuid.uuid4()),
        filename=filename,
        status=DocumentJobStatus.PENDING,
        ingest_request=ingest_request,
        metadata={
            "doc_intel": {
                "endpoint": ingest_request.endpoint or VISION_MODEL,
                "warehouse_id": ingest_request.warehouse_id,
            }
        },
    )
    await _save(job)
    return job


async def process_document_job(job: DocumentJob, file_path: str) -> None:
    """Run the extraction pipeline end-to-end. Updates `job` in place.

    Never raises into the caller; failures are surfaced as ``status=failed``
    so the BETA feature cannot break the rest of the app.
    """
    req = job.ingest_request
    if req is None:
        await _set_status(job, DocumentJobStatus.FAILED, error="Missing ingest_request on job")
        return

    t_total = time.monotonic()
    try:
        activity_log.emit(job.id, "Starting Document Intelligence pipeline...", "summary")

        # ───── 1. Inventory ─────
        await _set_status(job, DocumentJobStatus.INVENTORYING)
        activity_log.emit(job.id, "Scanning workbook for objects (images, checkboxes, comments)...", "detail")
        t = time.monotonic()
        inventory = await asyncio.to_thread(inventory_workbook, file_path)
        n_images = sum(len(s.images) for s in inventory.sheets)
        n_controls = sum(len(s.controls) for s in inventory.sheets)
        n_comments = sum(len(s.comments) for s in inventory.sheets)
        activity_log.emit(
            job.id,
            f"Inventory: {n_images} image(s), {n_controls} control(s), {n_comments} comment(s) "
            f"across {len(inventory.sheets)} sheet(s) in {int((time.monotonic() - t) * 1000)}ms",
            "detail",
        )

        primary = _pick_primary_sheet(inventory)
        if primary is None:
            await _set_status(job, DocumentJobStatus.FAILED, error="Workbook has no usable sheet")
            activity_log.emit(job.id, "No usable sheet found", "error")
            return

        # ───── 2. Render ─────
        await _set_status(job, DocumentJobStatus.RENDERING)
        activity_log.emit(job.id, f"Rendering sheet '{primary.sheet_name}' to image...", "detail")
        t = time.monotonic()
        png_bytes = await asyncio.to_thread(render_sheet_to_image, file_path, primary.sheet_name)
        if not png_bytes:
            await _set_status(job, DocumentJobStatus.FAILED, error="Sheet renderer returned no image")
            activity_log.emit(job.id, "Sheet renderer returned no image", "error")
            return
        activity_log.emit(
            job.id,
            f"Rendered {len(png_bytes)} byte PNG in {int((time.monotonic() - t) * 1000)}ms",
            "detail",
        )

        # ───── 3. Stage to Volume ─────
        client = get_workspace_client()
        volume_dir = f"{req.inbox_volume.rstrip('/')}/{job.id}/{_safe_sheet_name(primary.sheet_name)}"
        activity_log.emit(job.id, f"Staging image to {volume_dir}...", "detail")
        try:
            rendered_path = await asyncio.to_thread(
                upload_bytes_to_volume,
                client,
                volume_dir,
                "sheet.png",
                png_bytes,
            )
        except Exception as e:
            await _set_status(job, DocumentJobStatus.FAILED, error=f"Volume upload failed: {e}")
            activity_log.emit(job.id, f"Volume upload failed: {e}", "error")
            return

        # ───── 4. Extract ─────
        await _set_status(job, DocumentJobStatus.EXTRACTING)
        endpoint = req.endpoint or VISION_MODEL
        prompt = req.prompt_override or _build_prompt(primary)

        # Expose the generated SQL command on the job so the UI can preview it
        # before/while it runs. This is what makes the feature feel like an
        # enterprise tool — the user sees exactly what we asked the warehouse
        # to do, can copy it, and trust the system.
        try:
            sql_preview = build_ai_query_preview(endpoint, prompt, volume_dir)
        except Exception as exc:
            logger.warning("Failed to build SQL preview: %s", exc)
            sql_preview = ""
        job.metadata["proposed_sql"] = sql_preview
        job.metadata["prompt_used"] = prompt
        job.metadata["endpoint_used"] = endpoint
        job.metadata["volume_path"] = volume_dir
        await _save(job)
        if sql_preview:
            activity_log.emit(
                job.id,
                f"Generated ai_query SQL for {endpoint} ({len(sql_preview)} chars) — preview available.",
                "detail",
            )

        activity_log.emit(job.id, f"Calling {endpoint} for vision extraction (this may take ~30s)...", "detail")
        t = time.monotonic()
        try:
            describe: DescribeResult = await asyncio.to_thread(
                describe_image,
                client,
                req.warehouse_id,
                volume_dir,
                prompt,
                endpoint,
                DOC_INTEL_TIMEOUT_S,
            )
        except VisionError as e:
            await _set_status(job, DocumentJobStatus.FAILED, error=f"Vision call failed: {e}")
            activity_log.emit(job.id, f"Vision call failed: {e}", "error")
            return
        except Exception as e:
            logger.exception("Vision call raised unexpectedly")
            await _set_status(job, DocumentJobStatus.FAILED, error=f"Vision call raised: {e}")
            activity_log.emit(job.id, f"Vision call raised: {e}", "error")
            return
        vision_ms = int((time.monotonic() - t) * 1000)
        activity_log.emit(
            job.id,
            f"Vision returned in {vision_ms}ms (summary={len(describe.summary)} chars, "
            f"{len(describe.objects)} objects, {len(describe.rag_chunks)} chunks)",
            "detail",
        )

        if describe.error:
            raw_preview = (describe.raw_response or "")[:1200]
            logger.warning(
                "doc-intel %s: vision returned no valid JSON. raw_response (first 1200 chars): %r",
                job.id, raw_preview,
            )
            activity_log.emit(
                job.id,
                f"LLM raw response (first 400 chars): {raw_preview[:400]!r}",
                "detail",
            )
            await _set_status(
                job,
                DocumentJobStatus.READY_FOR_PREVIEW,
                result=DocumentResult(
                    doc_id=str(uuid.uuid4()),
                    sheet_name=primary.sheet_name,
                    summary=describe.summary,
                    extracted={"_raw_response_preview": raw_preview} if raw_preview else {},
                    rendered_volume_path=rendered_path,
                    model_used=endpoint,
                    extraction_status="error",
                    extraction_error=describe.error,
                    latency_ms=int((time.monotonic() - t_total) * 1000),
                ),
            )
            activity_log.emit(job.id, f"Partial result with error: {describe.error}", "warning")
            return

        # ───── 5. Build result ─────
        result = _build_result(
            describe=describe,
            sheet_name=primary.sheet_name,
            rendered_path=rendered_path,
            model=endpoint,
            total_ms=int((time.monotonic() - t_total) * 1000),
        )
        await _set_status(job, DocumentJobStatus.READY_FOR_PREVIEW, result=result)
        activity_log.emit(
            job.id,
            f"Ready for preview. Click Load to write 1 document + {len(result.chunks)} chunks to Delta.",
            "summary",
        )

    except Exception as e:
        logger.exception("Document-intel job %s failed", job.id)
        await _set_status(job, DocumentJobStatus.FAILED, error=f"Unexpected error: {e}")
        activity_log.emit(job.id, f"Failed: {e}", "error")


async def load_to_delta(job: DocumentJob, override_req: Optional[IngestRequest] = None) -> None:
    """Write the previewed result to the configured Delta tables."""
    req = override_req or job.ingest_request
    if req is None:
        raise ValueError("Job has no ingest_request")
    if job.result is None:
        raise ValueError("Job has no extracted result to load")

    await _set_status(job, DocumentJobStatus.LOADING)
    client = get_workspace_client()

    fqn = f"{req.target_catalog}.{req.target_schema}.{req.target_table}"
    chunks_fqn = f"{req.target_catalog}.{req.target_schema}.{req.chunk_table}"

    try:
        activity_log.emit(job.id, f"Ensuring {fqn} exists...", "detail")
        use_variant = await asyncio.to_thread(ensure_documents_table, client, req.warehouse_id, fqn)
        if not use_variant:
            activity_log.emit(
                job.id,
                "Warehouse lacks VARIANT; using STRING columns (RAG path requires VARIANT)",
                "warning",
            )

        if req.write_chunks:
            await asyncio.to_thread(ensure_chunks_table, client, req.warehouse_id, chunks_fqn)

        activity_log.emit(job.id, f"Inserting 1 document into {fqn}...", "detail")
        result = job.result
        await asyncio.to_thread(
            insert_document,
            client,
            req.warehouse_id,
            fqn,
            doc_id=result.doc_id,
            source_file=job.filename,
            sheet_name=result.sheet_name,
            title=result.title,
            summary=result.summary,
            extracted_json=json.dumps(result.extracted or {}),
            objects_json=json.dumps([o.model_dump() for o in result.objects]),
            rendered_volume_path=result.rendered_volume_path,
            model_used=result.model_used,
            extraction_status=result.extraction_status,
            extraction_error=result.extraction_error,
            use_variant=use_variant,
        )

        if req.write_chunks and result.chunks:
            activity_log.emit(job.id, f"Inserting {len(result.chunks)} chunk(s) into {chunks_fqn}...", "detail")
            lib_chunks = [
                LibChunkRow(
                    chunk_id=c.chunk_id,
                    chunk_type=c.chunk_type,
                    text=c.text,
                    metadata=c.metadata,
                )
                for c in result.chunks
            ]
            await asyncio.to_thread(
                insert_chunks,
                client,
                req.warehouse_id,
                chunks_fqn,
                result.doc_id,
                lib_chunks,
                use_variant,
            )

        await _set_status(job, DocumentJobStatus.COMPLETED)
        activity_log.emit(
            job.id,
            f"Wrote 1 document + {len(result.chunks)} chunks to Delta.",
            "summary",
        )
    except Exception as e:
        logger.exception("Load-to-Delta failed for job %s", job.id)
        await _set_status(job, DocumentJobStatus.FAILED, error=f"Delta write failed: {e}")
        activity_log.emit(job.id, f"Delta write failed: {e}", "error")
        raise


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _pick_primary_sheet(inv: WorkbookInventory) -> Optional[SheetInventory]:
    """Pick the most content-rich sheet. v1: first non-empty sheet."""
    for s in inv.sheets:
        if not s.is_empty():
            return s
    return inv.sheets[0] if inv.sheets else None


def _safe_sheet_name(name: str) -> str:
    import re
    return re.sub(r"[^\w\-]+", "_", name).strip("_") or "sheet"


def _build_prompt(sheet: SheetInventory) -> str:
    """Build a compact instruction prompt for the vision model.

    Design notes:
    - The model already sees the rendered PNG of the sheet, so we do NOT dump
      ``cell_text`` or the full ``named_ranges`` list. Pre v3 we did, which
      produced prompts of ~55K chars and caused some vision models to return
      empty responses (the prompt + image saturated their input budget).
    - We include ONLY the inventory items the image can't reveal cleanly:
      form controls (checkbox state, dropdown options), data validations
      (allowed values), embedded comments, hyperlinks, merged-cell layout, and
      image alt-text / anchors.
    - A small sample of named ranges is kept for context (caps at 12).
    """
    inventory_payload = {
        "sheet_name": sheet.sheet_name,
        "images": [i.model_dump(exclude={"bytes_b64"}) for i in sheet.images][:24],
        "controls": [c.model_dump() for c in sheet.controls][:64],
        "data_validations": [d.model_dump() for d in sheet.data_validations][:32],
        "comments": [c.model_dump() for c in sheet.comments][:32],
        "hyperlinks": [h.model_dump() for h in sheet.hyperlinks][:32],
        "merged_cells": sheet.merged_cells[:64],
        "named_ranges_sample": list(sheet.named_ranges)[:12],
        "named_ranges_total": len(sheet.named_ranges),
        "cells_total": len(sheet.cell_text),
    }
    inv_json = json.dumps(inventory_payload, ensure_ascii=False, indent=2)
    # Hard safety cap — the image is the primary signal, the inventory is a hint.
    if len(inv_json) > 8000:
        inv_json = inv_json[:8000] + "\n...(truncated)"
    return _DEFAULT_PROMPT.format(inventory_json=inv_json)


_DEFAULT_PROMPT = """\
You analyze Excel forms and documents containing form objects (checkboxes,
embedded images, dropdowns, text fields). You receive BOTH a rendered image
of the sheet AND a structured inventory of the form objects detected.

Return ONLY a JSON object with this exact shape:
{{
  "summary":     "1-3 paragraph natural-language description of the document's purpose and contents",
  "title":       "short title, derived from the document",
  "extracted":   {{ "...": "arbitrary structure capturing every field/value/checkbox state observable" }},
  "objects":     [
    {{
      "type": "checkbox|image|dropdown|comment|hyperlink|field",
      "anchor": "Sheet!A1",
      "label": "...",
      "value": "...",
      "description": "..."
    }}
  ],
  "rag_chunks":  [
    {{ "chunk_type": "summary|section|object", "text": "...", "metadata": {{}} }}
  ]
}}

Rules:
- For checkboxes: include "value" of "checked" or "unchecked"
- For images: describe what is visible AND any text/numbers shown
- Group related form fields into logical sections in rag_chunks
- Never guess values that aren't visible; use null
- Output valid JSON only, no markdown fences

Sheet inventory (JSON):
{inventory_json}
"""


def _build_result(
    describe: DescribeResult,
    sheet_name: str,
    rendered_path: str,
    model: str,
    total_ms: int,
) -> DocumentResult:
    doc_id = str(uuid.uuid4())

    objects = [ObjectRow(**_clean_obj(o)) for o in describe.objects]

    chunks: list[ChunkRow] = []
    # Always emit a summary chunk so RAG always has something to retrieve.
    if describe.summary:
        chunks.append(
            ChunkRow(
                chunk_id=f"{doc_id}:summary",
                chunk_type="summary",
                text=describe.summary,
                metadata={"sheet": sheet_name, "title": describe.title},
            )
        )

    for idx, raw in enumerate(describe.rag_chunks):
        if not isinstance(raw, dict):
            continue
        text = str(raw.get("text", "")).strip()
        if not text:
            continue
        chunks.append(
            ChunkRow(
                chunk_id=f"{doc_id}:chunk:{idx}",
                chunk_type=str(raw.get("chunk_type", "section")),
                text=text,
                metadata=dict(raw.get("metadata", {})) | {"sheet": sheet_name},
            )
        )

    # If model didn't return any chunks but produced objects, synthesize per-object chunks.
    if not describe.rag_chunks and objects:
        for idx, obj in enumerate(objects):
            text = " ".join(
                str(x) for x in [obj.label, obj.value, obj.description] if x
            ).strip()
            if not text:
                continue
            chunks.append(
                ChunkRow(
                    chunk_id=f"{doc_id}:object:{idx}",
                    chunk_type="object",
                    text=text,
                    metadata={
                        "sheet": sheet_name,
                        "anchor": obj.anchor,
                        "object_type": obj.type,
                    },
                )
            )

    return DocumentResult(
        doc_id=doc_id,
        sheet_name=sheet_name,
        title=describe.title or None,
        summary=describe.summary,
        extracted=describe.extracted,
        objects=objects,
        chunks=chunks,
        rendered_volume_path=rendered_path,
        model_used=model,
        extraction_status="ok",
        latency_ms=total_ms,
    )


def _clean_obj(o) -> dict:
    """Coerce raw LLM object dicts to ObjectRow-compatible shape."""
    if not isinstance(o, dict):
        return {"type": "unknown", "description": str(o)}
    return {
        "type": str(o.get("type", "unknown")),
        "anchor": _opt_str(o.get("anchor")),
        "label": _opt_str(o.get("label")),
        "value": _opt_str(o.get("value")),
        "description": _opt_str(o.get("description")),
    }


def _opt_str(v) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s or None
