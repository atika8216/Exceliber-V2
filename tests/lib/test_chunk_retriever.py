"""Unit tests for server.services.chunk_retriever (BM25 chunk retrieval)."""

from lib.data.chunk_utils import Chunk
from server.services.chunk_retriever import retrieve_chunks, should_use_chunking


def _chunk(sheet: str, text: str, i: int) -> Chunk:
    return Chunk(
        chunk_type="row_block",
        sheet=sheet,
        row_start=i,
        row_end=i + 1,
        col_start=0,
        col_end=1,
        text=text,
    )


def test_retrieve_chunks_bm25():
    """Query keyword appears in one chunk only → that chunk ranks first."""
    chunks = [
        _chunk("S", "apple banana cherry", 0),
        _chunk("S", "delta epsilon uniquekeyword foxtrot", 1),
        _chunk("S", "grape honey", 2),
    ]
    ranked = retrieve_chunks("uniquekeyword", chunks, top_k=3)
    assert ranked
    assert ranked[0][0].text == chunks[1].text


def test_retrieve_chunks_empty_query():
    assert retrieve_chunks("", [_chunk("S", "hello world", 0)], top_k=5) == []
    assert retrieve_chunks("   ", [_chunk("S", "hello world", 0)], top_k=5) == []


def test_retrieve_chunks_top_k():
    chunks = [_chunk("S", f"doc number {i} token", i) for i in range(20)]
    ranked = retrieve_chunks("token", chunks, top_k=5)
    assert len(ranked) == 5


def test_should_use_chunking():
    assert should_use_chunking(201, 5) is True
    assert should_use_chunking(5, 11) is True
    assert should_use_chunking(200, 10) is False
    assert should_use_chunking(50, 5) is False
