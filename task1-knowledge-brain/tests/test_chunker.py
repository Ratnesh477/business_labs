from ingestion.parser import ParsedArticle, ParsedSection
from retrieval.chunker import chunk_article, _split_long_text


def test_chunks_split_at_heading_boundaries():
    article = ParsedArticle(
        article_id="a1", url="http://x", title="Payment Gateways", category=None, folder=None,
        sections=[
            ParsedSection(heading="Setting Up", text="Step one. Step two."),
            ParsedSection(heading="Deleting", text="Click delete."),
        ],
    )
    chunks = chunk_article(article)
    assert len(chunks) == 2
    assert chunks[0].heading == "Setting Up"
    assert chunks[1].heading == "Deleting"
    assert "Step one" in chunks[0].text
    assert "Click delete" in chunks[1].text


def test_boilerplate_sections_are_dropped():
    article = ParsedArticle(
        article_id="a2", url="http://x", title="T", category=None, folder=None,
        sections=[
            ParsedSection(heading="Overview", text="Real content here."),
            ParsedSection(heading="Support", text="Email support@example.com"),
            ParsedSection(heading="Feedback", text="Was this helpful?"),
        ],
    )
    chunks = chunk_article(article)
    assert len(chunks) == 1
    assert chunks[0].heading == "Overview"


def test_long_section_splits_with_overlap():
    text = "Sentence number %d. " * 200
    text = text % tuple(range(200))
    pieces = _split_long_text(text, max_chars=500, overlap=50)
    assert len(pieces) > 1
    # every piece respects the max size (plus a small slack for sentence boundaries)
    assert all(len(p) <= 600 for p in pieces)


def test_no_sections_still_produces_one_discoverable_chunk():
    article = ParsedArticle(
        article_id="a3", url="http://x", title="Image-only article", category=None, folder=None,
        sections=[],
    )
    chunks = chunk_article(article)
    assert len(chunks) == 1
    assert chunks[0].text == "Image-only article"
