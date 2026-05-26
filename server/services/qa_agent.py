"""ReAct-style Q&A agent loop for spreadsheet question-answering (Phase B).

Uses Databricks FMAPI function calling to reason step-by-step, dispatch
specialised tools, and build cell-level provenance for every answer.
"""

import json
import logging
import time
from typing import Optional

from server.models.job import Job
from server.models.qa import EvidenceCell, QAResponse, ToolTraceEntry

logger = logging.getLogger(__name__)

_MAX_TURNS = 8

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """\
You are an expert spreadsheet analyst. The user has uploaded an Excel workbook \
and wants to ask questions about the data it contains.

## Workbook structure
{workbook_summary}

## Instructions
1. First review the workbook structure above to understand which sheets, \
tables, and columns are available.
2. Plan which tool(s) you need to call to answer the question.
3. Execute tools one at a time. After each tool result, evaluate whether \
you have enough information to answer.
4. For aggregation questions (sum, average, count, etc.), prefer the \
`aggregate` tool so every source cell is tracked.
5. When you need to do math on intermediate results, use the `arithmetic` tool.
6. When you have the final answer, respond with **only** a JSON object \
(no markdown fences, no extra text) in this format:
```
{{"answer": "<concise answer>", "explanation": "<short reasoning>", \
"confidence": <0.0-1.0>}}
```

## Row-of-Thought guidance
For questions that require examining many rows, iterate row-by-row rather \
than guessing from summaries. Use `filter_rows` to narrow down, then \
`get_cell_range` to inspect specific cells.
"""


def _build_workbook_summary(job: Job) -> str:
    """Create a concise text summary of the workbook for the system prompt."""
    parts: list[str] = []
    for sheet in job.sheets:
        lines = [f"Sheet: \"{sheet.name}\" ({sheet.row_count} rows x {sheet.col_count} cols)"]
        for table in sheet.tables:
            cols = [c.get("name", c.get("header", "?")) for c in table.suggested_columns]
            if not cols and table.preview_rows:
                cols = list(table.preview_rows[0].keys()) if table.preview_rows else []
            name = table.suggested_name or table.region_id
            lines.append(
                f"  Table \"{name}\" @ {table.location}: "
                f"{table.row_count} rows, columns: {cols}"
            )
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def _parse_final_answer(content: str) -> dict:
    """Extract a JSON answer from the assistant's last message."""
    text = content.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:])
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

    import re
    obj_match = re.search(r"\{.*\}", text, re.DOTALL)
    if obj_match:
        try:
            return json.loads(obj_match.group(0))
        except json.JSONDecodeError:
            pass

    return {"answer": text, "explanation": "", "confidence": 0.3}


# ---------------------------------------------------------------------------
# Evidence verification
# ---------------------------------------------------------------------------

def verify_evidence(response: QAResponse, job: Job) -> bool:
    """Post-hoc check that cited evidence cells exist in the workbook."""
    if not response.evidence_cells:
        return True

    sheet_lookup: dict[str, set[str]] = {}
    for sheet in job.sheets:
        cell_keys: set[str] = set()
        for table in sheet.tables:
            if not table.preview_rows:
                continue
            from server.services.qa_tools import _parse_range, _rc_to_a1
            try:
                loc_r1, loc_c1, _, _ = _parse_range(table.location)
            except ValueError:
                loc_r1, loc_c1 = 0, 0
            n_cols = len(table.preview_rows[0]) if table.preview_rows else 0
            for ri, row in enumerate(table.preview_rows):
                for ci in range(n_cols):
                    cell_keys.add(_rc_to_a1(loc_r1 + 1 + ri, loc_c1 + ci))
        sheet_lookup[sheet.name.lower()] = cell_keys

    for cell in response.evidence_cells:
        known = sheet_lookup.get(cell.sheet.lower(), set())
        if cell.cell_ref not in known:
            logger.warning(
                "Evidence cell %s on sheet '%s' not found in workbook data",
                cell.cell_ref, cell.sheet,
            )
            return False
    return True


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

