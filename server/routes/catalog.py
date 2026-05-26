import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.config import get_user_workspace_client, get_workspace_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/catalog", tags=["catalog"])


def _list_with_fallback(sdk_call_obo, sdk_call_sp):
    """Try OBO SDK call first; fall back to SP on scope/auth errors."""
    try:
        return list(sdk_call_obo())
    except Exception as obo_err:
        if "scope" in str(obo_err).lower() or "403" in str(obo_err) or "Forbidden" in str(obo_err):
            logger.info("OBO scope insufficient, falling back to SP: %s", obo_err)
            return list(sdk_call_sp())
        raise


@router.get("/catalogs")
async def list_catalogs():
    try:
        obo = get_user_workspace_client()
        sp = get_workspace_client()
        catalogs = _list_with_fallback(
            lambda: obo.catalogs.list(include_browse=True),
            lambda: sp.catalogs.list(include_browse=True),
        )
        return {"catalogs": [{"name": c.name, "comment": c.comment} for c in catalogs]}
    except Exception as e:
        logger.error(f"Failed to list catalogs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schemas/{catalog_name}")
async def list_schemas(catalog_name: str):
    try:
        obo = get_user_workspace_client()
        sp = get_workspace_client()
        schemas = _list_with_fallback(
            lambda: obo.schemas.list(catalog_name=catalog_name, include_browse=True),
            lambda: sp.schemas.list(catalog_name=catalog_name, include_browse=True),
        )
        return {"schemas": [{"name": s.name, "comment": s.comment} for s in schemas]}
    except Exception as e:
        logger.error(f"Failed to list schemas: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/tables/{catalog_name}/{schema_name}")
async def list_tables(catalog_name: str, schema_name: str):
    try:
        obo = get_user_workspace_client()
        sp = get_workspace_client()
        tables = _list_with_fallback(
            lambda: obo.tables.list(catalog_name=catalog_name, schema_name=schema_name, include_browse=True),
            lambda: sp.tables.list(catalog_name=catalog_name, schema_name=schema_name, include_browse=True),
        )
        return {
            "tables": [
                {
                    "name": t.name,
                    "type": str(t.table_type) if t.table_type else None,
                    "comment": t.comment,
                }
                for t in tables
            ]
        }
    except Exception as e:
        logger.error(f"Failed to list tables: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class SuggestTargetRequest(BaseModel):
    job_id: str
    region_id: str = ""
    catalogs: list[str] = []
    sheet_name: Optional[str] = None
    columns: Optional[list[str]] = None


@router.post("/suggest-target")
async def suggest_target(request: SuggestTargetRequest):
    """Use LLM to suggest catalog, schema, and table name based on the detected table."""
    from server.routes.upload import get_job_store
    from server.llm import suggest_load_target

    jobs = get_job_store()
    if request.job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[request.job_id]

    table_name = ""
    table_description = ""
    sheet_name = request.sheet_name or ""
    columns: list[str] = list(request.columns or [])

    if request.region_id:
        detected_table = None
        for sheet in job.sheets:
            for table in sheet.tables:
                if table.region_id == request.region_id:
                    detected_table = table
                    sheet_name = sheet.name
                    break

        if not detected_table:
            raise HTTPException(status_code=404, detail="Region not found")

        table_name = detected_table.suggested_name or detected_table.region_id
        table_description = detected_table.description or ""
        if not columns:
            columns = [c.get("name", "") for c in detected_table.suggested_columns]
            if not columns and detected_table.preview_rows:
                columns = list(detected_table.preview_rows[0].keys()) if detected_table.preview_rows else []
    else:
        table_name = sheet_name.replace(" ", "_").lower() if sheet_name else "normalized_table"
        table_description = f"Normalized data from sheet '{sheet_name}'"

    try:
        suggestion = await suggest_load_target(
            table_name=table_name,
            table_description=table_description,
            sheet_name=sheet_name,
            columns=columns,
            catalogs=request.catalogs or [],
            model=job.selected_model,
        )
        return suggestion
    except Exception as e:
        logger.error(f"AI suggestion failed: {e}")
        return {
            "catalog": "",
            "schema": "default",
            "table_name": table_name.lower().replace(" ", "_"),
            "reasoning": f"AI suggestion failed ({e}), using defaults",
        }


@router.get("/warehouses")
async def list_warehouses():
    try:
        obo = get_user_workspace_client()
        sp = get_workspace_client()
        warehouses = _list_with_fallback(
            lambda: obo.warehouses.list(),
            lambda: sp.warehouses.list(),
        )
        return {
            "warehouses": [
                {
                    "id": w.id,
                    "name": w.name,
                    "state": str(w.state) if w.state else "UNKNOWN",
                    "size": str(w.cluster_size) if w.cluster_size else None,
                    "type": str(w.warehouse_type) if w.warehouse_type else None,
                }
                for w in warehouses
            ]
        }
    except Exception as e:
        logger.error(f"Failed to list warehouses: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/columns/{catalog_name}/{schema_name}/{table_name}")
async def get_columns(catalog_name: str, schema_name: str, table_name: str):
    try:
        obo = get_user_workspace_client()
        sp = get_workspace_client()
        full_name = f"{catalog_name}.{schema_name}.{table_name}"
        try:
            table = obo.tables.get(full_name)
        except Exception as obo_err:
            if "scope" in str(obo_err).lower() or "403" in str(obo_err) or "Forbidden" in str(obo_err):
                logger.info("OBO scope insufficient for table get, falling back to SP: %s", obo_err)
                table = sp.tables.get(full_name)
            else:
                raise
        columns = []
        if table.columns:
            columns = [
                {
                    "name": col.name,
                    "type": str(col.type_name) if col.type_name else "STRING",
                    "comment": col.comment,
                    "position": col.position,
                    "nullable": col.nullable,
                }
                for col in table.columns
            ]
        return {"table": full_name, "columns": columns}
    except Exception as e:
        logger.error(f"Failed to get columns: {e}")
        raise HTTPException(status_code=500, detail=str(e))
