"""
Edits API: AI suggestions, apply, undo, history, preview, ai-edit.
"""

import json
import logging
import uuid
from typing import Optional

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from server.config import DEFAULT_MODEL
from server.llm import generate_ai_edit, suggest_cleansing
from server.routes.upload import get_job_store
from server.services.data_cleanser import analyze_data_quality, apply_cleansing, get_column_statistics
from server.services.edit_engine import get_edit_session_manager
from server.services.excel_parser import get_cell_range_data, deduplicate_headers

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/edits", tags=["edits"])


def _sanitize(obj):
    """Recursively convert numpy/pandas types to native Python for JSON serialization."""
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return None if np.isnan(obj) else float(obj)
    if isinstance(obj, (np.ndarray,)):
        return obj.tolist()
    try:
        if pd.isna(obj):
            return None
    except (ValueError, TypeError):
        pass
    return obj


def _df_to_preview(df: pd.DataFrame, max_rows: int = 20) -> dict:
    headers = list(df.columns)
    raw = json.loads(df.head(max_rows).to_json(orient="records", date_format="iso"))
    return {"headers": headers, "rows": _sanitize(raw), "total_rows": len(df)}


def _resolve_table(job_id: str, region_id: str) -> tuple:
    """Resolve job and table by region_id. Returns (job, target_table, sheet_name, file_path)."""
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    job = jobs[job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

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
    return job, target_table, target_sheet, file_path


def _load_table_df(file_path: str, sheet_name: str, location: str) -> pd.DataFrame:
    data = get_cell_range_data(file_path, sheet_name, location)
    if not data or len(data) < 2:
        return pd.DataFrame()
    headers = deduplicate_headers([str(v) if v is not None else f"col_{i}" for i, v in enumerate(data[0])])
    return pd.DataFrame(data[1:], columns=headers)


# --- Request/Response models ---


class ApplyRequest(BaseModel):
    edit_id: Optional[str] = None
    action_type: Optional[str] = None
    column: Optional[str] = None
    params: Optional[dict] = Field(default_factory=dict)


class ApplyAllRequest(BaseModel):
    suggestion_ids: Optional[list[str]] = None


class UndoRequest(BaseModel):
    edit_id: Optional[str] = None


class AiEditRequest(BaseModel):
    instruction: str
    model: Optional[str] = None


# --- Endpoints ---


@router.post("/{job_id}/{region_id}/suggest")
async def suggest_edits(job_id: str, region_id: str, model: Optional[str] = None):
    """Generate AI suggestions for a table."""
    _, target_table, target_sheet, file_path = _resolve_table(job_id, region_id)
    df = _load_table_df(file_path, target_sheet, target_table.location)
    if df.empty:
        return {"suggestions": [], "table_name": target_table.suggested_name or region_id, "total_rows": 0}

    effective_model = model or DEFAULT_MODEL
    manager = get_edit_session_manager()
    session = manager.get_or_create(job_id, region_id, df)

    rule_issues = analyze_data_quality(df)
    col_stats = get_column_statistics(df)
    sample_data = df.head(10).to_dict("records")
    ai_suggestions = await suggest_cleansing(sample_data, col_stats, model=effective_model)

    all_issues = list(rule_issues)
    seen_cols = {i.get("column") for i in rule_issues if i.get("column")}
    for s in ai_suggestions or []:
        if s.get("column") and s.get("column") not in seen_cols:
            all_issues.append(s)
            seen_cols.add(s.get("column"))

    suggestions_out = []
    for issue in all_issues:
        edit_id = str(uuid.uuid4())
        col = issue.get("column", "")
        suggestion_text = issue.get("suggestion", "")
        action = {"column": col, "suggestion": suggestion_text}
        try:
            fixed_df = apply_cleansing(df, [action])
        except Exception:
            fixed_df = df

        before_sample = json.loads(df.head(3).to_json(orient="records", date_format="iso"))
        after_sample = json.loads(fixed_df.head(3).to_json(orient="records", date_format="iso")) if not fixed_df.empty else []
        affected = len(df) if col in df.columns else 0

        suggestions_out.append({
            "edit_id": edit_id,
            "action_type": _infer_action_type(suggestion_text),
            "column": str(col),
            "issue": str(issue.get("issue", "")),
            "description": str(suggestion_text),
            "severity": str(issue.get("severity", "medium")),
            "auto_fixable": bool(issue.get("auto_fixable", True)),
            "affected_rows": int(affected),
            "before_after": {"before": _sanitize(before_sample), "after": _sanitize(after_sample)},
        })

    session.cache_suggestions(suggestions_out)
    return _sanitize({
        "suggestions": suggestions_out,
        "table_name": target_table.suggested_name or f"{target_sheet} · {target_table.location}",
        "total_rows": len(df),
    })


def _infer_action_type(suggestion: str) -> str:
    s = (suggestion or "").lower()
    if "trim" in s:
        return "trim"
    if "drop" in s and "column" in s:
        return "drop_column"
    if "fill" in s:
        return "fill"
    return "apply"


@router.post("/{job_id}/{region_id}/apply")
async def apply_edit(job_id: str, region_id: str, body: ApplyRequest):
    """Apply a single edit."""
    _, target_table, target_sheet, file_path = _resolve_table(job_id, region_id)
    df = _load_table_df(file_path, target_sheet, target_table.location)
    if df.empty:
        raise HTTPException(status_code=400, detail="Table has no data")

    manager = get_edit_session_manager()
    session = manager.get_or_create(job_id, region_id, df)

    if body.edit_id:
        result = session.apply_by_edit_id(body.edit_id)
        if result is None:
            raise HTTPException(status_code=404, detail=f"Edit '{body.edit_id}' not found")
        edit_id_out = result["edit_id"]
        description = session.applied_edits[-1].description if session.applied_edits else ""
    elif body.action_type and body.column:
        result = session.apply_action(
            body.action_type, body.column, body.params
        )
        edit_id_out = result["edit_id"]
        description = session.applied_edits[-1].description if session.applied_edits else ""
    else:
        raise HTTPException(status_code=400, detail="Provide edit_id or (action_type, column)")

    preview = _df_to_preview(session.current_df)
    return _sanitize({
        "success": True,
        "edit_id": edit_id_out,
        "description": description,
        "preview": preview,
        "history_count": len(session.applied_edits),
    })


@router.post("/{job_id}/{region_id}/apply-all")
async def apply_all_edits(job_id: str, region_id: str, body: ApplyAllRequest):
    """Apply all auto-fixable suggestions (or specified suggestion_ids)."""
    _, target_table, target_sheet, file_path = _resolve_table(job_id, region_id)
    df = _load_table_df(file_path, target_sheet, target_table.location)
    if df.empty:
        raise HTTPException(status_code=400, detail="Table has no data")

    manager = get_edit_session_manager()
    session = manager.get_or_create(job_id, region_id, df)
    cached = session._suggestions_cache
    ids_to_apply = body.suggestion_ids or [
        eid for eid, s in cached.items() if s.get("auto_fixable", True)
    ]

    applied = []
    for eid in ids_to_apply:
        result = session.apply_by_edit_id(eid)
        if result:
            applied.append(result["edit_id"])

    preview = _df_to_preview(session.current_df)
    history = [
        {
            "edit_id": a.id,
            "action_type": a.action_type.value,
            "column": a.column,
            "description": a.description,
        }
        for a in session.applied_edits
    ]
    return _sanitize({
        "applied_count": len(applied),
        "preview": preview,
        "history": history,
    })


@router.post("/{job_id}/{region_id}/undo")
async def undo_edit(job_id: str, region_id: str, body: UndoRequest):
    """Undo last edit or specific edit by edit_id."""
    manager = get_edit_session_manager()
    session = manager.get(job_id, region_id)
    if not session:
        raise HTTPException(status_code=404, detail="No edit session for this table")

    result = session.undo(body.edit_id)
    if not result.get("undone"):
        raise HTTPException(status_code=400, detail="Nothing to undo")

    df = session.current_df
    preview = _df_to_preview(df)
    return {
        "success": True,
        "undone_edit": result.get("undone_edit"),
        "preview": preview,
        "history_count": len(session.applied_edits),
    }


@router.get("/{job_id}/{region_id}/history")
async def get_edit_history(job_id: str, region_id: str):
    """Get edit history for the table."""
    manager = get_edit_session_manager()
    session = manager.get(job_id, region_id)
    if not session:
        return {"edits": [], "total_edits": 0}
    edits = [
        {
            "edit_id": a.id,
            "action_type": a.action_type.value,
            "column": a.column,
            "params": a.params,
            "description": a.description,
        }
        for a in session.applied_edits
    ]
    return {"edits": edits, "total_edits": len(edits)}


@router.get("/{job_id}/{region_id}/preview")
async def get_edit_preview(job_id: str, region_id: str, max_rows: int = 20):
    """Get current (post-edit) table preview."""
    _, target_table, target_sheet, file_path = _resolve_table(job_id, region_id)
    manager = get_edit_session_manager()
    session = manager.get(job_id, region_id)

    if session:
        df = session.current_df
    else:
        df = _load_table_df(file_path, target_sheet, target_table.location)

    preview = _df_to_preview(df, max_rows)
    preview["table_name"] = target_table.suggested_name or f"{target_sheet} · {target_table.location}"
    preview["location"] = target_table.location
    preview["edits_applied"] = len(session.applied_edits) if session else 0
    return _sanitize(preview)


@router.post("/{job_id}/{region_id}/ai-edit")
async def ai_edit(job_id: str, region_id: str, body: AiEditRequest):
    """Free-form AI edit via natural language instruction."""
    _, target_table, target_sheet, file_path = _resolve_table(job_id, region_id)
    df = _load_table_df(file_path, target_sheet, target_table.location)
    if df.empty:
        raise HTTPException(status_code=400, detail="Table has no data")

    manager = get_edit_session_manager()
    session = manager.get_or_create(job_id, region_id, df)
    current_df = session.current_df

    column_info = [{"column": c, "dtype": str(t)} for c, t in current_df.dtypes.items()]
    sample_data = current_df.head(10).to_dict("records")

    try:
        ai_result = await generate_ai_edit(body.instruction, column_info, sample_data, model=body.model)
        code = ai_result.get("code", "")
    except Exception as e:
        logger.error("AI edit generation failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))

    try:
        result = session.ai_transform(code, description=body.instruction)
    except Exception as e:
        logger.error("AI transform execution failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))

    preview = _df_to_preview(session.current_df)
    return _sanitize({
        "success": True,
        "edit_id": result["edit_id"],
        "description": body.instruction,
        "code": ai_result,
        "preview": preview,
    })
