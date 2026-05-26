from typing import Optional

from pydantic import BaseModel, Field


class ColumnMapping(BaseModel):
    source: str = Field(description="Source column name from detected table")
    target: Optional[str] = Field(default=None, description="Target column in Databricks table")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    type_coercion: Optional[str] = Field(default=None, description="e.g. string->date, int->float")
    notes: Optional[str] = None


class SchemaMapping(BaseModel):
    job_id: str
    region_id: str
    target_catalog: str
    target_schema: str
    target_table: str
    mappings: list[ColumnMapping] = Field(default_factory=list)
    create_if_missing: bool = False


class CleansingAction(BaseModel):
    column: str
    issue: str
    suggestion: str
    severity: str = Field(default="medium", description="high, medium, or low")
    auto_fixable: bool = False
    applied: bool = False


class CleansingPlan(BaseModel):
    job_id: str
    region_id: str
    actions: list[CleansingAction] = Field(default_factory=list)
