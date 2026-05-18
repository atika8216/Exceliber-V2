"""Unit tests for lib.vision.delta_writer."""

import pytest

from lib.vision.delta_writer import (
    ChunkRow,
    _is_variant_error,
    _validate_fqn,
    ensure_chunks_table,
    ensure_documents_table,
    insert_chunks,
    insert_document,
)


class _CapturingExecutor:
    """In-memory stand-in for client.statement_execution."""

    def __init__(self, fail_first_with: Exception | None = None):
        self.calls: list[dict] = []
        self._fail_first_with = fail_first_with
        self._call_count = 0

    def execute_statement(self, **kwargs):
        self._call_count += 1
        if self._fail_first_with and self._call_count == 1:
            raise self._fail_first_with
        self.calls.append(kwargs)
        return _StubResult()


class _StubResult:
    class status:  # noqa: N801
        class state:  # noqa: N801
            value = "SUCCEEDED"


class _StubClient:
    def __init__(self, executor):
        self.statement_execution = executor


class TestValidateFqn:
    def test_valid(self):
        _validate_fqn("c.s.t")
        _validate_fqn("my_cat.my-sch.my_table")

    def test_invalid(self):
        with pytest.raises(ValueError):
            _validate_fqn("two_parts.only")
        with pytest.raises(ValueError):
            _validate_fqn("a.b.c; DROP TABLE")
        with pytest.raises(ValueError):
            _validate_fqn("")


class TestEnsureDocumentsTable:
    def test_creates_with_variant(self):
        exec_ = _CapturingExecutor()
        client = _StubClient(exec_)
        used = ensure_documents_table(client, "wh1", "c.s.t")
        assert used is True
        assert len(exec_.calls) == 1
        assert "VARIANT" in exec_.calls[0]["statement"]

    def test_falls_back_to_string(self):
        exec_ = _CapturingExecutor(fail_first_with=RuntimeError("VARIANT NOT SUPPORTED on this runtime"))
        client = _StubClient(exec_)
        used = ensure_documents_table(client, "wh1", "c.s.t")
        assert used is False
        # 1 call captured (the fallback); the failing first call was raised before capture.
        assert len(exec_.calls) == 1
        assert "VARIANT" not in exec_.calls[0]["statement"]

    def test_unrelated_error_propagates(self):
        exec_ = _CapturingExecutor(fail_first_with=RuntimeError("permission denied"))
        client = _StubClient(exec_)
        with pytest.raises(RuntimeError):
            ensure_documents_table(client, "wh1", "c.s.t")


class TestEnsureChunksTable:
    def test_creates_with_variant(self):
        exec_ = _CapturingExecutor()
        client = _StubClient(exec_)
        used = ensure_chunks_table(client, "wh1", "c.s.t_chunks")
        assert used is True
        assert "chunk_metadata VARIANT" in exec_.calls[0]["statement"]


class TestInsertDocument:
    def test_uses_parse_json_when_variant(self):
        exec_ = _CapturingExecutor()
        client = _StubClient(exec_)
        insert_document(
            client, "wh1", "c.s.t",
            doc_id="d1", source_file="f.xlsx", sheet_name="Form",
            title="t", summary="s",
            extracted_json='{"a":1}', objects_json="[]",
            rendered_volume_path=None, model_used="m",
            extraction_status="ok", extraction_error=None,
            use_variant=True,
        )
        sql = exec_.calls[0]["statement"]
        assert "parse_json(?)" in sql
        # Two json columns => two parse_json placeholders.
        assert sql.count("parse_json(?)") == 2

    def test_no_parse_json_when_string_fallback(self):
        exec_ = _CapturingExecutor()
        client = _StubClient(exec_)
        insert_document(
            client, "wh1", "c.s.t",
            doc_id="d1", source_file="f.xlsx", sheet_name=None,
            title=None, summary=None,
            extracted_json="{}", objects_json="[]",
            rendered_volume_path=None, model_used="m",
            extraction_status="ok", extraction_error=None,
            use_variant=False,
        )
        sql = exec_.calls[0]["statement"]
        assert "parse_json" not in sql


class TestInsertChunks:
    def test_one_call_per_chunk(self):
        exec_ = _CapturingExecutor()
        client = _StubClient(exec_)
        chunks = [
            ChunkRow(chunk_id="1", chunk_type="summary", text="x", metadata={"a": 1}),
            ChunkRow(chunk_id="2", chunk_type="section", text="y", metadata={}),
        ]
        n = insert_chunks(client, "wh1", "c.s.t", "doc1", chunks, use_variant=True)
        assert n == 2
        assert len(exec_.calls) == 2
        assert "parse_json(?)" in exec_.calls[0]["statement"]

    def test_empty_short_circuits(self):
        exec_ = _CapturingExecutor()
        client = _StubClient(exec_)
        n = insert_chunks(client, "wh1", "c.s.t", "doc1", [], use_variant=True)
        assert n == 0
        assert exec_.calls == []


class TestVariantErrorClassifier:
    def test_matches_unsupported(self):
        assert _is_variant_error(RuntimeError("VARIANT is unsupported on this runtime"))
        assert _is_variant_error(RuntimeError("Unknown type VARIANT"))

    def test_misses_unrelated(self):
        assert not _is_variant_error(RuntimeError("permission denied"))
        assert not _is_variant_error(RuntimeError("network timeout"))
