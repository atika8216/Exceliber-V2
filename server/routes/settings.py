"""Admin settings API -- persisted in Lakebase app_settings table."""

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.db import db
from server.config import (
    DEFAULT_MODEL,
    AVAILABLE_MODELS,
    DOC_INTEL_ENABLED,
    USE_VISION_TABLE_DETECTION,
    get_workspace_client,
    get_workspace_host,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/settings", tags=["settings"])

DEFAULTS: dict[str, Any] = {
    "databricks.default_warehouse_id": "",
    "databricks.default_catalog": "",
    "databricks.default_schema": "",
    "databricks.workspace_profile": "",
    "models.default_model": DEFAULT_MODEL,
    "models.use_vision": USE_VISION_TABLE_DETECTION,
    "enhanced_detection_v2": False,
    "spreadsheet_qa": False,
    "enterprise_mode": False,
    "document_intelligence_beta": False,
    "sharepoint.use_lakeflow_connect": True,
    "sharepoint.lakeflow_connection_name": "",
}


async def _read_all_settings() -> dict[str, Any]:
    """Read all settings from Lakebase, merge with defaults and in-memory cache."""
    from server.config import _settings_cache

    result = dict(DEFAULTS)

    result.update(_settings_cache)

    if db.is_demo_mode:
        return result
    try:
        rows = await db.fetch("SELECT key, value_json FROM app_settings")
        for r in rows:
            val = r["value_json"]
            if isinstance(val, str):
                val = json.loads(val)
            result[r["key"]] = val
    except Exception as e:
        logger.warning("Failed to read settings: %s", e)
    return result


async def _write_setting(key: str, value: Any) -> None:
    from server.config import _settings_cache
    _settings_cache[key] = value

    if db.is_demo_mode:
        return
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO app_settings (key, value_json, updated_at)
        VALUES ($1, $2, $3)
        ON CONFLICT (key) DO UPDATE SET
            value_json = EXCLUDED.value_json,
            updated_at = EXCLUDED.updated_at
        """,
        key, json.dumps(value), now,
    )


class SettingsUpdate(BaseModel):
    settings: dict[str, Any]


class TestConnectionRequest(BaseModel):
    type: str
    config: dict[str, Any] = {}


@router.get("/")
async def get_settings():
    """Return all settings merged with defaults."""
    settings = await _read_all_settings()
    return {"settings": settings}


@router.get("/feature-availability")
async def feature_availability():
    """Return which optional features are available in this build.

    The frontend uses this to gray-out / hide feature flags whose backend
    is not deployed. Distinct from feature *enablement* (admin toggle):
    a build can include the feature but admins still need to enable it.
    """
    return {
        "doc_intel": DOC_INTEL_ENABLED,
    }


@router.put("/")
async def update_settings(body: SettingsUpdate):
    """Upsert settings key-value pairs."""
    errors = []
    for key, value in body.settings.items():
        try:
            await _write_setting(key, value)
        except Exception as e:
            errors.append({"key": key, "error": str(e)})
    if errors:
        return {"status": "partial", "errors": errors}
    return {"status": "ok"}


@router.get("/lakebase-status")
async def lakebase_status():
    """Return Lakebase connection health and table stats."""
    if db.is_demo_mode:
        return {
            "connected": False,
            "demo_mode": True,
            "tables": {},
            "message": "Running in demo mode -- no Lakebase connection",
        }

    tables = {}
    for table_name in ("jobs", "connections", "audit_log", "app_settings", "transform_history",
                        "batch_jobs", "batch_files", "patterns", "benchmark_results", "correction_log"):
        try:
            row = await db.fetchrow(f"SELECT COUNT(*) AS cnt FROM {table_name}")
            tables[table_name] = row["cnt"] if row else 0
        except Exception:
            tables[table_name] = "error"

    return {
        "connected": True,
        "demo_mode": False,
        "tables": tables,
        "message": "Lakebase is connected",
    }


@router.post("/test-connection")
async def test_source_connection(body: TestConnectionRequest):
    """Test a source connection (SharePoint, SFTP, or Volume) before saving."""
    start = time.perf_counter()
    conn_type = body.type.lower()
    cfg = body.config

    try:
        if conn_type == "sftp":
            from server.services.sftp_client import SFTPClient
            client = SFTPClient(
                host=cfg.get("host", ""),
                port=int(cfg.get("port", 22)),
                username=cfg.get("username", ""),
                password=cfg.get("password"),
                key_path=cfg.get("key_path"),
            )
            await asyncio.wait_for(client.connect(), timeout=15.0)
            await client.disconnect()
            latency = int((time.perf_counter() - start) * 1000)
            return {"success": True, "type": conn_type, "latency_ms": latency}

        if conn_type == "sharepoint":
            from server.services.sharepoint_client import SharePointClient
            client = SharePointClient(
                tenant_id=cfg.get("tenant_id", ""),
                client_id=cfg.get("client_id", ""),
                client_secret=cfg.get("client_secret", ""),
            )
            site_url = cfg.get("site_url", "")
            await asyncio.wait_for(client.list_files(site_url, "/"), timeout=15.0)
            latency = int((time.perf_counter() - start) * 1000)
            return {"success": True, "type": conn_type, "latency_ms": latency}

        if conn_type in ("databricks_volume", "volume"):
            from server.services import volumes_client
            catalog = cfg.get("catalog", "")
            schema = cfg.get("schema", "")
            volume = cfg.get("volume", "")
            await asyncio.wait_for(
                volumes_client.list_files(catalog=catalog, schema=schema, volume=volume, path=""),
                timeout=15.0,
            )
            latency = int((time.perf_counter() - start) * 1000)
            return {"success": True, "type": conn_type, "latency_ms": latency}

        if conn_type == "databricks":
            ws = get_workspace_client()
            host = get_workspace_host()
            latency = int((time.perf_counter() - start) * 1000)
            return {"success": True, "type": conn_type, "latency_ms": latency, "host": host}

        return {"success": False, "type": conn_type, "error": f"Unknown connection type: {conn_type}"}

    except asyncio.TimeoutError:
        latency = int((time.perf_counter() - start) * 1000)
        return {"success": False, "type": conn_type, "latency_ms": latency, "error": "Connection timed out (15s)"}
    except Exception as e:
        latency = int((time.perf_counter() - start) * 1000)
        msg = str(e)[:200]
        return {"success": False, "type": conn_type, "latency_ms": latency, "error": msg}
