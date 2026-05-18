"""Native Databricks ai_query multimodal wrapper.

Runs ``ai_query(endpoint, prompt, files => content, responseFormat => '{"type":"json_object"}')``
against a single image staged in a Unity Catalog Volume. Returns parsed JSON
or a typed `VisionExtractionError`.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from lib.vision.errors import UnsupportedRuntimeError, VisionExtractionError

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)

DEFAULT_VISION_ENDPOINT = "databricks-llama-4-maverick"
DEFAULT_TIMEOUT_S = 60


@dataclass
class DescribeResult:
    """Parsed response from a single ai_query multimodal call."""

    summary: str = ""
    title: str = ""
    extracted: dict = field(default_factory=dict)
    objects: list[dict] = field(default_factory=list)
    rag_chunks: list[dict] = field(default_factory=list)
    raw_response: str = ""
    error: Optional[str] = None

    def has_payload(self) -> bool:
        return bool(self.summary or self.extracted or self.objects)


def describe_image(
    client: "WorkspaceClient",
    warehouse_id: str,
    volume_path: str,
    prompt: str,
    endpoint: str = DEFAULT_VISION_ENDPOINT,
    timeout_s: int = DEFAULT_TIMEOUT_S,
) -> DescribeResult:
    """Call ``ai_query`` on a single image in a Volume folder.

    Parameters
    ----------
    client : WorkspaceClient
    warehouse_id : str
        SQL warehouse to route the call through.
    volume_path : str
        Volume folder containing exactly one image (e.g. ``/Volumes/c/s/v/job/sheet/``).
    prompt : str
        Instruction sent to the vision model. The function does not append
        any system prompt — the caller is responsible for shaping output.
    endpoint : str
        Foundation Model endpoint name. Default ``databricks-llama-4-maverick``.
    timeout_s : int
        Warehouse-side wait timeout (passed to ``wait_timeout``).

    Raises
    ------
    VisionExtractionError
        ai_query returned a row-level error (failOnError=false produced
        a non-null ``error`` field).
    UnsupportedRuntimeError
        Warehouse runtime does not support multimodal ``files =>`` parameter.
    """
    statement = _build_statement(volume_path)
    parameters = _build_parameters(endpoint=endpoint, prompt=prompt)

    logger.info(
        "ai_query (vision): endpoint=%s volume=%s prompt_len=%d",
        endpoint,
        volume_path,
        len(prompt),
    )

    try:
        result = client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=statement,
            parameters=parameters,
            wait_timeout=f"{min(timeout_s, 50)}s",
        )
    except Exception as e:
        msg = str(e)
        if "FUNCTION_NOT_FOUND" in msg or "files =>" in msg or "named parameter" in msg.lower():
            raise UnsupportedRuntimeError(
                f"Warehouse does not support multimodal ai_query: {msg}"
            ) from e
        raise

    status = getattr(result, "status", None)
    state = getattr(status, "state", None) if status else None
    state_val = state.value if state and hasattr(state, "value") else str(state)
    if state_val == "FAILED":
        err = getattr(status, "error", None)
        detail = getattr(err, "message", str(err)) if err else "ai_query failed"
        if "FUNCTION_NOT_FOUND" in detail or "files =>" in detail:
            raise UnsupportedRuntimeError(detail)
        raise VisionExtractionError(detail)

    # statement_execution returns a result manifest; extract the single row.
    response_text, error_text = _extract_response(result)
    if error_text:
        raise VisionExtractionError(error_text)

    parsed = _safe_json_loads(response_text)
    if parsed is None:
        return DescribeResult(
            raw_response=response_text,
            error="LLM did not return valid JSON",
        )

    return DescribeResult(
        summary=str(parsed.get("summary", "") or ""),
        title=str(parsed.get("title", "") or ""),
        extracted=parsed.get("extracted") or {},
        objects=parsed.get("objects") or [],
        rag_chunks=parsed.get("rag_chunks") or [],
        raw_response=response_text,
    )


# ─────────────────────────────────────────────────────────────────────────────
# SQL builders
# ─────────────────────────────────────────────────────────────────────────────

_STATEMENT_TEMPLATE = """\
SELECT ai_query(
    :endpoint,
    :prompt,
    files          => content,
    responseFormat => '{"type":"json_object"}',
    failOnError    => false,
    modelParameters => named_struct('temperature', CAST(0.0 AS DOUBLE), 'max_tokens', 8000)
) AS result
FROM read_files('__VOLUME_PATH__', format => 'binaryFile')
LIMIT 1
"""


def _build_statement(volume_path: str) -> str:
    """Build the SQL statement. ``volume_path`` is interpolated (not parameterized)
    because ``read_files`` requires a literal path argument. We use a sentinel
    instead of str.format to avoid collisions with the JSON braces in the
    ``responseFormat`` literal."""
    safe_path = _safe_volume_path(volume_path)
    return _STATEMENT_TEMPLATE.replace("__VOLUME_PATH__", safe_path)


def _build_parameters(endpoint: str, prompt: str) -> list[dict]:
    """Build the named-parameter list for ``execute_statement``."""
    return [
        {"name": "endpoint", "value": endpoint, "type": "STRING"},
        {"name": "prompt", "value": prompt, "type": "STRING"},
    ]


_VOLUME_PATH_RE = re.compile(r"^/Volumes/[\w\-./]+/?$")


def _safe_volume_path(path: str) -> str:
    """Defense-in-depth: reject anything that doesn't look like a Volume path."""
    if not _VOLUME_PATH_RE.match(path):
        raise ValueError(f"Invalid volume_path: {path!r}")
    return path


# ─────────────────────────────────────────────────────────────────────────────
# Response parsing
# ─────────────────────────────────────────────────────────────────────────────

def _extract_response(result) -> tuple[str, Optional[str]]:
    """Pull ``result.response`` / ``result.error`` from the statement result row.

    The SDK returns a ``StatementResponse`` whose ``result.data_array`` is a
    list of rows; each row is a list of column values. We expect 1 row with
    1 column that is a STRUCT serialized as JSON string by the SDK.
    """
    payload = getattr(result, "result", None)
    if payload is None:
        return "", "ai_query returned no result payload"

    data_array = getattr(payload, "data_array", None) or []
    if not data_array:
        return "", "ai_query returned no rows"

    cell = data_array[0][0]
    if isinstance(cell, str):
        # SDK serializes STRUCT as JSON string
        try:
            struct = json.loads(cell)
        except json.JSONDecodeError:
            return cell, None
    elif isinstance(cell, dict):
        struct = cell
    else:
        return str(cell), None

    response = struct.get("response", "") if isinstance(struct, dict) else ""
    error = struct.get("error") if isinstance(struct, dict) else None
    return response or "", error


def _safe_json_loads(text: str) -> Optional[dict]:
    """Parse a JSON object string, handling markdown fences if the model adds them."""
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:])
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    try:
        out = json.loads(cleaned)
        return out if isinstance(out, dict) else None
    except json.JSONDecodeError:
        # Try to pull the outermost {...}
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                out = json.loads(match.group(0))
                return out if isinstance(out, dict) else None
            except json.JSONDecodeError:
                return None
    return None
