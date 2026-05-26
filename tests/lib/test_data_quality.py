import pandas as pd

from lib.data.data_quality import get_column_statistics, analyze_data_quality, detect_mixed_types


def test_column_statistics():
    df = pd.DataFrame({"val": [1, 2, 3, None, 5]})
    stats = get_column_statistics(df)
    assert len(stats) == 1
    assert stats[0]["null_count"] == 1
    assert stats[0]["unique_count"] == 4


def test_column_statistics_string():
    df = pd.DataFrame({"name": ["Alice", "Bob", "Alice"]})
    stats = get_column_statistics(df)
    assert stats[0]["unique_count"] == 2
    assert stats[0]["most_common"] == "Alice"


def test_analyze_quality_finds_nulls():
    df = pd.DataFrame({"name": ["Alice", None, "Charlie"]})
    issues = analyze_data_quality(df)
    null_issues = [i for i in issues if "null" in i.get("issue", "").lower()]
    assert len(null_issues) > 0


def test_analyze_quality_clean_data():
    df = pd.DataFrame({"val": [1, 2, 3]})
    issues = analyze_data_quality(df)
    null_issues = [i for i in issues if "null" in i.get("issue", "").lower()]
    assert len(null_issues) == 0


def test_detect_mixed_types_clean():
    s = pd.Series([1, 2, 3], name="vals")
    assert detect_mixed_types(s) is None


def test_detect_mixed_types_mixed():
    s = pd.Series([1, "two", 3], name="vals")
    result = detect_mixed_types(s)
    assert result is not None
    assert "Mixed types" in result["issue"]


def test_detect_mixed_types_too_small():
    s = pd.Series([1], name="vals")
    assert detect_mixed_types(s) is None
