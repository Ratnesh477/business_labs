"""
CLI entrypoint for a one-off or cron-triggered ingestion pass against the
LIVE help center. Requires normal outbound network access (not available in
the sandbox this repo was originally built in -- use ingestion/seed_loader.py
there instead; see README).

Usage:
    python3 scripts/run_ingestion.py                 # incremental (daily-refresh behavior)
    python3 scripts/run_ingestion.py --full          # re-check every page, ignore prior failures
    python3 scripts/run_ingestion.py --max-pages 20  # bounded test run
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from app.db import init_db
from config import settings
from ingestion.crawler import PoliteCrawler
from ingestion.pipeline import ingest_article, rebuild_embeddings
from retrieval.embeddings import get_embedder


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--max-pages", type=int, default=None)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    init_db()

    crawler = PoliteCrawler()
    outcomes = await crawler.crawl(max_pages=args.max_pages, full=args.full)

    embedder = get_embedder()
    embedder.load(settings.embedder_path)

    from app.db import get_connection

    conn = get_connection()
    changed = failed = 0
    try:
        for outcome in outcomes:
            if outcome.ok and outcome.parsed and outcome.changed:
                ingest_article(conn, outcome.parsed, embedder)
                changed += 1
            elif not outcome.ok:
                failed += 1
        conn.commit()
        if changed:
            rebuild_embeddings(conn, embedder)
            conn.commit()
    finally:
        conn.close()

    print(f"crawled={len(outcomes)} changed={changed} failed={failed}")


if __name__ == "__main__":
    asyncio.run(main())
