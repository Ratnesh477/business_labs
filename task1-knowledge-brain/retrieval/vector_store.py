"""
The vector store: persists chunk embeddings in SQLite (as BLOBs) and loads
them into an in-memory numpy matrix for brute-force cosine similarity at
query time.

Why not a dedicated vector DB (see also app/db.py's note): at this corpus
size -- hundreds of articles, a few thousand chunks, each a few hundred
floats -- the whole matrix is a few MB. Loading it once per process and
doing `matrix @ query_vector` is faster than a network round trip to an
external vector DB would be, and it keeps "one command to run everything"
true. DESIGN.md documents exactly where this stops being true (roughly
10^5-10^6 chunks) and what we'd switch to (pgvector, given we're already
comfortable with relational storage, or Chroma/Qdrant for a drop-in
ANN index).

Deleting/updating a vector: because embeddings are deterministic given the
article's chunk text, re-ingesting an article is "delete this article_id's
chunks, insert new ones" -- see delete_article_chunks + upsert_chunks. This
is also what keeps re-ingestion idempotent (Step 1.7's requirement).
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass

import numpy as np

from app.db import get_connection
from retrieval.chunker import Chunk
from retrieval.embeddings import Embedder


@dataclass
class ScoredChunk:
    chunk_id: str
    article_id: str
    heading: str | None
    text: str
    image_refs: list[str]
    score: float


def _serialize(vec: np.ndarray) -> bytes:
    return vec.astype(np.float32).tobytes()


def _deserialize(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def delete_article_chunks(conn: sqlite3.Connection, article_id: str) -> None:
    conn.execute("DELETE FROM chunks WHERE article_id = ?", (article_id,))


def upsert_chunks(conn: sqlite3.Connection, chunks: list[Chunk], embeddings: np.ndarray) -> list[str]:
    chunk_ids = []
    for chunk, emb in zip(chunks, embeddings):
        chunk_id = str(uuid.uuid4())
        chunk_ids.append(chunk_id)
        conn.execute(
            "INSERT INTO chunks (chunk_id, article_id, heading, text, image_refs, embedding, token_estimate) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                chunk_id,
                chunk.article_id,
                chunk.heading,
                chunk.text,
                json.dumps(chunk.image_refs),
                _serialize(emb),
                max(1, len(chunk.text) // 4),
            ),
        )
    return chunk_ids


class InMemoryIndex:
    """Loaded once per process (or re-loaded after an ingestion run) --
    see app/main.py's lifespan hook."""

    def __init__(self) -> None:
        self.chunk_ids: list[str] = []
        self.article_ids: list[str] = []
        self.headings: list[str | None] = []
        self.texts: list[str] = []
        self.image_refs: list[list[str]] = []
        self.matrix: np.ndarray | None = None  # shape (n_chunks, dim), L2-normalized rows
        self._bm25 = None
        self._bm25_tokens: list[list[str]] = []

    def load_from_db(self) -> None:
        from rank_bm25 import BM25Okapi

        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT c.chunk_id, c.article_id, c.heading, c.text, c.image_refs, c.embedding "
                "FROM chunks c JOIN articles a ON a.article_id = c.article_id "
                "WHERE a.status = 'active'"
            ).fetchall()
        finally:
            conn.close()

        self.chunk_ids = [r["chunk_id"] for r in rows]
        self.article_ids = [r["article_id"] for r in rows]
        self.headings = [r["heading"] for r in rows]
        self.texts = [r["text"] for r in rows]
        self.image_refs = [json.loads(r["image_refs"] or "[]") for r in rows]

        if rows:
            vectors = [_deserialize(r["embedding"]) for r in rows]
            matrix = np.vstack(vectors)
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            self.matrix = matrix / norms
        else:
            self.matrix = None

        self._bm25_tokens = [t.lower().split() for t in self.texts]
        self._bm25 = BM25Okapi(self._bm25_tokens) if self._bm25_tokens else None

    @property
    def size(self) -> int:
        return len(self.chunk_ids)

    def semantic_search(self, query_vec: np.ndarray, top_k: int) -> list[tuple[int, float]]:
        if self.matrix is None or self.matrix.shape[0] == 0:
            return []
        q = query_vec / (np.linalg.norm(query_vec) or 1.0)
        scores = self.matrix @ q
        top_idx = np.argsort(-scores)[:top_k]
        return [(int(i), float(scores[i])) for i in top_idx]

    def keyword_search(self, query: str, top_k: int) -> list[tuple[int, float]]:
        if self._bm25 is None:
            return []
        scores = self._bm25.get_scores(query.lower().split())
        if scores.max(initial=0) > 0:
            scores = scores / scores.max()
        top_idx = np.argsort(-scores)[:top_k]
        return [(int(i), float(scores[i])) for i in top_idx]

    def get(self, idx: int) -> ScoredChunk:
        return ScoredChunk(
            chunk_id=self.chunk_ids[idx],
            article_id=self.article_ids[idx],
            heading=self.headings[idx],
            text=self.texts[idx],
            image_refs=self.image_refs[idx],
            score=0.0,
        )


_INDEX_SINGLETON: InMemoryIndex | None = None


def get_index(refresh: bool = False) -> InMemoryIndex:
    global _INDEX_SINGLETON
    if _INDEX_SINGLETON is None or refresh:
        _INDEX_SINGLETON = InMemoryIndex()
        _INDEX_SINGLETON.load_from_db()
    return _INDEX_SINGLETON
