import asyncio
import json
import logging
import os
import re
import threading
import time
from collections import deque
from typing import Optional

from openai import AsyncOpenAI, PermissionDeniedError
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from .config import (
    DEFAULT_MODEL,
    get_oauth_token,
    get_workspace_host,
    IS_DATABRICKS_APP,
    SERVING_ENDPOINT,
)

logger = logging.getLogger(__name__)


# --- Adaptive concurrency ---
_MIN_CONCURRENCY = 8
_MAX_CONCURRENCY = 16
_LATENCY_INCREASE_THRESHOLD = 3.0  # seconds — increase if p95 below this
_LATENCY_DECREASE_THRESHOLD = 12.0  # seconds — decrease if p95 above this
_WINDOW_SIZE = 20  # rolling window for latency tracking

_current_concurrency = _MIN_CONCURRENCY
_LLM_SEMAPHORE = asyncio.Semaphore(_current_concurrency)
_latency_window: deque[float] = deque(maxlen=_WINDOW_SIZE)
_error_window: deque[bool] = deque(maxlen=_WINDOW_SIZE)
_concurrency_lock = threading.Lock()


def _record_llm_call(latency: float, is_error: bool = False) -> None:
    """Record a completed LLM call for adaptive concurrency tracking."""
    global _current_concurrency, _LLM_SEMAPHORE
    _latency_window.append(latency)
    _error_window.append(is_error)

    if len(_latency_window) < 5:
        return

    with _concurrency_lock:
        sorted_latencies = sorted(_latency_window)
        p95_idx = max(0, int(len(sorted_latencies) * 0.95) - 1)
        p95 = sorted_latencies[p95_idx]
        error_rate = sum(1 for e in _error_window if e) / len(_error_window)

        old = _current_concurrency
        if error_rate > 0.3 or p95 > _LATENCY_DECREASE_THRESHOLD:
            _current_concurrency = max(_MIN_CONCURRENCY, _current_concurrency - 1)
        elif p95 < _LATENCY_INCREASE_THRESHOLD and error_rate < 0.1:
            _current_concurrency = min(_MAX_CONCURRENCY, _current_concurrency + 1)

        if _current_concurrency != old:
            _LLM_SEMAPHORE = asyncio.Semaphore(_current_concurrency)
            logger.info("Adaptive concurrency: %d -> %d (p95=%.1fs, err=%.0f%%)", old, _current_concurrency, p95, error_rate * 100)


def get_concurrency_stats() -> dict:
    """Return current adaptive concurrency stats for observability."""
    sorted_latencies = sorted(_latency_window) if _latency_window else []
    p95 = sorted_latencies[max(0, int(len(sorted_latencies) * 0.95) - 1)] if sorted_latencies else 0.0
    error_rate = (sum(1 for e in _error_window if e) / len(_error_window)) if _error_window else 0.0
    return {
        "current_concurrency": _current_concurrency,
        "min": _MIN_CONCURRENCY,
        "max": _MAX_CONCURRENCY,
        "p95_latency": round(p95, 2),
        "error_rate": round(error_rate, 3),
        "window_size": len(_latency_window),
    }


def _short_model(name: str) -> str:
    """Return a human-friendly short model name for activity logs."""
    return name.replace("databricks-", "").replace("-", " ").title() if name else "LLM"


_LLM_AUTH_TIMEOUT = 10  # seconds – prevents infinite SDK retry loops on expired tokens
_cached_client: AsyncOpenAI | None = None
_cached_client_ts: float = 0
_CLIENT_TTL = 300  # re-auth every 5 minutes
_client_lock = threading.Lock()


def _invalidate_llm_client() -> None:
    """Force re-authentication on next LLM call (e.g. after a 403)."""
    global _cached_client, _cached_client_ts
    with _client_lock:
        _cached_client = None
        _cached_client_ts = 0
    logger.info("LLM client cache invalidated — will re-auth on next call")


