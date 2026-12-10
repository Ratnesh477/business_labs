"""
The ingestion manifest is the crawler's memory of what it has already done.

It answers: for every URL in the sitemap, have we seen it before, has it
changed, and did it disappear? This is what makes the daily refresh cheap
(only reprocess what changed) and what makes a crash-and-restart safe
(resumable instead of starting from scratch).

Format on disk: one JSON object keyed by page_id, so a restart just loads
this file and diffs against the fresh sitemap fetch.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from config import settings


@dataclass
class ManifestRecord:
    page_id: str
    url: str
    content_hash: str | None = None       # None until first successful fetch
    last_modified_hint: str | None = None  # from sitemap <lastmod>, informational only
    status: str = "pending"                # pending | ok | failed | removed
    attempts: int = 0
    last_attempt_at: float | None = None
    last_success_at: float | None = None
    last_error: str | None = None


@dataclass
class Manifest:
    records: dict[str, ManifestRecord] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None = None) -> "Manifest":
        path = path or settings.manifest_path
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text())
        records = {pid: ManifestRecord(**r) for pid, r in raw.items()}
        return cls(records=records)

    def save(self, path: Path | None = None) -> None:
        path = path or settings.manifest_path
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {pid: asdict(r) for pid, r in self.records.items()}
        path.write_text(json.dumps(payload, indent=2))

    def diff(self, sitemap_page_ids: set[str]) -> dict[str, list[str]]:
        """Compare the manifest's known pages against a fresh sitemap fetch.
        Returns page_ids bucketed as new / known / removed. "Known" still
        needs a content-hash check after fetching to decide new vs unchanged."""
        known_ids = set(self.records.keys())
        return {
            "new": sorted(sitemap_page_ids - known_ids),
            "known": sorted(sitemap_page_ids & known_ids),
            "removed": sorted(known_ids - sitemap_page_ids),
        }

    def upsert_success(self, page_id: str, url: str, content: str) -> bool:
        """Returns True if content changed (or is brand new)."""
        new_hash = content_hash(content)
        existing = self.records.get(page_id)
        changed = existing is None or existing.content_hash != new_hash
        rec = existing or ManifestRecord(page_id=page_id, url=url)
        rec.url = url
        rec.content_hash = new_hash
        rec.status = "ok"
        rec.attempts = 0
        rec.last_success_at = time.time()
        rec.last_attempt_at = rec.last_success_at
        rec.last_error = None
        self.records[page_id] = rec
        return changed

    def record_failure(self, page_id: str, url: str, error: str) -> None:
        rec = self.records.get(page_id) or ManifestRecord(page_id=page_id, url=url)
        rec.attempts += 1
        rec.status = "failed"
        rec.last_attempt_at = time.time()
        rec.last_error = error
        self.records[page_id] = rec

    def mark_removed(self, page_id: str) -> None:
        if page_id in self.records:
            self.records[page_id].status = "removed"

    def should_retry(self, page_id: str, max_retries: int) -> bool:
        rec = self.records.get(page_id)
        return rec is None or rec.status != "failed" or rec.attempts < max_retries


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
