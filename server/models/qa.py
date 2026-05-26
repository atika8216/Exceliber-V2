"""Pydantic models for the Spreadsheet Q&A Agent (Phase B)."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class EvidenceCell(BaseModel):
    """A single cell that supports an answer — used for provenance tracking."""

    sheet: str
    row: int = Field(description="0-based row index")
    col: int = Field(description="0-based column index")
    value: str
    cell_ref: str = Field(description="A1-style reference, e.g. 'B15'")


class ToolTraceEntry(BaseModel):
    """One step in the agent's reasoning chain."""

    turn: int
    tool_name: str
    args: dict = Field(default_factory=dict)
    result_summary: str = ""
    duration_ms: int = 0


class QARequest(BaseModel):
    """Incoming question from the user."""

    question: str = Field(..., min_length=1, description="Natural language question")
    sheet_name: Optional[str] = None
    table_name: Optional[str] = None
    model: Optional[str] = None


class QAResponse(BaseModel):
    """Structured answer returned by the agent."""

    answer: str
    explanation: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_cells: list[EvidenceCell] = Field(default_factory=list)
    tool_trace: list[ToolTraceEntry] = Field(default_factory=list)
    verified: bool = False


class QAStreamEvent(BaseModel):
    """A single SSE event emitted during the agent loop."""

    type: Literal["thinking", "tool_call", "tool_result", "answer", "error"]
    data: dict = Field(default_factory=dict)
