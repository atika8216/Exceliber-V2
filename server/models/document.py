"""Pydantic v2 models for Document Intelligence (Flow C — BETA)."""

from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class DocumentJobStatus(str, Enum):
    PENDING = "pending"
    RENDERING = "rendering"
    INVENTORYING = "inventorying"
    EXTRACTING = "extracting"
    READY_FOR_PREVIEW = "ready_for_preview"
    LOADING = "loading"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestRequest(BaseModel):
    """Request body for /api/documents/upload and /load."""

    warehouse_id: str = Field(description="SQL warehouse id for ai_query + INSERTs")
    target_catalog: str
    target_schema: str
    target_table: str = Field(default="exceliber_documents")
    chunk_table: str = Field(default="exceliber_document_chunks")
    inbox_volume: str = Field(
        description="Absolute /Volumes/.../ folder used to stage rendered images",
    )
    write_chunks: bool = Field(default=True)
    prompt_override: Optional[str] = Field(
        default=None,
        description="Optional system+user prompt; defaults to the built-in form-extraction template",
    )
    endpoint: Optional[str] = Field(
        default=None,
        description="Override the vision model endpoint (default: server.config.VISION_MODEL)",
    )


class ObjectRow(BaseModel):
    type: str
    anchor: Optional[str] = None
    label: Optional[str] = None
    value: Optional[str] = None
    description: Optional[str] = None


class ChunkRow(BaseModel):
    chunk_id: str
    chunk_type: str
    text: str
    metadata: dict = Field(default_factory=dict)


class DocumentResult(BaseModel):
    doc_id: str
    sheet_name: str
    title: Optional[str] = None
    summary: str = ""
    extracted: dict = Field(default_factory=dict)
    objects: list[ObjectRow] = Field(default_factory=list)
    chunks: list[ChunkRow] = Field(default_factory=list)
    rendered_volume_path: Optional[str] = None
    model_used: str = ""
    extraction_status: Literal["ok", "partial", "error"] = "ok"
    extraction_error: Optional[str] = None
    latency_ms: int = 0


class DocumentJob(BaseModel):
    id: str
    filename: str
    mode: Literal["document_intelligence"] = "document_intelligence"
    status: DocumentJobStatus = DocumentJobStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = None
    result: Optional[DocumentResult] = None
    error: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    ingest_request: Optional[IngestRequest] = None
