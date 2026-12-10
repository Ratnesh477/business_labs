import pytest
from fastapi.testclient import TestClient

from app.db import get_connection, init_db
from config import settings
from ingestion.parser import ParsedArticle, ParsedSection
from ingestion.pipeline import ingest_article
from retrieval.embeddings import TfidfEmbedder


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "api_test.db")
    monkeypatch.setattr(settings, "embedder_path", tmp_path / "embedder.pkl")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # force the mock backend, deterministic
    init_db()

    article = ParsedArticle(
        article_id="refund", url="http://x/refund", title="How Refunds Work",
        category="Payments", folder=None,
        sections=[ParsedSection(heading="How to Process a Refund",
                                 text="Go to Payment History, click Actions, then Refund Payment.")],
    )
    embedder = TfidfEmbedder()
    embedder.fit([s.text for s in article.sections])
    embedder.save(settings.embedder_path)

    conn = get_connection()
    ingest_article(conn, article, embedder)
    conn.commit()
    conn.close()

    from app.main import app

    with TestClient(app) as c:
        yield c


def test_health_reports_indexed_counts(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["articles_indexed"] == 1
    assert body["chunks_indexed"] >= 1


def test_query_answers_in_scope_question(client):
    resp = client.post("/query", json={"question": "How do I refund a payment?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert body["sources"][0]["article_id"] == "refund"
    assert body["needs_human"] is False


def test_query_escalates_out_of_scope_question(client):
    resp = client.post("/query", json={"question": "What's the weather like in Tokyo today?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "escalated"
    assert body["needs_human"] is True
    assert body["escalation_id"] is not None


def test_escalation_resolve_adds_to_knowledge_base(client):
    create = client.post("/query", json={"question": "Do you support Bitcoin payments?"})
    escalation_id = create.json()["escalation_id"]
    assert escalation_id

    resolve = client.post(
        f"/escalations/{escalation_id}/resolve",
        json={"expert_answer": "No, Bitcoin is not a supported payment gateway today.",
              "publish_to_knowledge_base": True},
    )
    assert resolve.status_code == 200
    assert resolve.json()["status"] == "resolved"

    follow_up = client.post("/query", json={"question": "Do you support Bitcoin payments?"})
    assert follow_up.json()["status"] == "answered"


def test_query_rejects_too_short_question(client):
    resp = client.post("/query", json={"question": "hi"})
    assert resp.status_code == 422
