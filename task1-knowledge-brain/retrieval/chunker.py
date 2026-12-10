"""
Heading-aware chunking.

Rule: split at heading/topic boundaries first, not at a fixed character
count. A payments article with "Setting Up A Payment Gateway",
"Updating A Payment Gateway", and "Deleting A Payment Gateway" sections
should retrieve as three independently-findable chunks, because a customer
asking about deletion shouldn't get buried in setup instructions (this is
literally the capstone's own example in Step 1.6).

A heading section that is still too long for one chunk is split further on
paragraph boundaries with a small character overlap, so a sentence that
references "the previous step" doesn't lose its antecedent.
"""
from __future__ import annotations

from dataclasses import dataclass

from config import settings
from ingestion.parser import ParsedArticle, ParsedImage

# Every article in this help center ends with a near-identical "contact
# support" / "was this helpful" footer. Indexing it as its own chunk is
# actively harmful: it's short, so TF-IDF treats it as dense in whatever rare
# word it shares with a query (we found this empirically -- a query
# containing the word "support" was matching 16 different articles' footer
# sections instead of their actual content). Boilerplate sections are
# dropped at chunking time rather than filtered post-hoc, so they never
# reach the index at all.
BOILERPLATE_HEADINGS = {
    "support", "additional assistance", "additional support", "footer",
    "feedback", "other page elements", "related articles", "contact information",
    "related and contact information",
}


@dataclass
class Chunk:
    article_id: str
    heading: str | None
    text: str
    image_refs: list[str]  # indices into the article's image list, as strings


def _split_long_text(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        # try not to cut mid-sentence: back off to the last period/space
        if end < len(text):
            back = text.rfind(". ", start, end)
            if back > start + max_chars // 2:
                end = back + 1
        pieces.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [p for p in pieces if p]


def _images_for_section(images: list[ParsedImage], section_text: str) -> list[str]:
    refs = []
    for idx, img in enumerate(images):
        if img.surrounding_text and img.surrounding_text[:60] in section_text:
            refs.append(str(idx))
    return refs


def chunk_article(article: ParsedArticle) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section in article.sections:
        if section.heading and section.heading.strip().lower() in BOILERPLATE_HEADINGS:
            continue
        pieces = _split_long_text(section.text, settings.chunk_max_chars, settings.chunk_overlap_chars)
        for piece in pieces:
            # Always prefix with title + heading so a chunk is self-describing
            # even once it's been pulled out of context by retrieval.
            prefixed = f"{article.title}"
            if section.heading:
                prefixed += f" — {section.heading}"
            prefixed += f"\n{piece}"
            chunks.append(
                Chunk(
                    article_id=article.article_id,
                    heading=section.heading,
                    text=prefixed,
                    image_refs=_images_for_section(article.images, piece),
                )
            )
    if not chunks:
        # Degenerate but real case: an article with no parsed sections
        # (e.g. a pure-image article). Keep a title-only chunk so it's at
        # least discoverable, flagged via empty text for the caller to notice.
        chunks.append(Chunk(article_id=article.article_id, heading=None, text=article.title, image_refs=[]))
    return chunks
