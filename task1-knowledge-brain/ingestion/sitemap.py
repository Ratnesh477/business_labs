"""
Sitemap handling: fetch the XML, parse out article/folder/category URLs,
validate and de-duplicate them.

A sitemap tells you *what pages exist*, not the help center's category/folder
hierarchy -- that only becomes visible once we parse each page's breadcrumb
(see ingestion/parser.py). This module just gets a clean, deduplicated URL
list out of the XML.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import httpx

from config import settings

ARTICLE_RE = re.compile(r"/support/solutions/articles/(\d+)")
FOLDER_RE = re.compile(r"/support/solutions/folders/(\d+)")
SOLUTION_RE = re.compile(r"/support/solutions/(\d+)$")


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    kind: str  # "article" | "folder" | "solution" | "other"
    page_id: str | None
    last_modified: str | None = None


def classify(url: str) -> tuple[str, str | None]:
    if m := ARTICLE_RE.search(url):
        return "article", m.group(1)
    if m := FOLDER_RE.search(url):
        return "folder", m.group(1)
    if m := SOLUTION_RE.search(url):
        return "solution", m.group(1)
    return "other", None


def parse_sitemap_xml(xml_bytes: bytes) -> list[SitemapEntry]:
    """Parse a <urlset> sitemap. Tolerant of a missing namespace prefix."""
    root = ET.fromstring(xml_bytes)
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"

    entries: list[SitemapEntry] = []
    seen: set[str] = set()
    for url_el in root.findall(f"{ns}url"):
        loc_el = url_el.find(f"{ns}loc")
        if loc_el is None or not loc_el.text:
            continue
        url = loc_el.text.strip()
        if url in seen:
            continue
        seen.add(url)

        lastmod_el = url_el.find(f"{ns}lastmod")
        lastmod = lastmod_el.text.strip() if lastmod_el is not None and lastmod_el.text else None

        kind, page_id = classify(url)
        entries.append(SitemapEntry(url=url, kind=kind, page_id=page_id, last_modified=lastmod))
    return entries


async def fetch_sitemap(client: httpx.AsyncClient | None = None) -> list[SitemapEntry]:
    """Download and parse the live sitemap. Requires normal outbound network
    access -- in a network-restricted sandbox, use ingestion.seed_loader
    instead, which replays a fixed set of real articles fetched out-of-band."""
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(
            headers={"User-Agent": settings.user_agent},
            timeout=settings.crawl_timeout_seconds,
            follow_redirects=True,
        )
    try:
        resp = await client.get(settings.sitemap_url)
        resp.raise_for_status()
        return parse_sitemap_xml(resp.content)
    finally:
        if own_client:
            await client.aclose()


def article_urls_only(entries: list[SitemapEntry]) -> list[SitemapEntry]:
    """What we actually need to crawl for content. Folders/solutions are
    navigation containers; only `article` pages carry answerable text."""
    return [e for e in entries if e.kind == "article" and e.page_id]


def validate_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and parsed.netloc.endswith("brilliantdirectories.com")
