"""
Parquet export pipeline using PyArrow.

Converts detected table regions from Excel into typed Parquet files
with schema inference and optional type overrides.
"""

import logging
import os
import re
from typing import Optional

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from server.config import EXPORT_DIR
from server.services.excel_parser import get_cell_range_data, read_sheet_data, deduplicate_headers

logger = logging.getLogger(__name__)


def get_parquet_metadata(file_path: str) -> dict:
    """Return schema info (column names, types, row count) from an existing parquet file."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Parquet file not found: {file_path}")

    table = pq.read_table(file_path)
    schema = table.schema

    columns = []
    for i in range(len(schema)):
        field = schema.field(i)
        col_type = str(field.type) if field.type else "unknown"
        columns.append({"name": field.name, "type": col_type})

    return {
        "file_path": file_path,
        "column_names": [c["name"] for c in columns],
        "column_types": {c["name"]: c["type"] for c in columns},
        "row_count": table.num_rows,
        "columns": columns,
    }


def _sanitize_column_names(df: pd.DataFrame) -> pd.DataFrame:
    """Replace characters invalid in Delta Lake column names with underscores."""
    def _clean(name: str) -> str:
        s = re.sub(r'[^A-Za-z0-9_]', '_', str(name))
        s = re.sub(r'_+', '_', s)
        return s.strip('_') or 'col'
    df.columns = deduplicate_headers([_clean(c) for c in df.columns])
    return df


def sanitize_col_name(name: str) -> str:
    """Sanitize a single column name for Delta Lake compatibility (public helper)."""
    s = re.sub(r'[^A-Za-z0-9_]', '_', str(name))
    s = re.sub(r'_+', '_', s)
    return s.strip('_') or 'col'


def export_table_to_parquet(
    job_id: str,
    region_id: str,
    source_file: str,
    sheet_name: str,
    location: str,
    schema_overrides: Optional[dict] = None,
    sanitize_for_delta: bool = False,
) -> str:
    """Export a detected table region to a Parquet file."""
    os.makedirs(EXPORT_DIR, exist_ok=True)
    output_path = os.path.join(EXPORT_DIR, f"{job_id}_{region_id}.parquet")

    if ":" in location:
        data = get_cell_range_data(source_file, sheet_name, location)
    else:
        data = read_sheet_data(source_file, sheet_name)

    if not data:
        raise ValueError(f"No data found in {sheet_name}!{location}")

    headers = deduplicate_headers([str(v) if v is not None else f"col_{i}" for i, v in enumerate(data[0])])
    rows = data[1:]

    df = pd.DataFrame(rows, columns=headers)

    df = _infer_and_coerce_types(df)

    if sanitize_for_delta:
        df = _sanitize_column_names(df)

    if schema_overrides:
        df = _apply_schema_overrides(df, schema_overrides)

    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(table, output_path, compression="snappy")

    logger.info(f"Exported {len(df)} rows to {output_path}")
    return output_path


def export_dataframe_to_parquet(
    df: pd.DataFrame, job_id: str, name: str, sanitize_for_delta: bool = False
) -> str:
    """Export a pandas DataFrame directly to Parquet."""
    os.makedirs(EXPORT_DIR, exist_ok=True)
    output_path = os.path.join(EXPORT_DIR, f"{job_id}_{name}.parquet")

    safe_df = _infer_and_coerce_types(df.copy())
    if sanitize_for_delta:
        safe_df = _sanitize_column_names(safe_df)
    table = pa.Table.from_pandas(safe_df, preserve_index=False)
    pq.write_table(table, output_path, compression="snappy")
    return output_path


def _infer_and_coerce_types(df: pd.DataFrame) -> pd.DataFrame:
    """Attempt intelligent type inference on DataFrame columns.

    Falls back to StringDtype for any remaining object-dtype columns so
    PyArrow never encounters mixed Python types (float + str + None).
    """
    for col in df.columns:
        if pd.api.types.is_string_dtype(df[col]):
            try:
                converted = pd.to_numeric(df[col], errors="coerce")
                if converted.notna().sum() > len(df) * 0.5:
                    df[col] = converted
                    continue
            except (ValueError, TypeError):
                pass

            try:
                converted = pd.to_datetime(df[col], errors="coerce")
                if converted.notna().sum() > len(df) * 0.5:
                    df[col] = converted
                    continue
            except (ValueError, TypeError):
                pass

    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].apply(lambda v: str(v) if v is not None else None)
            df[col] = df[col].astype("string")

    return df


def _apply_schema_overrides(df: pd.DataFrame, overrides: dict) -> pd.DataFrame:
    """Apply explicit type overrides to DataFrame columns."""
    type_map = {
        "string": str,
        "int": "Int64",
        "float": float,
        "date": "datetime64[ns]",
        "bool": bool,
    }
    for col, target_type in overrides.items():
        if col in df.columns and target_type in type_map:
            try:
                df[col] = df[col].astype(type_map[target_type])
            except (ValueError, TypeError) as e:
                logger.warning(f"Failed to coerce {col} to {target_type}: {e}")
    return df
