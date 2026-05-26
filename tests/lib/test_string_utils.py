from lib.common.string_utils import normalize_pattern, pattern_similarity


def test_normalize_pattern_strips_and_lowers():
    assert normalize_pattern("  Hello World  ") == "hello world"


def test_pattern_similarity_identical():
    assert pattern_similarity("report", "report") == 1.0


def test_pattern_similarity_different():
    score = pattern_similarity("sales_report", "purchase_order")
    assert 0.0 <= score <= 1.0


def test_pattern_similarity_partial():
    score = pattern_similarity("sales_q1", "sales_q2")
    assert score > 0.6


def test_pattern_similarity_empty():
    assert pattern_similarity("", "anything") == 0.0
    assert pattern_similarity("something", "") == 0.0
