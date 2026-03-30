"""Tests for SheetCompressor encoding (structural anchors, inverse index, column types)."""

import os
import tempfile

import openpyxl
import pytest

from server.services.sheet_encoder import (
    _aggregate_column_types,
    _build_inverse_index,
    _find_structural_anchors,
    encode_sheet_compressed,
    encode_sheet_sampled,
)


def _empty_info(**kwargs) -> dict:
    d = {"number_format": "General"}
    d.update(kwargs)
    return d


def test_find_structural_anchors_headers_first_last_data_and_sampling():
    """Anchors include HDR, first/last DATA, and every 50th DATA row."""
    grid: list[list[tuple[object, dict]]] = [
        [("H1", _empty_info(bold=True, border=True)), ("H2", _empty_info(bold=True, border=True))],
    ]
    for _ in range(54):
        grid.append([("x", {}), ("y", {})])
    row_types = ["HDR"] + ["DATA"] * 54
    anchors = _find_structural_anchors(grid, row_types)
    assert 0 in anchors  # HDR
    assert 1 in anchors  # first DATA
    assert 54 in anchors  # last DATA (END)
    assert 49 in anchors  # row 50 -> index 49


def test_find_structural_anchors_pattern_transition():
    """DATA row with different value kinds from previous DATA row becomes anchor (both sides)."""
    grid = [
        [("Name", _empty_info(bold=True, border=True)), ("Amt", _empty_info(bold=True, border=True))],
        [("John", {}), ("hello", {})],
        [("Jane", {}), (42, _empty_info(number_format="0"))],
    ]
    row_types = ["HDR", "DATA", "DATA"]
    anchors = set(_find_structural_anchors(grid, row_types))
    assert 0 in anchors
    assert 1 in anchors
    assert 2 in anchors


def test_find_structural_anchors_title_and_empty():
    grid = [
        [("Big Title", _empty_info(bold=True, merge_range="A1:C1")) for _ in range(3)],
        [(None, {}), (None, {})],
        [("ColA", _empty_info(bold=True, border=True)), ("ColB", _empty_info(bold=True, border=True))],
        [("v", {}), ("w", {})],
    ]
    row_types = ["TITLE", "EMPTY", "HDR", "DATA"]
    anchors = set(_find_structural_anchors(grid, row_types))
    assert 0 in anchors and 1 in anchors and 2 in anchors and 3 in anchors


def test_build_inverse_index_repeated_values_to_ranges():
    """Values appearing 3+ times in non-anchor DATA rows get address ranges."""
    grid: list[list[tuple[object, dict]]] = []
    row_types: list[str] = []
    grid.append(
        [
            ("Status", _empty_info(bold=True, border=True)),
            ("Cur", _empty_info(bold=True, border=True)),
        ]
    )
    row_types.append("HDR")
    for _i in range(10):
        grid.append([("ok", {}), ("USD", {})])
        row_types.append("DATA")
    anchor_rows = {0, 1, 9}
    inv = _build_inverse_index(grid, 2, anchor_rows, row_types)
    assert 1 in inv
    assert "USD" in inv[1]
    ranges = inv[1]["USD"]
    joined = " ".join(ranges)
    assert "B" in joined
    assert len(ranges) >= 1


def test_aggregate_column_types_text_number_date():
    grid = [
        [("N", _empty_info(bold=True, border=True)), ("Amt", _empty_info(bold=True, border=True))],
        [("Alice", {}), (10.5, {})],
        [("Bob", {}), (20.0, {})],
    ]
    row_types = ["HDR", "DATA", "DATA"]
    headers = ["N", "Amt"]
    line = _aggregate_column_types(grid, headers, data_start=2, row_types=row_types)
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

    out = encode_sheet_compressed(str(path), "Report", cell_features=None, max_rows=500, max_cols=60)
    assert "[SHEET: Report" in out
    assert "| COMPRESSED]" in out
    assert "# STRUCTURE" in out
    assert "# COLUMN_TYPES" in out
    assert "COLS:" in out
    assert "# INVERSE_INDEX" in out
    assert "# HINTS" in out
    assert "EMPTY_ROWS:" in out


def test_compressed_smaller_than_sampled_encoding_on_same_input(tmp_path):
    """encode_sheet() collapses long DATA blocks (few lines); sampled encoding covers many rows (~4K)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bulk"
    ws.append(["ID", "Currency", "Status", "Amount"])
    for row in ws[1]:
        row.font = openpyxl.styles.Font(bold=True)
        row.border = openpyxl.styles.Border(
            bottom=openpyxl.styles.Side(style="thin"),
        )
    for i in range(400):
        ws.append([i + 1, "USD", "Active", float(i)])

    path = tmp_path / "bulk.xlsx"
    wb.save(path)

    sampled = encode_sheet_sampled(
        str(path), "Bulk", dense_rows=30, sample_interval=10, max_cols=60, cell_features=None
    )
    compressed = encode_sheet_compressed(str(path), "Bulk", cell_features=None, max_rows=500, max_cols=60)
    assert len(compressed) < len(sampled) * 0.5
    assert len(compressed) < 2000


@pytest.mark.parametrize(
    "sample_dir",
    [
        os.path.join(os.path.dirname(__file__), "..", "testing_file"),
        os.path.join(os.path.dirname(__file__), ".."),
    ],
)
def test_optional_project_xlsx_sample(sample_dir):
    """If a sample .xlsx exists under testing_file or project root, compressed encoding runs."""
    if not os.path.isdir(sample_dir):
        pytest.skip("no sample dir")
    xlsx_files = [f for f in os.listdir(sample_dir) if f.endswith(".xlsx")]
    if not xlsx_files:
        pytest.skip("no .xlsx in testing_file")
    path = os.path.join(sample_dir, xlsx_files[0])
    wb = openpyxl.load_workbook(path, read_only=True)
    name = wb.sheetnames[0]
    wb.close()
    out = encode_sheet_compressed(path, name, cell_features=None, max_rows=200, max_cols=40)
    assert "# STRUCTURE" in out
    assert "# INVERSE_INDEX" in out
