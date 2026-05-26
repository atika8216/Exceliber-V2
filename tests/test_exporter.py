"""Tests for the Parquet export pipeline."""

import os
import tempfile

import openpyxl
import pandas as pd
import pyarrow.parquet as pq
import pytest

from server.services.parquet_exporter import (
    export_table_to_parquet,
    export_dataframe_to_parquet,
    get_parquet_metadata,
    _infer_and_coerce_types,
)


@pytest.fixture
def sample_xlsx():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["Name", "Age", "Score", "Date"])
    ws.append(["Alice", 30, 95.5, "2026-01-15"])
    ws.append(["Bob", 25, 88.0, "2026-02-20"])
    ws.append(["Charlie", 35, 72.3, "2026-03-10"])

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name

    os.unlink(f.name)


def test_export_table_to_parquet(sample_xlsx, tmp_path):
    os.environ["EXPORT_DIR"] = str(tmp_path)
    import server.config
    original = server.config.EXPORT_DIR
    server.config.EXPORT_DIR = str(tmp_path)

    from server.services import parquet_exporter
    parquet_exporter.EXPORT_DIR = str(tmp_path)

    output = export_table_to_parquet(
        job_id="test-job",
        region_id="test-region",
        source_file=sample_xlsx,
        sheet_name="Data",
        location="A1:D4",
    )

    assert os.path.exists(output)
    table = pq.read_table(output)
    assert table.num_rows == 3
    assert "Name" in table.column_names


def test_export_dataframe(tmp_path):
    from server.services import parquet_exporter
    parquet_exporter.EXPORT_DIR = str(tmp_path)

    df = pd.DataFrame({"x": [1, 2, 3], "y": ["a", "b", "c"]})
    output = export_dataframe_to_parquet(df, "test-job", "direct")
    assert os.path.exists(output)


def test_infer_types():
    df = pd.DataFrame({
        "nums": ["1", "2", "3", "4"],
        "dates": ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"],
        "text": ["hello", "world", "foo", "bar"],
    })
    result = _infer_and_coerce_types(df)
    assert pd.api.types.is_numeric_dtype(result["nums"])


def test_get_parquet_metadata(sample_xlsx, tmp_path):
    from server.services import parquet_exporter
    parquet_exporter.EXPORT_DIR = str(tmp_path)

    output = export_table_to_parquet(
        job_id="test-job",
        region_id="test-region",
        source_file=sample_xlsx,
        sheet_name="Data",
        location="A1:D4",
    )
    meta = get_parquet_metadata(output)
    assert meta["row_count"] == 3
    assert "Name" in meta["column_names"]
    assert "Age" in meta["column_names"]
