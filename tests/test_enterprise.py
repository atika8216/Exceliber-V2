"""Integration tests for Phase C: Enterprise Scale-up.

Covers:
- Pattern library (fingerprinting, save, match, fuzzy match, stats)
- Batch processor (create, status, files)
- Correction logger (log, recent retrieval)
- Benchmark runner (discover, compute metrics)
- Toggle gating (enterprise_mode)
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from server.models.batch import (
    BatchFile,
    BatchJob,
    BenchmarkResult,
    CorrectionEntry,
    PatternMatch,
    PatternRecord,
)

_loop = None

def _run(coro):
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
    return _loop.run_until_complete(coro)


# ---------------------------------------------------------------------------
# Pattern Library tests
# ---------------------------------------------------------------------------

class TestPatternFingerprint:
    def test_compute_fingerprint_deterministic(self):
        from server.services.pattern_library import compute_fingerprint
        info = {
            "sheet_names": ["Sheet1", "Sheet2"],
            "headers": ["Name", "Age", "City"],
            "col_count": 3,
            "row_count": 100,
            "merge_count": 0,
        }
        fp1 = compute_fingerprint(info)
        fp2 = compute_fingerprint(info)
        assert fp1 == fp2
        assert len(fp1) == 64

    def test_compute_fingerprint_order_invariant(self):
        from server.services.pattern_library import compute_fingerprint
        info_a = {"sheet_names": ["A", "B"], "headers": ["X", "Y"], "col_count": 2, "row_count": 10, "merge_count": 0}
        info_b = {"sheet_names": ["B", "A"], "headers": ["Y", "X"], "col_count": 2, "row_count": 10, "merge_count": 0}
        assert compute_fingerprint(info_a) == compute_fingerprint(info_b)

    def test_different_data_different_fingerprint(self):
        from server.services.pattern_library import compute_fingerprint
        info_a = {"sheet_names": ["Sheet1"], "headers": ["A"], "col_count": 1, "row_count": 10, "merge_count": 0}
        info_b = {"sheet_names": ["Sheet1"], "headers": ["B"], "col_count": 1, "row_count": 10, "merge_count": 0}
        assert compute_fingerprint(info_a) != compute_fingerprint(info_b)


class TestPatternCRUD:
    @patch("server.services.pattern_library.db")
    def test_save_pattern(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.execute = AsyncMock()

        from server.services.pattern_library import save_pattern
        result = _run(save_pattern(
            fingerprint="abc123",
            name="Test Pattern",
            expected_columns=["A", "B"],
            description="A test",
        ))

        assert isinstance(result, PatternRecord)
        assert result.fingerprint == "abc123"
        assert result.name == "Test Pattern"
        assert result.expected_columns == ["A", "B"]
        mock_db.execute.assert_called_once()

    @patch("server.services.pattern_library.db")
    def test_list_patterns_demo_mode(self, mock_db):
        mock_db.is_demo_mode = True
        from server.services.pattern_library import list_patterns
        result = _run(list_patterns())
        assert result == []

    @patch("server.services.pattern_library.db")
    def test_find_exact_match(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.fetch = AsyncMock(return_value=[{
            "id": "p1",
            "fingerprint": "fp1",
            "confidence": 0.95,
            "name": "Match",
        }])

        from server.services.pattern_library import find_matching_pattern
        result = _run(find_matching_pattern("fp1", ["Name", "Age"]))
        assert result is not None
        assert result.pattern_id == "p1"
        assert result.similarity == 1.0

    @patch("server.services.pattern_library.db")
    def test_find_no_match(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.fetch = AsyncMock(return_value=[])

        from server.services.pattern_library import find_matching_pattern
        result = _run(find_matching_pattern("unknown_fp", []))
        assert result is None

    @patch("server.services.pattern_library.db")
    def test_find_fuzzy_match(self, mock_db):
        mock_db.is_demo_mode = False

        exact_call = [True]
        async def side_effect(query, *args):
            if exact_call[0]:
                exact_call[0] = False
                return []
            return [{
                "id": "p2",
                "fingerprint": "other_fp",
                "expected_columns": json.dumps(["Name", "Age", "City"]),
                "confidence": 0.7,
                "use_count": 5,
            }]

        mock_db.fetch = AsyncMock(side_effect=side_effect)

        from server.services.pattern_library import find_matching_pattern
        result = _run(find_matching_pattern("new_fp", ["Name", "Age", "City"]))
        assert result is not None
        assert result.pattern_id == "p2"
        assert result.similarity > 0.5

    @patch("server.services.pattern_library.db")
    def test_update_pattern_stats_success(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.execute = AsyncMock()

        from server.services.pattern_library import update_pattern_stats
        _run(update_pattern_stats("p1", success=True))

        call_args = mock_db.execute.call_args
        assert "success_count" in call_args[0][0]

    @patch("server.services.pattern_library.db")
    def test_update_pattern_stats_failure(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.execute = AsyncMock()

        from server.services.pattern_library import update_pattern_stats
        _run(update_pattern_stats("p1", success=False))

        call_args = mock_db.execute.call_args
        assert "success_count" not in call_args[0][0]


# ---------------------------------------------------------------------------
# Correction Logger tests
# ---------------------------------------------------------------------------

class TestCorrectionLogger:
    @patch("server.services.correction_logger.db")
    def test_log_correction(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.execute = AsyncMock()

        from server.services.correction_logger import log_correction
        result = _run(log_correction(
            fingerprint="fp1",
            pattern_id="p1",
            action="edit",
            proposed_mapping={"col_a": "col_x"},
            user_diff={"col_a": {"old": "x", "new": "y"}},
            user_email="test@example.com",
        ))

        assert isinstance(result, CorrectionEntry)
        assert result.action == "edit"
        assert result.fingerprint == "fp1"
        mock_db.execute.assert_called_once()

    @patch("server.services.correction_logger.db")
    def test_log_correction_demo_mode(self, mock_db):
        mock_db.is_demo_mode = True

        from server.services.correction_logger import log_correction
        result = _run(log_correction(
            fingerprint="fp1",
            pattern_id="p1",
            action="accept",
        ))
        assert result is None

    @patch("server.services.correction_logger.db")
    def test_get_recent_corrections(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.fetch = AsyncMock(return_value=[
            {
                "id": "c1",
                "fingerprint": "fp1",
                "pattern_id": "p1",
                "action": "edit",
                "proposed_mapping": json.dumps({"a": "b"}),
                "user_diff": None,
                "user_email": "test@example.com",
                "created_at": datetime.now(timezone.utc),
            },
        ])

        from server.services.correction_logger import get_recent_corrections
        results = _run(get_recent_corrections("fp1", limit=5))
        assert len(results) == 1
        assert results[0].action == "edit"

    @patch("server.services.correction_logger.db")
    def test_get_recent_corrections_demo_mode(self, mock_db):
        mock_db.is_demo_mode = True

        from server.services.correction_logger import get_recent_corrections
        results = _run(get_recent_corrections("fp1"))
        assert results == []


# ---------------------------------------------------------------------------
# Benchmark Suite tests
# ---------------------------------------------------------------------------

class TestBenchmarkMetrics:
    def test_detection_f1_perfect(self):
        from tests.benchmarks.run_benchmark import compute_detection_f1
        assert compute_detection_f1(["a", "b"], ["a", "b"]) == 1.0

    def test_detection_f1_no_overlap(self):
        from tests.benchmarks.run_benchmark import compute_detection_f1
        assert compute_detection_f1(["a"], ["b"]) == 0.0

    def test_detection_f1_partial(self):
        from tests.benchmarks.run_benchmark import compute_detection_f1
        f1 = compute_detection_f1(["a", "b", "c"], ["a", "b"])
        assert 0.0 < f1 < 1.0

    def test_detection_f1_empty(self):
        from tests.benchmarks.run_benchmark import compute_detection_f1
        assert compute_detection_f1([], []) == 1.0

    def test_normalization_accuracy_identical(self):
        from tests.benchmarks.run_benchmark import compute_normalization_accuracy
        rows = [["Name", "Age"], ["Alice", "30"], ["Bob", "25"]]
        assert compute_normalization_accuracy(rows, rows) == 1.0

    def test_normalization_accuracy_no_output(self):
        from tests.benchmarks.run_benchmark import compute_normalization_accuracy
        expected = [["Name", "Age"], ["Alice", "30"]]
        assert compute_normalization_accuracy([], expected) == 0.0

    def test_data_loss_score_no_loss(self):
        from tests.benchmarks.run_benchmark import compute_data_loss_score
        rows = [["Name"], ["Alice"], ["Bob"]]
        assert compute_data_loss_score(rows, rows) == 1.0

    def test_data_loss_score_total_loss(self):
        from tests.benchmarks.run_benchmark import compute_data_loss_score
        expected = [["Name"], ["Alice"], ["Bob"]]
        assert compute_data_loss_score([], expected) == 0.0


class TestBenchmarkDiscovery:
    def test_discover_templates(self):
        from tests.benchmarks.run_benchmark import discover_templates
        templates = discover_templates()
        assert len(templates) >= 1
        first = templates[0]
        assert "name" in first
        assert "xlsx_path" in first
        assert "expected_csvs" in first
        assert os.path.exists(first["xlsx_path"])


# ---------------------------------------------------------------------------
# Batch Processor tests
# ---------------------------------------------------------------------------

class TestBatchProcessor:
    @patch("server.services.batch_processor.db")
    def test_create_batch(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.execute = AsyncMock()

        from server.services.batch_processor import create_batch
        result = _run(create_batch(
            ["/tmp/file1.xlsx", "/tmp/file2.xlsx"],
            user_email="test@test.com",
        ))

        assert isinstance(result, BatchJob)
        assert result.file_count == 2
        assert result.status == "pending"
        assert mock_db.execute.call_count == 3

    @patch("server.services.batch_processor.db")
    def test_get_batch_status_not_found(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.fetchrow = AsyncMock(return_value=None)

        from server.services.batch_processor import get_batch_status
        result = _run(get_batch_status("nonexistent"))
        assert result is None

    @patch("server.services.batch_processor.db")
    def test_get_batch_status_found(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.fetchrow = AsyncMock(return_value={
            "id": "b1",
            "user_email": "test@test.com",
            "status": "running",
            "file_count": 3,
            "completed_count": 1,
            "failed_count": 0,
            "template_id": None,
            "created_at": datetime.now(timezone.utc),
            "finished_at": None,
        })

        from server.services.batch_processor import get_batch_status
        result = _run(get_batch_status("b1"))
        assert isinstance(result, BatchJob)
        assert result.status == "running"
        assert result.completed_count == 1

    @patch("server.services.batch_processor.db")
    def test_get_batch_files(self, mock_db):
        mock_db.is_demo_mode = False
        mock_db.fetch = AsyncMock(return_value=[
            {
                "id": "f1",
                "batch_id": "b1",
                "file_path": "/tmp/test.xlsx",
                "file_name": "test.xlsx",
                "status": "completed",
                "job_id": "j1",
                "fingerprint": "fp1",
                "pattern_id": None,
                "error_detail": None,
                "row_count": 42,
                "started_at": datetime.now(timezone.utc),
                "finished_at": datetime.now(timezone.utc),
            },
        ])

        from server.services.batch_processor import get_batch_files
        result = _run(get_batch_files("b1"))
        assert len(result) == 1
        assert result[0].file_name == "test.xlsx"
        assert result[0].row_count == 42


# ---------------------------------------------------------------------------
# Toggle Gating tests
# ---------------------------------------------------------------------------

class TestToggleGating:
    def test_enterprise_mode_defaults_false(self):
        from server.routes.settings import DEFAULTS
        assert DEFAULTS.get("enterprise_mode") is False

    def test_enterprise_mode_in_defaults(self):
        from server.routes.settings import DEFAULTS
        assert "enterprise_mode" in DEFAULTS

    def test_batch_route_requires_enterprise(self):
        from server.routes.batch import _require_enterprise
        with patch("server.routes.batch.get_setting", return_value=False):
            from fastapi import HTTPException
            with pytest.raises(HTTPException) as exc_info:
                _require_enterprise()
            assert exc_info.value.status_code == 404

    def test_batch_route_passes_when_enabled(self):
        from server.routes.batch import _require_enterprise
        with patch("server.routes.batch.get_setting", return_value=True):
            _require_enterprise()


# ---------------------------------------------------------------------------
# Pydantic Model tests
# ---------------------------------------------------------------------------

class TestPydanticModels:
    def test_batch_job_defaults(self):
        job = BatchJob(id="b1")
        assert job.status == "pending"
        assert job.file_count == 0
        assert job.completed_count == 0
        assert job.failed_count == 0

    def test_batch_file_defaults(self):
        bf = BatchFile(id="f1", batch_id="b1")
        assert bf.status == "pending"
        assert bf.job_id is None

    def test_pattern_record_defaults(self):
        p = PatternRecord(id="p1", fingerprint="fp")
        assert p.version == 1
        assert p.use_count == 0
        assert p.confidence == 0.8

    def test_pattern_match_validation(self):
        pm = PatternMatch(pattern_id="p1", fingerprint="fp", similarity=0.9, confidence=0.85)
        assert pm.similarity == 0.9

    def test_correction_entry(self):
        ce = CorrectionEntry(id="c1", action="accept")
        assert ce.action == "accept"
        assert ce.fingerprint is None

    def test_benchmark_result(self):
        br = BenchmarkResult(id="br1", run_id="r1")
        assert br.template_name is None
        assert br.aggregate_score is None


# ---------------------------------------------------------------------------
# Legacy Compatibility tests
# ---------------------------------------------------------------------------

class TestLegacyCompat:
    def test_pattern_templates_still_available(self):
        from server.services.pattern_library import PATTERN_TEMPLATES
        assert "repeating_sections_year_melt" in PATTERN_TEMPLATES

    def test_get_template(self):
        from server.services.pattern_library import get_template
        t = get_template("repeating_sections_year_melt")
        assert t is not None
        assert "name" in t
        assert "scout_system_prompt" in t

    def test_list_templates(self):
        from server.services.pattern_library import list_templates
        templates = list_templates()
        assert len(templates) >= 1
        assert templates[0]["id"] == "repeating_sections_year_melt"
