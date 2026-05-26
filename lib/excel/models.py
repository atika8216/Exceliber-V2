"""Minimal data models for the reusable Excel library."""

from dataclasses import dataclass


@dataclass
class SheetInfo:
    """Basic sheet metadata returned by parse_workbook."""
    name: str
    index: int
    row_count: int
    col_count: int
