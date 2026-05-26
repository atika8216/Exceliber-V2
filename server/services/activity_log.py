"""Per-job activity log streamed to the frontend via SSE."""

import asyncio
import json
import logging
import time
from collections import defaultdict

logger = logging.getLogger(__name__)

_queues: dict[str, list[asyncio.Queue]] = defaultdict(list)
_history: dict[str, list[dict]] = defaultdict(list)

MAX_HISTORY = 200


def emit(job_id: str, message: str, level: str = "info") -> None:
    """Broadcast an activity event to all subscribers of a job."""
    event = {
        "ts": round(time.time(), 3),
        "message": message,
        "level": level,
    }
    history = _history[job_id]
    history.append(event)
    if len(history) > MAX_HISTORY:
        _history[job_id] = history[-MAX_HISTORY:]

    for q in _queues.get(job_id, []):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


async def subscribe(job_id: str):
    """Async generator yielding SSE-formatted lines for a job."""
    q: asyncio.Queue = asyncio.Queue(maxsize=256)
    _queues[job_id].append(q)

    for past in _history.get(job_id, []):
        yield f"data: {json.dumps(past)}\n\n"

    try:
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=30.0)
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("level") == "done":
                    break
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
    finally:
        _queues[job_id].remove(q)
        if not _queues[job_id]:
            del _queues[job_id]


def cleanup(job_id: str) -> None:
    """Remove all history and queues for a finished job."""
    _history.pop(job_id, None)
    for q in _queues.pop(job_id, []):
        q.put_nowait({"ts": time.time(), "message": "done", "level": "done"})
