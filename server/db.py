import asyncio
import os
import logging
import socket
import subprocess
import uuid
from typing import Any, Optional

import asyncpg

from .config import generate_db_credential, IS_DATABRICKS_APP

logger = logging.getLogger(__name__)

TOKEN_REFRESH_SECONDS = 3000  # 50 minutes (tokens expire after 60 min)


def _resolve_host(hostname: str) -> str:
    """Resolve hostname, with macOS dig fallback for long Lakebase hostnames."""
    try:
        return socket.gethostbyname(hostname)
    except socket.gaierror:
        pass

    try:
        result = subprocess.run(
            ["dig", "+short", hostname],
            capture_output=True, text=True, timeout=5,
        )
        for line in result.stdout.strip().split("\n"):
            line = line.strip()
            if line and not line.startswith(";"):
                return line
    except Exception:
        pass

    raise RuntimeError(f"Could not resolve hostname: {hostname}")


class DatabasePool:
    def __init__(self):
        self._pool: Optional[asyncpg.Pool] = None
        self._demo_mode = False
        self._refresh_task: Optional[asyncio.Task] = None

    async def get_pool(self) -> Optional[asyncpg.Pool]:
        if not os.environ.get("PGHOST"):
            self._demo_mode = True
            return None

        if self._pool is None:
            host = os.environ["PGHOST"]

            if not IS_DATABRICKS_APP:
                try:
                    ip = _resolve_host(host)
                    logger.info("Resolved %s -> %s", host, ip)
                except Exception as dns_err:
                    logger.warning("DNS resolution failed for %s: %s", host, dns_err)

            max_attempts = 6
            initial_delay = 5.0
            retry_interval = 3.0

            for attempt in range(1, max_attempts + 1):
                try:
                    token = await asyncio.to_thread(generate_db_credential)

                    if attempt == 1:
                        logger.info(
                            "Waiting %.0fs for Lakebase credential propagation...",
                            initial_delay,
                        )
                        await asyncio.sleep(initial_delay)

                    self._pool = await asyncpg.create_pool(
                        host=host,
                        port=int(os.environ.get("PGPORT", "5432")),
                        database=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"],
                        password=token,
                        ssl="require",
                        min_size=2,
                        max_size=10,
                    )
                    logger.info("Lakebase Autoscale connection pool created (%s)", host)
                    break
                except Exception as e:
                    if attempt < max_attempts:
                        logger.warning(
                            "Lakebase connection attempt %d/%d failed: %s — retrying in %.0fs",
                            attempt, max_attempts, e, retry_interval,
                        )
                        await asyncio.sleep(retry_interval)
                    else:
                        logger.warning(
                            "Lakebase connection failed after %d attempts, running in demo mode: %s",
                            max_attempts, e,
                        )
                        self._demo_mode = True
                        return None
        return self._pool

    async def _refresh_pool(self) -> None:
        """Close the current pool and create a new one with a fresh token."""
        if self._pool:
            try:
                await self._pool.close()
            except Exception:
                pass
            self._pool = None
        await self.get_pool()

    async def _refresh_loop(self) -> None:
        """Background task: refresh the DB token every 50 minutes."""
        while True:
            await asyncio.sleep(TOKEN_REFRESH_SECONDS)
            try:
                logger.info("Refreshing Lakebase token...")
                await self._refresh_pool()
                logger.info("Lakebase token refreshed successfully")
            except Exception as e:
                logger.warning("Token refresh failed: %s", e)

    def start_token_refresh(self) -> None:
        """Start the background token refresh loop."""
        if self._demo_mode or self._refresh_task is not None:
            return
        self._refresh_task = asyncio.create_task(self._refresh_loop())
        logger.info("Lakebase token refresh loop started (every %ds)", TOKEN_REFRESH_SECONDS)

    async def stop_token_refresh(self) -> None:
        """Stop the background token refresh loop."""
        if self._refresh_task:
            self._refresh_task.cancel()
            try:
                await self._refresh_task
            except asyncio.CancelledError:
                pass
            self._refresh_task = None
            logger.info("Lakebase token refresh loop stopped")

    async def execute(self, query: str, *args):
        pool = await self.get_pool()
        if pool is None:
            logger.warning("No database connection, skipping query")
            return None
        async with pool.acquire() as conn:
            return await conn.execute(query, *args)

    async def fetch(self, query: str, *args):
        pool = await self.get_pool()
        if pool is None:
            return []
        async with pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def fetchrow(self, query: str, *args):
        pool = await self.get_pool()
        if pool is None:
            return None
        async with pool.acquire() as conn:
            return await conn.fetchrow(query, *args)

    @property
    def is_demo_mode(self) -> bool:
        return self._demo_mode


db = DatabasePool()


