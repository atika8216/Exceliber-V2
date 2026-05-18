"""Native Databricks ``ai_query`` multimodal wrapper.

Runs ``ai_query(endpoint, prompt, files => content, failOnError => false)``
against a single image staged in a Unity Catalog Volume. Returns parsed JSON
or a typed ``VisionExtractionError``.

Implementation notes (verified against the official ai_query docs):

- Multimodal vision is supplied via ``files => content`` paired with
  ``read_files('/Volumes/.../', format => 'binaryFile')`` so the binary column
  ``content`` is bound to the vision model's image input. (per docs example)
- ``responseFormat => '{"type":"json_object"}'`` is **not** used. Anthropic
  endpoints on Databricks (e.g. ``databricks-claude-sonnet-4-6``) reject this
  with HTTP 400 ("Response format type json_object is not supported for this
  model."). We instead rely on prompt instructions to coerce JSON output and
  ``_safe_json_loads`` to recover from minor formatting drift.
- ``failOnError => false`` makes the cell a ``STRUCT`` containing the response
  and any error. The struct field names empirically observed are ``result``
  (not ``response``) and ``errorMessage`` (not ``errorStatus``). The official
  docs and the ai-dev-kit reference disagree on the names; we read both.
- When ``wait_timeout`` elapses before the warehouse completes the
  statement, the SDK returns a PENDING / RUNNING state with no rows. We
  poll ``get_statement`` until SUCCEEDED / FAILED / CANCELED.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from databricks.sdk.service.sql import StatementParameterListItem

from lib.vision.errors import UnsupportedRuntimeError, VisionExtractionError

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)

DEFAULT_VISION_ENDPOINT = "databricks-claude-sonnet-4-6"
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

    deadline = time.monotonic() + max(timeout_s, 30)
    try:
        # The server-side wait_timeout maxes at 50s per the Statement Execution
        # API contract. Use the full timeout budget but capped at 50s, then
        # client-side poll for the remainder.
        server_wait = min(max(timeout_s, 30), 50)
        result = client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=statement,
            parameters=parameters,
            wait_timeout=f"{server_wait}s",
        )
    except Exception as e:
        msg = str(e)
        if "FUNCTION_NOT_FOUND" in msg or "files =>" in msg or "named parameter" in msg.lower():
            raise UnsupportedRuntimeError(
                f"Warehouse does not support multimodal ai_query: {msg}"
            ) from e
        raise

    # Poll until terminal state if the server-side wait expired.
    result = _wait_until_terminal(client, result, deadline)

    status = getattr(result, "status", None)
    state = getattr(status, "state", None) if status else None
    state_val = state.value if state and hasattr(state, "value") else str(state)

    if state_val == "FAILED":
        err = getattr(status, "error", None)
        detail = getattr(err, "message", str(err)) if err else "ai_query failed"
        if "FUNCTION_NOT_FOUND" in detail or "files =>" in detail:
            raise UnsupportedRuntimeError(detail)
        raise VisionExtractionError(detail)
    if state_val == "CANCELED":
        raise VisionExtractionError("ai_query was canceled")
    if state_val != "SUCCEEDED":
        # Still pending after our timeout budget — give up gracefully.
        raise VisionExtractionError(
            f"ai_query did not complete within {max(timeout_s, 30)}s "
            f"(last state={state_val}). Try a smaller image or longer "
            f"EXCELIBER_DOC_TIMEOUT_S."
        )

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
    failOnError    => false,
    modelParameters => named_struct('temperature', CAST(0.0 AS DOUBLE), 'max_tokens', 8000)
) AS result
FROM read_files('__VOLUME_PATH__', format => 'binaryFile')
LIMIT 1
"""

# Note: ``responseFormat => '{"type":"json_object"}'`` is intentionally NOT
# used here. Databricks Claude endpoints (databricks-claude-sonnet-4-6 etc.)
# reject the json_object response format with HTTP 400. We rely on the prompt
# itself to instruct the model to return strict JSON; ``_safe_json_loads``
# parses the response robustly (strips markdown fences, locates balanced
# braces).


def _build_statement(volume_path: str) -> str:
    """Build the parameterised SQL statement. ``volume_path`` is interpolated
    (not parameterized) because ``read_files`` requires a literal path
    argument."""
    safe_path = _safe_volume_path(volume_path)
    return _STATEMENT_TEMPLATE.replace("__VOLUME_PATH__", safe_path)


def build_ai_query_preview(endpoint: str, prompt: str, volume_path: str) -> str:
    """Return a ready-to-read (parameters substituted) version of the SQL
    statement, suitable for surfacing in the UI / activity log.

    This is what the user sees in the SQL preview card. It is functionally
    equivalent to the parameterised form executed by ``describe_image``.
    """
    safe_path = _safe_volume_path(volume_path)
    p = (prompt or "").replace("'", "''")
    e = (endpoint or "").replace("'", "''")
    return (
        "SELECT ai_query(\n"
        f"    '{e}',\n"
        f"    '{p}',\n"
        "    files          => content,\n"
        "    failOnError    => false,\n"
        "    modelParameters => named_struct('temperature', CAST(0.0 AS DOUBLE), 'max_tokens', 8000)\n"
        ") AS result\n"
        f"FROM read_files('{safe_path}', format => 'binaryFile')\n"
        "LIMIT 1"
    )


