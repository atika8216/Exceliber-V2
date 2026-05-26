import io
import logging
import os
import re
import time

import numpy as np
import openpyxl
import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from server.config import EXPORT_DIR, get_workspace_client
from server.routes.upload import get_job_store
from server.services.edit_engine import get_edit_session_manager
from server.services.parquet_exporter import export_dataframe_to_parquet, export_table_to_parquet, sanitize_col_name

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/export", tags=["export"])


class ExportRequest(BaseModel):
    job_id: str
    region_id: str
    format: str = "parquet"


class DeltaLoadRequest(BaseModel):
    job_id: str
    region_id: str
    target_catalog: str
    target_schema: str
    target_table: str
    mappings: list[dict] = []
    create_if_missing: bool = False
    volume_path: str | None = None
    warehouse_id: str | None = None


class NormalizedExportRequest(BaseModel):
    job_id: str
    sheet_name: str


class NormalizedDeltaRequest(BaseModel):
    job_id: str
    sheet_name: str
    target_catalog: str
    target_schema: str
    target_table: str
    mappings: list[dict] = []
    create_if_missing: bool = False
    warehouse_id: str | None = None


def _get_normalized_dataframe(job, sheet_name: str) -> pd.DataFrame:
    """Re-execute the stored transform code to produce the FULL DataFrame (not truncated)."""
    nt = job.normalized_tables.get(sheet_name)
    if not nt:
        raise ValueError(f"No normalized table for sheet '{sheet_name}'")
    if not nt.transform_code:
        raise ValueError(f"No transform code stored for sheet '{sheet_name}'")

    file_path = job.metadata.get("file_path")
    if not file_path:
        raise ValueError("No file associated with this job")

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    namespace = {
        "wb": wb,
        "SHEET_NAME": sheet_name,
        "pd": pd,
        "np": np,
        "re": re,
        "openpyxl": openpyxl,
    }
    try:
        exec(nt.transform_code, namespace)
    except Exception as e:
        raise RuntimeError(f"Transform execution failed: {e}")
    finally:
        try:
            wb.close()
        except Exception:
            pass

    result_df = namespace.get("result")
    if result_df is None:
        raise RuntimeError("Transform code did not produce a 'result' variable")
    if not isinstance(result_df, pd.DataFrame):
        raise RuntimeError(f"'result' is {type(result_df).__name__}, expected DataFrame")

    result_df = result_df.reset_index(drop=True)
    result_df.columns = [str(c).strip() for c in result_df.columns]
    return result_df


@router.post("/parquet")
async def export_parquet(request: ExportRequest):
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

    try:
        manager = get_edit_session_manager()
        session = manager.get(request.job_id, request.region_id)
        if session and session.applied_edits:
            file_path = export_dataframe_to_parquet(
                session.current_df, request.job_id, request.region_id
            )
        else:
            file_path = export_table_to_parquet(
                job_id=request.job_id,
                region_id=request.region_id,
                source_file=job.metadata.get("file_path", ""),
                sheet_name=next(
                    (s.name for s in job.sheets for t in s.tables if t.region_id == request.region_id),
                    "Sheet1",
                ),
                location=detected_table.location,
            )
        return {"file_path": file_path, "download_url": f"/api/export/download/{request.job_id}/{request.region_id}"}
    except Exception as e:
        logger.error(f"Parquet export failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/download/{job_id}/{region_id}")
async def download_parquet(job_id: str, region_id: str):
    file_path = os.path.join(EXPORT_DIR, f"{job_id}_{region_id}.parquet")
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Export file not found")
    return FileResponse(
        file_path,
        media_type="application/octet-stream",
        filename=f"{region_id}.parquet",
    )


@router.get("/load-method/{job_id}/{region_id}")
async def get_load_method(job_id: str, region_id: str):
    """Return which load method will be used: native_excel or parquet."""
    manager = get_edit_session_manager()
    session = manager.get(job_id, region_id)
    has_edits = session is not None and bool(session.applied_edits)
    return {"method": "parquet" if has_edits else "native_excel"}


# ──────────────────────────────────────────────────────────
# Normalized-table endpoints (AI Normalize results)
# ──────────────────────────────────────────────────────────

