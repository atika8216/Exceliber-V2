import json
import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from server.config import UPLOAD_DIR
from server.db import db
from server.models.connection import Connection, ConnectionType
from server.services import volumes_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/connectors", tags=["connectors"])

_cache: dict[str, Connection] = {}
_loaded = False


async def _ensure_loaded():
    """Lazy-load connections from Lakebase into the in-memory cache."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    if db.is_demo_mode:
        return
    try:
        rows = await db.fetch(
            "SELECT id, name, type, config_json, created_at, last_used, is_active FROM connections WHERE is_active = TRUE"
        )
        for r in rows:
            cfg = r["config_json"] if isinstance(r["config_json"], dict) else json.loads(r["config_json"] or "{}")
            conn = Connection(
                id=r["id"],
                name=r["name"],
                type=ConnectionType(r["type"]),
                config=cfg,
            )
            _cache[conn.id] = conn
        logger.info("Loaded %d connections from Lakebase", len(rows))
    except Exception as e:
        logger.warning("Failed to load connections from Lakebase: %s", e)


async def _persist(conn: Connection) -> None:
    """Write-through a connection to Lakebase."""
    _cache[conn.id] = conn
    if db.is_demo_mode:
        return
    try:
        now = datetime.now(timezone.utc)
        await db.execute(
            """
            INSERT INTO connections (id, name, type, config_json, created_at, is_active)
            VALUES ($1, $2, $3, $4, $5, TRUE)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                type = EXCLUDED.type,
                config_json = EXCLUDED.config_json,
                is_active = TRUE
            """,
            conn.id, conn.name, conn.type.value, json.dumps(conn.config), now,
        )
    except Exception as e:
        logger.warning("Failed to persist connection %s: %s", conn.id, e)


async def _delete_persisted(connection_id: str) -> None:
    if connection_id in _cache:
        del _cache[connection_id]
    if db.is_demo_mode:
        return
    try:
        await db.execute("UPDATE connections SET is_active = FALSE WHERE id = $1", connection_id)
    except Exception as e:
        logger.warning("Failed to delete connection %s: %s", connection_id, e)


class ConnectionCreate(BaseModel):
    name: str
    type: ConnectionType
    config: dict = {}


class BrowseRequest(BaseModel):
    path: str = Field(default="/", description="Folder path to browse")


class DownloadRequest(BaseModel):
    file_path: str = Field(..., description="Remote path to the file to download")


class VolumesBrowseParams(BaseModel):
    catalog: str
    schema_name: str = Field(alias="schema")
    volume: str
    path: str = Field(default="", description="Path within the volume")


@router.get("/", response_model=list[Connection])
async def list_connections():
    await _ensure_loaded()
    return list(_cache.values())


@router.get("/volumes/browse")
async def browse_volumes(catalog: str, schema: str, volume: str, path: str = ""):
    try:
        items = await volumes_client.list_files(
            catalog=catalog, schema=schema, volume=volume, path=path or "",
        )
        return {"files": items, "path": path or "/"}
    except Exception as e:
        logger.exception("Volumes browse failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/volumes/list")
async def list_volumes_endpoint(catalog: str, schema: str):
    try:
        vols = await volumes_client.list_volumes(catalog=catalog, schema=schema)
        return {"volumes": vols}
    except Exception as e:
        logger.exception("List volumes failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{connection_id}", response_model=Connection)
async def get_connection(connection_id: str):
    await _ensure_loaded()
    if connection_id not in _cache:
        raise HTTPException(status_code=404, detail="Connection not found")
    return _cache[connection_id]


@router.put("/{connection_id}", response_model=Connection)
async def update_connection(connection_id: str, conn: ConnectionCreate):
    await _ensure_loaded()
    if connection_id not in _cache:
        raise HTTPException(status_code=404, detail="Connection not found")
    existing = _cache[connection_id]
    existing.name = conn.name
    existing.config = conn.config
    await _persist(existing)
    return existing


@router.post("/", response_model=Connection)
async def create_connection(conn: ConnectionCreate):
    await _ensure_loaded()
    connection = Connection(
        id=str(uuid.uuid4()),
        name=conn.name,
        type=conn.type,
        config=conn.config,
    )
    await _persist(connection)
    logger.info("Connection created: %s (%s)", connection.name, connection.type)
    return connection


@router.delete("/{connection_id}")
async def delete_connection(connection_id: str):
    await _ensure_loaded()
    if connection_id not in _cache:
        raise HTTPException(status_code=404, detail="Connection not found")
    await _delete_persisted(connection_id)
    return {"status": "deleted"}


@router.post("/{connection_id}/browse")
async def browse_connection(connection_id: str, body: BrowseRequest = BrowseRequest()):
    await _ensure_loaded()
    if connection_id not in _cache:
        raise HTTPException(status_code=404, detail="Connection not found")
    conn = _cache[connection_id]
    path = (body.path or "/").strip() or "/"

    try:
        if conn.type == ConnectionType.SHAREPOINT:
            from server.services.sharepoint_client import SharePointClient
            cfg = conn.config
            client = SharePointClient(
                tenant_id=cfg.get("tenant_id", ""),
                client_id=cfg.get("client_id", ""),
                client_secret=cfg.get("client_secret", ""),
            )
            site_url = cfg.get("site_url", "")
            items = await client.list_files(site_url, path)
            return {"files": items, "path": path}

        if conn.type == ConnectionType.SFTP:
            from server.services.sftp_client import SFTPClient
            cfg = conn.config
            client = SFTPClient(
                host=cfg.get("host", ""),
                port=int(cfg.get("port", 22)),
                username=cfg.get("username", ""),
                password=cfg.get("password"),
                key_path=cfg.get("key_path"),
            )
            await client.connect()
            try:
                items = await client.list_files(path)
                return {"files": items, "path": path}
            finally:
                await client.disconnect()

        if conn.type == ConnectionType.DATABRICKS_VOLUME:
            cfg = conn.config
            items = await volumes_client.list_files(
                catalog=cfg.get("catalog", ""),
                schema=cfg.get("schema", ""),
                volume=cfg.get("volume", ""),
                path=path,
            )
            return {"files": items, "path": path}

        raise HTTPException(status_code=400, detail=f"Unsupported connection type: {conn.type}")
    except Exception as e:
        logger.exception("Browse failed for %s: %s", connection_id, e)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{connection_id}/download")
async def download_from_connection(connection_id: str, body: DownloadRequest):
    await _ensure_loaded()
    if connection_id not in _cache:
        raise HTTPException(status_code=404, detail="Connection not found")
    conn = _cache[connection_id]
    file_path = body.file_path

    if not file_path or ".." in file_path:
        raise HTTPException(status_code=400, detail="Invalid file path")

    filename = os.path.basename(file_path)
    local_path = os.path.join(UPLOAD_DIR, str(uuid.uuid4()) + "_" + filename)

    try:
        if conn.type == ConnectionType.SHAREPOINT:
            from server.services.sharepoint_client import SharePointClient
            cfg = conn.config
            client = SharePointClient(
                tenant_id=cfg.get("tenant_id", ""),
                client_id=cfg.get("client_id", ""),
                client_secret=cfg.get("client_secret", ""),
            )
            site_url = cfg.get("site_url", "")
            await client.download_file(site_url, file_path, local_path)

        elif conn.type == ConnectionType.SFTP:
            from server.services.sftp_client import SFTPClient
            cfg = conn.config
            client = SFTPClient(
                host=cfg.get("host", ""),
                port=int(cfg.get("port", 22)),
                username=cfg.get("username", ""),
                password=cfg.get("password"),
                key_path=cfg.get("key_path"),
            )
            await client.connect()
            try:
                await client.download_file(file_path, local_path)
            finally:
                await client.disconnect()

        elif conn.type == ConnectionType.DATABRICKS_VOLUME:
            cfg = conn.config
            await volumes_client.download_file(
                catalog=cfg.get("catalog", ""),
                schema=cfg.get("schema", ""),
                volume=cfg.get("volume", ""),
                file_path=file_path,
                local_path=local_path,
            )

        else:
            raise HTTPException(status_code=400, detail=f"Unsupported connection type: {conn.type}")

        return {"local_path": local_path, "filename": filename}
    except Exception as e:
        logger.exception("Download failed for %s: %s", connection_id, e)
        raise HTTPException(status_code=500, detail=str(e))
