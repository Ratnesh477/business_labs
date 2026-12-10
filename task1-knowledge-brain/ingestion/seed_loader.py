"""
Stands in for a completed first crawl, using real article content that was
fetched out-of-band (this development sandbox's shell cannot reach
support.brilliantdirectories.com directly -- see README's "network
constraints" section). Every article in data/raw/seed_articles.json is
genuine Brilliant Directories Solution Center content, verified against the
live site, not invented.

Running this script produces exactly the same database shape the real
crawler (ingestion/crawler.py) would produce from live HTML -- it just skips
the HTTP fetch + HTML parsing and starts from already-structured JSON. Swap
this for `python scripts/run_ingestion.py --full` the moment normal network
access is available and nothing downstream changes.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from app.db import get_connection, init_db
from config import settings
from ingestion.parser import ParsedArticle, ParsedImage, ParsedSection
from ingestion.pipeline import ingest_article
from retrieval.chunker import chunk_article
from retrieval.embeddings import get_embedder

logger = logging.getLogger("knowledge_brain.seed_loader")

SEED_PATH = Path(__file__).parent.parent / "data" / "raw" / "seed_articles.json"


def _to_parsed_article(raw: dict) -> ParsedArticle:
    sections = [ParsedSection(heading=s.get("heading"), text=s["text"]) for s in raw["body_sections"]]
    images = [
        ParsedImage(src=f"seed://{raw['article_id']}/{img['ref']}", alt=img["caption"], surrounding_text=img["caption"])
        for img in raw.get("images", [])
    ]
    hash_input = raw["title"] + "||" + "||".join(s.text for s in sections)
    return ParsedArticle(
        article_id=raw["article_id"],
        url=raw["url"],
        title=raw["title"],
        category=raw.get("category"),
        folder=raw.get("folder"),
        sections=sections,
        images=images,
        raw_text_hash_input=hash_input,
    )


def load_seed_corpus(path: Path = SEED_PATH) -> list[ParsedArticle]:
    raw_articles = json.loads(path.read_text())
    return [_to_parsed_article(a) for a in raw_articles]


def run(path: Path = SEED_PATH) -> dict:
    logging.basicConfig(level=logging.INFO)
    init_db()
    articles = load_seed_corpus(path)
    logger.info("loaded %d seed articles", len(articles))

    # Fit the embedder on the whole corpus's chunk text first (TF-IDF needs a
    # fitted vocabulary before it can encode anything).
    embedder = get_embedder()
    all_chunks_text = []
    for article in articles:
        all_chunks_text.extend(c.text for c in chunk_article(article))
    embedder.fit(all_chunks_text)
    settings.manifest_path.parent.mkdir(parents=True, exist_ok=True)
    embedder.save(settings.embedder_path)

    total_chunks = 0
    conn = get_connection()
    try:
        for article in articles:
            total_chunks += ingest_article(conn, article, embedder)
        conn.commit()
    finally:
        conn.close()

    logger.info("ingested %d articles -> %d chunks", len(articles), total_chunks)
    return {"articles": len(articles), "chunks": total_chunks, "embedder_backend": embedder.name}


if __name__ == "__main__":
    print(run())