@router.post("/normalized/parquet")
async def export_normalized_parquet(request: NormalizedExportRequest):
    """Export a normalized table to Parquet for download."""
    jobs = get_job_store()
    if request.job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[request.job_id]
    try:
        df = _get_normalized_dataframe(job, request.sheet_name)
        file_path = export_dataframe_to_parquet(
            df, request.job_id, f"norm_{request.sheet_name}", sanitize_for_delta=False
        )
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', request.sheet_name)
        return {
            "file_path": file_path,
            "download_url": f"/api/export/normalized/download/{request.job_id}/{safe_name}",
            "row_count": len(df),
            "col_count": len(df.columns),
        }
    except Exception as e:
        logger.error("Normalized Parquet export failed for sheet '%s': %s", request.sheet_name, e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/normalized/download/{job_id}/{sheet_safe_name}")
async def download_normalized_parquet(job_id: str, sheet_safe_name: str):
    """Serve a previously-exported normalized Parquet file."""
    file_path = os.path.join(EXPORT_DIR, f"{job_id}_norm_{sheet_safe_name}.parquet")
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Export file not found")
    return FileResponse(
        file_path,
        media_type="application/octet-stream",
        filename=f"{sheet_safe_name}_normalized.parquet",
    )


@router.post("/normalized/delta")
async def load_normalized_to_delta(request: NormalizedDeltaRequest):
    """Load a normalized table to a Databricks Delta table via Parquet upload + SQL."""
    steps: list[dict] = []
    sql = ""
    volume_path = ""
    full_table = f"{request.target_catalog}.{request.target_schema}.{request.target_table}"
    load_method = "parquet"

    jobs = get_job_store()
    if request.job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[request.job_id]
    warehouse_id = request.warehouse_id or os.environ.get("DATABRICKS_SQL_WAREHOUSE_ID")
    if not warehouse_id:
        raise HTTPException(
            status_code=400,
            detail="warehouse_id required. Set DATABRICKS_SQL_WAREHOUSE_ID or pass warehouse_id in request.",
        )

    client = get_workspace_client()
    select_clause = _build_select_clause(request.mappings)
    insert_cols = _build_insert_columns(request.mappings)

    # Step 1: Re-execute transform to get DataFrame
    t0 = time.time()
    try:
        df = _get_normalized_dataframe(job, request.sheet_name)
        _step(steps, "Re-execute transform code", "ok", f"{len(df)} rows, {len(df.columns)} cols", int((time.time() - t0) * 1000))
    except Exception as e:
        _step(steps, "Re-execute transform code", "failed", str(e), int((time.time() - t0) * 1000))
        return _fail_response(steps, str(e), load_method, sql, full_table, volume_path)

    # Step 2: Export to Parquet
    t0 = time.time()
    safe_sheet = re.sub(r'[^a-zA-Z0-9_]', '_', request.sheet_name)
    try:
        parquet_path = export_dataframe_to_parquet(
            df, request.job_id, f"norm_{safe_sheet}", sanitize_for_delta=True,
        )
        _step(steps, "Export normalized data to Parquet", "ok", parquet_path, int((time.time() - t0) * 1000))
    except Exception as e:
        _step(steps, "Export normalized data to Parquet", "failed", str(e), int((time.time() - t0) * 1000))
        return _fail_response(steps, str(e), load_method, sql, full_table, volume_path)

    # Step 3: Create staging volume
    t0 = time.time()
    vol_sql = f"CREATE VOLUME IF NOT EXISTS `{request.target_catalog}`.`{request.target_schema}`.`staging`"
    try:
        client.statement_execution.execute_statement(
            warehouse_id=warehouse_id, statement=vol_sql, wait_timeout="30s",
        )
        _step(steps, "Create staging volume", "ok", vol_sql, int((time.time() - t0) * 1000))
    except Exception as vol_err:
        _step(steps, "Create staging volume", "warning", str(vol_err), int((time.time() - t0) * 1000))
        logger.warning("Could not auto-create staging volume: %s", vol_err)

    # Step 4: Upload Parquet to Volume
    volume_path = f"/Volumes/{request.target_catalog}/{request.target_schema}/staging/{request.job_id}_norm_{safe_sheet}.parquet"
    t0 = time.time()
    try:
        with open(parquet_path, "rb") as f:
            client.files.upload(volume_path, io.BytesIO(f.read()), overwrite=True)
        _step(steps, "Upload Parquet to Volume", "ok", volume_path, int((time.time() - t0) * 1000))
    except Exception as e:
        _step(steps, "Upload Parquet to Volume", "failed", str(e), int((time.time() - t0) * 1000))
        return _fail_response(steps, f"Failed to upload to volume: {e}", load_method, sql, full_table, volume_path)

    # Step 5: Build & execute SQL
    if request.create_if_missing:
        sql = f"CREATE TABLE IF NOT EXISTS {full_table} AS SELECT {select_clause} FROM parquet.`{volume_path}`"
    else:
        sql = f"INSERT INTO {full_table} {insert_cols} SELECT {select_clause} FROM parquet.`{volume_path}`"

    _step(steps, "Build SQL statement", "ok", sql)

    t0 = time.time()
    try:
        logger.info("Executing normalized load SQL: %s", sql)
        result = client.statement_execution.execute_statement(
            warehouse_id=warehouse_id, statement=sql, wait_timeout="50s",
        )
        elapsed = int((time.time() - t0) * 1000)
        status = getattr(result, "status", None)
        state = getattr(status, "state", None) if status else None
        if state and state.value == "FAILED":
            error_msg = getattr(status, "error", None)
            detail = getattr(error_msg, "message", str(error_msg)) if error_msg else "Unknown SQL error"
            logger.error("SQL execution failed: %s", detail)
            _step(steps, "Execute SQL on warehouse", "failed", detail, elapsed)
            return _fail_response(steps, f"SQL execution failed: {detail}", load_method, sql, full_table, volume_path)
        _step(steps, "Execute SQL on warehouse", "ok", f"warehouse={warehouse_id}", elapsed)
    except Exception as e:
        elapsed = int((time.time() - t0) * 1000)
        logger.error("SQL execution failed: %s", e)
        _step(steps, "Execute SQL on warehouse", "failed", str(e), elapsed)
        return _fail_response(steps, f"Failed to load Delta table: {e}", load_method, sql, full_table, volume_path)

    return {
        "status": "completed",
        "message": "Normalized data loaded successfully",
        "target": full_table,
        "volume_path": volume_path,
        "load_method": load_method,
        "sql": sql,
        "steps": steps,
    }


def _build_select_clause(mappings: list[dict]) -> str:
    """Build a SQL SELECT clause from column mappings (source -> target)."""
    if not mappings:
        return "*"
    parts = []
    for m in mappings:
        src = m.get("source", "")
        tgt = m.get("target", "")
        if not src:
            continue
        safe_src = f"`{src}`"
        if tgt and tgt != src:
            parts.append(f"{safe_src} AS `{tgt}`")
        else:
            parts.append(safe_src)
    return ", ".join(parts) if parts else "*"


def _build_insert_columns(mappings: list[dict]) -> str:
    """Build the column list for INSERT INTO ... (col1, col2)."""
    if not mappings:
        return ""
    cols = [f"`{m['target']}`" for m in mappings if m.get("target")]
    return f"({', '.join(cols)})" if cols else ""


def _build_sanitized_select(headers: list[str]) -> str:
    """Build a SELECT clause that aliases columns with Delta-invalid chars to safe names."""
    parts = []
    for h in headers:
        safe = sanitize_col_name(h)
        if safe != h:
            parts.append(f"`{h}` AS `{safe}`")
        else:
            parts.append(f"`{h}`")
    return ", ".join(parts) if parts else "*"


def _step(steps: list, name: str, status: str, detail: str = "", elapsed_ms: int = 0) -> dict:
    entry = {"step": name, "status": status, "detail": detail, "elapsed_ms": elapsed_ms}
    steps.append(entry)
    return entry


def _fail_response(steps: list, detail: str, load_method: str = "", sql: str = "", target: str = "", volume_path: str = ""):
    """Return a JSONResponse with 500 status that includes the step log."""
    return JSONResponse(
        status_code=500,
        content={
            "status": "failed",
            "detail": detail,
            "target": target,
            "volume_path": volume_path,
            "load_method": load_method,
            "sql": sql,
            "steps": steps,
        },
    )


@router.post("/delta")
async def load_to_delta(request: DeltaLoadRequest):
    """Load a detected table to a Databricks Delta table.

    Dual-path:
    - Native Excel path (read_files): when no edits have been applied
    - Parquet path: when user has applied AI edits
    """
    steps: list[dict] = []
    sql = ""
    volume_path = ""
    load_method = ""
    full_table = ""

    jobs = get_job_store()
    if request.job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[request.job_id]
    file_path = job.metadata.get("file_path")
    if not file_path:
        raise HTTPException(status_code=400, detail="No file associated with this job")

    detected_table = None
    sheet_name = "Sheet1"
    for sheet in job.sheets:
        for table in sheet.tables:
            if table.region_id == request.region_id:
                detected_table = table
                sheet_name = sheet.name
                break

    if not detected_table:
        raise HTTPException(status_code=404, detail="Region not found")

    manager = get_edit_session_manager()
    session = manager.get(request.job_id, request.region_id)
    has_edits = session is not None and bool(session.applied_edits)

    full_table = f"{request.target_catalog}.{request.target_schema}.{request.target_table}"
    warehouse_id = request.warehouse_id or os.environ.get("DATABRICKS_SQL_WAREHOUSE_ID")
    if not warehouse_id:
        raise HTTPException(
            status_code=400,
            detail="warehouse_id required. Set DATABRICKS_SQL_WAREHOUSE_ID or pass warehouse_id in request.",
        )

    client = get_workspace_client()
    select_clause = _build_select_clause(request.mappings)
    insert_cols = _build_insert_columns(request.mappings)

    # Step 1: Create staging volume
    if not request.volume_path:
        t0 = time.time()
        vol_sql = f"CREATE VOLUME IF NOT EXISTS `{request.target_catalog}`.`{request.target_schema}`.`staging`"
        try:
            client.statement_execution.execute_statement(
                warehouse_id=warehouse_id,
                statement=vol_sql,
                wait_timeout="30s",
            )
            _step(steps, "Create staging volume", "ok", vol_sql, int((time.time() - t0) * 1000))
        except Exception as vol_err:
            _step(steps, "Create staging volume", "warning", str(vol_err), int((time.time() - t0) * 1000))
            logger.warning("Could not auto-create staging volume: %s", vol_err)

    if has_edits:
        load_method = "parquet"

        # Step 2a: Export edited data to Parquet
        t0 = time.time()
        try:
            parquet_path = export_dataframe_to_parquet(
                session.current_df, request.job_id, request.region_id,
                sanitize_for_delta=True,
            )
            _step(steps, "Export edited data to Parquet", "ok", parquet_path, int((time.time() - t0) * 1000))
        except Exception as e:
            _step(steps, "Export edited data to Parquet", "failed", str(e), int((time.time() - t0) * 1000))
            return _fail_response(steps, str(e), load_method, sql, full_table, volume_path)

        volume_path = (
            request.volume_path
            or f"/Volumes/{request.target_catalog}/{request.target_schema}/staging/{request.job_id}_{request.region_id}.parquet"
        )

        # Step 3: Upload to Volume
        t0 = time.time()
        try:
            with open(parquet_path, "rb") as f:
                client.files.upload(volume_path, io.BytesIO(f.read()), overwrite=True)
            _step(steps, "Upload file to Volume", "ok", volume_path, int((time.time() - t0) * 1000))
        except Exception as e:
            _step(steps, "Upload file to Volume", "failed", str(e), int((time.time() - t0) * 1000))
            return _fail_response(steps, f"Failed to upload to volume: {e}", load_method, sql, full_table, volume_path)

        if request.create_if_missing:
            sql = f"CREATE TABLE IF NOT EXISTS {full_table} AS SELECT {select_clause} FROM parquet.`{volume_path}`"
        else:
            sql = f"INSERT INTO {full_table} {insert_cols} SELECT {select_clause} FROM parquet.`{volume_path}`"
    else:
        cell_range = detected_table.location
        has_header = detected_table.header_row_index is not None
        sheet_safe = bool(re.match(r'^[A-Za-z0-9_]+$', sheet_name))

        if sheet_safe and cell_range:
            # Native Excel path: sheet name has no spaces/special chars
            load_method = "native_excel"
            filename = os.path.basename(file_path)
            volume_path = (
                request.volume_path
                or f"/Volumes/{request.target_catalog}/{request.target_schema}/staging/{request.job_id}_{filename}"
            )

            t0 = time.time()
            try:
                with open(file_path, "rb") as f:
                    client.files.upload(volume_path, io.BytesIO(f.read()), overwrite=True)
                _step(steps, "Upload Excel to Volume", "ok", volume_path, int((time.time() - t0) * 1000))
            except Exception as e:
                _step(steps, "Upload Excel to Volume", "failed", str(e), int((time.time() - t0) * 1000))
                return _fail_response(steps, f"Failed to upload to volume: {e}", load_method, sql, full_table, volume_path)

            data_address = f"{sheet_name}!{cell_range}"
            opts = f"format => 'excel', header => {str(has_header).lower()}, dataAddress => '{data_address}'"
            read_files_expr = f"read_files('{volume_path}', {opts})"

            native_select = select_clause
            if native_select == "*" and hasattr(detected_table, "headers") and detected_table.headers:
                native_select = _build_sanitized_select(detected_table.headers)

            if request.create_if_missing:
                sql = f"CREATE TABLE IF NOT EXISTS {full_table} AS SELECT {native_select} FROM {read_files_expr}"
            else:
                sql = f"INSERT INTO {full_table} {insert_cols} SELECT {native_select} FROM {read_files_expr}"
        else:
            # Parquet fallback: sheet name has spaces/special chars that break read_files
            load_method = "parquet"
            _step(steps, "Sheet name check", "ok",
                  f"Sheet '{sheet_name}' requires Parquet fallback (name contains spaces/special chars)")

            t0 = time.time()
            try:
                parquet_path = export_table_to_parquet(
                    job_id=request.job_id,
                    region_id=request.region_id,
                    source_file=file_path,
                    sheet_name=sheet_name,
                    location=cell_range or "A1:ZZ10000",
                    sanitize_for_delta=True,
                )
                _step(steps, "Export sheet region to Parquet", "ok",
                      f"'{sheet_name}'!{cell_range}", int((time.time() - t0) * 1000))
            except Exception as e:
                _step(steps, "Export sheet region to Parquet", "failed", str(e), int((time.time() - t0) * 1000))
                return _fail_response(steps, f"Failed to export sheet data: {e}", load_method, sql, full_table, volume_path)

            volume_path = (
                request.volume_path
                or f"/Volumes/{request.target_catalog}/{request.target_schema}/staging/{request.job_id}_{request.region_id}.parquet"
            )

            t0 = time.time()
            try:
                with open(parquet_path, "rb") as f:
                    client.files.upload(volume_path, io.BytesIO(f.read()), overwrite=True)
                _step(steps, "Upload Parquet to Volume", "ok", volume_path, int((time.time() - t0) * 1000))
            except Exception as e:
                _step(steps, "Upload Parquet to Volume", "failed", str(e), int((time.time() - t0) * 1000))
                return _fail_response(steps, f"Failed to upload to volume: {e}", load_method, sql, full_table, volume_path)

            if request.create_if_missing:
                sql = f"CREATE TABLE IF NOT EXISTS {full_table} AS SELECT {select_clause} FROM parquet.`{volume_path}`"
            else:
                sql = f"INSERT INTO {full_table} {insert_cols} SELECT {select_clause} FROM parquet.`{volume_path}`"

    # Step 4: Build SQL
    _step(steps, "Build SQL statement", "ok", sql)

    # Step 5: Execute SQL
    t0 = time.time()
    try:
        logger.info("Executing load SQL: %s", sql)
        result = client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=sql,
            wait_timeout="50s",
        )
        elapsed = int((time.time() - t0) * 1000)
        status = getattr(result, "status", None)
        state = getattr(status, "state", None) if status else None
        if state and state.value == "FAILED":
            error_msg = getattr(status, "error", None)
            detail = getattr(error_msg, "message", str(error_msg)) if error_msg else "Unknown SQL error"
            logger.error("SQL execution failed: %s", detail)
            _step(steps, "Execute SQL on warehouse", "failed", detail, elapsed)
            return _fail_response(steps, f"SQL execution failed: {detail}", load_method, sql, full_table, volume_path)
        _step(steps, "Execute SQL on warehouse", "ok", f"warehouse={warehouse_id}", elapsed)
    except Exception as e:
        elapsed = int((time.time() - t0) * 1000)
        logger.error("SQL execution failed: %s", e)
        _step(steps, "Execute SQL on warehouse", "failed", str(e), elapsed)
        return _fail_response(steps, f"Failed to load Delta table: {e}", load_method, sql, full_table, volume_path)

    return {
        "status": "completed",
        "message": "Data loaded successfully",
        "target": full_table,
        "volume_path": volume_path,
        "load_method": load_method,
        "sql": sql,
        "steps": steps,
    }
