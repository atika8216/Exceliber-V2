"""Tests for lib.excel.encoder: classify_row, encode_sheet_compressed, anchors."""

import os
import tempfile

import openpyxl
import pytest

from lib.excel.encoder import (
    aggregate_column_types,
    build_inverse_index,
    classify_row,
    encode_sheet_compressed,
    encode_sheet_sampled,
    find_structural_anchors,
)


def _empty_info(**kwargs) -> dict:
    d = {"number_format": "General"}
    d.update(kwargs)
    return d


def test_classify_row_empty():
    row = [(None, {}), ("", {}), (None, {})]
    assert classify_row(1, row, 10, 3) == "EMPTY"


def test_classify_row_title_via_merge():
    row = [("Big Title", _empty_info(bold=True, merge_range="A1:E1"))]
    assert classify_row(1, row, 10, 5) == "TITLE"


def test_classify_row_title_via_font_size():
    row = [("Report", _empty_info(size=18))]
    assert classify_row(1, row, 10, 1) == "TITLE"


def test_classify_row_header():
    row = [
        ("Name", _empty_info(bold=True, border=True)),
        ("Amount", _empty_info(bold=True, border=True)),
    ]
    assert classify_row(2, row, 10, 2) == "HDR"


def test_classify_row_data():
    row = [("Alice", {}), (42, {})]
    assert classify_row(3, row, 10, 2) == "DATA"


def test_find_structural_anchors_includes_hdr_first_last_data():
    grid = [
        [("H1", _empty_info(bold=True, border=True)), ("H2", _empty_info(bold=True, border=True))],
    ]
    for _ in range(54):
        grid.append([("x", {}), ("y", {})])
    row_types = ["HDR"] + ["DATA"] * 54
    anchors = find_structural_anchors(grid, row_types)
    assert 0 in anchors
    assert 1 in anchors
    assert 54 in anchors
    assert 49 in anchors


def test_find_structural_anchors_pattern_transition():
    grid = [
        [("Name", _empty_info(bold=True, border=True)), ("Amt", _empty_info(bold=True, border=True))],
        [("John", {}), ("hello", {})],
        [("Jane", {}), (42, _empty_info(number_format="0"))],
    ]
    row_types = ["HDR", "DATA", "DATA"]
    anchors = set(find_structural_anchors(grid, row_types))
    assert 0 in anchors
    assert 1 in anchors
    assert 2 in anchors


def test_build_inverse_index_repeated_values():
    grid = [
        [("Status", _empty_info(bold=True, border=True)), ("Cur", _empty_info(bold=True, border=True))],
    ]
    row_types = ["HDR"]
    for _ in range(10):
        grid.append([("ok", {}), ("USD", {})])
        row_types.append("DATA")
    anchor_rows = {0, 1, 9}
    inv = build_inverse_index(grid, 2, anchor_rows, row_types)
    assert 1 in inv
    assert "USD" in inv[1]
    ranges = inv[1]["USD"]
    joined = " ".join(ranges)
    assert "B" in joined


def test_aggregate_column_types_text_and_number():
    grid = [
        [("N", _empty_info(bold=True, border=True)), ("Amt", _empty_info(bold=True, border=True))],
        [("Alice", {}), (10.5, {})],
        [("Bob", {}), (20.0, {})],
    ]
    row_types = ["HDR", "DATA", "DATA"]
    headers = ["N", "Amt"]
    line = aggregate_column_types(grid, headers, data_start=2, row_types=row_types)
    assert line.startswith("COLS:")
    assert "text(" in line
    assert "number(" in line


def test_encode_sheet_compressed_sections(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.merge_cells("A1:E1")
    ws["A1"] = "Sales Report Q4 2024"
    ws["A1"].font = openpyxl.styles.Font(bold=True, size=16)
    ws.append([])
    ws.append(["Name", "Currency", "Date", "Amount", "Status"])
    for row in ws[3]:
        row.font = openpyxl.styles.Font(bold=True)
        row.border = openpyxl.styles.Border(
            left=openpyxl.styles.Side(style="thin"),
            right=openpyxl.styles.Side(style="thin"),
            top=openpyxl.styles.Side(style="thin"),
            bottom=openpyxl.styles.Side(style="thin"),
        )
    for i in range(20):
        ws.append(["Name", "USD", "2024-01-15", 100 + i, "Active"])
    path = tmp_path / "t.xlsx"
    wb.save(path)

    out = encode_sheet_compressed(str(path), "Report")
    assert "[SHEET: Report" in out
    assert "| COMPRESSED]" in out
    assert "# STRUCTURE" in out
    assert "# HINTS" in out


def test_encode_sheet_sampled_runs(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bulk"
    ws.append(["ID", "Currency", "Status", "Amount"])
    for row in ws[1]:
        row.font = openpyxl.styles.Font(bold=True)
        row.border = openpyxl.styles.Border(bottom=openpyxl.styles.Side(style="thin"))
    for i in range(100):
        ws.append([i + 1, "USD", "Active", float(i)])
    path = tmp_path / "bulk.xlsx"
    wb.save(path)

    out = encode_sheet_sampled(str(path), "Bulk", dense_rows=30, sample_interval=10)
    assert "SHEET: Bulk" in out
    assert "SAMPLED:" in out
