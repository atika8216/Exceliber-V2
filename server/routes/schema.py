import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.models.mapping import SchemaMapping, CleansingPlan
from server.llm import suggest_schema_mapping, suggest_cleansing
from server.routes.upload import get_job_store
from server.services.schema_matcher import build_mapping_candidates, get_target_columns

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/schema", tags=["schema"])


class QuickMatchRequest(BaseModel):
    job_id: str
    region_id: str
    target_catalog: str
    target_schema: str
    target_table: str


@router.post("/match")
async def match_schema(
    job_id: str,
    region_id: str,
    target_catalog: str,
    target_schema: str,
    target_table: str,
):
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    detected_table = None
    for sheet in job.sheets:
        for table in sheet.tables:
            if table.region_id == region_id:
                detected_table = table
                break

    if not detected_table:
        raise HTTPException(status_code=404, detail="Region not found")

    source_columns = [
        {"name": col.get("name", f"col_{i}"), "type": col.get("type", "string")}
        for i, col in enumerate(detected_table.suggested_columns)
    ]

    try:
        from server.services.schema_matcher import get_target_columns
        target_columns = await get_target_columns(target_catalog, target_schema, target_table)
    except Exception:
        target_columns = []

    mappings = await suggest_schema_mapping(source_columns, target_columns)

    return SchemaMapping(
        job_id=job_id,
        region_id=region_id,
        target_catalog=target_catalog,
        target_schema=target_schema,
        target_table=target_table,
        mappings=mappings,
    )


@router.post("/quick-match")
async def quick_match_schema(request: QuickMatchRequest):
    """Fast matching without LLM using build_mapping_candidates."""
    jobs = get_job_store()
    if request.job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[request.job_id]
    detected_table = None
    for sheet in job.sheets:
        for table in sheet.tables:
            if table.region_id == request.region_id:
                detected_table = table
                break

    if not detected_table:
        raise HTTPException(status_code=404, detail="Region not found")

    source_columns = [
        {"name": col.get("name", f"col_{i}"), "type": col.get("type", "string")}
        for i, col in enumerate(detected_table.suggested_columns)
    ]
    if not source_columns and detected_table.preview_rows:
        headers = list(detected_table.preview_rows[0].keys()) if detected_table.preview_rows else []
        source_columns = [{"name": h, "type": "string"} for h in headers]

    try:
        target_columns = await get_target_columns(
            request.target_catalog, request.target_schema, request.target_table
        )
    except Exception as e:
        logger.warning(f"Could not fetch target columns: {e}")
        target_columns = []

    candidates = build_mapping_candidates(source_columns, target_columns)
    return {
        "job_id": request.job_id,
        "region_id": request.region_id,
        "target_catalog": request.target_catalog,
        "target_schema": request.target_schema,
        "target_table": request.target_table,
        "candidates": candidates,
    }


class ValidateRequest(BaseModel):
    job_id: str
    region_id: str
    target_catalog: str
    target_schema: str
    target_table: str


@router.post("/validate")
async def validate_schema(request: ValidateRequest):
    """Check source vs target schema compatibility; return violations and AI suggestions."""
    jobs = get_job_store()
    if request.job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[request.job_id]
    detected_table = None
    for sheet in job.sheets:
        for table in sheet.tables:
            if table.region_id == request.region_id:
                detected_table = table
                break

    if not detected_table:
        raise HTTPException(status_code=404, detail="Region not found")

    source_columns = [
        {"name": col.get("name", f"col_{i}"), "type": col.get("type", "string")}
        for i, col in enumerate(detected_table.suggested_columns)
    ]
    if not source_columns and detected_table.preview_rows:
        headers = list(detected_table.preview_rows[0].keys()) if detected_table.preview_rows else []
        source_columns = [{"name": h, "type": "string"} for h in headers]

    try:
        target_columns = await get_target_columns(
            request.target_catalog, request.target_schema, request.target_table
        )
    except Exception as e:
        logger.warning(f"Could not fetch target columns: {e}")
        target_columns = []

    if not target_columns:
        return {
            "valid": True,
            "mappings": [{"source": c["name"], "target": c["name"], "score": 1.0} for c in source_columns],
            "violations": [],
            "ai_suggestions": [],
            "source_columns": source_columns,
            "target_columns": target_columns,
            "create_recommended": True,
        }

    candidates = build_mapping_candidates(source_columns, target_columns)

    target_names = {c["name"] for c in target_columns}
    target_not_null = {c["name"] for c in target_columns if not c.get("nullable", True)}

    best_for_source: dict[str, dict] = {}
    for cand in candidates:
        src = cand["source"]
        if src not in best_for_source or cand["combined_score"] > best_for_source[src]["combined_score"]:
            best_for_source[src] = cand

    mappings = []
    violations = []
    mapped_targets: set[str] = set()

    for src_col in source_columns:
        src_name = src_col["name"]
        best = best_for_source.get(src_name)

        if best and best["combined_score"] >= 0.5:
            mappings.append({
                "source": src_name,
                "target": best["target"],
                "score": best["combined_score"],
                "source_type": src_col.get("type", "string"),
            })
            mapped_targets.add(best["target"])

            from server.services.schema_matcher import _normalize_type
            src_type = _normalize_type(str(src_col.get("type", "string")))
            tgt_col = next((c for c in target_columns if c["name"] == best["target"]), None)
            tgt_type = _normalize_type(str(tgt_col["type"])) if tgt_col else "string"
            if src_type != tgt_type and best["type_score"] < 0.8:
                violations.append({
                    "column": src_name,
                    "target_column": best["target"],
                    "issue": f"Type mismatch: {src_col.get('type', 'string')} → {tgt_col['type'] if tgt_col else 'unknown'}",
                    "severity": "warning" if best["type_score"] >= 0.5 else "error",
                    "fixable": best["type_score"] >= 0.5,
                })
        else:
            mappings.append({
                "source": src_name,
                "target": None,
                "score": best["combined_score"] if best else 0,
                "source_type": src_col.get("type", "string"),
            })
            violations.append({
                "column": src_name,
                "issue": "Not mapped to any target column",
                "severity": "warning",
                "fixable": False,
            })

    for tgt_col in target_columns:
        if tgt_col["name"] not in mapped_targets and tgt_col["name"] in target_not_null:
            violations.append({
                "column": tgt_col["name"],
                "issue": f"Required target column '{tgt_col['name']}' has no source mapping",
                "severity": "error",
                "fixable": False,
            })

    has_errors = any(v["severity"] == "error" for v in violations)

    return {
        "valid": not has_errors,
        "mappings": mappings,
        "violations": violations,
        "ai_suggestions": [
            c for c in candidates[:10] if c["combined_score"] >= 0.4
        ],
        "source_columns": source_columns,
        "target_columns": target_columns,
        "create_recommended": False,
    }


@router.post("/cleanse")
async def suggest_cleansing_plan(job_id: str, region_id: str):
    jobs = get_job_store()
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]
    detected_table = None
    for sheet in job.sheets:
        for table in sheet.tables:
            if table.region_id == region_id:
                detected_table = table
                break

    if not detected_table:
        raise HTTPException(status_code=404, detail="Region not found")

    actions = await suggest_cleansing(
        detected_table.preview_rows,
        detected_table.suggested_columns,
    )

    return CleansingPlan(
        job_id=job_id,
        region_id=region_id,
        actions=actions,
    )