def get_llm_client() -> AsyncOpenAI:
    global _cached_client, _cached_client_ts
    import time

    # Always use the SP token for model serving calls.
    # OBO tokens are scoped to sql/catalog and don't cover serving endpoints.
    # This matches the Forge pattern: SP for AI, OBO for data access.

    with _client_lock:
        now = time.time()
        if _cached_client and (now - _cached_client_ts) < _CLIENT_TTL:
            return _cached_client

    host = get_workspace_host()

    import concurrent.futures
    def _get_token() -> str:
        if IS_DATABRICKS_APP:
            return os.environ.get("DATABRICKS_TOKEN") or get_oauth_token()
        return get_oauth_token()

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_get_token)
        try:
            token = future.result(timeout=_LLM_AUTH_TIMEOUT)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise RuntimeError(
                f"Databricks authentication timed out after {_LLM_AUTH_TIMEOUT}s. "
                "Run `databricks auth login` to refresh your token."
            )

    client = AsyncOpenAI(
        api_key=token,
        base_url=f"{host}/serving-endpoints",
    )
    with _client_lock:
        _cached_client = client
        _cached_client_ts = time.time()
    logger.info("LLM client (re-)authenticated")
    return client


async def _with_timeout(coro, timeout_seconds: float = 30.0):
    """Run coroutine with timeout."""
    return await asyncio.wait_for(coro, timeout=timeout_seconds)


def _parse_json_response(text: str) -> list[dict]:
    """Extract JSON array from LLM response, handling markdown fences and repair."""
    cleaned = text.strip()
    # Strip markdown fences
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:])
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Try regex for JSON array
    arr_match = re.search(r"\[.*\]", cleaned, re.DOTALL)
    if arr_match:
        try:
            return json.loads(arr_match.group(0))
        except json.JSONDecodeError:
            pass
    # Try regex for JSON object (wrap in array)
    obj_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if obj_match:
        try:
            return [json.loads(obj_match.group(0))]
        except json.JSONDecodeError:
            pass
    logger.error(f"Failed to parse LLM JSON response: {cleaned[:200]}")
    return []


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, min=2, max=30),
    retry=retry_if_exception(lambda e: not isinstance(e, PermissionDeniedError)),
    before_sleep=before_sleep_log(logger, logging.WARNING),
)
async def _chat_completion_inner(
    client: AsyncOpenAI,
    effective_model: str,
    messages: list[dict],
    temperature: float,
    max_tokens: int,
    timeout_seconds: float,
) -> str:
    async def _call():
        response = await client.chat.completions.create(
            model=effective_model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    return await _with_timeout(_call(), timeout_seconds=timeout_seconds)


async def chat_completion(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.3,
    max_tokens: int = 4096,
    timeout_seconds: float = 60.0,
) -> str:
    effective_model = model or DEFAULT_MODEL or SERVING_ENDPOINT

    async with _LLM_SEMAPHORE:
        t0 = time.monotonic()
        is_err = False
        client = get_llm_client()
        try:
            result = await _chat_completion_inner(
                client, effective_model, messages, temperature, max_tokens, timeout_seconds
            )
            return result
        except PermissionDeniedError:
            logger.warning("LLM returned 403 — refreshing auth token and retrying once")
            _invalidate_llm_client()
            client = get_llm_client()
            return await _chat_completion_inner(
                client, effective_model, messages, temperature, max_tokens, timeout_seconds
            )
        except Exception:
            is_err = True
            raise
        finally:
            _record_llm_call(time.monotonic() - t0, is_err)


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, min=2, max=30),
    retry=retry_if_exception(lambda e: not isinstance(e, PermissionDeniedError)),
    before_sleep=before_sleep_log(logger, logging.WARNING),
)
async def _chat_completion_tools_inner(
    client: AsyncOpenAI,
    effective_model: str,
    messages: list[dict],
    tools: list[dict],
    temperature: float,
    max_tokens: int,
    timeout_seconds: float,
) -> dict:
    async def _call():
        response = await client.chat.completions.create(
            model=effective_model,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        choice = response.choices[0]
        msg = choice.message
        tool_calls = None
        if msg.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in msg.tool_calls
            ]
        return {
            "content": msg.content or "",
            "tool_calls": tool_calls,
            "finish_reason": choice.finish_reason,
        }

    return await _with_timeout(_call(), timeout_seconds=timeout_seconds)


