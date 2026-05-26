"""Rule-based data quality analysis: column statistics, type mixing, date detection."""

from typing import Optional

import pandas as pd


def get_column_statistics(df: pd.DataFrame) -> list[dict]:
    """Return min, max, unique count, null count, most common value for each column."""
    stats = []
    for col_idx, col in enumerate(df.columns):
        s = df.iloc[:, col_idx]
        if isinstance(s, pd.DataFrame):
            continue
        null_count = int(s.isna().sum())
        unique_count = int(s.nunique())

        most_common = None
        if len(s.dropna()) > 0:
            mode_val = s.mode()
            most_common = mode_val.iloc[0] if len(mode_val) > 0 else None

        min_val = None
        max_val = None
        if pd.api.types.is_numeric_dtype(s):
            min_val = float(s.min()) if s.notna().any() else None
            max_val = float(s.max()) if s.notna().any() else None
        elif pd.api.types.is_datetime64_any_dtype(s):
            min_val = str(s.min()) if s.notna().any() else None
            max_val = str(s.max()) if s.notna().any() else None

        stats.append({
            "column": col,
            "min": min_val,
            "max": max_val,
            "unique_count": unique_count,
            "null_count": null_count,
            "most_common": most_common,
        })
    return stats


def detect_mixed_types(col_series: pd.Series) -> Optional[dict]:
    """Detect if column has mixed data types (e.g. numbers and strings)."""
    non_null = col_series.dropna()
    if len(non_null) < 2:
        return None

    type_counts: dict[str, int] = {}
    for v in non_null:
        t = type(v).__name__
        type_counts[t] = type_counts.get(t, 0) + 1

    if len(type_counts) > 1:
        return {
            "column": col_series.name,
            "issue": f"Mixed types: {type_counts}",
            "suggestion": "Convert to consistent type (e.g. string)",
            "severity": "medium",
            "auto_fixable": True,
        }
    return None


def detect_potential_date_strings(col_series: pd.Series) -> Optional[dict]:
    """Detect columns that look like dates but are stored as strings."""
    if not pd.api.types.is_string_dtype(col_series):
        return None

    non_null = col_series.dropna().astype(str)
    if len(non_null) < 2:
        return None

    date_patterns = ["-", "/", "202", "199", "jan", "feb", "mar", "apr",
                     "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    sample = non_null.head(100)
    date_like = sum(1 for v in sample if any(p in v.lower() for p in date_patterns))
    if date_like > len(sample) * 0.5:
        try:
            parsed = pd.to_datetime(col_series, errors="coerce")
            if parsed.notna().sum() > len(col_series) * 0.5:
                return {
                    "column": col_series.name,
                    "issue": "Dates stored as strings",
                    "suggestion": "Convert to datetime type",
                    "severity": "low",
                    "auto_fixable": True,
                }
        except (ValueError, TypeError):
            pass
    return None


def analyze_data_quality(df: pd.DataFrame) -> list[dict]:
    """Run rule-based data quality checks on a DataFrame.

    Checks for: null values, mixed types, date-as-string columns,
    whitespace, high duplicate ratios, and numeric outliers.
    """
    issues = []

    for col_idx, col in enumerate(df.columns):
        col_series = df.iloc[:, col_idx]
        if isinstance(col_series, pd.DataFrame):
            continue

        mixed = detect_mixed_types(col_series)
        if mixed:
            issues.append(mixed)

        date_str = detect_potential_date_strings(col_series)
        if date_str:
            issues.append(date_str)

        null_count = int(col_series.isna().sum())
        null_pct = null_count / len(df) * 100 if len(df) > 0 else 0

        if null_pct > 0:
            severity = "high" if null_pct > 50 else "medium" if null_pct > 10 else "low"
            issues.append({
                "column": col,
                "issue": f"{null_pct:.1f}% null values ({null_count}/{len(df)})",
                "suggestion": "Drop column" if null_pct > 90 else "Fill with default/mode",
                "severity": severity,
                "auto_fixable": null_pct <= 50,
            })

        if col_series.dtype == object:
            whitespace = col_series.dropna().apply(lambda x: str(x) != str(x).strip()).sum()
            if whitespace > 0:
                issues.append({
                    "column": col,
                    "issue": f"{whitespace} values with leading/trailing whitespace",
                    "suggestion": "Trim whitespace",
                    "severity": "low",
                    "auto_fixable": True,
                })

            duplicates = col_series.dropna().duplicated().sum()
            total_non_null = col_series.dropna().shape[0]
            if total_non_null > 0 and duplicates / total_non_null > 0.9:
                issues.append({
                    "column": col,
                    "issue": "Column has >90% duplicate values",
                    "suggestion": "Consider if this column is needed",
                    "severity": "medium",
                    "auto_fixable": False,
                })

        if pd.api.types.is_numeric_dtype(col_series):
            q1 = col_series.quantile(0.25)
            q3 = col_series.quantile(0.75)
            iqr = q3 - q1
            outliers = ((col_series < q1 - 1.5 * iqr) | (col_series > q3 + 1.5 * iqr)).sum()
            if outliers > 0:
                issues.append({
                    "column": col,
                    "issue": f"{outliers} potential outlier values detected",
                    "suggestion": "Review outliers; consider capping or removal",
                    "severity": "medium",
                    "auto_fixable": False,
                })

    return issues
