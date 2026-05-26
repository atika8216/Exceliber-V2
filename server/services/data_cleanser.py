"""
Data cleansing engine with rule-based checks and AI-powered suggestions.

Analyzes detected table data for common quality issues and generates
actionable cleansing recommendations.
"""

import logging
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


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


def _detect_mixed_types(col_series: pd.Series) -> Optional[dict]:
    """Detect if column has mixed data types (e.g. numbers and strings)."""
    non_null = col_series.dropna()
    if len(non_null) < 2:
        return None

    type_counts = {}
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


def _detect_potential_date_strings(col_series: pd.Series) -> Optional[dict]:
    """Detect columns that look like dates but are stored as strings."""
    if not pd.api.types.is_string_dtype(col_series):
        return None

    non_null = col_series.dropna().astype(str)
    if len(non_null) < 2:
        return None

    date_patterns = ["-", "/", "202", "199", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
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
    """Run rule-based data quality checks on a DataFrame."""
    issues = []

    for col_idx, col in enumerate(df.columns):
        col_series = df.iloc[:, col_idx]
        if isinstance(col_series, pd.DataFrame):
            continue
        mixed = _detect_mixed_types(col_series)
        if mixed:
            issues.append(mixed)

        date_str = _detect_potential_date_strings(col_series)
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
                    "issue": f"Column has >90% duplicate values",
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


async def analyze_with_ai(
    df: pd.DataFrame,
    model: str | None = None,
) -> dict:
    """Hybrid analysis: rule-based + LLM enrichment."""
    from server.llm import suggest_cleansing

    issues = analyze_data_quality(df)
    column_info = get_column_statistics(df)
    sample_data = df.head(10).to_dict("records")

    ai_suggestions: list[dict] = []
    try:
        ai_suggestions = await suggest_cleansing(sample_data, column_info, model=model)
    except Exception as e:
        logger.warning("AI cleansing suggestion failed: %s", e)

    # Merge: keep all rule-based findings, add LLM findings that don't overlap
    seen_columns: set[str] = set()
    for i in issues:
        col = i.get("column")
        if col:
            seen_columns.add(col)

    for s in ai_suggestions or []:
        col = s.get("column")
        if col and col not in seen_columns:
            issues.append(s)
            seen_columns.add(col)

    high_issues = sum(1 for i in issues if i.get("severity") == "high")
    medium_issues = sum(1 for i in issues if i.get("severity") == "medium")
    low_issues = sum(1 for i in issues if i.get("severity") == "low")
    quality_score = max(
        0.0,
        1.0 - (high_issues * 0.3 + medium_issues * 0.15 + low_issues * 0.05),
    )

    return {
        "quality_score": quality_score,
        "issues": issues,
        "ai_suggestions": ai_suggestions or [],
    }


def apply_cleansing(df: pd.DataFrame, actions: list[dict]) -> pd.DataFrame:
    """Apply a list of cleansing actions to a DataFrame."""
    df = df.copy()

    for action in actions:
        col = action.get("column")
        suggestion = action.get("suggestion", "").lower()

        if col not in df.columns:
            continue

        if "trim" in suggestion:
            df[col] = df[col].apply(lambda x: str(x).strip() if pd.notna(x) else x)

        elif "fill" in suggestion:
            if pd.api.types.is_numeric_dtype(df[col]):
                df[col] = df[col].fillna(df[col].median())
            else:
                mode = df[col].mode()
                df[col] = df[col].fillna(mode[0] if len(mode) > 0 else "")

        elif "drop column" in suggestion:
            df = df.drop(columns=[col])

    return df
