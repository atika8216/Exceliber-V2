from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font

from lib.excel.cell_features import (
    extract_cell_features_v2,
    sample_rows,
    infer_data_type,
    number_format_category,
    is_date_like,
    is_percentage,
    is_currency,
    has_special_chars,
)


def test_sample_rows_small():
    result = sample_rows(10, budget=200)
    assert result == list(range(1, 11))


def test_sample_rows_large():
    result = sample_rows(1000, budget=50)
    assert len(result) <= 50
    assert all(1 <= r <= 1000 for r in result)


def test_infer_data_type_number():
    assert infer_data_type(42, None) == "number"


def test_infer_data_type_date():
    assert infer_data_type(datetime(2024, 1, 1), None) == "date"


def test_infer_data_type_empty():
    assert infer_data_type(None, None) == "empty"


def test_infer_data_type_text():
    assert infer_data_type("hello", None) == "text"


def test_infer_data_type_bool():
    assert infer_data_type(True, None) == "bool"


def test_number_format_category_currency():
    assert number_format_category("$#,##0.00") == "Currency"


def test_number_format_category_general():
    assert number_format_category(None) == "General"


def test_is_percentage():
    assert is_percentage("0.00%") is True
    assert is_percentage("General") is False


def test_is_currency():
    assert is_currency("$#,##0") is True
    assert is_currency("General") is False


def test_has_special_chars():
    assert has_special_chars("hello!@#") is True
    assert has_special_chars("hello world") is False


_V2_KEYS = (
    "above_is_empty",
    "below_is_empty",
    "format_group_id",
    "is_header_like",
    "is_integer",
    "is_total_row",
    "row_fill_ratio",
    "col_fill_ratio",
)

_V1_SAMPLE_KEYS = (
    "font_bold",
    "data_type",
    "is_first_row",
    "is_first_col",
    "has_border",
    "cell_value",
    "coord",
)


def test_extract_cell_features_v2_returns_more_features(tmp_path):
    """v2 adds neighbor, density, and semantic keys on top of v1."""
    path = tmp_path / "table.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["Name", "Amount"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.append(["A", 10])
    ws.append(["B", 20])
    wb.save(path)

    feats = extract_cell_features_v2(str(path), "Data", max_rows=50, max_cols=10)
    assert len(feats) >= 4
    for f in feats:
        for k in _V2_KEYS:
            assert k in f, f"missing v2 key {k}"


def test_v2_neighbor_features(tmp_path):
    """Row 1 text header, row 2 numeric data → above_type_differs on row 2."""
    path = tmp_path / "neighbor.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Label", "Value"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.append([100, 200])
    wb.save(path)

    feats = extract_cell_features_v2(str(path), ws.title, max_rows=20, max_cols=5)
    row2 = [f for f in feats if f["row"] == 2]
    assert row2
    for f in row2:
        assert f["above_type_differs"] is True


def test_v2_total_row_detection(tmp_path):
    """First column 'Total' marks is_total_row."""
    path = tmp_path / "total.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Item", "Qty"])
    ws.append(["Widget", 5])
    ws.append(["Total", 5])
    wb.save(path)

    feats = extract_cell_features_v2(str(path), ws.title, max_rows=20, max_cols=5)
    total_feats = [f for f in feats if f.get("cell_value") == "Total"]
    assert total_feats
    assert all(f["is_total_row"] for f in total_feats)


def test_v2_preserves_v1_fields(tmp_path):
    """v2 extends v1; original feature keys remain."""
    path = tmp_path / "v1.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["H1", "H2"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.append([1, 2])
    wb.save(path)

    feats = extract_cell_features_v2(str(path), ws.title, max_rows=20, max_cols=5)
    assert feats
    for f in feats:
        for k in _V1_SAMPLE_KEYS:
            assert k in f, f"missing v1 key {k}"