def _build_parameters(endpoint: str, prompt: str) -> list[StatementParameterListItem]:
    """Build the named-parameter list for ``execute_statement``.

    The Databricks SDK requires ``StatementParameterListItem`` objects (it calls
    ``.as_dict()`` on each entry), so plain dicts will not work.
    """
    return [
        StatementParameterListItem(name="endpoint", value=endpoint, type="STRING"),
        StatementParameterListItem(name="prompt", value=prompt, type="STRING"),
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

def _wait_until_terminal(client: "WorkspaceClient", result, deadline: float):
    """Poll ``get_statement`` until terminal state or deadline.

    ``execute_statement`` may return early with state PENDING/RUNNING if the
    server-side ``wait_timeout`` elapses. For long vision calls (a few seconds
    of network + several seconds of model inference) this is normal and we
    must poll the statement id until it terminates.

    Terminal states per the Statement Execution API:
    ``SUCCEEDED``, ``FAILED``, ``CANCELED``, ``CLOSED``.
    """
    terminal = {"SUCCEEDED", "FAILED", "CANCELED", "CLOSED"}

    def _state_value(s) -> str:
        v = getattr(s, "state", None) if s else None
        return v.value if v and hasattr(v, "value") else str(v)

    state_val = _state_value(getattr(result, "status", None))
    if state_val in terminal:
        return result

    statement_id = getattr(result, "statement_id", None)
    if not statement_id:
        return result  # nothing else we can do

    # Linear back-off, capped at ~2s between polls.
    delay = 0.5
    while time.monotonic() < deadline:
        time.sleep(delay)
        try:
            result = client.statement_execution.get_statement(statement_id)
        except Exception as e:
            logger.warning("get_statement polling failed: %s", e)
            return result
        state_val = _state_value(getattr(result, "status", None))
        if state_val in terminal:
            return result
        delay = min(delay * 1.5, 2.0)
    return result


def _extract_response(result) -> tuple[str, Optional[str]]:
    """Pull ``result`` / ``errorMessage`` from the statement result row.

    With ``failOnError=false`` the warehouse wraps each row as a
    STRUCT<result: STRING, errorMessage: STRING>. The SDK serialises that
    STRUCT as a JSON-encoded string.

    On success: ``{"result": "<model output>", "errorMessage": null}``.
    On failure: ``{"result": null, "errorMessage": "[REMOTE_FUNCTION_...]"}``.

    If the cell isn't a JSON struct (some runtimes return the response
    string directly), we treat it as the response.
    """
    payload = getattr(result, "result", None)
    if payload is None:
        return "", "ai_query returned no result payload"

    data_array = getattr(payload, "data_array", None) or []
    if not data_array:
        return "", "ai_query returned no rows"

    cell = data_array[0][0]
    if cell is None:
        return "", "ai_query returned a null cell"

    struct: Optional[dict] = None
    if isinstance(cell, str):
        try:
            decoded = json.loads(cell)
            if isinstance(decoded, dict):
                struct = decoded
        except json.JSONDecodeError:
            # Cell is plain text response, not a struct.
            return cell, None
    elif isinstance(cell, dict):
        struct = cell
    else:
        return str(cell), None

    if struct is None:
        return cell if isinstance(cell, str) else str(cell), None

    # The struct field names depend on whether ai_query is in failOnError mode.
    response = struct.get("result") or struct.get("response") or ""
    error = struct.get("errorMessage") or struct.get("error")
    return response or "", error


def _safe_json_loads(text: str) -> Optional[dict]:
    """Parse a JSON object string, handling common LLM artefacts:
    markdown code fences, leading "Here is the JSON:" preambles, and trailing
    commentary after the closing brace.

    The order of operations is:
    1. Strip whitespace and surrounding code fences (```json ... ``` or ``` ... ```).
    2. Attempt a direct ``json.loads``.
    3. Fall back to extracting the widest balanced ``{...}`` block via regex
       and parsing that.
    """
    if not text:
        return None

    cleaned = text.strip()

    # 1. Strip ```json ... ``` or ``` ... ``` fences (anywhere in the string).
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    elif cleaned.startswith("```"):
        # Unclosed fence — drop the opening line and any trailing fence.
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:])
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    # 2. Direct parse.
    try:
        out = json.loads(cleaned)
        return out if isinstance(out, dict) else None
    except json.JSONDecodeError:
        pass

    # 3. Fallback — locate the widest balanced JSON object.
    obj = _find_balanced_object(cleaned)
    if obj is not None:
        try:
            out = json.loads(obj)
            return out if isinstance(out, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _find_balanced_object(s: str) -> Optional[str]:
    """Return the substring from the first ``{`` to the matching ``}``,
    respecting quoted strings and escape sequences. Returns ``None`` if no
    balanced object is found.
    """
    start = s.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start : i + 1]
    return None
