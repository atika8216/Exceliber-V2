"""Tests for the table detection engine."""

import os
import tempfile

import openpyxl
import pytest

from server.services.table_detector import detect_tables, _detect_heuristic


@pytest.fixture
def multi_table_xlsx():
    """Create an Excel file with multiple data regions."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Complex"

    ws.append(["Sales Report Q1 2026"])
    ws.append([])
    ws.append(["Product", "Units", "Revenue"])
    ws.append(["Widget A", 100, 1500])
    ws.append(["Widget B", 200, 2300])
    ws.append([])
    ws.append([])
    ws.append(["Region Summary"])
    ws.append(["Region", "Total"])
    ws.append(["North", 5000])
    ws.append(["South", 3000])

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name

    os.unlink(f.name)


def test_heuristic_detection(multi_table_xlsx):
    tables = _detect_heuristic(multi_table_xlsx, "Complex")
    assert len(tables) >= 1
    assert tables[0].sheet_name == "Complex"
    assert any(t.row_count > 0 for t in tables), "at least one table should have data rows"


def test_detect_tables_fallback(multi_table_xlsx):
    tables = detect_tables(multi_table_xlsx, "Complex")
    assert len(tables) >= 1
    for table in tables:
        assert table.region_id
        assert table.sheet_name == "Complex"
