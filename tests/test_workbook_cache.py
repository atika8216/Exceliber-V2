"""Tests for WorkbookCache and parse_workbook integration."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import openpyxl
import pytest

from server.services.excel_parser import parse_workbook
from server.services.workbook_cache import WorkbookCache

WORKSPACE = Path(__file__).resolve().parent.parent
TESTING_DIR = WORKSPACE / "testing_file"


@pytest.fixture
def sample_xlsx_path() -> str:
    """Minimal workbook with merged cells for cache tests."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws["A1"] = "h1"
    ws["B1"] = "h2"
    ws["A2"] = 1
    ws["B2"] = 2
    ws.merge_cells("A3:B3")
    ws["A3"] = "merged title"

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    yield path
    os.unlink(path)


def test_open_close_lifecycle(sample_xlsx_path: str) -> None:
    cache = WorkbookCache(sample_xlsx_path)
    cache.open()
    assert cache.get_workbook() is not None
    assert cache.get_sheet_names() == ["Data"]
    cache.close()
    cache.open()
    assert cache.get_sheet("Data").title == "Data"
    cache.close()


def test_get_sheet_returns_worksheet(sample_xlsx_path: str) -> None:
    cache = WorkbookCache(sample_xlsx_path)
    cache.open()
    ws = cache.get_sheet("Data")
    assert ws["A1"].value == "h1"
    cache.close()


def test_get_values_grid(sample_xlsx_path: str) -> None:
    cache = WorkbookCache(sample_xlsx_path)
    grid = cache.get_values_grid("Data", 1, 2, 1, 2)
    assert grid == [["h1", "h2"], [1, 2]]
    grid2 = cache.get_values_grid("Data", 1, 2, 1, 2)
    assert grid2 == grid
    cache.close()


def test_get_merged_map(sample_xlsx_path: str) -> None:
    cache = WorkbookCache(sample_xlsx_path)
    m = cache.get_merged_map("Data")
    assert m[(3, 1)] == "A3:B3"
    assert m[(3, 2)] == "A3:B3"
    cache.close()


def test_context_manager(sample_xlsx_path: str) -> None:
    with WorkbookCache(sample_xlsx_path) as cache:
        assert cache.get_sheet_names() == ["Data"]
        assert cache.get_values_grid("Data", 1, 1, 1, 1) == [["h1"]]


def test_parse_workbook_with_wb_cache(sample_xlsx_path: str) -> None:
    with WorkbookCache(sample_xlsx_path) as cache:
        sheets = parse_workbook(sample_xlsx_path, wb_cache=cache)
    assert len(sheets) == 1
    assert sheets[0].name == "Data"
    assert sheets[0].row_count >= 1


def test_optional_testing_file_xlsx() -> None:
    """If testing_file contains an .xlsx, WorkbookCache can open it."""
    paths = sorted(TESTING_DIR.glob("*.xlsx")) if TESTING_DIR.is_dir() else []
    if not paths:
        pytest.skip("No .xlsx under testing_file/")
    path = str(paths[0])
    with WorkbookCache(path) as cache:
        names = cache.get_sheet_names()
        assert len(names) >= 1
        _ = cache.get_sheet(names[0])
