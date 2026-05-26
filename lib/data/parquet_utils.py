"""Parquet export utilities: DataFrame to Parquet with type coercion and metadata extraction."""

import os

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from lib.data.column_utils import sanitize_column_names
from lib.data.type_inference import infer_and_coerce_types


def get_parquet_metadata(file_path: str) -> dict:
    """Return schema info (column names, types, row count) from an existing Parquet file."""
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


def export_dataframe_to_parquet(
    df: pd.DataFrame,
    output_path: str,
    sanitize_for_delta: bool = False,
) -> str:
    """Export a pandas DataFrame to Parquet with type inference.

    Args:
        df: DataFrame to export.
        output_path: Full path for the output .parquet file.
        sanitize_for_delta: If True, sanitize column names for Delta Lake compatibility.

    Returns:
        The output_path where the file was written.
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    safe_df = infer_and_coerce_types(df.copy())
    if sanitize_for_delta:
        safe_df = sanitize_column_names(safe_df)
    table = pa.Table.from_pandas(safe_df, preserve_index=False)
    pq.write_table(table, output_path, compression="snappy")
    return output_path
