"""Tests for formatting-aware table detection and lightweight cell features."""

import os
import tempfile

import openpyxl
import pytest
from openpyxl.styles import Border, Font, Side

from server.services.cell_features import extract_cell_features, extract_cell_features_light
from server.services.table_detector import (
    _detect_formatting_aware,
    _detect_heuristic,
    detect_tables,
)


def _thin_border() -> Border:
    t = Side(style="thin")
    return Border(left=t, right=t, top=t, bottom=t)


@pytest.fixture
def bordered_table_xlsx():
    """Workbook with a fully bordered data table (header + 2+ data rows)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    b = _thin_border()
    bold = Font(bold=True)
    header = ["Name", "Qty", "Price", "Total"]
    body = [
        ["a", 10, 1.5, 15],
        ["b", 20, 2.0, 40],
        ["c", 5, 3.0, 15],
        ["d", 1, 1.0, 1],
    ]
    for c, h in enumerate(header, start=1):
        cell = ws.cell(row=1, column=c)
        cell.border = b
        cell.font = bold
        cell.value = h
    for r, row_vals in enumerate(body, start=2):
        for c, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r, column=c)
            cell.border = b
            cell.value = val
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def section_header_xlsx():
    """Section title row (merged + bold) above a bordered sub-table."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Mixed"
    b = _thin_border()
    ws.merge_cells("A1:D1")
    t = ws["A1"]
    t.value = "Quarterly Summary"
    t.font = Font(bold=True)
    for c in range(1, 5):
        ws.cell(row=2, column=c).border = b
        ws.cell(row=3, column=c).border = b
        ws.cell(row=4, column=c).border = b
    ws["A2"].value = "Item"
    ws["B2"].value = "A"
    ws["C2"].value = "B"
    ws["D2"].value = "C"
    for cell in ws[2]:
        cell.font = Font(bold=True)
    ws["A3"], ws["B3"], ws["C3"], ws["D3"] = "x", 1, 2, 3
    ws["A4"], ws["B4"], ws["C4"], ws["D4"] = "y", 4, 5, 6
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        path = f.name
    yield path
    os.unlink(path)


@pytest.fixture
def weak_format_xlsx():
    """Sparse borders: only two cells marked — formatting-aware should yield nothing useful."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Weak"
    t = Side(style="thin")
    ws["A1"].border = Border(left=t, right=t, top=t, bottom=t)
    ws["A1"].value = "only"
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        path = f.name
    yield path
    os.unlink(path)


def test_extract_cell_features_light_subset_keys(bordered_table_xlsx):
    light = extract_cell_features_light(bordered_table_xlsx, "Data", max_rows=10, max_cols=10)
    assert light, "expected light features"
    first = light[0]
    allowed = {
        "row",
        "col",
        "font_bold",
        "has_border",
        "is_merged_cell",
        "merge_range",
        "bg_color_rgb",
        "cell_value",
        "data_type",
    }
    assert set(first.keys()) == allowed
    assert "font_size" not in first
    assert "font_italic" not in first
    full = extract_cell_features(bordered_table_xlsx, "Data", max_rows=10, max_cols=10)
    assert full
    assert "font_size" in full[0]
    assert len(first.keys()) < len(full[0].keys())


def test_detect_formatting_aware_bordered_region(bordered_table_xlsx):
    light = extract_cell_features_light(bordered_table_xlsx, "Data")
    tables = _detect_formatting_aware(bordered_table_xlsx, "Data", light)
    assert len(tables) >= 1
    t0 = tables[0]
    assert t0.detection_method == "formatting-aware"
    assert t0.confidence >= 0.3
    assert t0.row_count >= 2
    assert t0.preview_rows


def test_section_header_excluded_from_table_body(section_header_xlsx):
    light = extract_cell_features_light(section_header_xlsx, "Mixed")
    tables = _detect_formatting_aware(section_header_xlsx, "Mixed", light)
    assert tables
    loc = tables[0].location
    assert "A1" not in loc.split(":")[0], "section title row should not start data range"
    assert tables[0].header_row_index is not None
    headers = list(tables[0].preview_rows[0].keys())
    assert "Item" in str(headers) or "A" in str(headers)


def test_confidence_higher_for_structured_vs_weak(bordered_table_xlsx, weak_format_xlsx):
    light_good = extract_cell_features_light(bordered_table_xlsx, "Data")
    good = _detect_formatting_aware(bordered_table_xlsx, "Data", light_good)
    light_weak = extract_cell_features_light(weak_format_xlsx, "Weak")
    weak = _detect_formatting_aware(weak_format_xlsx, "Weak", light_weak)
    assert good
    assert good[0].confidence >= 0.5
    if weak:
        assert good[0].confidence >= weak[0].confidence
    else:
        assert good[0].confidence > 0.3


def test_detect_tables_chain_skips_gridgulp_uses_formatting(monkeypatch, bordered_table_xlsx):
    monkeypatch.setattr(
        "server.services.table_detector._detect_with_gridgulp",
        lambda *args, **kwargs: [],
    )
    tables = detect_tables(bordered_table_xlsx, "Data")
    assert tables
    assert tables[0].detection_method == "formatting-aware"


def test_detect_tables_falls_through_to_heuristic(monkeypatch, weak_format_xlsx):
    monkeypatch.setattr(
        "server.services.table_detector._detect_with_gridgulp",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(
        "server.services.table_detector._detect_formatting_aware",
        lambda *args, **kwargs: [],
    )
    tables = detect_tables(weak_format_xlsx, "Weak")
    assert tables
    assert tables[0].detection_method == "heuristic"


def test_testing_file_optional_xlsx_smoke():
    """If an .xlsx exists under testing_file/, light extraction does not crash."""
    import pathlib

    base = pathlib.Path(__file__).resolve().parents[1] / "testing_file"
    if not base.is_dir():
        return
    xlsx_files = list(base.rglob("*.xlsx"))
    if not xlsx_files:
        return
    path = str(xlsx_files[0])
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = wb.sheetnames[0]
    wb.close()
    feats = extract_cell_features_light(path, sheet, max_rows=30, max_cols=20)
    assert isinstance(feats, list)


def test_detect_formatting_aware_empty_light_features():
    assert _detect_formatting_aware("dummy.xlsx", "S", []) == []


def test_heuristic_fallback_still_works():
    """Heuristic detector still returns tables for simple unbordered grids."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plain"
    ws.append(["A", "B"])
    ws.append([1, 2])
    ws.append([3, 4])
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        path = f.name
    try:
        tables = _detect_heuristic(path, "Plain")
        assert len(tables) >= 1
    finally:
        os.unlink(path)
