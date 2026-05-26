"""Column name utilities: deduplication and Delta Lake sanitization."""

import re

import pandas as pd


def deduplicate_headers(headers: list[str]) -> list[str]:
    """Make column names unique by appending _1, _2 etc. for duplicates."""
    seen: dict[str, int] = {}
    result: list[str] = []
    for h in headers:
        if h in seen:
            seen[h] += 1
            result.append(f"{h}_{seen[h]}")
        else:
            seen[h] = 0
            result.append(h)
    return result


def sanitize_col_name(name: str) -> str:
    """Sanitize a single column name for Delta Lake compatibility."""
    s = re.sub(r'[^A-Za-z0-9_]', '_', str(name))
    s = re.sub(r'_+', '_', s)
    return s.strip('_') or 'col'


def sanitize_column_names(df: pd.DataFrame) -> pd.DataFrame:
    """Replace characters invalid in Delta Lake column names with underscores.

    Also deduplicates resulting column names.
    """
    df = df.copy()
    df.columns = deduplicate_headers([sanitize_col_name(c) for c in df.columns])
    return df
