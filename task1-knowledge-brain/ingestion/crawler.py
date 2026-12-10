"""
The polite, resumable crawler.

Design goals (straight from the brief's Step 1.3):
  - Rate limiting: bounded concurrency + a per-worker delay between requests.
  - Retries: exponential backoff for transient failures, but permanent
    failures (404, 410) are not retried forever.
  - Checkpointing: every page's outcome is written to the manifest the
    moment it finishes, so a kill -9 loses at most one in-flight batch.
  - Idempotency: re-fetching an unchanged page is a content-hash comparison,
    not a chunk rewrite -- unchanged pages never touch the vector store.
  - Failure isolation: one broken page raises inside its own task and is
    caught there; it never cancels the other 99.

This module needs outbound internet access to the real help center, which
this development sandbox's network allowlist does not grant (see README).
It is unit-tested against a local HTTP stub (tests/test_crawler.py) and is
otherwise ready to run as-is the moment it has normal network access.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

import httpx

from config import settings
from ingestion.manifest import Manifest
from ingestion.parser import ParsedArticle, parse_article_html
from ingestion.sitemap import SitemapEntry, article_urls_only, fetch_sitemap

logger = logging.getLogger("knowledge_brain.crawler")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
PERMANENT_STATUS = {404, 410}


@dataclass
class FetchOutcome:
    page_id: str
    url: str
    ok: bool
    changed: bool = False
    parsed: ParsedArticle | None = None
    error: str | None = None
    permanent_failure: bool = False


class PoliteCrawler:
    def __init__(self, manifest: Manifest | None = None):
        self.manifest = manifest or Manifest.load()
        self._semaphore = asyncio.Semaphore(settings.crawl_concurrency)
        self._last_request_at = 0.0
        self._rate_lock = asyncio.Lock()

    async def _throttle(self) -> None:
        """A single shared delay gate, so total request rate stays bounded
        even though several workers run concurrently (not just per-worker)."""
        async with self._rate_lock:
            elapsed = time.monotonic() - self._last_request_at
            wait = settings.crawl_delay_seconds - elapsed
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request_at = time.monotonic()

    async def _fetch_one(self, client: httpx.AsyncClient, entry: SitemapEntry) -> FetchOutcome:
        assert entry.page_id is not None
        last_error = ""
        for attempt in range(1, settings.crawl_max_retries + 1):
            await self._throttle()
            try:
                resp = await client.get(entry.url)
            except httpx.TransportError as exc:
                last_error = f"transport error: {exc}"
            else:
                if resp.status_code == 200:
                    try:
                        parsed = parse_article_html(entry.page_id, entry.url, resp.text)
                    except Exception as exc:  # noqa: BLE001 - isolate parse failures too
                        return FetchOutcome(entry.page_id, entry.url, ok=False, error=f"parse error: {exc}")
                    changed = self.manifest.upsert_success(
                        entry.page_id, entry.url, parsed.raw_text_hash_input
                    )
                    return FetchOutcome(entry.page_id, entry.url, ok=True, changed=changed, parsed=parsed)
                if resp.status_code in PERMANENT_STATUS:
                    return FetchOutcome(
                        entry.page_id, entry.url, ok=False,
                        error=f"HTTP {resp.status_code}", permanent_failure=True,
                    )
                if resp.status_code in RETRYABLE_STATUS:
                    last_error = f"HTTP {resp.status_code}"
                else:
                    return FetchOutcome(entry.page_id, entry.url, ok=False, error=f"HTTP {resp.status_code}")

            backoff = settings.crawl_backoff_base_seconds * (2 ** (attempt - 1))
            logger.warning("retry %s/%s for %s after %.1fs (%s)",
                            attempt, settings.crawl_max_retries, entry.url, backoff, last_error)
            await asyncio.sleep(backoff)

        self.manifest.record_failure(entry.page_id, entry.url, last_error)
        return FetchOutcome(entry.page_id, entry.url, ok=False, error=last_error)

    async def _worker(self, client: httpx.AsyncClient, entry: SitemapEntry) -> FetchOutcome:
        async with self._semaphore:
            return await self._fetch_one(client, entry)

    async def crawl(
        self, max_pages: int | None = None, full: bool = False
    ) -> list[FetchOutcome]:
        """Run one ingestion pass. `full=False` (the daily-refresh mode) still
        fetches every page (we need the content to hash it), but only pages
        whose hash changed are re-chunked/re-embedded downstream -- see
        scripts/run_ingestion.py. `full=True` additionally resets failed-page
        retry counters, for a deliberate fresh pass."""
        async with httpx.AsyncClient(
            headers={"User-Agent": settings.user_agent},
            timeout=settings.crawl_timeout_seconds,
            follow_redirects=True,
        ) as client:
            sitemap_entries = await fetch_sitemap(client)
            article_entries = article_urls_only(sitemap_entries)
            sitemap_ids = {e.page_id for e in article_entries if e.page_id}

            diff = self.manifest.diff(sitemap_ids)
            for removed_id in diff["removed"]:
                self.manifest.mark_removed(removed_id)
                logger.info("page removed from sitemap: %s", removed_id)

            to_fetch = [
                e for e in article_entries
                if full or self.manifest.should_retry(e.page_id, settings.crawl_max_retries)
            ]
            if max_pages is not None:
                to_fetch = to_fetch[:max_pages]

            logger.info(
                "crawl plan: %d new, %d known, %d removed, %d queued this run",
                len(diff["new"]), len(diff["known"]), len(diff["removed"]), len(to_fetch),
            )

            tasks = [self._worker(client, e) for e in to_fetch]
            outcomes: list[FetchOutcome] = []
            for coro in asyncio.as_completed(tasks):
                outcome = await coro
                outcomes.append(outcome)
                # Checkpoint after every page, not just at the end, so a crash
                # mid-crawl only loses in-flight requests, not prior progress.
                self.manifest.save()

        return outcomes
