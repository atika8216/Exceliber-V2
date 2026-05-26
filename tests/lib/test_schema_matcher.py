from lib.data.schema_matcher import (
    levenshtein, normalize_name, compute_name_similarity,
    compute_type_compatibility, build_mapping_candidates, normalize_type,
)


def test_levenshtein_identical():
    assert levenshtein("hello", "hello") == 0


def test_levenshtein_different():
    assert levenshtein("kitten", "sitting") == 3


def test_levenshtein_empty():
    assert levenshtein("", "abc") == 3
    assert levenshtein("abc", "") == 3


def test_normalize_name():
    assert normalize_name("Customer_ID") == "customer_id"
    assert normalize_name("  Order Number  ") == "order_number"


def test_normalize_type():
    assert normalize_type("varchar") == "string"
    assert normalize_type("INT64") == "long"
    assert normalize_type("FLOAT64") == "double"


def test_name_similarity_exact():
    assert compute_name_similarity("customer_id", "customer_id") == 1.0


def test_name_similarity_similar():
    score = compute_name_similarity("cust_id", "customer_id")
    assert score > 0.5


def test_name_similarity_substring():
    score = compute_name_similarity("id", "customer_id")
    assert score == 0.8


def test_type_compatibility_same():
    assert compute_type_compatibility("string", "string") == 1.0


def test_type_compatibility_related():
    assert compute_type_compatibility("int", "long") == 0.9


def test_type_compatibility_unrelated():
    score = compute_type_compatibility("boolean", "string")
    assert score == 0.3


def test_build_candidates():
    source = [{"name": "id", "type": "integer"}]
    target = [{"name": "customer_id", "type": "long"}]
    result = build_mapping_candidates(source, target)
    assert len(result) > 0
    assert result[0]["source"] == "id"
    assert result[0]["target"] == "customer_id"


def test_build_candidates_multiple():
    source = [{"name": "name", "type": "string"}, {"name": "age", "type": "int"}]
    target = [{"name": "full_name", "type": "string"}, {"name": "age_years", "type": "integer"}]
    result = build_mapping_candidates(source, target)
    assert len(result) == 4
