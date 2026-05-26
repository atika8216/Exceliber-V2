"""Tests for lib.detection.complexity."""

import pytest

from lib.detection.complexity import (
    COMPLEX_MERGE_COUNT,
    COMPLEX_TABLE_COUNT,
    MULTI_TABLE_INDICATOR_GAP_COUNT,
    SIMPLE_MAX_ROWS,
    TRIVIAL_MAX_COLS,
    TRIVIAL_MAX_ROWS,
    extract_complexity_signals,
    score_sheet_complexity,
)


def test_trivial_sheet():
    score = score_sheet_complexity("S1", 10, 5, [])
    assert score == 0.0


def test_simple_sheet():
    score = score_sheet_complexity("S1", 50, 8, [{}])
    assert 0.0 < score < 0.5


def test_complex_sheet():
    tables = [{}, {}, {}]
    score = score_sheet_complexity(
        "S1", 600, 20, tables,
        merge_count=10, max_merge_span=6,
        empty_row_gap_count=3, multi_row_header=True,
    )
    assert score >= 0.7


def test_score_clamped_to_1():
    tables = [{}, {}, {}, {}]
    score = score_sheet_complexity(
        "S1", 1000, 50, tables,
        merge_count=20, max_merge_span=10,
        empty_row_gap_count=5, multi_row_header=True,
    )
    assert score <= 1.0


def test_score_never_negative():
    score = score_sheet_complexity("S1", 0, 0, [])
    assert score >= 0.0


def test_extract_complexity_signals_no_features():
    signals = extract_complexity_signals("S1", 10, 5, [])
    assert signals["merge_count"] == 0
    assert signals["max_merge_span"] == 0
    assert signals["empty_row_gap_count"] == 0
    assert signals["multi_row_header"] is False


def test_extract_complexity_signals_with_merges():
    features = [
        {"row": 1, "col": 1, "cell_value": "Title", "merge_range": "A1:D1"},
        {"row": 1, "col": 2, "cell_value": None, "merge_range": "A1:D1"},
        {"row": 2, "col": 1, "cell_value": "Data"},
    ]
    signals = extract_complexity_signals("S1", 10, 5, [], light_features=features)
    assert signals["merge_count"] == 1
    assert signals["max_merge_span"] == 4


def test_extract_complexity_signals_empty_row_gaps():
    features = [
        {"row": 1, "col": 1, "cell_value": "A"},
        {"row": 3, "col": 1, "cell_value": "B"},
        {"row": 5, "col": 1, "cell_value": "C"},
    ]
    signals = extract_complexity_signals("S1", 5, 1, [], light_features=features)
    assert signals["empty_row_gap_count"] == 2


def test_extract_complexity_signals_multi_row_header():
    tables = [{"header_row_index": 3, "location": "A1:D10"}]
    signals = extract_complexity_signals("S1", 10, 4, tables)
    assert signals["multi_row_header"] is True