async def init_schema() -> None:
    """Create Lakebase tables if they don't exist."""
    pool = await db.get_pool()
    if pool is None:
        logger.info("Skipping schema init: no Lakebase connection")
        return

    schema_sql = """
    CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY,
        filename TEXT NOT NULL,
        mode TEXT NOT NULL DEFAULT 'smart_parse',
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ,
        metadata_json JSONB,
        error TEXT,
        job_json JSONB,
        ai_summary TEXT,
        selected_model TEXT,
        enhancement_status TEXT DEFAULT 'pending'
    );

    CREATE TABLE IF NOT EXISTS connections (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        type TEXT NOT NULL,
        config_json JSONB,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        last_used TIMESTAMPTZ,
        is_active BOOLEAN DEFAULT TRUE
    );

    CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY,
        user_email TEXT NOT NULL,
        action TEXT NOT NULL,
        resource_type TEXT NOT NULL,
        resource_id TEXT,
        details_json JSONB,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS transform_history (
        id TEXT PRIMARY KEY,
        job_id TEXT NOT NULL,
        code TEXT,
        description TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value_json JSONB NOT NULL,
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS batch_jobs (
        id TEXT PRIMARY KEY,
        user_email TEXT,
        status TEXT NOT NULL DEFAULT 'pending',
        file_count INT NOT NULL DEFAULT 0,
        completed_count INT NOT NULL DEFAULT 0,
        failed_count INT NOT NULL DEFAULT 0,
        template_id TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        finished_at TIMESTAMPTZ
    );

    CREATE TABLE IF NOT EXISTS batch_files (
        id TEXT PRIMARY KEY,
        batch_id TEXT NOT NULL REFERENCES batch_jobs(id),
        file_path TEXT,
        file_name TEXT,
        status TEXT NOT NULL DEFAULT 'pending',
        job_id TEXT,
        fingerprint TEXT,
        pattern_id TEXT,
        error_detail TEXT,
        row_count INT,
        started_at TIMESTAMPTZ,
        finished_at TIMESTAMPTZ
    );

    CREATE TABLE IF NOT EXISTS patterns (
        id TEXT PRIMARY KEY,
        fingerprint TEXT NOT NULL,
        name TEXT,
        description TEXT,
        version INT NOT NULL DEFAULT 1,
        transform_code TEXT,
        expected_columns JSONB,
        source_file_hash TEXT,
        confidence FLOAT DEFAULT 0.8,
        use_count INT NOT NULL DEFAULT 0,
        success_count INT NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_patterns_fingerprint ON patterns (fingerprint);

    CREATE TABLE IF NOT EXISTS benchmark_results (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        timestamp TIMESTAMPTZ DEFAULT NOW(),
        template_name TEXT,
        detection_f1 FLOAT,
        normalization_accuracy FLOAT,
        data_loss_score FLOAT,
        aggregate_score FLOAT,
        details JSONB
    );

    CREATE TABLE IF NOT EXISTS correction_log (
        id TEXT PRIMARY KEY,
        fingerprint TEXT,
        pattern_id TEXT,
        action TEXT NOT NULL,
        proposed_mapping JSONB,
        user_diff JSONB,
        user_email TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """
    migrate_sql = """
    DO $$ BEGIN
        ALTER TABLE jobs ADD COLUMN IF NOT EXISTS job_json JSONB;
    EXCEPTION WHEN OTHERS THEN NULL;
    END $$;
    DO $$ BEGIN
        ALTER TABLE jobs ADD COLUMN IF NOT EXISTS ai_summary TEXT;
    EXCEPTION WHEN OTHERS THEN NULL;
    END $$;
    DO $$ BEGIN
        ALTER TABLE jobs ADD COLUMN IF NOT EXISTS selected_model TEXT;
    EXCEPTION WHEN OTHERS THEN NULL;
    END $$;
    DO $$ BEGIN
        ALTER TABLE jobs ADD COLUMN IF NOT EXISTS enhancement_status TEXT DEFAULT 'pending';
    EXCEPTION WHEN OTHERS THEN NULL;
    END $$;
    """

    try:
        async with pool.acquire() as conn:
            await conn.execute(schema_sql)
            await conn.execute(migrate_sql)
        logger.info("Lakebase schema initialized")
    except Exception as e:
        logger.warning("Schema init failed: %s", e)


async def log_audit_event(
    user: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> None:
    """Log an audit event to the audit_log table."""
    pool = await db.get_pool()
    if pool is None:
        return

    event_id = str(uuid.uuid4())

    try:
        await db.execute(
            """
            INSERT INTO audit_log (id, user_email, action, resource_type, resource_id, details_json)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            event_id,
            user,
            action,
            resource_type,
            resource_id,
            details,
        )
    except Exception as e:
        logger.warning("Audit log failed: %s", e)
