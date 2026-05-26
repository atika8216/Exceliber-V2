# Phase B: Spreadsheet Q&A Agent

**Status:** Implemented  
**Toggle:** "Spreadsheet Q&A" in Settings > AI Models  
**Depends on:** Phase A encoding (falls back to current encoding if Phase A toggle is off)  
**Goal:** Add natural language question-answering over uploaded spreadsheets with tool-augmented reasoning, cell-level provenance, and verifiable answers.

---

## 1. Problem Statement

Users can detect, normalize, and export Excel data — but they cannot *ask questions* about it. Common enterprise needs:

- "What's the total HDPE production capacity across all regions?"
- "Which metric has the highest year-over-year growth?"
- "Compare Q1 vs Q2 revenue for LDPE"

Today, users must visually scan tables or export to a BI tool. The LlamaIndex Spreadsheet Agent achieves 96.1% accuracy on financial Q&A — Exceliber has no Q&A capability at all.

## 2. Solution Overview

A ReAct-style tool-augmented agent that:
1. Receives a natural language question + the parsed workbook context
2. Reasons step-by-step using Chain-of-Thought
3. Calls specialized tools (filter, aggregate, lookup, arithmetic)
4. Returns an answer with cell-level provenance (traced back to source cells)
5. Streams progress via SSE

```
User Question
     │
     ▼
┌──────────────┐     ┌──────────────┐
│  Context     │────▶│  ReAct Agent │◀──── Tool Results
│  Preparation │     │  Loop        │────▶ Tool Calls
│  (encoding   │     │              │
│  + retrieval)│     │  max 8 turns │
└──────────────┘     └──────┬───────┘
                            │
                     ┌──────▼───────┐
                     │   Answer     │
                     │ + Evidence   │
                     │ + Tool Trace │
                     └──────────────┘
```

## 3. Component Details

### 3.1 Tool Definitions

Six specialized tools registered via Databricks FMAPI function calling:

| Tool | Purpose | Args | Returns |
|------|---------|------|---------|
| `get_cell_range` | Read specific cells | `sheet`, `range` (A1:D10) | Cell values + types + coordinates |
| `filter_rows` | Find rows matching condition | `sheet`, `table_name`, `column`, `operator`, `value` | Matching rows (max 20) + cell refs |
| `aggregate` | Compute summary stats | `sheet`, `table_name`, `column`, `operation` (sum/avg/min/max/count) | Result + source cell range |
| `lookup` | Find value by key | `sheet`, `table_name`, `key_column`, `key_value`, `return_column` | Value + cell ref |
| `arithmetic` | Safe math evaluation | `expression` (e.g., "245.3 / 1000 * 100") | Numeric result |
| `search_blocks` | Semantic search over chunks | `query` | Top-5 relevant chunks with coordinates |

**Databricks FMAPI constraints:**
- Max 32 function definitions (we use 6, well within)
- No parallel tool calls — agent loop is sequential
- Claude models recommended for multi-turn tool loops

**Tool output format:** Every tool returns `{result, evidence_cells: [{sheet, row, col, value}], error?}`. This enables provenance tracking.

### 3.2 ReAct Agent Loop

**File:** `server/services/qa_agent.py`

```
def agent_loop(question, workbook_context, tools, max_turns=8):
    messages = [system_prompt, workbook_context, user_question]
    
    for turn in range(max_turns):
        response = fmapi.chat_completion(messages, tools=tool_schemas)
        
        if response has no tool_calls:
            return parse_final_answer(response)
        
        for tool_call in response.tool_calls:
            result = dispatch_tool(tool_call)
            messages.append(tool_result_message(result))
            emit_sse(turn, tool_call.name, result.summary)
    
    return timeout_answer(messages)
```

**System prompt** instructs the agent to:
1. First examine the workbook structure (sheets, tables, columns)
2. Plan which tools to use
3. Execute tools one at a time
4. Verify results before answering
5. Output final answer as JSON: `{answer, explanation, evidence_cells, confidence}`

**ROT (Row-of-Thought) integration:** For aggregate questions, the system prompt instructs iterative row-wise traversal — examine rows individually rather than guessing from summaries. This is a training-free technique that improves accuracy by ~4.3% on table QA benchmarks.

### 3.3 Context Preparation

Before the agent loop, prepare the workbook context:

