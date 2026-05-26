"""Unit tests for server.services.qa_agent — ReAct loop and verification."""

import asyncio
import json
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from server.models.job import Job, SheetInfo, DetectedTable
from server.models.qa import EvidenceCell, QAResponse, ToolTraceEntry
from server.services.qa_agent import (
    _build_workbook_summary,
    _parse_final_answer,
    verify_evidence,
    run_qa_agent,
)


def _run(coro):
    """Run an async coroutine synchronously (no pytest-asyncio needed)."""
    return asyncio.get_event_loop().run_until_complete(coro)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _sample_job() -> Job:
    table = DetectedTable(
        region_id="t1",
        sheet_name="Data",
        location="A1:B4",
        suggested_name="metrics",
        row_count=3,
        col_count=2,
        suggested_columns=[{"name": "Metric"}, {"name": "Value"}],
        preview_rows=[
            {"Metric": "Revenue", "Value": "1000"},
            {"Metric": "Cost", "Value": "600"},
            {"Metric": "Profit", "Value": "400"},
        ],
    )
    sheet = SheetInfo(name="Data", index=0, row_count=4, col_count=2, tables=[table])
    return Job(id="test-qa-1", filename="report.xlsx", mode="smart_parse", sheets=[sheet])


# ---------------------------------------------------------------------------
# _build_workbook_summary
# ---------------------------------------------------------------------------

class TestBuildWorkbookSummary:
    def test_contains_sheet_name(self):
        job = _sample_job()
        summary = _build_workbook_summary(job)
        assert "Data" in summary

    def test_contains_table_info(self):
        job = _sample_job()
        summary = _build_workbook_summary(job)
        assert "metrics" in summary
        assert "A1:B4" in summary

    def test_contains_columns(self):
        job = _sample_job()
        summary = _build_workbook_summary(job)
        assert "Metric" in summary
        assert "Value" in summary


# ---------------------------------------------------------------------------
# _parse_final_answer
# ---------------------------------------------------------------------------

class TestParseFinalAnswer:
    def test_parses_json(self):
        raw = '{"answer": "42", "explanation": "computed", "confidence": 0.9}'
        parsed = _parse_final_answer(raw)
        assert parsed["answer"] == "42"
        assert parsed["confidence"] == 0.9

    def test_parses_json_in_markdown(self):
        raw = '```json\n{"answer": "hello", "explanation": "test", "confidence": 0.5}\n```'
        parsed = _parse_final_answer(raw)
        assert parsed["answer"] == "hello"

    def test_plain_text_fallback(self):
        raw = "The answer is 42."
        parsed = _parse_final_answer(raw)
        assert parsed["answer"] == "The answer is 42."
        assert parsed["confidence"] == 0.3

    def test_json_embedded_in_text(self):
        raw = 'Here is the answer:\n{"answer": "yes", "explanation": "data confirms", "confidence": 0.8}\nDone.'
        parsed = _parse_final_answer(raw)
        assert parsed["answer"] == "yes"


# ---------------------------------------------------------------------------
# verify_evidence
# ---------------------------------------------------------------------------

class TestVerifyEvidence:
    def test_valid_evidence(self):
        job = _sample_job()
        response = QAResponse(
            answer="1000",
            evidence_cells=[
                EvidenceCell(sheet="Data", row=1, col=1, value="1000", cell_ref="B2"),
            ],
        )
        assert verify_evidence(response, job) is True

    def test_empty_evidence_passes(self):
        job = _sample_job()
        response = QAResponse(answer="42")
        assert verify_evidence(response, job) is True

    def test_fake_evidence_fails(self):
        job = _sample_job()
        response = QAResponse(
            answer="fake",
            evidence_cells=[
                EvidenceCell(sheet="Data", row=99, col=99, value="fake", cell_ref="ZZ100"),
            ],
        )
        assert verify_evidence(response, job) is False

    def test_wrong_sheet_fails(self):
        job = _sample_job()
        response = QAResponse(
            answer="x",
            evidence_cells=[
                EvidenceCell(sheet="NonExistent", row=1, col=0, value="x", cell_ref="A2"),
            ],
        )
        assert verify_evidence(response, job) is False


# ---------------------------------------------------------------------------
# run_qa_agent (mocked LLM)
# ---------------------------------------------------------------------------

class TestRunQaAgent:
    def test_direct_answer_no_tools(self):
        """Agent returns a direct answer without calling any tools."""
        job = _sample_job()

        mock_response = {
            "content": '{"answer": "The total revenue is 1000", "explanation": "Read from Value column", "confidence": 0.9}',
            "tool_calls": None,
            "finish_reason": "stop",
        }

        with patch("server.llm.chat_completion_with_tools", new_callable=AsyncMock) as mock_llm:
            mock_llm.return_value = mock_response
            with patch("server.services.activity_log.emit"):
                result = _run(run_qa_agent("What is the revenue?", job))

        assert result.answer == "The total revenue is 1000"
        assert result.confidence == 0.9
        assert len(result.tool_trace) == 0

    def test_single_tool_call(self):
        """Agent calls aggregate tool then returns answer."""
        job = _sample_job()

        tool_call_response = {
            "content": "I need to sum the Value column.",
            "tool_calls": [{
                "id": "call_1",
                "function": {
                    "name": "aggregate",
                    "arguments": json.dumps({
                        "sheet": "Data",
                        "table_name": "metrics",
                        "column": "Value",
                        "operation": "sum",
                    }),
                },
            }],
            "finish_reason": "tool_calls",
        }

        final_response = {
            "content": '{"answer": "2000", "explanation": "Sum of Value column", "confidence": 0.95}',
            "tool_calls": None,
            "finish_reason": "stop",
        }

        call_count = 0

        async def mock_llm(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return tool_call_response
            return final_response

        with patch("server.llm.chat_completion_with_tools", side_effect=mock_llm):
            with patch("server.services.activity_log.emit"):
                result = _run(run_qa_agent("What is the total value?", job))

        assert result.answer == "2000"
        assert len(result.tool_trace) == 1
        assert result.tool_trace[0].tool_name == "aggregate"
        assert len(result.evidence_cells) > 0

    def test_llm_failure_returns_error(self):
        """Agent handles LLM call failure gracefully."""
        job = _sample_job()

        with patch("server.llm.chat_completion_with_tools", new_callable=AsyncMock) as mock_llm:
            mock_llm.side_effect = RuntimeError("LLM unavailable")
            with patch("server.services.activity_log.emit"):
                result = _run(run_qa_agent("What is X?", job))

        assert "error" in result.answer.lower()
        assert result.confidence == 0.0

    def test_max_turns_exhausted(self):
        """Agent returns timeout answer when loop exceeds max turns."""
        job = _sample_job()

        perpetual_tool_call = {
            "content": "Still thinking...",
            "tool_calls": [{
                "id": "call_loop",
                "function": {
                    "name": "arithmetic",
                    "arguments": json.dumps({"expression": "1+1"}),
                },
            }],
            "finish_reason": "tool_calls",
        }

        with patch("server.llm.chat_completion_with_tools", new_callable=AsyncMock) as mock_llm:
            mock_llm.return_value = perpetual_tool_call
            with patch("server.services.activity_log.emit"):
                result = _run(run_qa_agent("Infinite question", job))

        assert result.confidence == 0.1
        assert "unable" in result.answer.lower() or "exhausted" in result.explanation.lower()
        assert len(result.tool_trace) == 8  # _MAX_TURNS
