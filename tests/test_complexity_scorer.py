import pytest
from server.services.complexity_scorer import score_sheet_complexity, extract_complexity_signals


class TestScoreSheetComplexity:
    def test_trivial_sheet(self):
        score = score_sheet_complexity("Summary", row_count=3, col_count=2, detected_tables=[])
        assert score == 0.0

    def test_trivial_with_one_table(self):
        mock_table = type("T", (), {"header_row_index": None, "location": "A1:B3"})()
        score = score_sheet_complexity("Sheet1", row_count=10, col_count=5, detected_tables=[mock_table])
        assert score < 0.15

    def test_simple_sheet(self):
        mock_table = type("T", (), {"header_row_index": None, "location": "A1:J50"})()
        score = score_sheet_complexity("Data", row_count=50, col_count=10, detected_tables=[mock_table])
        assert 0.05 <= score <= 0.3

    def test_complex_multi_table(self):
        tables = [
            type("T", (), {"header_row_index": None, "location": "A1:D10"})(),
            type("T", (), {"header_row_index": None, "location": "A15:D25"})(),
            type("T", (), {"header_row_index": None, "location": "A30:D40"})(),
        ]
        score = score_sheet_complexity(
            "Complex",
            row_count=200,
            col_count=20,
            detected_tables=tables,
            merge_count=8,
            max_merge_span=6,
            empty_row_gap_count=3,
            multi_row_header=True,
        )
        assert score >= 0.6

    def test_merges_increase_complexity(self):
        base = score_sheet_complexity("S", row_count=50, col_count=10, detected_tables=[], merge_count=0)
        with_merges = score_sheet_complexity(
            "S", row_count=50, col_count=10, detected_tables=[], merge_count=10, max_merge_span=6
        )
        assert with_merges > base

    def test_score_capped_at_1(self):
        tables = [type("T", (), {"header_row_index": None, "location": f"A{i}:Z{i+10}"})() for i in range(5)]
        score = score_sheet_complexity(
            "Max",
            row_count=1000,
            col_count=50,
            detected_tables=tables,
            merge_count=20,
            max_merge_span=10,
            empty_row_gap_count=5,
            multi_row_header=True,
        )
        assert score <= 1.0


class TestExtractComplexitySignals:
    def test_no_features(self):
        signals = extract_complexity_signals("S", 10, 5, [])
        assert signals["merge_count"] == 0
        assert signals["empty_row_gap_count"] == 0
        assert signals["multi_row_header"] is False

    def test_with_light_features(self):
        features = [
            {"row": 1, "col": 1, "cell_value": "Header", "merge_range": "A1:D1"},
            {"row": 2, "col": 1, "cell_value": "Data1", "merge_range": None},
            {"row": 5, "col": 1, "cell_value": "Data2", "merge_range": None},
        ]
        signals = extract_complexity_signals("S", 10, 5, [], light_features=features)
        assert signals["merge_count"] == 1
        assert signals["max_merge_span"] == 4
        assert signals["empty_row_gap_count"] >= 1
