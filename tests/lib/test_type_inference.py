import pandas as pd

from lib.data.type_inference import infer_and_coerce_types, apply_schema_overrides


def test_infer_numeric_strings():
    df = pd.DataFrame({"amount": ["100", "200.5", "300"]})
    result = infer_and_coerce_types(df)
    assert result["amount"].dtype in ("float64", "int64")


def test_infer_date_strings():
    df = pd.DataFrame({"date": ["2024-01-01", "2024-02-15"]})
    result = infer_and_coerce_types(df)
    assert "datetime" in str(result["date"].dtype)


def test_infer_preserves_already_typed():
    df = pd.DataFrame({"val": [1, 2, 3]})
    result = infer_and_coerce_types(df)
    assert result["val"].dtype in ("int64", "float64")


def test_infer_mixed_to_string():
    df = pd.DataFrame({"mixed": ["hello", "world", "foo"]})
    result = infer_and_coerce_types(df)
    assert result["mixed"].dtype.name == "string" or result["mixed"].dtype == object


def test_schema_override_to_string():
    df = pd.DataFrame({"val": [1, 2, 3]})
    result = apply_schema_overrides(df, {"val": "string"})
    assert result["val"].dtype == object or result["val"].dtype.name == "string"


def test_schema_override_unknown_type():
    df = pd.DataFrame({"val": [1, 2, 3]})
    result = apply_schema_overrides(df, {"val": "unknown_type"})
    assert result["val"].dtype == df["val"].dtype


def test_schema_override_missing_column():
    df = pd.DataFrame({"val": [1, 2, 3]})
    result = apply_schema_overrides(df, {"nonexistent": "string"})
    assert list(result.columns) == ["val"]
