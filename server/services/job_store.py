import json
import logging
from datetime import datetime, timezone

from server.db import db
from server.models.job import Job

logger = logging.getLogger(__name__)


class JobStore:
    """Hybrid job store: in-memory cache + Lakebase write-through persistence.

    Reads are always from the in-memory cache (synchronous, fast).
    Writes go to both the cache and Lakebase (when available).
    On startup, load_all() hydrates the cache from Lakebase.
    Falls back to in-memory-only when Lakebase is unavailable (demo mode).
    """

    def __init__(self):
        self._cache: dict[str, Job] = {}

    def get(self, job_id: str) -> Job | None:
        return self._cache.get(job_id)

    def __contains__(self, job_id: str) -> bool:
        return job_id in self._cache

    def __getitem__(self, job_id: str) -> Job:
        return self._cache[job_id]

    def values(self):
        return self._cache.values()

    def items(self):
        return self._cache.items()

    def keys(self):
        return self._cache.keys()

    @property
    def as_dict(self) -> dict[str, Job]:
        """Backward-compatible dict access for callers using get_job_store()."""
        return self._cache

    async def save(self, job: Job) -> None:
        """Save a job to both cache and Lakebase."""
        self._cache[job.id] = job

        if db.is_demo_mode:
            return

        try:
            job_data = json.loads(job.model_dump_json())
            now = datetime.now(timezone.utc)

            await db.execute(
                """
                INSERT INTO jobs (id, filename, mode, status, created_at, updated_at,
                                  metadata_json, error, job_json, ai_summary,
                                  selected_model, enhancement_status)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                ON CONFLICT (id) DO UPDATE SET
                    status = EXCLUDED.status,
                    updated_at = EXCLUDED.updated_at,
                    metadata_json = EXCLUDED.metadata_json,
                    error = EXCLUDED.error,
                    job_json = EXCLUDED.job_json,
                    ai_summary = EXCLUDED.ai_summary,
                    selected_model = EXCLUDED.selected_model,
                    enhancement_status = EXCLUDED.enhancement_status
                """,
                job.id,
                job.filename,
                job.mode,
                job.status.value if hasattr(job.status, "value") else str(job.status),
                job.created_at,
                now,
                json.dumps(job.metadata) if job.metadata else None,
                job.error,
                json.dumps(job_data),
                job.ai_summary,
                job.selected_model,
                job.enhancement_status,
            )
        except Exception as e:
            logger.warning("Failed to persist job %s to Lakebase: %s", job.id, e)

    async def delete(self, job_id: str) -> None:
        self._cache.pop(job_id, None)
        if db.is_demo_mode:
            return
        try:
            await db.execute("DELETE FROM jobs WHERE id = $1", job_id)
        except Exception as e:
            logger.warning("Failed to delete job %s from Lakebase: %s", job_id, e)

    async def load_all(self) -> int:
        """Hydrate cache from Lakebase on startup. Returns count of loaded jobs."""
        if db.is_demo_mode:
            logger.info("JobStore: demo mode, skipping Lakebase hydration")
            return 0

        try:
            rows = await db.fetch(
                "SELECT id, job_json FROM jobs WHERE job_json IS NOT NULL ORDER BY created_at DESC LIMIT 200"
            )
            loaded = 0
            for row in rows:
                try:
                    raw = row["job_json"]
                    if isinstance(raw, str):
                        data = json.loads(raw)
                    else:
                        data = raw
                    job = Job.model_validate(data)
                    self._cache[job.id] = job
                    loaded += 1
                except Exception as e:
                    logger.warning("Failed to deserialize job %s: %s", row["id"], e)
            logger.info("JobStore: hydrated %d jobs from Lakebase", loaded)
            return loaded
        except Exception as e:
            logger.warning("JobStore: failed to load from Lakebase: %s", e)
            return 0


job_store = JobStore()