async def chat_completion_with_tools(
    messages: list[dict],
    tools: list[dict],
    model: str | None = None,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    timeout_seconds: float = 60.0,
) -> dict:
    """Call FMAPI with function-calling tools.

    Returns dict with keys: content, tool_calls, finish_reason.
    ``tool_calls`` is ``None`` when the model produces a plain text answer
    or a list of ``{id, function: {name, arguments}}`` dicts.
    """
    effective_model = model or DEFAULT_MODEL or SERVING_ENDPOINT

    async with _LLM_SEMAPHORE:
        t0 = time.monotonic()
        is_err = False
        client = get_llm_client()
        try:
            return await _chat_completion_tools_inner(
                client, effective_model, messages, tools, temperature, max_tokens, timeout_seconds
            )
        except PermissionDeniedError:
            logger.warning("LLM returned 403 — refreshing auth token and retrying once")
            _invalidate_llm_client()
            client = get_llm_client()
            return await _chat_completion_tools_inner(
                client, effective_model, messages, tools, temperature, max_tokens, timeout_seconds
            )
        except Exception:
            is_err = True
            raise
        finally:
            _record_llm_call(time.monotonic() - t0, is_err)


async def classify_regions(sheet_data: list[dict], model: str | None = None) -> list[dict]:
    """Use LLM to classify detected regions as table, metadata, or notes."""
    prompt = (
        "You are an Excel analysis expert. Given the following detected regions from a spreadsheet, "
        "classify each region as one of: 'table' (structured tabular data), 'metadata' (headers, titles, "
        "summary info), or 'notes' (free-form text, comments). For tables, suggest column names and data types.\n\n"
        "Return JSON array with: region_id, classification, confidence (0-1), suggested_columns (if table).\n\n"
        f"Regions:\n{sheet_data}"
    )
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a data analysis assistant. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        model=model,
    )
    return _parse_json_response(result)


async def generate_transform_code(
    description: str, file_info: list[dict], model: str | None = None
) -> str:
    """Generate Python pandas transformation code from natural language."""
    prompt = (
        "You are a Python data engineering expert. Generate clean, well-structured pandas code "
        "to perform the following transformation.\n\n"
        f"Available files and their sheets:\n{file_info}\n\n"
        f"User request: {description}\n\n"
        "Rules:\n"
        "- Use pandas for all operations\n"
        "- Input DataFrames are pre-loaded as variables named df_0, df_1, etc.\n"
        "- Store the final result in a variable called `result`\n"
        "- Include brief inline comments\n"
        "- Do NOT include import statements or file I/O\n"
        "Return ONLY the Python code, no markdown fences."
    )
    return await chat_completion(
        messages=[
            {"role": "system", "content": "You are a Python code generator. Return only executable code."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )


async def suggest_schema_mapping(
    source_columns: list[dict],
    target_columns: list[dict],
    model: str | None = None,
) -> list[dict]:
    """Use LLM to intelligently match source columns to target schema."""
    prompt = (
        "You are a data schema matching expert. Match source columns to target columns based on "
        "column name similarity, data type compatibility, and semantic meaning.\n\n"
        f"Source columns: {source_columns}\n\n"
        f"Target columns: {target_columns}\n\n"
        "Return a JSON array of mappings:\n"
        '[{"source": "col_name", "target": "col_name", "confidence": 0.95, '
        '"type_coercion": "string->date", "notes": "reason for match"}]\n\n'
        "Include unmapped columns with target: null."
    )
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a schema matching assistant. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        model=model,
    )
    return _parse_json_response(result)


async def suggest_cleansing(
    sample_data: list[dict], column_info: list[dict], model: str | None = None, job_id: str = ""
) -> list[dict]:
    """Suggest data cleansing operations based on sample data."""
    from server.services import activity_log

    prompt = (
        "You are a data quality expert. Analyze the sample data and suggest cleansing operations.\n\n"
        f"Column info: {column_info}\n\n"
        f"Sample rows (first 10): {sample_data[:10]}\n\n"
        "For each issue found, return a JSON array:\n"
        '[{"column": "name", "issue": "description", "suggestion": "fix", '
        '"severity": "high|medium|low", "auto_fixable": true}]'
    )
    if job_id:
        activity_log.emit(job_id, "Analyzing data quality for cleansing suggestions...", "detail")
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a data quality assistant. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )
    return _parse_json_response(result)


