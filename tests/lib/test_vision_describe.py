"""Unit tests for lib.vision.ai_describe (SQL construction + response parsing)."""

import json

import pytest

from lib.vision.ai_describe import (
    DescribeResult,
    _build_parameters,
    _build_statement,
    _extract_response,
    _safe_json_loads,
    describe_image,
)
from lib.vision.errors import UnsupportedRuntimeError, VisionExtractionError


class TestBuildStatement:
    def test_includes_required_clauses(self):
        sql = _build_statement("/Volumes/c/s/v/job/sheet/")
        assert "ai_query(" in sql
        assert "files          => content" in sql
        # We do NOT pass responseFormat — Claude endpoints reject json_object,
        # and prompt-level JSON instructions work reliably across models.
        assert "responseFormat" not in sql
        assert "failOnError    => false" in sql
        assert "modelParameters" in sql
        assert "read_files('/Volumes/c/s/v/job/sheet/'" in sql

    def test_rejects_invalid_paths(self):
        with pytest.raises(ValueError):
            _build_statement("../etc/passwd")
        with pytest.raises(ValueError):
            _build_statement("/some/other/path")
        with pytest.raises(ValueError):
            _build_statement("/Volumes/c/s/v/job/'; DROP TABLE")


class TestBuildParameters:
    def test_named_parameters_shape(self):
        params = _build_parameters(endpoint="my-model", prompt="hi")
        names = [p.name for p in params]
        assert names == ["endpoint", "prompt"]
        values = {p.name: p.value for p in params}
        assert values["endpoint"] == "my-model"
        assert values["prompt"] == "hi"
        assert all(p.type == "STRING" for p in params)


class TestSafeJsonLoads:
    def test_plain_json(self):
        out = _safe_json_loads('{"a": 1}')
        assert out == {"a": 1}

    def test_markdown_fenced(self):
        out = _safe_json_loads('```json\n{"a": 1}\n```')
        assert out == {"a": 1}

    def test_embedded_json(self):
        out = _safe_json_loads('Sure! Here you go: {"a": 1} done.')
        assert out == {"a": 1}

    def test_invalid_returns_none(self):
        assert _safe_json_loads("nope") is None
        assert _safe_json_loads("") is None

    def test_array_returns_none(self):
        # We only accept top-level objects to match the contract.
        assert _safe_json_loads("[1, 2, 3]") is None


class TestExtractResponse:
    def test_struct_in_string(self):
        class StubResult:
            class result:  # noqa: N801
                data_array = [[json.dumps({"response": "hi", "error": None})]]
        text, err = _extract_response(StubResult())
        assert text == "hi"
        assert err is None

    def test_struct_dict(self):
        class StubResult:
            class result:  # noqa: N801
                data_array = [[{"response": "yo", "error": None}]]
        text, err = _extract_response(StubResult())
        assert text == "yo"
        assert err is None

    def test_error_surfaced(self):
        class StubResult:
            class result:  # noqa: N801
                data_array = [[json.dumps({"response": "", "error": "rate_limited"})]]
        _, err = _extract_response(StubResult())
        assert err == "rate_limited"

    def test_no_rows(self):
        class StubResult:
            class result:  # noqa: N801
                data_array = []
        text, err = _extract_response(StubResult())
        assert err is not None


class TestDescribeImage:
    def test_unsupported_runtime_translated(self):
        class StubClient:
            class statement_execution:  # noqa: N801
                @staticmethod
                def execute_statement(**kwargs):
                    raise RuntimeError("FUNCTION_NOT_FOUND ai_query")

        with pytest.raises(UnsupportedRuntimeError):
            describe_image(StubClient(), "wh1", "/Volumes/c/s/v/x/", "p")

    def test_happy_path_returns_describe_result(self):
        payload = json.dumps({
            "summary": "a form",
            "title": "Order Form",
            "extracted": {"customer": "Acme"},
            "objects": [{"type": "checkbox", "anchor": "C3", "value": "checked"}],
            "rag_chunks": [{"chunk_type": "summary", "text": "a form for Acme", "metadata": {}}],
        })

        class StubStatus:
            class state:  # noqa: N801
                value = "SUCCEEDED"

        class StubResult:
            status = StubStatus()
            class result:  # noqa: N801
                data_array = [[json.dumps({"response": payload, "error": None})]]

        class StubClient:
            class statement_execution:  # noqa: N801
                @staticmethod
                def execute_statement(**kwargs):
                    return StubResult()

        out = describe_image(StubClient(), "wh1", "/Volumes/c/s/v/x/", "p")
        assert isinstance(out, DescribeResult)
        assert out.summary == "a form"
        assert out.title == "Order Form"
        assert out.extracted == {"customer": "Acme"}
        assert len(out.objects) == 1
        assert out.objects[0]["type"] == "checkbox"
        assert len(out.rag_chunks) == 1

    def test_row_level_error_raises(self):
        class StubStatus:
            class state:  # noqa: N801
                value = "SUCCEEDED"

        class StubResult:
            status = StubStatus()
            class result:  # noqa: N801
                data_array = [[json.dumps({"response": "", "error": "timeout"})]]

        class StubClient:
            class statement_execution:  # noqa: N801
                @staticmethod
                def execute_statement(**kwargs):
                    return StubResult()

        with pytest.raises(VisionExtractionError):
            describe_image(StubClient(), "wh1", "/Volumes/c/s/v/x/", "p")