1. **If Phase A toggle ON:** Use anchor-compressed encoding + chunk retriever. Send top-10 relevant chunks as context.
2. **If Phase A toggle OFF:** Use current `encode_sheet_sampled()` for each sheet (up to 3 sheets, capped at 8K tokens total).
3. **Always include:** Sheet names, table names, column names with types, row counts — a structural "map" that the agent can reason about.

### 3.4 Cell-Level Provenance

**Source:** TraceBack (arXiv:2602.13059), ViTaB-A (arXiv:2602.15769)

Every answer includes:
- `evidence_cells`: Array of `{sheet, row, col, value}` — the specific cells that support the answer
- `tool_trace`: Array of `{turn, tool, args, result_summary}` — the reasoning chain

**Verification:** After the agent returns, programmatically verify that:
1. All cited cells exist in the workbook
2. Cited cells were in the retrieved/encoded context
3. If the answer is numeric, re-execute the arithmetic from evidence cells

**Data model:**

```python
class EvidenceCell(BaseModel):
    sheet: str
    row: int
    col: int
    value: str
    cell_ref: str  # e.g., "B15"

class ToolTraceEntry(BaseModel):
    turn: int
    tool_name: str
    args: dict
    result_summary: str
    duration_ms: int

class QAResponse(BaseModel):
    answer: str
    explanation: str
    confidence: float  # 0.0 - 1.0
    evidence_cells: list[EvidenceCell]
    tool_trace: list[ToolTraceEntry]
    verified: bool  # post-hoc verification passed
```

### 3.5 API Endpoint

**Route:** `POST /api/qa/{job_id}/ask`

```python
class QARequest(BaseModel):
    question: str
    sheet_name: Optional[str] = None  # scope to specific sheet
    table_name: Optional[str] = None  # scope to specific table
    model: Optional[str] = None

class QAStreamEvent:
    type: Literal["thinking", "tool_call", "tool_result", "answer", "error"]
    data: dict
```

**SSE streaming:** Progress is streamed via `GET /api/qa/{job_id}/stream` using the existing `activity_log` pattern. Events include: thinking steps, tool calls, tool results, final answer.

### 3.6 Frontend: Chat Sidebar

A collapsible chat panel on the right side of the Smart Parse page:

- **Collapsed state:** Small "Ask AI" button in the toolbar
- **Expanded state:** Chat-style interface with:
  - Message input at bottom
  - Agent messages with expandable tool trace
  - Evidence cells highlighted with sheet/cell references (clickable to scroll to cell in data grid)
  - Confidence badge on each answer
  - "Verify" button to re-run provenance check

**Conditional render:** Only visible when `Spreadsheet Q&A` toggle is ON and a file has been parsed.

## 4. Toggle Behavior

**Setting key:** `spreadsheet_qa` (boolean, default: `false`)

**When OFF:**
- No `/api/qa/` endpoints registered
- Chat sidebar hidden from Smart Parse UI
- Zero overhead on existing parse/enhance flow

**When ON:**
- QA routes registered
- Chat sidebar appears after file parsing completes
- Agent uses FMAPI function calling for tool dispatch

## 5. Testing Strategy

- Unit tests for each tool function (filter, aggregate, lookup, arithmetic)
- Integration test with `test_upload.xlsx`: ask "What is the total of column B?" and verify answer + evidence
- Agent loop test: mock FMAPI responses, verify correct tool dispatch sequence
- Provenance verification test: ensure fake evidence cells are caught

## 6. Success Metrics

| Metric | Target |
|--------|--------|
| Answer accuracy (internal test set, 20 questions) | >85% |
| Provenance verification pass rate | >95% |
| Average turns per question | <4 |
| P95 answer latency | <15s |
| Tool call accuracy (right tool selected) | >90% |

## 7. Files Changed (Summary)

| File | Change |
|------|--------|
| `server/services/qa_agent.py` | **New**: ReAct agent loop |
| `server/services/qa_tools.py` | **New**: 6 tool implementations |
| `server/routes/qa.py` | **New**: `/api/qa/` endpoints |
| `server/models/qa.py` | **New**: QARequest, QAResponse, EvidenceCell, ToolTrace |
| `server/llm.py` | Add `chat_completion_with_tools()` for function calling |
| `server/routes/settings.py` | Expose toggle |
| `frontend/src/components/QAChatPanel.tsx` | **New**: Chat sidebar component |
| `frontend/src/api/client.ts` | Add QA API functions |
| `frontend/src/stores/qaStore.ts` | **New**: Zustand store for QA state |