async def generate_excel_export_code(
    transform_code: str, model: str | None = None
) -> str:
    """Generate code to save the result DataFrame as an Excel file using openpyxl."""
    prompt = (
        "You are a Python data export expert. Given the following pandas transformation code that produces "
        "a variable `result` (a DataFrame), generate additional code to save it as an Excel file.\n\n"
        f"Transform code:\n```python\n{transform_code}\n```\n\n"
        "Rules:\n"
        "- Use pandas: result.to_excel('output.xlsx', index=False, engine='openpyxl')\n"
        "- The output file must be named 'output.xlsx'\n"
        "- Do NOT modify the transform code; only ADD the export logic after it\n"
        "- Return the COMPLETE code (transform + export) as a single block\n"
        "Return ONLY the Python code, no markdown fences."
    )
    return await chat_completion(
        messages=[
            {"role": "system", "content": "You are a Python code generator. Return only executable code."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        model=model,
    )


async def explain_transform(code: str, model: str | None = None) -> str:
    """Explain what a piece of transformation code does in plain English."""
    prompt = (
        "You are a data engineering educator. Explain the following Python pandas code in plain English. "
        "Be concise but complete. Describe what data operations it performs, what the inputs are, "
        "and what the output (result) represents.\n\n"
        f"Code:\n```python\n{code}\n```\n\n"
        "Respond in 2-4 short paragraphs. No code blocks in the response."
    )
    return await chat_completion(
        messages=[
            {"role": "system", "content": "You are a helpful technical writer. Explain code clearly."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )


async def refine_transform_code(
    code: str, feedback: str, model: str | None = None
) -> str:
    """Take existing code and user feedback to improve it."""
    prompt = (
        "You are a Python data engineering expert. The user has transformation code and wants to improve it "
        "based on their feedback.\n\n"
        f"Current code:\n```python\n{code}\n```\n\n"
        f"User feedback: {feedback}\n\n"
        "Rules:\n"
        "- Use pandas for all operations\n"
        "- Input DataFrames are df_0, df_1, etc.\n"
        "- Store the final result in a variable called `result`\n"
        "- Do NOT include import statements or file I/O\n"
        "- Return ONLY the improved Python code, no markdown fences."
    )
    return await chat_completion(
        messages=[
            {"role": "system", "content": "You are a Python code generator. Return only executable code."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )


async def detect_table_boundaries(encoded_sheet: str, model: str | None = None, job_id: str = "") -> list[dict]:
    """Use LLM to detect table boundaries from compact sheet encoding."""
    from server.services import activity_log

    system_prompt = (
        "You are an expert at detecting precise table boundaries in Excel spreadsheets.\n"
        "Given a compressed sheet encoding, identify ALL distinct table regions.\n\n"
        "Encoding key: [TITLE]=metadata/title row, [HDR]=header row, [DATA]=data rows, "
        "[EMPTY]=boundary, MERGE=merged cell range, Fn=format clusters, bold/border=formatting cues.\n\n"
        "CRITICAL RULES:\n"
        "- Merged cells spanning many columns are TITLE/LABEL rows, NOT data columns. "
        "Do NOT include merged-title column extent when determining the table width.\n"
        "- The true column range is determined by the HEADER ROW and DATA ROWS only.\n"
        "- Title/label rows (e.g. 'WORKLOADS & COST BREAKDOWN') sit ABOVE the table but are NOT part of it.\n"
        "- The location range must cover the header row through the last data row, "
        "using only the columns that actually contain header/data values.\n\n"
        "For each table region return a JSON object with:\n"
        "- location: exact Excel range including header and data (e.g. 'A2:L12'), NOT inflated by merged titles\n"
        "- header_row: 1-based row number of the column headers\n"
        "- headers: array of column header names in order\n"
        "- data_start_row: 1-based row number of the first data row (row after header)\n"
        "- title_rows: array of 1-based row numbers that are title/label rows above the table\n"
        "- classification: 'table' | 'metadata' | 'notes'\n"
        "- confidence: 0.0 to 1.0\n"
        "- suggested_name: a short human-friendly name for the table\n\n"
        "Return ONLY a JSON array. No markdown fences."
    )
    effective = model or DEFAULT_MODEL
    if job_id:
        activity_log.emit(job_id, f"Calling {_short_model(effective)} for table boundaries...", "detail")
    result = await chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": encoded_sheet},
        ],
        temperature=0.1,
        model=model,
    )
    parsed = _parse_json_response(result)
    if job_id:
        activity_log.emit(job_id, f"LLM returned {len(parsed)} boundary region(s)", "detail")
    return parsed


async def summarize_workbook(sheet_summaries: list[dict], model: str | None = None, job_id: str = "") -> dict:
    """Summarize workbook structure and purpose from sheet summaries."""
    from server.services import activity_log

    prompt = (
        "You are an Excel workbook analyst. Given summaries of each sheet, produce a concise workbook summary.\n\n"
        f"Sheets:\n{sheet_summaries}\n\n"
        "Return a JSON object with: summary (string), purpose (string), "
        "sheet_relationships (array of {from_sheet, to_sheet, relationship}), "
        "extraction_hints (array of strings with tips for extracting data)."
    )
    effective = model or DEFAULT_MODEL
    if job_id:
        activity_log.emit(job_id, f"Calling {_short_model(effective)} for workbook summary...", "detail")
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a data analyst. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )
    if job_id:
        activity_log.emit(job_id, "Workbook summary received", "detail")
    parsed = _parse_json_response(result)
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        return parsed[0]
    return {"summary": "", "purpose": "", "sheet_relationships": [], "extraction_hints": []}


async def infer_semantic_types(columns: list[dict], model: str | None = None, job_id: str = "") -> list[dict]:
    """Infer semantic types for columns from name + sample values."""
    from server.services import activity_log

    prompt = (
        "You are a data schema expert. For each column (name + 10 sample values), infer:\n"
        "- semantic_type (e.g. date, currency, identifier, text, number)\n"
        "- format_hint (e.g. YYYY-MM-DD, ISO8601)\n"
        "- is_key (boolean, true if likely primary/foreign key)\n\n"
        f"Columns:\n{columns}\n\n"
        "Return a JSON array with one object per column: {column, semantic_type, format_hint, is_key}."
    )
    if job_id:
        activity_log.emit(job_id, f"Inferring types for {len(columns)} column(s)...", "detail")
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a schema inference assistant. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        model=model,
    )
    return _parse_json_response(result)


async def name_tables_and_relationships(
    tables: list[dict], model: str | None = None, job_id: str = ""
) -> list[dict]:
    """Suggest names and relationships for detected tables."""
    from server.services import activity_log

    prompt = (
        "You are a data modeling expert. Given detected tables, suggest meaningful names and relationships.\n\n"
        f"Tables:\n{tables}\n\n"
        "Return a JSON array, one object per table: "
        "{region_id, suggested_name, description, related_tables (array of region_ids)}."
    )
    if job_id:
        activity_log.emit(job_id, f"Naming {len(tables)} table(s) and finding relationships...", "detail")
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a data modeling assistant. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )
    return _parse_json_response(result)


async def generate_ai_edit_code(
    instruction: str,
    df_preview: dict,
    model: str | None = None,
) -> str:
    """Generate pandas code to apply a free-form AI edit to a table DataFrame (legacy)."""
    prompt = (
        "You are a Python data engineering expert. Generate clean pandas code to perform "
        "the following edit on a DataFrame.\n\n"
        f"Table preview (columns and sample rows): {df_preview}\n\n"
        f"User instruction: {instruction}\n\n"
        "Rules:\n"
        "- The input DataFrame is in variable `df`\n"
        "- Store the transformed result in variable `result` (must be a DataFrame)\n"
        "- Use only pandas and standard Python; no file I/O or external APIs\n"
        "- Do NOT include import statements\n"
        "- Return ONLY the Python code, no markdown fences or explanation"
    )
    return await chat_completion(
        messages=[
            {"role": "system", "content": "You are a Python code generator. Return only executable code."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )


async def generate_ai_edit(
    user_instruction: str,
    column_info: list[dict],
    sample_data: list[dict],
    model: str | None = None,
) -> dict:
    """
    Generate pandas code from a natural language instruction for table editing.
    Returns dict with code, description, affected_columns, and action_type.
    """
    prompt = (
        "You are a Python data engineering expert. Given a user instruction, column info, and sample data, "
        "generate pandas code that transforms the DataFrame in place.\n\n"
        f"Column info: {column_info}\n\n"
        f"Sample rows (first 10): {sample_data[:10]}\n\n"
        f"User instruction: {user_instruction}\n\n"
        "Rules:\n"
        "- The DataFrame is available as variable `df`\n"
        "- Modify `df` in place (e.g. df['col'] = ..., df.drop(columns=[...], inplace=True))\n"
        "- Use only pandas (pd), numpy (np), and re - no other imports\n"
        "- Return a JSON object with: code (string), description (string), "
        "affected_columns (array of column names), action_type (must be 'ai_transform')\n\n"
        "Return ONLY valid JSON. No markdown fences."
    )
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a code generator. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )
    parsed = _parse_json_response(result)
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        out = parsed[0]
        out.setdefault("action_type", "ai_transform")
        out.setdefault("affected_columns", out.get("affected_columns", []))
        return out
    return {"code": "", "description": "", "affected_columns": [], "action_type": "ai_transform"}


def generate_suggestion_diffs(
    suggestions: list[dict],
    sample_data: list[dict],
) -> list[dict]:
    """
    Generate before/after previews for each suggestion using the edit engine.
    Takes suggestions (from suggest_cleansing format) and sample data.
    Returns list of {suggestion, before_sample, after_sample} per suggestion.
    """
    import pandas as pd

    from server.services.edit_engine import EditSession, suggestion_to_edit_action

    if not sample_data:
        return []
    df = pd.DataFrame(sample_data)
    session = EditSession(job_id="_preview", region_id="_preview", original_df=df)
    results = []
    for suggestion in suggestions:
        action = suggestion_to_edit_action(suggestion)
        if action is None:
            results.append({
                "suggestion": suggestion,
                "before_sample": sample_data[:5],
                "after_sample": [],
                "error": "Could not map suggestion to edit action",
            })
            continue
        try:
            diff = session.get_diff(action)
            results.append({
                "suggestion": suggestion,
                "before_sample": diff.get("before_sample", []),
                "after_sample": diff.get("after_sample", []),
                "error": diff.get("error"),
            })
        except Exception as e:
            results.append({
                "suggestion": suggestion,
                "before_sample": sample_data[:5],
                "after_sample": [],
                "error": str(e),
            })
    return results


async def suggest_load_target(
    table_name: str,
    table_description: str,
    sheet_name: str,
    columns: list[str],
    catalogs: list[str],
    model: str | None = None,
) -> dict:
    """Suggest the best catalog, schema, and table name for loading data."""
    prompt = (
        "You are a Databricks Unity Catalog expert. Given a detected table from an Excel file, "
        "suggest the best destination catalog, schema, and table name.\n\n"
        f"Source table: {table_name}\n"
        f"Description: {table_description}\n"
        f"Sheet name: {sheet_name}\n"
        f"Columns: {columns[:20]}\n\n"
        f"Available catalogs: {catalogs}\n\n"
        "Rules:\n"
        "- Pick the most appropriate catalog from the available list\n"
        "- Suggest a schema (e.g. 'bronze', 'raw', 'staging', 'silver', 'default')\n"
        "- Suggest a clean snake_case table name derived from the table content\n"
        "- Provide a brief reasoning\n\n"
        "Return ONLY a JSON object: "
        '{"catalog": "...", "schema": "...", "table_name": "...", "reasoning": "..."}'
    )
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a data catalog assistant. Always respond with valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )
    parsed = _parse_json_response(result)
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        return parsed[0]
    if isinstance(parsed, dict):
        return parsed
    return {"catalog": "", "schema": "", "table_name": "", "reasoning": "Could not generate suggestion"}


async def vision_detect_tables(
    image_base64: str, sheet_name: str, model: str | None = None
) -> list[dict]:
    """Use vision model to detect table boundaries from a screenshot."""
    prompt = (
        f"This is a screenshot of Excel sheet '{sheet_name}'. "
        "Identify all distinct table regions. For each region return: "
        "location (Excel range like A1:D10), header_row (1-based), "
        "classification (table|metadata|notes), confidence (0-1), suggested_name.\n\n"
        "Return ONLY a JSON array. No markdown."
    )
    messages = [
        {"role": "system", "content": "You are an Excel table detection expert. Always respond with valid JSON."},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_base64}"}},
            ],
        },
    ]
    result = await chat_completion(
        messages=messages,
        temperature=0.1,
        model=model,
    )
    return _parse_json_response(result)


