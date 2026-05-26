from datetime import datetime

from lib.excel.parser import parse_workbook, read_sheet_data, get_cell_range_data, serialize_value


def test_parse_workbook(simple_xlsx_path):
    sheets = parse_workbook(simple_xlsx_path)
    assert len(sheets) == 2
    assert sheets[0].name == "Sales"
    assert sheets[0].row_count >= 3


def test_read_sheet_data(simple_xlsx_path):
    data = read_sheet_data(simple_xlsx_path, "Sales", 1, 4, 1, 3)
    assert len(data) >= 3
    assert data[0][0] == "Product"


def test_get_cell_range_data(simple_xlsx_path):
    data = get_cell_range_data(simple_xlsx_path, "Sales", "A1:C3")
    assert len(data) == 3


def test_serialize_value_datetime():
    result = serialize_value(datetime(2024, 1, 15))
    assert isinstance(result, str)
    assert "2024" in result


def test_serialize_value_none():
    assert serialize_value(None) is None


def test_serialize_value_int():
    assert serialize_value(42) == 42


def test_serialize_value_string():
    assert serialize_value("hello") == "hello"
