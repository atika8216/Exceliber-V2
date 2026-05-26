import os
import logging
import time

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from server.routes import upload, parse, transform, schema, export, connectors, catalog, analytics, models, edits, settings, qa, batch
from server.middleware import (
    UserTokenMiddleware,
    RequestLoggingMiddleware,
    ErrorHandlingMiddleware,
    RateLimitHeadersMiddleware,
)
from server.db import db, init_schema
from server.config import DOC_INTEL_ENABLED, load_settings_cache, get_workspace_client, get_oauth_token
from server.services.job_store import job_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("exceliber")

app = FastAPI(
    title="Exceliber",
    description="AI-Powered Excel Intelligence Platform",
    version="0.1.0",
)

app.add_middleware(RateLimitHeadersMiddleware)
app.add_middleware(ErrorHandlingMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(UserTokenMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router, prefix="/api")
app.include_router(parse.router, prefix="/api")
app.include_router(transform.router, prefix="/api")
app.include_router(schema.router, prefix="/api")
app.include_router(export.router, prefix="/api")
app.include_router(connectors.router, prefix="/api")
app.include_router(catalog.router, prefix="/api")
app.include_router(analytics.router, prefix="/api")
app.include_router(models.router, prefix="/api")
app.include_router(edits.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(qa.router, prefix="/api")
app.include_router(batch.router, prefix="/api")

# Document Intelligence (Flow C) — BETA, build-time gated. Lazy import so the
# module is never loaded when the env var is off (zero impact on Flow A/B).
if DOC_INTEL_ENABLED:
    from server.routes import documents
    app.include_router(documents.router, prefix="/api")
    logger.info("Document Intelligence (BETA) router registered")


@app.on_event("startup")
async def startup_event():
    """Initialize schema, load settings, and hydrate job store from Lakebase."""
    await init_schema()

    # Load settings cache for get_setting() in config.py
    if not db.is_demo_mode:
        try:
            rows = await db.fetch("SELECT key, value_json FROM app_settings")
            load_settings_cache(rows)
        except Exception as e:
            logger.warning("Could not load settings from Lakebase: %s", e)

    loaded = await job_store.load_all()
    if loaded:
        logger.info("Hydrated %d jobs from Lakebase", loaded)

    db.start_token_refresh()


@app.on_event("shutdown")
async def shutdown_event():
    await db.stop_token_refresh()


_health_cache: dict = {}
_health_cache_ts: float = 0
HEALTH_CACHE_TTL = 10  # seconds

@app.get("/api/health")
async def health():
    global _health_cache, _health_cache_ts
    now = time.time()
    if _health_cache and (now - _health_cache_ts) < HEALTH_CACHE_TTL:
        return _health_cache

    checks: dict[str, str] = {}

    try:
        client = get_workspace_client()
        client.config.authenticate()
        checks["databricks"] = "ok"
    except Exception as e:
        checks["databricks"] = str(e)[:120]

    if db.is_demo_mode:
        checks["lakebase"] = "demo_mode"
    else:
        try:
            await db.fetchrow("SELECT 1")
            checks["lakebase"] = "ok"
        except Exception as e:
            checks["lakebase"] = str(e)[:120]

    try:
        get_oauth_token()
        checks["llm"] = "ok"
    except Exception as e:
        checks["llm"] = str(e)[:120]

    try:
        from server.llm import get_concurrency_stats
        checks["llm_concurrency"] = get_concurrency_stats()
    except Exception:
        pass

    try:
        from server.services.llm_cache import get_llm_cache
        checks["llm_cache"] = get_llm_cache().stats()
    except Exception:
        pass

    all_ok = all(v in ("ok", "demo_mode") for k, v in checks.items() if isinstance(v, str))
    result = {
        "status": "ok" if all_ok else "degraded",
        "app": "exceliber",
        "version": "0.2.0",
        "checks": checks,
    }
    _health_cache = result
    _health_cache_ts = now
    return result


@app.get("/api/audit-log")
async def get_audit_log(limit: int = 50):
    """Return recent audit log entries from Lakebase."""
    if db.is_demo_mode:
        return {"entries": []}
    try:
        rows = await db.fetch(
            """
            SELECT id, user_email, action, resource_type, resource_id, details_json, created_at
            FROM audit_log
            ORDER BY created_at DESC
            LIMIT $1
            """,
            limit,
        )
    except Exception as e:
        logger.warning("Audit log fetch failed: %s", e)
        return {"entries": []}
    return {
        "entries": [
            {
                "id": r["id"],
                "user_email": r["user_email"],
                "action": r["action"],
                "resource_type": r["resource_type"],
                "resource_id": r["resource_id"],
                "details": r["details_json"],
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            }
            for r in rows
        ]
    }


frontend_dir = os.path.join(os.path.dirname(__file__), "frontend", "dist")
if os.path.exists(frontend_dir):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dir, "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        file_path = os.path.join(frontend_dir, full_path)
        if os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(frontend_dir, "index.html"))
