"""Tests for lib.excel.renderer."""

import pytest

from lib.excel.renderer import (
    merge_detection_results,
    render_sheet_to_html,
    should_use_vision,
)


def test_render_sheet_to_html(simple_xlsx_path):
    html = render_sheet_to_html(simple_xlsx_path, "Sales", max_rows=10, max_cols=5)
    assert "<table" in html
    assert "Product" in html
    assert "Widget" in html


def test_render_empty_sheet(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Empty"
    path = tmp_path / "empty.xlsx"
    wb.save(path)
    html = render_sheet_to_html(str(path), "Empty")
    assert "<table" in html


def test_should_use_vision_merges():
    assert should_use_vision(merged_count=5, colored_count=0, text_tables=[], text_confidence=0.8) is True


def test_should_use_vision_low_confidence():
    assert should_use_vision(merged_count=0, colored_count=0, text_tables=[], text_confidence=0.3) is True


def test_should_use_vision_simple():
    assert should_use_vision(merged_count=0, colored_count=0, text_tables=[{}], text_confidence=0.9) is False


def test_merge_detection_results_text_only():
    text = [{"region_id": "t1", "location": "A1:D10", "confidence": 0.8}]
    merged = merge_detection_results(text, [])
    assert len(merged) == 1
    assert merged[0]["source"] == "text"


def test_merge_detection_results_combined():
    text = [{"region_id": "t1", "location": "A1:D10", "confidence": 0.8}]
    vision = [{"region_id": "v1", "location": "A1:D10", "confidence": 0.7}]
    merged = merge_detection_results(text, vision)
    assert len(merged) == 1
    assert merged[0]["source"] == "text+vision"
