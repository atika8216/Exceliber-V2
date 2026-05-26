"""Tests for the schema matching engine."""

import pytest

from server.services.schema_matcher import (
    compute_name_similarity,
    compute_type_compatibility,
    build_mapping_candidates,
    _normalize_name,
)


def test_exact_name_match():
    assert compute_name_similarity("product_name", "product_name") == 1.0


def test_similar_names():
    score = compute_name_similarity("product_name", "productname")
    assert score > 0.7


def test_substring_match():
    score = compute_name_similarity("rev", "revenue")
    assert score >= 0.8


def test_different_names():
    score = compute_name_similarity("product", "zipcode")
    assert score < 0.5


def test_type_compatibility_same():
    assert compute_type_compatibility("string", "string") == 1.0


def test_type_compatibility_numeric():
    assert compute_type_compatibility("int", "long") == 0.9
    assert compute_type_compatibility("float", "double") == 0.95


def test_type_compatibility_coercion():
    assert compute_type_compatibility("string", "date") == 0.6


def test_normalize_name():
    assert _normalize_name("Product Name") == "product_name"
    assert _normalize_name("REVENUE ($)") == "revenue"
    assert _normalize_name("  col__1  ") == "col_1"


def test_build_mapping_candidates():
    source = [{"name": "product_name", "type": "string"}, {"name": "revenue", "type": "float"}]
    target = [{"name": "product_name", "type": "string"}, {"name": "amount", "type": "double"}]
    candidates = build_mapping_candidates(source, target)
    assert len(candidates) == 4
    top = candidates[0]
    assert top["source"] == "product_name"
    assert top["target"] == "product_name"
    assert top["combined_score"] == 1.0