async def run_qa_agent(
    question: str,
    job: Job,
    model: Optional[str] = None,
    sheet_name: Optional[str] = None,
    table_name: Optional[str] = None,
    job_id: str = "",
) -> QAResponse:
    """Execute the ReAct Q&A agent loop and return a structured answer."""
    from server.llm import chat_completion_with_tools
    from server.services import activity_log
    from server.services.qa_tools import TOOL_SCHEMAS, dispatch_tool

    workbook_summary = _build_workbook_summary(job)
    system_content = _SYSTEM_PROMPT.format(workbook_summary=workbook_summary)

    if sheet_name:
        system_content += f"\n\nThe user wants to focus on sheet: \"{sheet_name}\""
    if table_name:
        system_content += f"\nFocus on table: \"{table_name}\""

    messages: list[dict] = [
        {"role": "system", "content": system_content},
        {"role": "user", "content": question},
    ]

    tool_trace: list[ToolTraceEntry] = []
    all_evidence: list[EvidenceCell] = []

    effective_model = model or job.selected_model

    for turn in range(_MAX_TURNS):
        if job_id:
            activity_log.emit(job_id, f"QA Agent turn {turn + 1}/{_MAX_TURNS} — thinking...", "detail")

        t0 = time.monotonic()
        try:
            response = await chat_completion_with_tools(
                messages=messages,
                tools=TOOL_SCHEMAS,
                model=effective_model,
                temperature=0.1,
                max_tokens=4096,
                timeout_seconds=60.0,
            )
        except Exception as e:
            logger.error("Agent LLM call failed on turn %d: %s", turn, e)
            if job_id:
                activity_log.emit(job_id, f"QA Agent error: {e}", "error")
            return QAResponse(
                answer=f"Sorry, an error occurred: {e}",
                explanation="The LLM call failed during the agent loop.",
                confidence=0.0,
                tool_trace=tool_trace,
                verified=False,
            )

        content = response.get("content", "")
        tool_calls = response.get("tool_calls")
        finish_reason = response.get("finish_reason", "")

        if not tool_calls:
            parsed = _parse_final_answer(content)
            if job_id:
                activity_log.emit(job_id, "QA Agent finished — composing answer", "detail")

            qa_response = QAResponse(
                answer=str(parsed.get("answer", content)),
                explanation=str(parsed.get("explanation", "")),
                confidence=float(parsed.get("confidence", 0.5)),
                evidence_cells=all_evidence,
                tool_trace=tool_trace,
                verified=False,
            )
            qa_response.verified = verify_evidence(qa_response, job)
            return qa_response

        messages.append({
            "role": "assistant",
            "content": content,
            "tool_calls": tool_calls,
        })

        for tc in tool_calls:
            tc_name = tc["function"]["name"]
            tc_args_str = tc["function"]["arguments"]

            if job_id:
                activity_log.emit(
                    job_id,
                    f"QA Agent calling tool: {tc_name}({tc_args_str[:120]})",
                    "detail",
                )

            t_tool = time.monotonic()
            tool_result = dispatch_tool(tc, job)
            tool_duration = int((time.monotonic() - t_tool) * 1000)

            result_summary = str(tool_result.get("result", ""))[:200]
            if tool_result.get("error"):
                result_summary = f"ERROR: {tool_result['error']}"

            trace_entry = ToolTraceEntry(
                turn=turn,
                tool_name=tc_name,
                args=json.loads(tc_args_str) if tc_args_str else {},
                result_summary=result_summary,
                duration_ms=tool_duration,
            )
            tool_trace.append(trace_entry)

            for ec in tool_result.get("evidence_cells", []):
                all_evidence.append(EvidenceCell(
                    sheet=ec.get("sheet", ""),
                    row=ec.get("row", 0),
                    col=ec.get("col", 0),
                    value=str(ec.get("value", "")),
                    cell_ref=ec.get("cell_ref", ""),
                ))

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(tool_result, default=str),
            })

            if job_id:
                activity_log.emit(
                    job_id,
                    f"Tool {tc_name} returned: {result_summary[:100]}",
                    "detail",
                )

    if job_id:
        activity_log.emit(job_id, "QA Agent reached max turns — returning best answer", "detail")

    return QAResponse(
        answer="I was unable to reach a conclusive answer within the allowed reasoning steps.",
        explanation=f"Agent exhausted {_MAX_TURNS} turns without producing a final answer.",
        confidence=0.1,
        evidence_cells=all_evidence,
        tool_trace=tool_trace,
        verified=False,
    )
