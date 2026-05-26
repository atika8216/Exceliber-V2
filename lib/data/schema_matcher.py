"""Schema matching: column name similarity, type compatibility, and mapping candidates."""

import re


def levenshtein(s1: str, s2: str) -> int:
    """Compute Levenshtein edit distance between two strings."""
    if len(s1) < len(s2):
        return levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)

    prev_row = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev_row[j + 1] + 1
            deletions = curr_row[j] + 1
            substitutions = prev_row[j] + (c1 != c2)
            curr_row.append(min(insertions, deletions, substitutions))
        prev_row = curr_row

    return prev_row[-1]


def normalize_name(name: str) -> str:
    """Normalize column name for comparison: lowercase, replace non-alphanumeric with _."""
    name = name.lower().strip()
    name = re.sub(r"[^a-z0-9]", "_", name)
    name = re.sub(r"_+", "_", name).strip("_")
    return name


def normalize_type(type_str: str) -> str:
    """Normalize type strings to canonical forms for comparison."""
    type_str = type_str.lower().strip()
    mapping = {
        "string": "string", "varchar": "string", "text": "string", "object": "string",
        "int": "int", "integer": "int", "int32": "int", "int64": "long",
        "long": "long", "bigint": "long",
        "float": "float", "float32": "float", "float64": "double",
        "double": "double", "decimal": "double",
        "date": "date", "datetime": "timestamp", "timestamp": "timestamp",
        "bool": "boolean", "boolean": "boolean",
    }
    return mapping.get(type_str, "string")


def compute_name_similarity(source: str, target: str) -> float:
    """Compute similarity between column names using normalized edit distance."""
    s1 = normalize_name(source)
    s2 = normalize_name(target)

    if s1 == s2:
        return 1.0
    if s1 in s2 or s2 in s1:
        return 0.8

    max_len = max(len(s1), len(s2))
    if max_len == 0:
        return 0.0

    distance = levenshtein(s1, s2)
    return max(0.0, 1.0 - distance / max_len)


def compute_type_compatibility(source_type: str, target_type: str) -> float:
    """Score type compatibility between source and target columns (0.0 to 1.0)."""
    compatible_pairs = {
        ("string", "string"): 1.0,
        ("int", "long"): 0.9,
        ("int", "double"): 0.8,
        ("float", "double"): 0.95,
        ("string", "date"): 0.6,
        ("string", "timestamp"): 0.6,
        ("int", "string"): 0.5,
        ("float", "string"): 0.5,
        ("boolean", "boolean"): 1.0,
        ("date", "date"): 1.0,
        ("timestamp", "timestamp"): 1.0,
    }
    pair = (normalize_type(source_type), normalize_type(target_type))
    reverse_pair = (pair[1], pair[0])
    return compatible_pairs.get(pair, compatible_pairs.get(reverse_pair, 0.3))


def build_mapping_candidates(
    source_columns: list[dict],
    target_columns: list[dict],
) -> list[dict]:
    """Build ranked mapping candidates using name similarity AND type compatibility.

    Returns list of {source, target, combined_score, name_score, type_score},
    sorted by combined_score descending.
    """
    candidates = []

    for src in source_columns:
        src_name = src.get("name", "")
        src_type = normalize_type(str(src.get("type", "string")))

        for tgt in target_columns:
            tgt_name = tgt.get("name", "")
            tgt_type = normalize_type(str(tgt.get("type", "string")))

            name_score = compute_name_similarity(src_name, tgt_name)
            type_score = compute_type_compatibility(src_type, tgt_type)
            combined_score = 0.6 * name_score + 0.4 * type_score

            candidates.append({
                "source": src_name,
                "target": tgt_name,
                "combined_score": round(combined_score, 4),
                "name_score": round(name_score, 4),
                "type_score": round(type_score, 4),
            })

    candidates.sort(key=lambda x: x["combined_score"], reverse=True)
    return candidates
