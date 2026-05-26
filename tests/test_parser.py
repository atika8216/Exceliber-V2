"""Tests for the Excel parsing engine."""

import os
import tempfile

import openpyxl
import pytest

from server.services.excel_parser import parse_workbook, read_sheet_data, get_sheet_preview


@pytest.fixture
def sample_xlsx():
    """Create a temporary Excel file for testing."""
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Sales"
    ws1.append(["Product", "Region", "Revenue", "Date"])
    ws1.append(["Widget A", "North", 1500.50, "2026-01-15"])
    ws1.append(["Widget B", "South", 2300.00, "2026-02-20"])
    ws1.append(["Widget C", "East", 980.75, "2026-03-10"])

    ws2 = wb.create_sheet("Metadata")
    ws2.append(["Report Title", "Q1 2026 Sales Summary"])
    ws2.append(["Generated", "2026-03-18"])

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name

    os.unlink(f.name)


def test_parse_workbook(sample_xlsx):
    sheets = parse_workbook(sample_xlsx)
    assert len(sheets) == 2
    assert sheets[0].name == "Sales"
    assert sheets[0].row_count == 4
    assert sheets[0].col_count == 4
    assert sheets[1].name == "Metadata"


def test_read_sheet_data(sample_xlsx):
    data = read_sheet_data(sample_xlsx, "Sales")
    assert len(data) == 4
    assert data[0] == ["Product", "Region", "Revenue", "Date"]
    assert data[1][0] == "Widget A"


def test_get_sheet_preview(sample_xlsx):
    preview = get_sheet_preview(sample_xlsx, "Sales")
    assert preview["sheet_name"] == "Sales"
    assert len(preview["headers"]) == 4
    assert preview["headers"][0] == "Product"
    assert len(preview["rows"]) == 3
