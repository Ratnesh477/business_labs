"""
Glue between "we have a ParsedArticle" and "it's in the database, chunked,
embedded, and searchable." Used by both the real crawler (ingestion/crawler.py,
once it has network access) and the sandbox seed loader
(ingestion/seed_loader.py), so both paths are guaranteed to produce
identically-shaped data for Tasks 2 and 3 to query.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
import uuid

from ingestion.manifest import content_hash
from ingestion.parser import ParsedArticle
from multimodal.image_understanding import describe_image
from retrieval.chunker import chunk_article
from retrieval.embeddings import Embedder
from retrieval.vector_store import delete_article_chunks, upsert_chunks


def upsert_article_images(conn: sqlite3.Connection, article: ParsedArticle) -> None:
    conn.execute("DELETE FROM images WHERE article_id = ?", (article.article_id,))
    for idx, img in enumerate(article.images):
        desc = describe_image(alt=img.alt, surrounding_text=img.surrounding_text)
        conn.execute(
            "INSERT INTO images (image_id, article_id, ref, caption, source_path, description, "
            "description_confidence) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                article.article_id,
                str(idx),
                img.alt or img.surrounding_text[:120],
                img.src,
                desc.description,
                desc.confidence,
            ),
        )


def upsert_article_record(conn: sqlite3.Connection, article: ParsedArticle) -> None:
    conn.execute(
        """
        INSERT INTO articles (article_id, url, title, category, folder, content_hash,
                               last_modified, ingested_at, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active')
        ON CONFLICT(article_id) DO UPDATE SET
            url=excluded.url, title=excluded.title, category=excluded.category,
            folder=excluded.folder, content_hash=excluded.content_hash,
            ingested_at=excluded.ingested_at, status='active'
        """,
        (
            article.article_id,
            article.url,
            article.title,
            article.category,
            article.folder,
            content_hash(article.raw_text_hash_input),
            dt.datetime.utcnow().isoformat(),
            dt.datetime.utcnow().isoformat(),
        ),
    )


def ingest_article(conn: sqlite3.Connection, article: ParsedArticle, embedder: Embedder) -> int:
    """Full idempotent upsert for one article: article row, images, and
    re-chunked + re-embedded chunks. Returns the number of chunks written."""
    upsert_article_record(conn, article)
    upsert_article_images(conn, article)

    chunks = chunk_article(article)
    delete_article_chunks(conn, article.article_id)

    texts = [c.text for c in chunks]
    embeddings = embedder.encode(texts)
    upsert_chunks(conn, chunks, embeddings)
    return len(chunks)


def rebuild_embeddings(conn: sqlite3.Connection, embedder: Embedder) -> int:
    """Refit the embedder on the *entire* active corpus and re-embed every
    chunk, then persist the refitted embedder.

    Why this has to exist: TF-IDF's vocabulary is fixed at fit time. If we
    only encoded a newly-added chunk (e.g. a promoted expert answer, or one
    changed article from a daily refresh) with the *old* vectorizer, any
    word that's new to the corpus would silently vanish from that chunk's
    vector -- a real bug we hit while testing escalation resolution (an
    expert's answer mentioning "Bitcoin" embedded as all-zeros because
    "bitcoin" wasn't in the original seed corpus's vocabulary, so the
    answer was unfindable even though it had just been added). Re-fitting
    on the whole corpus is the honest fix for a lexical embedder; it's also
    exactly the "self-evolving" requirement from the brief: the brain's
    vocabulary grows every time real content is added, not just its
    document count. At this corpus size (low thousands of chunks) refitting
    takes well under a second -- see EVALS.md for the measured cost at
    ingestion time, which is the only time this runs."""
    from retrieval.chunker import Chunk

    rows = conn.execute(
        "SELECT c.chunk_id, c.article_id, c.heading, c.text, c.image_refs FROM chunks c "
        "JOIN articles a ON a.article_id = c.article_id WHERE a.status='active'"
    ).fetchall()
    if not rows:
        return 0

    texts = [r["text"] for r in rows]
    embedder.fit(texts)
    embeddings = embedder.encode(texts)
    from config import settings as _settings

    embedder.save(_settings.embedder_path)

    for row, emb in zip(rows, embeddings):
        conn.execute(
            "UPDATE chunks SET embedding = ? WHERE chunk_id = ?",
            (emb.astype("float32").tobytes(), row["chunk_id"]),
        )
    return len(rows)


def deactivate_article(conn: sqlite3.Connection, article_id: str) -> None:
    """A removed article must stop appearing in answers (brief's requirement) --
    we keep the row (for audit/history) but flip status, and vector_store's
    load_from_db only ever selects status='active' chunks."""
    conn.execute("UPDATE articles SET status = 'removed' WHERE article_id = ?", (article_id,))
    delete_article_chunks(conn, article_id)