async def analyze_sheet_structure(
    encoded_sheet: str, model: str | None = None, job_id: str = ""
) -> dict:
    """Scout Agent: analyze sheet structure — pattern-agnostic."""
    from server.services import activity_log

    system_prompt = (
        "You are an Excel structure analyst. Given a sampled sheet encoding, "
        "identify the structural pattern **without assuming any particular layout**.\n\n"
        "Classify the sheet into ONE of these pattern types:\n"
        "  flat_table        — a single rectangular table with one header row and data rows below it\n"
        "  repeating_sections — multiple vertical blocks separated by empty rows, each with a section header\n"
        "  pivot_table       — cross-tabulated data with row and column dimensions\n"
        "  multi_table       — multiple independent tables on the same sheet\n"
        "  key_value_pairs   — label/value pairs arranged vertically or in two columns\n"
        "  hierarchical      — nested groups with sub-totals or indented categories\n"
        "  unknown           — cannot determine structure\n\n"
        "Return a JSON object with ALL of these fields:\n"
        "  pattern_type       — one of the types above\n"
        "  description        — one-sentence summary of what the sheet contains\n"
        "  header_rows        — list of 1-based row numbers that form the column header (often just one row)\n"
        "  data_start_row     — 1-based row number where data begins (after headers)\n"
        "  data_end_row       — 1-based row number where data ends\n"
        "  key_columns        — list of column letters that identify each row (labels, categories, IDs)\n"
        "  data_columns       — list of column letters that contain values/measures\n"
        "  metadata_rows      — list of row numbers that are titles, units, or other non-data\n"
        "  data_orientation   — 'row' (each row is a record) or 'column' (each column is a record)\n"
        "  suggested_output_format — 'keep_wide' | 'melt_long' | 'unpivot' | 'transpose'\n"
        "  notes              — any special observations (merged cells, formulas, multi-row headers, etc.)\n\n"
        "Optional fields (include ONLY when the pattern warrants them):\n"
        "  sections           — list of {name, label_row, data_start_row, data_end_row} for repeating_sections\n"
        "  metric_column      — column letter for row labels (repeating_sections / pivot)\n"
        "  value_columns      — dict mapping block_name to column range (side-by-side blocks)\n"
        "  unit_info          — dict mapping block_name to unit string\n"
        "  metrics            — list of metric/category names found\n"
        "  header_row         — single int (kept for backward compat; use first of header_rows)\n\n"
        "Return ONLY valid JSON. No markdown fences."
    )
    effective = model or DEFAULT_MODEL
    if job_id:
        activity_log.emit(job_id, f"Scout: analyzing structure with {_short_model(effective)}...", "detail")
    result = await chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": encoded_sheet},
        ],
        temperature=0.1,
        model=model,
        max_tokens=4096,
    )
    parsed = _parse_json_response(result)
    if isinstance(parsed, list) and parsed:
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        parsed = {}
    if job_id:
        n_sections = len(parsed.get("sections", []))
        pattern = parsed.get("pattern_type", "unknown")
        activity_log.emit(
            job_id,
            f"Scout: found pattern '{pattern}' with {n_sections} section(s)",
            "detail",
        )
    return parsed


