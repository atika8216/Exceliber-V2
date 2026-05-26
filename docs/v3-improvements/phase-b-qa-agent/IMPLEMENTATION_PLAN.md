# Phase B Implementation Plan: Spreadsheet Q&A Agent

## Stitch Mockup

- **Q&A Chat Sidebar Screen**: `395b44138a6c4ae9b146e07e8d765911` in Stitch project "Smart Parse"
  - Shows Smart Parse page with Ask AI chat panel, evidence cells, confidence badge, and tool trace

## Implementation Order

Models first, then tools, then agent loop, then API route, then frontend.

### Step 1: Data Models

**Files:**
- `server/models/qa.py` (new)

**Tasks:**
1. Define Pydantic models:
   - `EvidenceCell(sheet, row, col, value, cell_ref)`
   - `ToolTraceEntry(turn, tool_name, args, result_summary, duration_ms)`
   - `QARequest(question, sheet_name?, table_name?, model?)`
   - `QAResponse(answer, explanation, confidence, evidence_cells, tool_trace, verified)`
   - `QAStreamEvent(type: Literal["thinking","tool_call","tool_result","answer","error"], data)`

### Step 2: Tool Implementations

**Files:**
- `server/services/qa_tools.py` (new)

**Tasks:**
1. Implement 6 tools, each returning `{result, evidence_cells, error?}`:
   - `get_cell_range(workbook_data, sheet, range_str)` — extract cells from parsed data
   - `filter_rows(workbook_data, sheet, table_name, column, operator, value)` — filter with pandas
   - `aggregate(workbook_data, sheet, table_name, column, operation)` — sum/avg/min/max/count
   - `lookup(workbook_data, sheet, table_name, key_col, key_val, return_col)` — single value lookup
   - `arithmetic(expression)` — safe eval using `ast.literal_eval` + basic math operators
   - `search_blocks(workbook_data, query)` — delegates to chunk_retriever (Phase A) or fallback text search
2. Define tool schemas in OpenAI function-calling format
3. Tool dispatcher: `dispatch_tool(tool_call, workbook_data) -> ToolResult`
4. Unit tests for each tool

### Step 3: ReAct Agent Loop

**Files:**
- `server/services/qa_agent.py` (new)

**Tasks:**
1. System prompt template with:
   - Workbook structure summary (sheets, tables, columns, row counts)
   - Instructions: examine structure first, plan tools, execute one at a time, verify, output JSON
   - ROT instruction: for aggregations, iterate rows individually
2. `async def run_qa_agent(question, workbook_data, settings) -> QAResponse`
   - Prepare context (v2 encoding if Phase A toggle ON, else sampled encoding)
   - ReAct loop: max 8 turns
   - Each turn: call FMAPI with tools, parse response, dispatch tool, append result
   - SSE emission at each step
   - Parse final answer JSON from last assistant message
3. Post-hoc verification:
   - `verify_evidence(response, workbook_data) -> bool`
   - Check evidence cells exist in workbook
   - For numeric answers, re-execute arithmetic from evidence
4. Integration test with mock FMAPI responses

### Step 4: LLM Function Calling Support

**Files:**
- `server/llm.py`

**Tasks:**
1. Add `async def chat_completion_with_tools(messages, tools, model) -> dict`
   - Uses Databricks FMAPI `/serving-endpoints/{model}/invocations` with `tools` parameter
   - Handles tool_calls in response, returns parsed response
2. Handle serialized tool rounds (FMAPI constraint: one tool call per turn)
3. Add retry logic for transient failures

### Step 5: API Route

**Files:**
- `server/routes/qa.py` (new)

**Tasks:**
1. `POST /api/qa/{job_id}/ask` — accepts QARequest, returns QAResponse
   - Loads workbook data from job store
   - Calls `run_qa_agent()`
   - Returns structured response
2. `GET /api/qa/{job_id}/stream` — SSE stream for agent progress
   - Reuses existing `activity_log` SSE pattern
   - Events: thinking, tool_call, tool_result, answer, error
3. Gate: only register routes when `spreadsheet_qa` toggle is ON
4. Register router in `app.py`

### Step 6: Frontend — QA Store

**Files:**
- `frontend/src/stores/qaStore.ts` (new)

**Tasks:**
1. Zustand store with:
   - `messages: QAMessage[]`
   - `isStreaming: boolean`
   - `askQuestion(jobId, question)` — calls API, handles SSE stream
   - `clearMessages()`
2. `QAMessage` type: `{role, content, evidence?, toolTrace?, confidence?, verified?}`

### Step 7: Frontend — Chat Panel Component

**Files:**
- `frontend/src/components/QAChatPanel.tsx` (new)
- `frontend/src/api/client.ts` (add QA functions)

**Tasks:**
1. Collapsible panel (320px wide, right side)
2. Header: "Ask AI" with sparkle icon + collapse/expand toggle
3. Message list:
   - User messages: simple text bubble
   - AI messages: answer text, confidence badge, expandable evidence section, expandable tool trace
4. Evidence cells: clickable references that highlight the cell in the data grid
5. Input: text field + send button, disabled during streaming
6. Conditional render: only when `spreadsheet_qa` toggle ON and file has been parsed
7. Wire to QA store

### Step 8: Integration Testing

**Tasks:**
1. End-to-end test: upload `test_upload.xlsx`, ask "What is the total of column B?"
2. Verify answer correctness, evidence cells, tool trace
3. Test toggle OFF: verify no QA routes or UI
4. Test with Phase A toggle ON and OFF: verify fallback encoding works

## Dependencies

- No new Python packages (uses existing FMAPI client)
- Frontend: no new npm packages

## Estimated Effort

| Step | Effort |
|------|--------|
| 1 (models) | 0.5 day |
| 2 (tools) | 2 days |
| 3 (agent loop) | 2 days |
| 4 (LLM support) | 1 day |
| 5 (API route) | 1 day |
| 6-7 (frontend) | 2 days |
| 8 (testing) | 1 day |
| **Total** | **~10 days** |
