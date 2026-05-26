import pandas as pd

from lib.data.column_utils import deduplicate_headers, sanitize_col_name, sanitize_column_names


def test_deduplicate_no_dupes():
    assert deduplicate_headers(["A", "B", "C"]) == ["A", "B", "C"]


def test_deduplicate_with_dupes():
    result = deduplicate_headers(["Name", "Name", "Name"])
    assert result == ["Name", "Name_1", "Name_2"]


def test_deduplicate_empty_headers():
    result = deduplicate_headers(["", "", "Col"])
    assert result[0] == ""
    assert result[2] == "Col"


def test_sanitize_col_name_spaces():
    assert sanitize_col_name("my column") == "my_column"


def test_sanitize_col_name_special_chars():
    result = sanitize_col_name("price ($)")
    assert "(" not in result and ")" not in result
    assert "$" not in result


def test_sanitize_col_name_empty():
    assert sanitize_col_name("") == "col"


def test_sanitize_column_names_dataframe():
    df = pd.DataFrame({"col 1": [1], "col (2)": [2]})
    result = sanitize_column_names(df)
    for col in result.columns:
        assert " " not in col
        assert "(" not in col


def test_sanitize_preserves_data():
    df = pd.DataFrame({"col 1": [42]})
    result = sanitize_column_names(df)
    assert result.iloc[0, 0] == 42
