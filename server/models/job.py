from datetime import datetime
from enum import Enum
from typing import Any, Optional, Union

from pydantic import BaseModel, Field, field_validator


class JobStatus(str, Enum):
    PENDING = "pending"
    PARSING = "parsing"
    DETECTING = "detecting"
    MAPPING = "mapping"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    FAILED = "failed"


class DetectedTable(BaseModel):
    region_id: str
    sheet_name: str
    location: str = Field(description="Cell range e.g. A1:D10")
    classification: str = Field(default="table", description="table, metadata, or notes")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    row_count: int = 0
    col_count: int = 0
    suggested_columns: list[dict] = Field(default_factory=list)
    preview_rows: list[dict] = Field(default_factory=list)
    suggested_name: Optional[str] = None
    description: Optional[str] = None
    header_row_index: Optional[int] = None
    detection_method: str = "heuristic"
    semantic_types: list[dict] = Field(default_factory=list)
    quality_score: Optional[float] = None
    quality_issues: list[dict] = Field(default_factory=list)
    related_tables: list[Any] = Field(default_factory=list)

    @field_validator("related_tables", mode="before")
    @classmethod
    def _coerce_related_tables(cls, v):
        if not v:
            return []
        out = []
        for item in v:
            if isinstance(item, str):
                out.append({"region_id": item, "relationship_type": "related"})
            elif isinstance(item, dict):
                out.append(item)
            else:
                out.append({"region_id": str(item), "relationship_type": "related"})
        return out


class SheetInfo(BaseModel):
    name: str
    index: int
    row_count: int
    col_count: int
    tables: list[DetectedTable] = Field(default_factory=list)


class NormalizedTable(BaseModel):
    sheet_name: str
    columns: list[str] = Field(default_factory=list)
    row_count: int = 0
    preview_rows: list[dict] = Field(default_factory=list)
    transform_code: str = ""
    pattern_group: str = ""
    description: str = ""


class JobCreate(BaseModel):
    filename: str
    mode: str = Field(default="smart_parse", description="smart_parse or combine_transform")


class Job(BaseModel):
    id: str = Field(description="Unique job identifier")
    filename: str
    mode: str
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: Optional[datetime] = None
    sheets: list[SheetInfo] = Field(default_factory=list)
    error: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    ai_summary: Optional[str] = None
    ai_insights: Optional[dict] = None
    enhancement_status: str = "pending"
    selected_model: str = Field(default="databricks-claude-sonnet-4-6")
    normalized_tables: dict[str, NormalizedTable] = Field(default_factory=dict)
    normalization_status: str = "pending"
