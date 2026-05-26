"""
Analytics endpoints: job counts, files processed, tables detected.
"""

import logging
from collections import Counter

from fastapi import APIRouter

from server.models.job import JobStatus
from server.routes.upload import get_job_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary")
async def get_analytics_summary():
    """Return job counts by status, files processed, tables detected."""
    jobs = get_job_store()
    status_counts = Counter(j.status.value for j in jobs.values())
    total_files = len(jobs)
    total_tables = sum(
        sum(len(s.tables) for s in j.sheets)
        for j in jobs.values()
    )
    return {
        "total_jobs": total_files,
        "by_status": dict(status_counts),
        "files_processed": sum(1 for j in jobs.values() if j.status == JobStatus.COMPLETED),
        "tables_detected": total_tables,
    }


@router.get("/recent")
async def get_recent_jobs(limit: int = 20):
    """Return last N jobs with basic stats."""
    jobs = get_job_store()
    sorted_jobs = sorted(
        jobs.values(),
        key=lambda j: j.created_at,
        reverse=True,
    )[:limit]
    return {
        "jobs": [
            {
                "id": j.id,
                "filename": j.filename,
                "mode": j.mode,
                "status": j.status.value,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "sheet_count": len(j.sheets),
                "table_count": sum(len(s.tables) for s in j.sheets),
            }
            for j in sorted_jobs
        ]
    }
