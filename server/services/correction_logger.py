"""Correction Logger: records user corrections for few-shot RAG retrieval.

Always active (not gated by enterprise_mode) so the system can learn
from user edits regardless of tier.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from server.db import db
from server.models.batch import CorrectionEntry

logger = logging.getLogger(__name__)


async def log_correction(
    fingerprint: Optional[str],
    pattern_id: Optional[str],
    action: str,
    proposed_mapping: Optional[dict] = None,
    user_diff: Optional[dict] = None,
    user_email: Optional[str] = None,
) -> Optional[CorrectionEntry]:
    """Insert a correction into the correction_log table.

    Returns the created CorrectionEntry, or None if in demo mode.
    """
    if db.is_demo_mode:
        return None

    entry_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    try:
        await db.execute(
            """
            INSERT INTO correction_log (id, fingerprint, pattern_id, action,
                                        proposed_mapping, user_diff, user_email, created_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
            entry_id,
            fingerprint,
            pattern_id,
            action,
            json.dumps(proposed_mapping) if proposed_mapping else None,
            json.dumps(user_diff) if user_diff else None,
            user_email,
            now,
        )
    except Exception as e:
        logger.warning("Failed to log correction: %s", e)
        return None

    return CorrectionEntry(
        id=entry_id,
        fingerprint=fingerprint,
        pattern_id=pattern_id,
        action=action,
        proposed_mapping=proposed_mapping,
        user_diff=user_diff,
        user_email=user_email,
        created_at=now,
    )


async def get_recent_corrections(
    fingerprint: str,
    limit: int = 5,
) -> list[CorrectionEntry]:
    """Retrieve recent corrections for a given fingerprint (for few-shot RAG)."""
    if db.is_demo_mode:
        return []

    try:
        rows = await db.fetch(
            """
            SELECT * FROM correction_log
            WHERE fingerprint = $1
            ORDER BY created_at DESC
            LIMIT $2
            """,
            fingerprint,
            limit,
        )
    except Exception as e:
        logger.warning("Failed to fetch corrections: %s", e)
        return []

    results: list[CorrectionEntry] = []
    for r in rows:
        proposed = r.get("proposed_mapping")
        if isinstance(proposed, str):
            proposed = json.loads(proposed)
        diff = r.get("user_diff")
        if isinstance(diff, str):
            diff = json.loads(diff)

        results.append(CorrectionEntry(
            id=r["id"],
            fingerprint=r.get("fingerprint"),
            pattern_id=r.get("pattern_id"),
            action=r["action"],
            proposed_mapping=proposed,
            user_diff=diff,
            user_email=r.get("user_email"),
            created_at=r.get("created_at", datetime.now(timezone.utc)),
        ))

    return results
