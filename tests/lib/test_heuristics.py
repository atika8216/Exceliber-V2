"""Tests for lib.detection.heuristics."""

import pytest

from lib.detection.heuristics import (
    border_components_bboxes,
    build_light_grid,
    color_break_rows,
    column_types_consistent,
    contiguous_row_runs,
    detect_header_row,
    formatting_confidence,
    hierarchical_header_pattern,
    region_color_consistent,
    row_has_any_value,
    row_has_header_signal,
    section_header_rows,
    split_into_regions,
)


def test_build_light_grid():
    features = [
        {"row": 1, "col": 1, "cell_value": "A"},
        {"row": 1, "col": 2, "cell_value": "B"},
        {"row": 2, "col": 1, "cell_value": "C"},
    ]
    grid, max_r, max_c = build_light_grid(features)
    assert max_r == 2
    assert max_c == 2
    assert grid[(1, 1)]["cell_value"] == "A"


def test_build_light_grid_empty():
    grid, mr, mc = build_light_grid([])
    assert grid == {}
    assert mr == 0


def test_border_components_bboxes_single():
    grid = {
        (1, 1): {"has_border": True},
        (1, 2): {"has_border": True},
        (2, 1): {"has_border": True},
        (2, 2): {"has_border": True},
    }
    bboxes = border_components_bboxes(grid)
    assert len(bboxes) == 1
    assert bboxes[0] == (1, 2, 1, 2)


def test_border_components_bboxes_disconnected():
    grid = {
        (1, 1): {"has_border": True},
        (5, 5): {"has_border": True},
    }
    bboxes = border_components_bboxes(grid)
    assert len(bboxes) == 2


def test_section_header_rows_finds_bold_merged():
    grid = {
        (1, 1): {"cell_value": "Title", "font_bold": True, "merge_range": "A1:D1"},
        (1, 2): {"cell_value": None},
        (2, 1): {"cell_value": "Data", "font_bold": False},
    }
    result = section_header_rows(grid, 1, 2, 1, 2)
    assert 1 in result
    assert 2 not in result


def test_color_break_rows_detects_change():
    grid = {
        (1, 1): {"bg_color_rgb": "#ff0000"},
        (2, 1): {"bg_color_rgb": "#00ff00"},
        (3, 1): {"bg_color_rgb": "#00ff00"},
    }
    breaks = color_break_rows(grid, 1, 3, 1, 1)
    assert 2 in breaks
    assert 3 not in breaks


def test_row_has_header_signal():
    grid = {
        (1, 1): {"cell_value": "Name", "font_bold": True, "has_border": True},
        (1, 2): {"cell_value": "Age", "font_bold": True, "has_border": True},
    }
    assert row_has_header_signal(grid, 1, 1, 2) is True


def test_row_has_header_signal_no_bold():
    grid = {
        (1, 1): {"cell_value": "Name", "font_bold": False, "has_border": True},
        (1, 2): {"cell_value": "Age", "font_bold": False, "has_border": True},
    }
    assert row_has_header_signal(grid, 1, 1, 2) is False


def test_region_color_consistent_uniform():
    grid = {
        (1, 1): {"bg_color_rgb": "#aaa"},
        (1, 2): {"bg_color_rgb": "#aaa"},
        (2, 1): {"bg_color_rgb": "#aaa"},
    }
    assert region_color_consistent(grid, 1, 2, 1, 2) is True


def test_region_color_consistent_mixed():
    grid = {
        (1, 1): {"bg_color_rgb": "#aaa"},
        (1, 2): {"bg_color_rgb": "#bbb"},
        (2, 1): {"bg_color_rgb": "#ccc"},
        (2, 2): {"bg_color_rgb": "#ddd"},
    }
    assert region_color_consistent(grid, 1, 2, 1, 2) is False


def test_column_types_consistent_uniform():
    grid = {
        (2, 1): {"data_type": "text"},
        (3, 1): {"data_type": "text"},
        (2, 2): {"data_type": "number"},
        (3, 2): {"data_type": "number"},
    }
    assert column_types_consistent(grid, [2, 3], 1, 2) is True


def test_column_types_consistent_mixed():
    grid = {
        (2, 1): {"data_type": "text"},
        (3, 1): {"data_type": "number"},
        (4, 1): {"data_type": "date"},
    }
    assert column_types_consistent(grid, [2, 3, 4], 1, 1) is False


def test_contiguous_row_runs():
    assert contiguous_row_runs([1, 2, 3, 7, 8, 10]) == [(1, 3), (7, 8), (10, 10)]
    assert contiguous_row_runs([]) == []
    assert contiguous_row_runs([5]) == [(5, 5)]


def test_row_has_any_value():
    assert row_has_any_value([None, "", "  "]) is False
    assert row_has_any_value([None, "hello"]) is True


def test_split_into_regions_single_block():
    raw_rows = [
        ["A", "B", "C"],
        ["1", "2", "3"],
        [None, None, None],
        ["X", "Y", "Z"],
    ]
    regions = split_into_regions(raw_rows, 0, 3)
    assert len(regions) == 2


def test_detect_header_row():
    raw_rows = [
        [None, None],
        ["Name", "Amount"],
        ["Alice", 10],
    ]
    assert detect_header_row(raw_rows, 0, 2, 0, 1) == 1


def test_formatting_confidence_ranges():
    grid = {
        (1, 1): {"cell_value": "Name", "font_bold": True, "has_border": True, "data_type": "text"},
        (1, 2): {"cell_value": "Amt", "font_bold": True, "has_border": True, "data_type": "text"},
        (2, 1): {"cell_value": "A", "data_type": "text"},
        (2, 2): {"cell_value": "10", "data_type": "number"},
        (3, 1): {"cell_value": "B", "data_type": "text"},
        (3, 2): {"cell_value": "20", "data_type": "number"},
        (4, 1): {"cell_value": "C", "data_type": "text"},
        (4, 2): {"cell_value": "30", "data_type": "number"},
    }
    conf = formatting_confidence(grid, 1, 4, 1, 2, 1, 2, False, set())
    assert 0.0 <= conf <= 1.0
    assert conf >= 0.5
