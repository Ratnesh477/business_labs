"""
SQLite is the storage layer for articles, chunks (with their embeddings stored
as serialized numpy arrays), images, and escalations.

Why SQLite instead of a dedicated vector DB: at this scale (hundreds of
articles -> a few thousand chunks) brute-force cosine similarity over an
in-memory numpy matrix is sub-millisecond, and SQLite gives us transactions,
a single file to back up, and zero extra infrastructure to run the whole
project with one command. DESIGN.md documents the upgrade path (Postgres +
pgvector, or Chroma/Qdrant) once the help center is large enough that
loading all vectors into memory stops being the right trade-off.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    article_id      TEXT PRIMARY KEY,
    url             TEXT NOT NULL,
    title           TEXT NOT NULL,
    category        TEXT,
    folder          TEXT,
    content_hash    TEXT NOT NULL,
    last_modified   TEXT,
    ingested_at     TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active'  -- active | removed
);

CREATE TABLE IF NOT EXISTS images (
    image_id        TEXT PRIMARY KEY,
    article_id      TEXT NOT NULL REFERENCES articles(article_id),
    ref             TEXT,
    caption         TEXT,
    source_path     TEXT,
    description     TEXT,          -- vision-model output
    description_confidence REAL
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id        TEXT PRIMARY KEY,
    article_id      TEXT NOT NULL REFERENCES articles(article_id),
    heading         TEXT,
    text            TEXT NOT NULL,
    image_refs      TEXT,          -- JSON list of image_ids attached to this chunk
    embedding       BLOB,          -- serialized float32 numpy array
    token_estimate  INTEGER
);

CREATE TABLE IF NOT EXISTS escalations (
    escalation_id   TEXT PRIMARY KEY,
    question        TEXT NOT NULL,
    retrieved_chunk_ids TEXT,       -- JSON list, evidence that was insufficient
    status          TEXT NOT NULL DEFAULT 'open',  -- open | resolved
    expert_answer   TEXT,
    expert_sources  TEXT,
    created_at      TEXT NOT NULL,
    resolved_at     TEXT,
    resolution_article_id TEXT      -- set once promoted into a knowledge record
);

CREATE INDEX IF NOT EXISTS idx_chunks_article ON chunks(article_id);
CREATE INDEX IF NOT EXISTS idx_images_article ON images(article_id);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    settings.ensure_dirs()
    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
