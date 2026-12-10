"""
Turns one raw Freshdesk/Freshworks-style help-center article page (the HTML
Brilliant Directories' Solution Center serves) into a normalized, structured
article: title, breadcrumb (category/folder), heading-tagged body sections,
and image references with their surrounding-text context.

This is the part of the pipeline that keeps retrieval from drowning in
navigation, banners, and ads: we deliberately throw away anything outside the
`.article-body` / `#articleContent`-style container.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

# Freshdesk-family help centers (which Brilliant Directories' Solution
# Center runs on) render the article body inside one of these containers,
# tried in order. If the vendor changes templates, add the new selector here
# -- nothing else in the pipeline needs to change.
BODY_SELECTORS = [
    "div.article-body",
    "div#articleContent",
    "div.article-content",
    "article .content",
    "main article",
]

PROMO_PATTERNS = re.compile(
    r"(cyber monday|holiday sale|countdown|marketplace|tracking pixel|advertisement)",
    re.IGNORECASE,
)


@dataclass
class ParsedImage:
    src: str
    alt: str
    surrounding_text: str  # the paragraph/list item immediately before or after the image


@dataclass
class ParsedSection:
    heading: str | None
    text: str


@dataclass
class ParsedArticle:
    article_id: str
    url: str
    title: str
    category: str | None
    folder: str | None
    sections: list[ParsedSection] = field(default_factory=list)
    images: list[ParsedImage] = field(default_factory=list)
    raw_text_hash_input: str = ""  # concatenation used for change-detection hashing


def _is_promo_image(img: Tag) -> bool:
    alt = (img.get("alt") or "").lower()
    src = (img.get("src") or "").lower()
    return bool(PROMO_PATTERNS.search(alt) or PROMO_PATTERNS.search(src) or "banner" in src)


def _nearest_text(img: Tag) -> str:
    """Grab the text of the nearest preceding block-level sibling, falling
    back to the following one. This is what lets us say 'this screenshot
    belongs to step 3', per the capstone's image-context requirement."""
    for sib in img.find_all_previous(["p", "li", "h1", "h2", "h3"], limit=1):
        txt = sib.get_text(" ", strip=True)
        if txt:
            return txt
    for sib in img.find_all_next(["p", "li"], limit=1):
        txt = sib.get_text(" ", strip=True)
        if txt:
            return txt
    return ""


def extract_breadcrumb(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    crumb = soup.select_one(".breadcrumb, nav.breadcrumbs, .cp-breadcrumb")
    if not crumb:
        return None, None
    parts = [a.get_text(strip=True) for a in crumb.find_all("a")]
    # Typical shape: Solution home > Category > Folder > Article title
    parts = [p for p in parts if p and p.lower() not in ("solution home", "home")]
    category = parts[0] if len(parts) >= 1 else None
    folder = parts[1] if len(parts) >= 2 else None
    return category, folder


def parse_article_html(article_id: str, url: str, html: str) -> ParsedArticle:
    soup = BeautifulSoup(html, "lxml")

    title_el = soup.select_one("h1, .article-title, title")
    title = title_el.get_text(strip=True) if title_el else f"Untitled article {article_id}"

    category, folder = extract_breadcrumb(soup)

    body: Tag | None = None
    for selector in BODY_SELECTORS:
        body = soup.select_one(selector)
        if body:
            break
    if body is None:
        body = soup.body or soup

    sections: list[ParsedSection] = []
    current_heading: str | None = None
    buffer: list[str] = []

    def flush():
        text = " ".join(buffer).strip()
        if text:
            sections.append(ParsedSection(heading=current_heading, text=text))
        buffer.clear()

    for el in body.find_all(["h1", "h2", "h3", "h4", "p", "li", "table"], recursive=True):
        if el.name in ("h1", "h2", "h3", "h4"):
            flush()
            current_heading = el.get_text(strip=True)
            continue
        txt = el.get_text(" ", strip=True)
        if txt:
            buffer.append(txt)
    flush()

    images: list[ParsedImage] = []
    for img in body.find_all("img"):
        if _is_promo_image(img):
            continue
        src = img.get("src") or img.get("data-src") or ""
        if not src:
            continue
        images.append(
            ParsedImage(src=src, alt=img.get("alt") or "", surrounding_text=_nearest_text(img))
        )

    raw_hash_input = title + "||" + "||".join(s.text for s in sections)

    return ParsedArticle(
        article_id=article_id,
        url=url,
        title=title,
        category=category,
        folder=folder,
        sections=sections,
        images=images,
        raw_text_hash_input=raw_hash_input,
    )
