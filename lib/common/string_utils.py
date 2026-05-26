"""String pattern matching utilities for fuzzy file/column matching."""


def normalize_pattern(s: str) -> str:
    """Lowercase and strip whitespace for fuzzy matching."""
    return s.lower().strip()


def pattern_similarity(a: str, b: str) -> float:
    """Ratio of matching chars to max length (0.0 to 1.0)."""
    a, b = normalize_pattern(a), normalize_pattern(b)
    if not a or not b:
        return 0.0
    common = sum(1 for c in a if c in b)
    return common / max(len(a), len(b))
