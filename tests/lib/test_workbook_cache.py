"""Tests for lib.excel.workbook_cache."""

import pytest

from lib.excel.workbook_cache import WorkbookCache


def test_context_manager(simple_xlsx_path):
    with WorkbookCache(simple_xlsx_path) as cache:
        names = cache.get_sheet_names()
        assert "Sales" in names
        assert "Metadata" in names


def test_get_values_grid(simple_xlsx_path):
    with WorkbookCache(simple_xlsx_path) as cache:
        grid = cache.get_values_grid("Sales", 1, 3, 1, 3)
        assert len(grid) == 3
        assert grid[0][0] == "Product"


def test_get_values_grid_cached(simple_xlsx_path):
    with WorkbookCache(simple_xlsx_path) as cache:
        g1 = cache.get_values_grid("Sales", 1, 3, 1, 3)
        g2 = cache.get_values_grid("Sales", 1, 3, 1, 3)
        assert g1 == g2
        g1[0][0] = "CHANGED"
        g3 = cache.get_values_grid("Sales", 1, 3, 1, 3)
        assert g3[0][0] == "Product"


def test_get_merged_map(merged_xlsx_path):
    with WorkbookCache(merged_xlsx_path) as cache:
        mm = cache.get_merged_map("Sheet")
        assert len(mm) > 0
        assert (1, 1) in mm


def test_get_sheet(simple_xlsx_path):
    with WorkbookCache(simple_xlsx_path) as cache:
        ws = cache.get_sheet("Sales")
        assert ws.max_row >= 3
