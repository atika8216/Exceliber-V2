# OBO Authentication & Deployment Guide

Hard-won lessons from deploying `exceliber-v2` as a Databricks App with On-Behalf-Of (OBO) user authentication. This document covers every auth-related pitfall encountered and the proven patterns that work.

---

## 1. Auth Model Overview

A Databricks App has two identities:

| Identity | Token Source | Used For |
|----------|-------------|----------|
| **Service Principal (SP)** | Auto-injected via `DATABRICKS_CLIENT_ID` / `DATABRICKS_CLIENT_SECRET` | Lakebase DB access, Foundation Model API (LLM calls), background tasks |
| **User (OBO)** | `X-Forwarded-Access-Token` header set by the Databricks Apps reverse proxy | Unity Catalog listing (catalogs, schemas, tables), SQL warehouse listing, any operation that should reflect the logged-in user's permissions |

The SP identity is always available. The OBO token is only present when a real user is making a request through the Databricks Apps proxy.

### Why Two Identities?

- **LLM / Model Serving**: Must use SP. OBO tokens are scoped to catalog/SQL operations and do not cover serving endpoints. Attempting to use OBO for serving calls returns `403 Forbidden`.
- **Unity Catalog browsing**: Must use OBO. The SP has minimal UC permissions and only sees a handful of catalogs (`system`, `samples`, shared catalogs). OBO lets users see everything their workspace identity has access to.
- **Lakebase**: Must use SP. The database connection authenticates via the SP's credentials, not the user's.

---

## 2. Scope Configuration (Critical)

### Scope Format

Catalog scopes **require the `:read` suffix**. This is the single most impactful finding.

| Correct | Wrong | Effect of Wrong |
|---------|-------|-----------------|
| `catalog.catalogs:read` | `catalog.catalogs` | OBO token missing UC scope, API returns `403 Forbidden: Invalid scope, required scopes: unity-catalog` |
| `catalog.schemas:read` | `catalog.schemas` | Same — schemas not visible via OBO |
| `catalog.tables:read` | `catalog.tables` | Same — tables not visible via OBO |

### Proven Working Scope Set

