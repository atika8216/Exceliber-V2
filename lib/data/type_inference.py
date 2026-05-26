"""DataFrame type inference and coercion for Parquet-safe export."""

import pandas as pd


def infer_and_coerce_types(df: pd.DataFrame) -> pd.DataFrame:
    """Attempt intelligent type inference on DataFrame columns.

    Falls back to StringDtype for any remaining object-dtype columns so
    PyArrow never encounters mixed Python types (float + str + None).
    """
    df = df.copy()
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


def apply_schema_overrides(df: pd.DataFrame, overrides: dict) -> pd.DataFrame:
    """Apply explicit type overrides to DataFrame columns."""
    df = df.copy()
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
            except (ValueError, TypeError):
                pass
    return df
