"""Tests for sheet HTML/image rendering and vision merge helpers."""

import os
import tempfile

import pytest
import openpyxl
from openpyxl.styles import Font, PatternFill

from server.services.sheet_renderer import (
    merge_detection_results,
    render_sheet_to_html,
    render_sheet_to_image,
    should_use_vision,
)


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

try:
    from PIL import Image  # noqa: F401
    _HAS_PILLOW = True
except ImportError:
    _HAS_PILLOW = False

needs_pillow = pytest.mark.skipif(not _HAS_PILLOW, reason="Pillow not installed")


@pytest.fixture
def sample_xlsx_path():
    """Temporary workbook with two sheets."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["Product", "Region", "Revenue"])
    ws.append(["A", "N", 100])
    ws.append(["B", "S", 200])

    ws2 = wb.create_sheet("Meta")
    ws2.append(["k", "v"])

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    yield path
    os.unlink(path)


@needs_pillow
def test_render_sheet_to_image_produces_png(sample_xlsx_path):
    out = render_sheet_to_image(sample_xlsx_path, "Data", max_rows=80, max_cols=30)
    assert out is not None
    assert out.startswith(PNG_MAGIC)


@needs_pillow
def test_render_sheet_to_image_empty_workbook_cell():
    """Single empty cell still has dimensions in openpyxl; expect valid minimal PNG."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Emptyish"
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    try:
        out = render_sheet_to_image(path, "Emptyish", max_rows=80, max_cols=30)
        assert out is not None
        assert out.startswith(PNG_MAGIC)
    finally:
        os.unlink(path)


def test_render_sheet_to_image_invalid_path_returns_none():
    assert render_sheet_to_image("/nonexistent/path/file.xlsx", "Sheet1") is None


@needs_pillow
def test_render_sheet_to_image_respects_max_rows_and_cols():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Big"
    for i in range(50):
        ws.append([f"c{j}" for j in range(40)])
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    try:
        full = render_sheet_to_image(path, "Big", max_rows=80, max_cols=30)
        limited = render_sheet_to_image(path, "Big", max_rows=5, max_cols=3)
        assert full is not None and limited is not None
        assert len(limited) < len(full)
    finally:
        os.unlink(path)


@needs_pillow
def test_render_sheet_to_image_merged_cells_no_crash():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Merged"
    ws["A1"] = "Title across"
    ws.merge_cells("A1:D1")
    ws["A2"] = "x"
    ws["B2"] = "y"
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    try:
        out = render_sheet_to_image(path, "Merged", max_rows=20, max_cols=10)
        assert out is not None
        assert out.startswith(PNG_MAGIC)
    finally:
        os.unlink(path)


@needs_pillow
def test_render_sheet_to_image_bold_differs_from_normal():
    wb = openpyxl.Workbook()

    ws_b = wb.active
    ws_b.title = "Bold"
    ws_b["A1"] = "Hello"
    ws_b["A1"].font = Font(bold=True)

    ws_n = wb.create_sheet("Norm")
    ws_n["A1"] = "Hello"
    ws_n["A1"].font = Font(bold=False)

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    try:
        img_b = render_sheet_to_image(path, "Bold", max_rows=5, max_cols=5)
        img_n = render_sheet_to_image(path, "Norm", max_rows=5, max_cols=5)
        assert img_b is not None and img_n is not None
        assert img_b != img_n
    finally:
        os.unlink(path)


@needs_pillow
def test_render_sheet_to_image_fill_background():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Fill"
    ws["A1"] = "x"
    ws["A1"].fill = PatternFill(fill_type="solid", start_color="FFFF00", end_color="FFFF00")
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    wb.save(path)
    wb.close()
    try:
        out = render_sheet_to_image(path, "Fill", max_rows=5, max_cols=5)
        assert out is not None
        assert out.startswith(PNG_MAGIC)
    finally:
        os.unlink(path)


def test_render_sheet_to_html_regression(sample_xlsx_path):
    html = render_sheet_to_html(sample_xlsx_path, "Data", max_rows=80, max_cols=30)
    assert "<table" in html
    assert "Product" in html


def test_should_use_vision_regression():
    assert should_use_vision(merged_count=3, colored_count=0, text_tables=[], text_confidence=0.9) is True
    assert should_use_vision(merged_count=0, colored_count=0, text_tables=[], text_confidence=0.9) is False


def test_merge_detection_results_regression():
    text_tables = [{"location": "A1:B2", "confidence": 0.5, "region_id": "t1"}]
    vision_tables = [{"location": "A1:B2", "confidence": 0.9, "region_id": "v1"}]
    merged = merge_detection_results(text_tables, vision_tables, overlap_threshold=0.3)
    assert len(merged) >= 1
    assert any(m.get("source") == "text+vision" for m in merged)