From the [databricks-forge](https://github.com/althrussell/databricks-forge) reference app (`deploy.sh`):

```json
["sql", "catalog.tables:read", "catalog.schemas:read", "catalog.catalogs:read", "files.files", "dashboards.genie"]
```

The exceliber-v2 scope set:

```yaml
user_api_scopes:
  - sql
  - sql.warehouses
  - catalog.catalogs:read
  - catalog.schemas:read
  - catalog.tables:read
  - catalog.connections
```

### Invalid Scope Names

- `unity-catalog` — rejected by the API with `The specified scope unity-catalog is not a valid scope`
- Scopes without `:read` suffix on catalog resources — accepted by the API but do not grant the expected permissions to the OBO token

---

## 3. Applying Scopes: Deploy vs Update

### The Trap

`databricks apps deploy` does **NOT** propagate `user_api_scopes` from `app.yaml` to the app registration. The scopes in `app.yaml` are for documentation only.

You **must** apply scopes explicitly via the Apps API:

```bash
databricks apps update <app-name> \
  --profile <profile> \
  --json '{
    "user_api_scopes": [
      "sql",
      "sql.warehouses",
      "catalog.catalogs:read",
      "catalog.schemas:read",
      "catalog.tables:read",
      "catalog.connections"
    ]
  }'
```

### Verification

Always verify after applying:

```bash
databricks apps get <app-name> --profile <profile> -o json \
  | python3 -c "import sys,json; print(json.dumps(json.load(sys.stdin)['effective_user_api_scopes'], indent=2))"
```

Expected output should include your custom scopes **plus** the two auto-added defaults:
- `iam.current-user:read`
- `iam.access-control:read`

### Serving Endpoint Permissions

The SP needs explicit `CAN_QUERY` permission on serving endpoints. This is done via resource bindings, not scopes:

```bash
databricks apps update <app-name> --profile <profile> --json '{
  "resources": [
    {
      "name": "serving-endpoint",
      "serving_endpoint": {
        "name": "databricks-claude-sonnet-4-6",
        "permission": "CAN_QUERY"
      }
    }
  ]
}'
```

Without this, LLM calls from the SP return `403 Forbidden`.

---

## 4. Consent Flow

### How It Works

1. User visits the app URL for the first time (or after scope changes)
2. Databricks redirects to an OAuth consent page listing the requested scopes
3. User approves → OBO token is issued with those scopes
4. Token is passed to the app as `X-Forwarded-Access-Token` on every request

### Re-Consent After Scope Changes

When `user_api_scopes` change, users must re-consent. The old token still has the old scopes until re-consent happens.

To force re-consent:
- Open the app in an **incognito/private browser window**
- Or clear cookies for `*.databricksapps.com`

### "Something went wrong" on Consent Page

If the consent page shows an error after repeated scope changes, the OAuth app registration may be corrupted. The nuclear fix:

1. **Delete the app**: `databricks apps delete <app-name> --profile <profile>`
2. **Recreate it**: `databricks apps create --json '{"name": "<app-name>"}'`
3. **Re-apply scopes** via `databricks apps update` (see Section 3)
4. **Update `PGUSER`** in `app.yaml` to the new SP client ID (it changes on recreation)
5. **Re-create the Lakebase role** for the new SP (see Section 6)
6. **Re-upload files and redeploy**

---

## 5. Code Patterns

### OBO Client Factory (`server/config.py`)

Creates a `WorkspaceClient` using the user's OBO token. Includes a workaround for [databricks-sdk issue #1183](https://github.com/databricks/databricks-sdk-go/issues) where the SDK rejects config when both a token and client_id/secret are present in env vars.

```python
def get_user_workspace_client() -> WorkspaceClient:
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
```

### OBO-First with SP Fallback (`server/routes/catalog.py`)

All catalog/warehouse endpoints use this pattern: try OBO first, fall back to SP on scope or permission errors.

```python
def _list_with_fallback(sdk_call_obo, sdk_call_sp):
    try:
        return list(sdk_call_obo())
    except Exception as obo_err:
        if "scope" in str(obo_err).lower() or "403" in str(obo_err) or "Forbidden" in str(obo_err):
            logger.info("OBO scope insufficient, falling back to SP: %s", obo_err)
            return list(sdk_call_sp())
        raise
```

Usage with `include_browse=True` for broader UC visibility:

```python
obo = get_user_workspace_client()
sp = get_workspace_client()
catalogs = _list_with_fallback(
    lambda: obo.catalogs.list(include_browse=True),
    lambda: sp.catalogs.list(include_browse=True),
)
```

### OBO Token Extraction (Middleware)

The `X-Forwarded-Access-Token` header is extracted in middleware and stored in a `ContextVar`:

```python
class UserTokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        token = request.headers.get("X-Forwarded-Access-Token")
        reset_token = user_access_token.set(token)
        try:
            return await call_next(request)
        finally:
            user_access_token.reset(reset_token)
```

### LLM Calls: SP Only

LLM / model serving calls must always use the SP token. OBO scopes do not cover serving endpoints.

```python
def get_llm_client() -> AsyncOpenAI:
    # Always use the SP token — OBO tokens are scoped to sql/catalog
    if IS_DATABRICKS_APP:
        token = os.environ.get("DATABRICKS_TOKEN") or get_oauth_token()
    else:
        token = get_oauth_token()

    return AsyncOpenAI(api_key=token, base_url=f"{host}/serving-endpoints")
```

---

## 6. Lakebase Authentication

### SDK Version Mismatch

The Databricks Apps runtime may ship an older `databricks-sdk` that lacks the `.postgres` attribute. Workaround: call the REST API directly with `httpx`.

```python
def generate_db_credential() -> str:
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
```

### SP Role Setup

The SP must have a PostgreSQL role created via the `databricks_auth` extension. This is a one-time setup per SP per Lakebase project:

```python
import asyncpg, asyncio

async def setup_role():
    conn = await asyncpg.connect(
        host="<lakebase-endpoint>",
        database="databricks_postgres",
        user="<your-user-email>",  # must have admin access
        password="<your-token>",
        ssl="require",
    )
    await conn.execute("CREATE EXTENSION IF NOT EXISTS databricks_auth CASCADE")
    await conn.execute(
        "SELECT databricks_create_role($1, 'service_principal')",
        "<sp-client-id>",
    )
    await conn.close()
```

### Connection Retry Logic

Lakebase credentials take a few seconds to propagate after generation. The connection pool initialization needs retry logic:

```python
max_attempts = 6
initial_delay = 5.0   # wait before first attempt
retry_interval = 3.0  # wait between retries
```

---

## 7. Troubleshooting Checklist

| Symptom | Root Cause | Fix |
|---------|-----------|-----|
| Catalog/schema/warehouse dropdowns empty | OBO scopes missing or wrong format | Apply scopes with `:read` suffix via `databricks apps update` |
| `Provided OAuth token does not have required scopes: unity-catalog` | Catalog scopes missing `:read` suffix | Change `catalog.catalogs` → `catalog.catalogs:read` (same for schemas, tables) |
| `Provided OAuth token does not have required scopes: sql` | `sql` scope not applied or user hasn't re-consented | Run `databricks apps update` with `sql` scope, have user re-consent in incognito |
| `403 Forbidden` on `/serving-endpoints/chat/completions` | SP missing CAN_QUERY on serving endpoint, or LLM client using OBO token | Add serving-endpoint resource binding; ensure `get_llm_client()` uses SP token |
| `effective_user_api_scopes` only shows IAM defaults | Scopes from `app.yaml` not applied | `databricks apps deploy` doesn't set scopes — use `databricks apps update` |
| OAuth consent page "Something went wrong" | Corrupted OAuth registration from repeated scope changes | Delete and recreate the app, re-apply all config |
| `'WorkspaceClient' object has no attribute 'postgres'` | Outdated SDK in deployed runtime | Use `httpx` to call `/api/2.0/postgres/credentials` directly |
| `password authentication failed for user '<sp-client-id>'` | SP role not created in Lakebase | Run `databricks_create_role()` with the SP client ID |
| Lakebase connection fails on first attempt then works | Credential propagation delay | Add 5s initial delay + retry logic (6 attempts, 3s interval) |
| Only 3 catalogs visible (system, samples, shared) | OBO failing, SP has limited UC access | Fix OBO scopes so user identity is used; SP is only a fallback |

---

## 8. Deployment Checklist

Run through this every time you deploy or recreate the app:

- [ ] `app.yaml` has correct `user_api_scopes` with `:read` suffixes (for documentation)
- [ ] Run `databricks apps update` to apply scopes (deploy doesn't do this)
- [ ] Verify `effective_user_api_scopes` includes all custom scopes
- [ ] Serving endpoint resource binding added with `CAN_QUERY`
- [ ] `PGUSER` in `app.yaml` matches the current SP client ID
- [ ] Lakebase `databricks_auth` extension installed and SP role created
- [ ] Upload all files (including `frontend/dist/`) and deploy
- [ ] Test in incognito browser to force fresh OAuth consent
- [ ] Check app logs for OBO success (no "scope insufficient" fallback messages)
