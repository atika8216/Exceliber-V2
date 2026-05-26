"""BRTR-style chunk retriever for large spreadsheet sheets.

Uses BM25 scoring over chunk text with optional embedding-based reranking
and Reciprocal Rank Fusion (RRF) to select the most relevant chunks for
LLM-based tasks (detection, Q&A, normalization).

Activated only when a sheet exceeds the complexity threshold (>200 rows
or >10 columns) AND the enhanced_detection_v2 toggle is ON.
"""

import logging
import math
from typing import Optional

from lib.data.chunk_utils import Chunk, chunk_sheet

logger = logging.getLogger(__name__)

_RRF_K = 60
_MIN_ROWS_FOR_CHUNKING = 200
_MIN_COLS_FOR_CHUNKING = 10


def should_use_chunking(total_rows: int, total_cols: int) -> bool:
    """Return True when the sheet is large enough to benefit from chunk retrieval."""
    return total_rows > _MIN_ROWS_FOR_CHUNKING or total_cols > _MIN_COLS_FOR_CHUNKING


def _tokenize(text: str) -> list[str]:
    """Whitespace+punctuation tokenizer for BM25."""
    tokens: list[str] = []
    for word in text.lower().split():
        cleaned = word.strip(".,;:!?|\"'()[]{}")
        if cleaned:
            tokens.append(cleaned)
    return tokens


class _BM25:
    """Minimal BM25 implementation (Okapi BM25 with k1=1.5, b=0.75)."""

    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus = corpus
        self.n = len(corpus)
        self.avgdl = sum(len(d) for d in corpus) / max(1, self.n)

        self.df: dict[str, int] = {}
        for doc in corpus:
            seen: set[str] = set()
            for token in doc:
                if token not in seen:
                    self.df[token] = self.df.get(token, 0) + 1
                    seen.add(token)

    def score(self, query_tokens: list[str], doc_idx: int) -> float:
        doc = self.corpus[doc_idx]
        dl = len(doc)
        tf: dict[str, int] = {}
        for t in doc:
            tf[t] = tf.get(t, 0) + 1

        total = 0.0
        for q in query_tokens:
            df_q = self.df.get(q, 0)
            if df_q == 0:
                continue
            idf = math.log((self.n - df_q + 0.5) / (df_q + 0.5) + 1.0)
            tf_q = tf.get(q, 0)
            numerator = tf_q * (self.k1 + 1)
            denominator = tf_q + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
            total += idf * numerator / denominator
        return total

    def rank(self, query_tokens: list[str]) -> list[tuple[int, float]]:
        scores = [(i, self.score(query_tokens, i)) for i in range(self.n)]
        scores.sort(key=lambda x: -x[1])
        return scores


def _rrf_fuse(
    rankings: list[list[tuple[int, float]]],
    n_items: int,
    k: int = _RRF_K,
) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion over multiple ranking lists."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank_pos, (idx, _score) in enumerate(ranking):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank_pos + 1)
    result = sorted(scores.items(), key=lambda x: -x[1])
    return result


def retrieve_chunks(
    query: str,
    chunks: list[Chunk],
    top_k: int = 10,
) -> list[tuple[Chunk, float]]:
    """Retrieve the top_k most relevant chunks for a query using BM25 + RRF.

    Returns list of (chunk, score) tuples sorted by relevance.
    """
    if not chunks or not query.strip():
        return []

    corpus = [_tokenize(c.text) for c in chunks]
    query_tokens = _tokenize(query)

    bm25 = _BM25(corpus)
    bm25_ranking = bm25.rank(query_tokens)

    fused = _rrf_fuse([bm25_ranking], len(chunks))
    result: list[tuple[Chunk, float]] = []
    for idx, score in fused[:top_k]:
        result.append((chunks[idx], score))

    return result


async def retrieve_chunks_with_embeddings(
    query: str,
    chunks: list[Chunk],
    top_k: int = 10,
    embedding_endpoint: Optional[str] = None,
) -> list[tuple[Chunk, float]]:
    """Retrieve chunks using BM25 + optional FMAPI embedding with RRF fusion.

    Falls back to BM25-only if the embedding endpoint is unavailable.
    """
    if not chunks or not query.strip():
        return []

    corpus = [_tokenize(c.text) for c in chunks]
    query_tokens = _tokenize(query)
    bm25 = _BM25(corpus)
    bm25_ranking = bm25.rank(query_tokens)

    rankings = [bm25_ranking]

    if embedding_endpoint:
        try:
            embed_ranking = await _embedding_rank(query, chunks, embedding_endpoint)
            if embed_ranking:
                rankings.append(embed_ranking)
        except Exception as e:
            logger.warning("Embedding retrieval failed, using BM25 only: %s", e)

    fused = _rrf_fuse(rankings, len(chunks))
    result: list[tuple[Chunk, float]] = []
    for idx, score in fused[:top_k]:
        result.append((chunks[idx], score))

    return result


async def _embedding_rank(
    query: str,
    chunks: list[Chunk],
    endpoint: str,
) -> list[tuple[int, float]]:
    """Rank chunks by cosine similarity with query embedding from FMAPI."""
    import httpx

    from server.config import get_workspace_host, get_oauth_token

    host = get_workspace_host()
    token = get_oauth_token()

    texts = [query] + [c.text[:2000] for c in chunks]
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{host}/serving-endpoints/{endpoint}/invocations",
            headers={"Authorization": f"Bearer {token}"},
            json={"input": texts},
        )
        resp.raise_for_status()

    data = resp.json().get("data", [])
    if len(data) < 2:
        return []

    query_emb = data[0]["embedding"]
    scores: list[tuple[int, float]] = []
    for i, item in enumerate(data[1:]):
        chunk_emb = item["embedding"]
        sim = _cosine_similarity(query_emb, chunk_emb)
        scores.append((i, sim))
    scores.sort(key=lambda x: -x[1])
    return scores


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
