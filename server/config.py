import contextvars
import json
import os
import logging
from typing import Any, Optional

from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)

IS_DATABRICKS_APP = bool(os.environ.get("DATABRICKS_APP_NAME"))

# On-behalf-of user token injected per-request by UserTokenMiddleware.
# When running inside Databricks Apps the proxy forwards the caller's
# OAuth token via X-Forwarded-Access-Token; this ContextVar makes it
# available to downstream code (e.g. LLM client) without threading
# the request object through every layer.
user_access_token: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "user_access_token", default=None
)

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads")
EXPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "exports")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)

AVAILABLE_MODELS = [
    {"id": "databricks-gpt-5-4", "name": "GPT-5.4", "provider": "OpenAI", "tier": "premium", "supports_vision": True},
    {"id": "databricks-gpt-5-4-mini", "name": "GPT-5.4 Mini", "provider": "OpenAI", "tier": "fast", "supports_vision": False},
    {"id": "databricks-claude-sonnet-4-6", "name": "Claude Sonnet 4.6", "provider": "Anthropic", "tier": "balanced", "supports_vision": True},
    {"id": "databricks-claude-opus-4-6", "name": "Claude Opus 4.6", "provider": "Anthropic", "tier": "premium", "supports_vision": True},
    {"id": "databricks-claude-haiku-4-5", "name": "Claude Haiku 4.5", "provider": "Anthropic", "tier": "fast", "supports_vision": False},
    {"id": "databricks-gemini-2-5-pro", "name": "Gemini 2.5 Pro", "provider": "Google", "tier": "balanced", "supports_vision": True},
    {"id": "databricks-llama-4-maverick", "name": "Llama 4 Maverick", "provider": "Meta", "tier": "open-source", "supports_vision": False},
]

SERVING_ENDPOINT = os.environ.get("SERVING_ENDPOINT", "databricks-claude-sonnet-4-6")
DEFAULT_MODEL = os.environ.get("SERVING_ENDPOINT", "databricks-claude-sonnet-4-6")
USE_VISION_TABLE_DETECTION = os.environ.get("USE_VISION_TABLE_DETECTION", "true").lower() == "true"

# ─── Document Intelligence (Flow C) — BETA, build-time gated ────────────────
#
# Resolution order for runtime values (highest precedence first):
#   1. Caller (IngestRequest body) — supplied by the React page
#   2. app_settings cache (`document_intelligence_beta` toggle)
#   3. Environment variable (listed below)
#   4. Hardcoded default
#
# Two-level gating:
#   DOC_INTEL_ENABLED (env var EXCELIBER_DOC_INTEL_ENABLED)
#     - Build/deploy-level switch. When false the /api/documents/* router is
#       not registered and the React page is hidden.
#   document_intelligence_beta (app_settings)
#     - Runtime admin toggle. When false the routes return 403 and the nav
#       entry is hidden even if the build supports it.
#
# Env vars:
#   EXCELIBER_DOC_INTEL_ENABLED  -- true/false. Default false.
#   EXCELIBER_VISION_MODEL       -- foundation model endpoint name.
#                                   Default 'databricks-llama-4-maverick'.
#   EXCELIBER_DOC_TARGET         -- '<catalog>.<schema>.<table>' default for
#                                   primary documents table (UI prefill only).
#   EXCELIBER_DOC_CHUNK_TABLE    -- '<catalog>.<schema>.<table>' default for
#                                   the RAG sidecar table (UI prefill only).
#   EXCELIBER_DOC_INBOX_VOLUME   -- absolute '/Volumes/...' folder where
#                                   rendered PNGs are staged before ai_query.
#   EXCELIBER_DOC_TIMEOUT_S      -- vision call wait timeout. Default 60.
DOC_INTEL_ENABLED = os.environ.get("EXCELIBER_DOC_INTEL_ENABLED", "false").lower() in ("1", "true", "yes")
VISION_MODEL = os.environ.get("EXCELIBER_VISION_MODEL", "databricks-claude-sonnet-4-6")
DOC_INTEL_TARGET = os.environ.get("EXCELIBER_DOC_TARGET", "")
DOC_INTEL_CHUNK_TABLE = os.environ.get("EXCELIBER_DOC_CHUNK_TABLE", "")
DOC_INTEL_INBOX_VOL = os.environ.get("EXCELIBER_DOC_INBOX_VOLUME", "")
DOC_INTEL_TIMEOUT_S = int(os.environ.get("EXCELIBER_DOC_TIMEOUT_S", "120"))