async def plan_normalization(
    structure: dict,
    sample_data: list[dict],
    sheet_name: str,
    model: str | None = None,
    job_id: str = "",
) -> str:
    """Architect Agent: generate pandas transformation code to normalize the sheet."""
    from server.services import activity_log

    system_prompt = (
        "You are a Python pandas transformation expert. Generate clean, executable Python code "
        "to normalize an Excel sheet based on its detected structure.\n\n"
        "The code will be executed in an environment with these pre-defined variables:\n"
        "- `wb`: an openpyxl Workbook (already loaded, read_only=True, data_only=True)\n"
        "- `SHEET_NAME`: string with the sheet name to process\n"
        "- `pd`, `numpy as np`, `re`, `openpyxl` are available\n\n"
        "Your code MUST:\n"
        "1. Access the sheet via `ws = wb[SHEET_NAME]`\n"
        "2. Read data using ws.iter_rows() or cell access\n"
        "3. Store the final normalized DataFrame in a variable called `result`\n"
        "4. Handle None/empty values gracefully\n"
        "5. NOT close the workbook\n"
        "6. NOT include import statements\n\n"
        "OUTPUT FORMAT — choose based on the detected pattern_type:\n"
        "- flat_table: keep the table wide. Clean headers (strip whitespace, make unique), "
        "drop fully-empty rows/columns, convert numeric strings to numbers, fix data types.\n"
        "- repeating_sections: melt into long format. Identify the dimension(s) that repeat "
        "(e.g. Region, Category) and unpivot value columns into rows.\n"
        "- pivot_table: unpivot so each row is a single observation with dimension columns + a value column.\n"
        "- key_value_pairs: transpose into a single-row or columnar DataFrame.\n"
        "- hierarchical: flatten the hierarchy, adding parent columns as needed.\n"
        "- multi_table: extract the primary/largest table and normalize it.\n\n"
        "IMPORTANT: Let the actual data dictate column names. Do NOT hardcode column names "
        "like 'Region', 'Metric', 'Year', 'Value' — use whatever labels the data actually has.\n\n"
        "Return ONLY the Python code. No markdown fences or explanation."
    )

    pattern_type = structure.get("pattern_type", "unknown")
    output_fmt = structure.get("suggested_output_format", "keep_wide")

    user_prompt = (
        f"Sheet name: {sheet_name}\n\n"
        f"Detected pattern: {pattern_type}\n"
        f"Suggested output format: {output_fmt}\n\n"
        f"Full structure analysis:\n{structure}\n\n"
        f"Sample data:\n{sample_data}\n\n"
        "Generate Python code that normalizes this sheet into a clean, "
        "analysis-ready DataFrame stored in `result`. "
        "Match the transformation to the detected pattern:\n"
        "- If flat_table: read the header row, extract data rows, clean types, drop blanks.\n"
        "- If repeating_sections: identify section boundaries, melt to long format with "
        "appropriate dimension and value columns.\n"
        "- If pivot_table: unpivot into tidy format.\n"
        "- Otherwise: produce the cleanest rectangular DataFrame possible.\n\n"
        "Always: skip metadata/title rows, convert numeric strings to numbers, "
        "drop rows that are entirely empty."
    )

    effective = model or DEFAULT_MODEL
    if job_id:
        activity_log.emit(job_id, f"Architect: generating transform code with {_short_model(effective)}...", "detail")
    code = await chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        model=model,
        max_tokens=4096,
    )
    # Strip markdown fences if present
    cleaned = code.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:])
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    if job_id:
        activity_log.emit(job_id, f"Architect: generated {len(cleaned)} chars of transform code", "detail")
    return cleaned


async def refine_normalization(
    code: str, feedback: str, structure: dict | None = None, model: str | None = None
) -> str:
    """Refine normalization code based on user feedback."""
    prompt = (
        "You are a Python pandas transformation expert. The user has normalization code "
        "and wants to improve it based on their feedback.\n\n"
        f"Current code:\n```python\n{code}\n```\n\n"
        f"User feedback: {feedback}\n\n"
    )
    if structure:
        prompt += f"Sheet structure for context:\n{structure}\n\n"
    prompt += (
        "Rules:\n"
        "- The code runs with pre-defined variables: wb (openpyxl Workbook), SHEET_NAME, pd, np, re\n"
        "- Store the result in variable `result` (must be a DataFrame)\n"
        "- Do NOT include import statements or close the workbook\n"
        "- Return ONLY the improved Python code, no markdown fences."
    )
    result = await chat_completion(
        messages=[
            {"role": "system", "content": "You are a Python code generator. Return only executable code."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        model=model,
    )
    cleaned = result.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:])
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    return cleaned
