import pytest

from app.db import get_connection, init_db
from config import settings
from ingestion.parser import ParsedArticle, ParsedSection
from ingestion.pipeline import ingest_article
from retrieval.embeddings import TfidfEmbedder
from retrieval.hybrid_search import retrieve
from retrieval.vector_store import get_index


@pytest.fixture
def seeded_index(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "test.db")
    init_db()

    articles = [
        ParsedArticle(
            article_id="refund", url="http://x/refund", title="How Refunds Work",
            category="Payments", folder=None,
            sections=[ParsedSection(heading="How to Process a Refund",
                                     text="Go to Payment History, click Actions, then Refund Payment.")],
        ),
        ParsedArticle(
            article_id="ssl", url="http://x/ssl", title="SSL HTTPS FAQ",
            category="Settings", folder=None,
            sections=[ParsedSection(heading="Why secure a site",
                                     text="HTTPS protects billing information and search ranking.")],
        ),
        ParsedArticle(
            article_id="gateways", url="http://x/gw", title="Supported Payment Gateways",
            category="Payments", folder=None,
            sections=[ParsedSection(heading="Stripe", text="Stripe is on-site, with refunds within 365 days.")],
        ),
    ]
    embedder = TfidfEmbedder()
    all_text = [s.text for a in articles for s in a.sections]
    embedder.fit(all_text)

    conn = get_connection()
    for a in articles:
        ingest_article(conn, a, embedder)
    conn.commit()
    conn.close()

    index = get_index(refresh=True)
    return index, embedder


def test_relevant_query_ranks_matching_article_first(seeded_index):
    index, embedder = seeded_index
    result = retrieve("How do I refund a payment?", index, embedder, top_k=3)
    assert result.chunks[0].article_id == "refund"


def test_keyword_only_mode_still_finds_exact_terms(seeded_index):
    index, embedder = seeded_index
    result = retrieve("Stripe 365 days", index, embedder, top_k=3, mode="keyword")
    assert result.chunks[0].article_id == "gateways"


def test_unrelated_query_is_flagged_not_grounded(seeded_index):
    index, embedder = seeded_index
    result = retrieve("What is the weather in Paris today", index, embedder, top_k=3)
    assert result.grounded is False


def test_empty_index_returns_no_chunks(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "empty.db")
    init_db()
    index = get_index(refresh=True)
    embedder = TfidfEmbedder()
    embedder.fit(["placeholder"])
    result = retrieve("anything", index, embedder, top_k=3)
    assert result.chunks == []
    assert result.grounded is False