# ── Lakebase Autoscale project settings ──────────────────────────────────────
LAKEBASE_PROJECT_ID = os.environ.get("LAKEBASE_PROJECT_ID", "exceliber-v2")
LAKEBASE_BRANCH = os.environ.get("LAKEBASE_BRANCH", "production")

# ── runtime settings cache (populated from Lakebase on startup) ──────────────
_settings_cache: dict[str, Any] = {}


def load_settings_cache(rows: list) -> None:
    """Populate the in-memory settings cache from DB rows.

    Called once at startup from app.py after schema init.
    Each row must have 'key' and 'value_json' columns.
    """
    _settings_cache.clear()
    for r in rows:
        val = r["value_json"]
        if isinstance(val, str):
            val = json.loads(val)
        _settings_cache[r["key"]] = val
    if _settings_cache:
        logger.info("Loaded %d settings from Lakebase", len(_settings_cache))


def get_setting(key: str, default: Any = None) -> Any:
    """Read a setting: Lakebase cache -> env var -> default."""
    if key in _settings_cache:
        return _settings_cache[key]
    env_key = key.upper().replace(".", "_")
    env_val = os.environ.get(env_key)
    if env_val is not None:
        return env_val
    return default


import time as _time
import threading as _threading

_ws_client: Optional[WorkspaceClient] = None
_ws_client_ts: float = 0
_ws_client_lock = _threading.Lock()
_WS_CLIENT_TTL = 300  # 5 minutes


def get_workspace_client() -> WorkspaceClient:
    global _ws_client, _ws_client_ts
    if IS_DATABRICKS_APP:
        return WorkspaceClient()
    now = _time.time()
    with _ws_client_lock:
        if _ws_client is not None and (now - _ws_client_ts) < _WS_CLIENT_TTL:
            return _ws_client
        profile = get_setting(
            "databricks.workspace_profile",
            os.environ.get("DATABRICKS_PROFILE", "DEFAULT"),
        )
        client = WorkspaceClient(profile=profile)
        _ws_client = client
        _ws_client_ts = now
        return client


def get_user_workspace_client() -> WorkspaceClient:
    """Create a WorkspaceClient using the caller's OBO token when available.

    Falls back to the SP-backed client for background tasks or local dev.
    """
    token = user_access_token.get(None)
    if token and IS_DATABRICKS_APP:
        host = os.environ.get("DATABRICKS_HOST", "")
        if host and not host.startswith("http"):
            host = f"https://{host}"
        saved = {}
        for key in ("DATABRICKS_CLIENT_ID", "DATABRICKS_CLIENT_SECRET"):
            val = os.environ.pop(key, None)
            if val is not None:
                saved[key] = val
        try:
            return WorkspaceClient(host=host, token=token)
        finally:
            os.environ.update(saved)
    return get_workspace_client()


def get_oauth_token() -> str:
    client = get_workspace_client()
    auth_headers = client.config.authenticate()
    if auth_headers and "Authorization" in auth_headers:
        return auth_headers["Authorization"].replace("Bearer ", "")
    raise RuntimeError("Failed to obtain OAuth token")


def generate_db_credential() -> str:
    """Generate a Lakebase Autoscale database credential.

    Uses the POST /api/2.0/postgres/credentials REST API directly so that
    the correct Lakebase-scoped token is obtained regardless of SDK version.
    This also auto-creates the PostgreSQL role on first use.
    """
    import httpx

    host = get_workspace_host()
    client = get_workspace_client()
    auth_headers = client.config.authenticate()

    endpoint = os.environ.get(
        "ENDPOINT_NAME",
        f"projects/{LAKEBASE_PROJECT_ID}/branches/{LAKEBASE_BRANCH}/endpoints/primary",
    )
    resp = httpx.post(
        f"{host}/api/2.0/postgres/credentials",
        headers=auth_headers,
        json={"endpoint": endpoint},
    )
    resp.raise_for_status()
    return resp.json()["token"]


def get_workspace_host() -> str:
    if IS_DATABRICKS_APP:
        host = os.environ.get("DATABRICKS_HOST", "")
        if host and not host.startswith("http"):
            host = f"https://{host}"
        return host
    client = get_workspace_client()
    return client.config.host
