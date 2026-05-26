import os
import tempfile

import pandas as pd

from lib.data.parquet_utils import export_dataframe_to_parquet, get_parquet_metadata


def test_export_and_metadata():
    df = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "test.parquet")
        result_path = export_dataframe_to_parquet(df, path)
        assert os.path.exists(result_path)

        meta = get_parquet_metadata(result_path)
        assert meta["row_count"] == 2
        assert len(meta["columns"]) == 2


def test_export_with_sanitize():
    df = pd.DataFrame({"col 1": [1], "col (2)": [2]})
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "sanitized.parquet")
        export_dataframe_to_parquet(df, path, sanitize_for_delta=True)

        meta = get_parquet_metadata(path)
        for col_name in meta["column_names"]:
            assert " " not in col_name
            assert "(" not in col_name


def test_export_infers_types():
    df = pd.DataFrame({"amount": ["100", "200", "300"]})
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "typed.parquet")
        export_dataframe_to_parquet(df, path)
        meta = get_parquet_metadata(path)
        assert "int" in meta["column_types"]["amount"] or "double" in meta["column_types"]["amount"]


def test_metadata_file_not_found():
    import pytest
    with pytest.raises(FileNotFoundError):
        get_parquet_metadata("/nonexistent/path.parquet")
