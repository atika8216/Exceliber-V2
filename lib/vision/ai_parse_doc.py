"""Native Databricks ai_parse_document wrapper.

Requires DBR 17.1+. Wraps the SQL function and surfaces a typed
``UnsupportedRuntimeError`` so the caller can fall back to ``ai_describe``.
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING

from lib.vision.errors import UnsupportedRuntimeError, VisionExtractionError

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)


def parse_document(
    client: "WorkspaceClient",
    warehouse_id: str,
    volume_path: str,
    timeout_s: int = 120,
) -> dict:
    """Run ``ai_parse_document`` on a single document in a Volume folder.

    Returns the parsed dict with ``pages[*].elements[*]``.

    Raises
    ------
    UnsupportedRuntimeError
        Warehouse runtime lacks ai_parse_document (DBR < 17.1).
    VisionExtractionError
        The function ran but returned an error.
    """
    safe_path = _safe_volume_path(volume_path)
    statement = f"""\
SELECT ai_parse_document(content) AS result
FROM read_files('{safe_path}', format => 'binaryFile')
LIMIT 1
"""
    try:
        result = client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=statement,
            wait_timeout=f"{min(timeout_s, 50)}s",
        )
    except Exception as e:
        msg = str(e)
        if "FUNCTION_NOT_FOUND" in msg or "ai_parse_document" in msg:
            raise UnsupportedRuntimeError(
                f"ai_parse_document is not available on this warehouse (DBR < 17.1?): {msg}"
            ) from e
        raise

    status = getattr(result, "status", None)
    state = getattr(status, "state", None) if status else None
    state_val = state.value if state and hasattr(state, "value") else str(state)
    if state_val == "FAILED":
        err = getattr(status, "error", None)
        detail = getattr(err, "message", str(err)) if err else "ai_parse_document failed"
        if "FUNCTION_NOT_FOUND" in detail:
            raise UnsupportedRuntimeError(detail)
        raise VisionExtractionError(detail)

    payload = getattr(result, "result", None)
    rows = getattr(payload, "data_array", None) or []
    if not rows:
        raise VisionExtractionError("ai_parse_document returned no rows")

    cell = rows[0][0]
    if isinstance(cell, dict):
        return cell
    if isinstance(cell, str):
        try:
            return json.loads(cell)
        except json.JSONDecodeError as e:
            raise VisionExtractionError(f"Could not parse ai_parse_document JSON: {e}") from e
    return {"raw": str(cell)}


_VOLUME_PATH_RE = re.compile(r"^/Volumes/[\w\-./]+/?$")


def _safe_volume_path(path: str) -> str:
    if not _VOLUME_PATH_RE.match(path):
        raise ValueError(f"Invalid volume_path: {path!r}")
    return path
