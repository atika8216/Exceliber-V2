"""Pydantic models for Enterprise Scale-up (Phase C): batch processing, patterns, corrections, benchmarks."""

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BatchJob(BaseModel):
    id: str
    user_email: Optional[str] = None
    status: str = Field(default="pending", description="pending | running | completed | failed")
    file_count: int = 0
    completed_count: int = 0
    failed_count: int = 0
    template_id: Optional[str] = None
    created_at: datetime = Field(default_factory=_utcnow)
    finished_at: Optional[datetime] = None


class BatchFile(BaseModel):
    id: str
    batch_id: str
    file_path: Optional[str] = None
    file_name: Optional[str] = None
    status: str = Field(default="pending", description="pending | processing | completed | failed | skipped")
    job_id: Optional[str] = None
    fingerprint: Optional[str] = None
    pattern_id: Optional[str] = None
    error_detail: Optional[str] = None
    row_count: Optional[int] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class PatternRecord(BaseModel):
    id: str
    fingerprint: str
    name: Optional[str] = None
    description: Optional[str] = None
    version: int = 1
    transform_code: Optional[str] = None
    expected_columns: Optional[list[str]] = None
    confidence: float = 0.8
    use_count: int = 0
    success_count: int = 0
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class PatternMatch(BaseModel):
    pattern_id: str
    fingerprint: str
    similarity: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)


class CorrectionEntry(BaseModel):
    id: str
    fingerprint: Optional[str] = None
    pattern_id: Optional[str] = None
    action: str = Field(description="accept | reject | edit")
    proposed_mapping: Optional[dict] = None
    user_diff: Optional[dict] = None
    user_email: Optional[str] = None
    created_at: datetime = Field(default_factory=_utcnow)


class BenchmarkResult(BaseModel):
    id: str
    run_id: str
    template_name: Optional[str] = None
    detection_f1: Optional[float] = None
    normalization_accuracy: Optional[float] = None
    data_loss_score: Optional[float] = None
    aggregate_score: Optional[float] = None
    details: Optional[dict] = None
    timestamp: datetime = Field(default_factory=_utcnow)
