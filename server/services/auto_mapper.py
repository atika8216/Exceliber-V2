"""
Pattern learning for recurring file formats.
Stores successful mappings and suggests from history using string similarity.
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# In-memory store; use Lakebase in production
_mappings: list[dict] = []


def _normalize_pattern(s: str) -> str:
    """Normalize filename for pattern matching (lowercase, strip)."""
    return s.lower().strip()


def _col_set_key(cols: list[str]) -> str:
    """Create a comparable key from column list."""
    return "|".join(sorted(_normalize_pattern(c) for c in cols))


def _pattern_similarity(a: str, b: str) -> float:
    """Simple string similarity: ratio of matching chars in shorter string."""
    a, b = _normalize_pattern(a), _normalize_pattern(b)
    if not a or not b:
        return 0.0
    common = sum(1 for c in a if c in b)
    return common / max(len(a), len(b))


def record_mapping(
    filename_pattern: str,
    source_cols: list[str],
    target_table: str,
    mappings: dict,
) -> None:
    """Save a successful mapping for future suggestions."""
    entry = {
        "filename_pattern": _normalize_pattern(filename_pattern),
        "source_cols": source_cols,
        "source_cols_key": _col_set_key(source_cols),
        "target_table": target_table,
        "mappings": mappings,
    }
    _mappings.append(entry)
    logger.info("Recorded mapping for pattern %s -> %s", filename_pattern, target_table)


def suggest_from_history(
    filename: str,
    source_cols: list[str],
) -> Optional[dict]:
    """
    Look up similar past mappings by filename pattern and column set.
    Returns best match or None.
    """
    if not _mappings:
        return None

    cols_key = _col_set_key(source_cols)
    best_score = 0.0
    best: Optional[dict] = None

    for m in _mappings:
        pattern_score = _pattern_similarity(filename, m["filename_pattern"])
        col_match = 1.0 if m["source_cols_key"] == cols_key else 0.0
        # Weight: pattern 0.4, columns 0.6
        score = 0.4 * pattern_score + 0.6 * col_match
        if score > best_score and score >= 0.5:
            best_score = score
            best = {
                "target_table": m["target_table"],
                "mappings": m["mappings"],
                "score": score,
            }

    return best
