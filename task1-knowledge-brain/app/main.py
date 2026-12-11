"""
The Knowledge Brain's public API. This file is the contract: Task 2 and
Task 3 are only ever allowed to call these six endpoints -- never import
anything from retrieval/, ingestion/, or multimodal/ directly. That
boundary is what keeps "Tasks 2 and 3 must call Task 1 through its API, not
copy its code" true as the codebase grows.

Run: `uvicorn app.main:app --reload --port 8000` (from task1-knowledge-brain/)
Docs: http://localhost:8000/docs (FastAPI's auto-generated OpenAPI UI --
this, plus this file's docstrings, is "documentation Tasks 2/3 can build a
client from alone").
"""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from contextlib import asynccontextmanager

from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from app.db import get_connection, init_db
from app.models import (
    EscalationCreate,
    EscalationOut,
    EscalationResolve,
    HealthStatus,
    IngestionRunRequest,
    IngestionStatus,
    ImageRef,
    QueryRequest,
    QueryResponse,
    SourceRef,
)
from app.rag import generate_answer
from config import settings
from ingestion.parser import ParsedArticle, ParsedSection
from ingestion.pipeline import deactivate_article, ingest_article, rebuild_embeddings
from retrieval.embeddings import get_embedder
from retrieval.hybrid_search import retrieve
from retrieval.vector_store import get_index

logger = logging.getLogger("knowledge_brain.api")

_ingestion_state = IngestionStatus(state="idle")
_embedder = None  # lazily loaded, see _load_embedder()


def _load_embedder():
    global _embedder
    embedder = get_embedder()
    embedder.load(settings.embedder_path)
    return embedder


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    global _embedder
    _embedder = _load_embedder()
    get_index(refresh=True)
    logger.info("Knowledge Brain started: %d chunks indexed", get_index().size)
    yield


app = FastAPI(
    title="AI Tech Consultant — Knowledge Brain",
    description="RAG service over a software product's public help center. "
                "See README.md and DESIGN.md for architecture.",
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# GET / (Simple Web UI) & GET /escalations
# ---------------------------------------------------------------------------
_STATIC_INDEX = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def ui_home() -> HTMLResponse:
    return HTMLResponse(_STATIC_INDEX.read_text(encoding="utf-8"))


@app.get("/escalations", response_model=list[EscalationOut])
def list_escalations(status: str | None = None) -> list[EscalationOut]:
    conn = get_connection()
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM escalations WHERE status = ? ORDER BY created_at DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM escalations ORDER BY created_at DESC").fetchall()
        return [
            EscalationOut(
                escalation_id=r["escalation_id"],
                question=r["question"],
                status=r["status"],
                expert_answer=r["expert_answer"],
                created_at=r["created_at"],
                resolved_at=r["resolved_at"],
            )
            for r in rows
        ]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# POST /query
# ---------------------------------------------------------------------------
@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest) -> QueryResponse:
    index = get_index()
    result = retrieve(req.question, index, _embedder, top_k=req.top_k, mode="hybrid")

    if not result.chunks or result.chunks[0].score < settings.retrieval_min_score or not result.grounded:
        escalation_id = _create_escalation(req.question, [c.chunk_id for c in result.chunks])
        return QueryResponse(
            answer="I don't have enough verified information in the help center to answer "
                   "this confidently. I've flagged it for a human expert.",
            status="escalated",
            sources=[],
            images=[],
            confidence=0.0,
            needs_human=True,
            escalation_id=escalation_id,
        )

    generated = generate_answer(req.question, result.chunks)

    conn = get_connection()
    try:
        articles = {
            row["article_id"]: row
            for row in conn.execute(
                "SELECT article_id, title, url FROM articles WHERE article_id IN (%s)"
                % ",".join("?" * len({c.article_id for c in result.chunks}))
                if result.chunks else "SELECT article_id, title, url FROM articles WHERE 0",
                list({c.article_id for c in result.chunks}),
            ).fetchall()
        }
        sources = []
        for i in generated.cited_chunk_indices or range(min(2, len(result.chunks))):
            c = result.chunks[i]
            art = articles.get(c.article_id)
            if art is None:
                continue
            sources.append(
                SourceRef(
                    article_id=c.article_id,
                    title=art["title"],
                    url=art["url"],
                    relevance=c.score,
                    matched_heading=c.heading,
                )
            )

        image_refs: list[ImageRef] = []
        cited_article_ids = {s.article_id for s in sources}
        if cited_article_ids:
            img_rows = conn.execute(
                "SELECT image_id, article_id, caption, description FROM images "
                "WHERE article_id IN (%s)" % ",".join("?" * len(cited_article_ids)),
                list(cited_article_ids),
            ).fetchall()
            image_refs = [
                ImageRef(image_id=r["image_id"], article_id=r["article_id"],
                          caption=r["caption"], description=r["description"])
                for r in img_rows
            ]
    finally:
        conn.close()

    confidence = result.chunks[0].score if result.chunks else 0.0
    return QueryResponse(
        answer=generated.text,
        status="answered",
        sources=sources,
        images=image_refs,
        confidence=round(min(confidence, 1.0), 4),
        needs_human=False,
        escalation_id=None,
    )


# ---------------------------------------------------------------------------
# Escalations: POST /escalations, POST /escalations/{id}/resolve
# ---------------------------------------------------------------------------
def _create_escalation(question: str, chunk_ids: list[str]) -> str:
    import json

    escalation_id = str(uuid.uuid4())
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO escalations (escalation_id, question, retrieved_chunk_ids, status, created_at) "
            "VALUES (?, ?, ?, 'open', ?)",
            (escalation_id, question, json.dumps(chunk_ids), dt.datetime.utcnow().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()
    return escalation_id


@app.post("/escalations", response_model=EscalationOut)
def create_escalation(req: EscalationCreate) -> EscalationOut:
    escalation_id = _create_escalation(req.question, req.retrieved_chunk_ids)
    return EscalationOut(
        escalation_id=escalation_id, question=req.question, status="open",
        created_at=dt.datetime.utcnow().isoformat(),
    )


@app.post("/escalations/{escalation_id}/resolve", response_model=EscalationOut)
def resolve_escalation(escalation_id: str, req: EscalationResolve) -> EscalationOut:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM escalations WHERE escalation_id = ?", (escalation_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "escalation not found")

        resolved_article_id = None
        if req.publish_to_knowledge_base:
            # Promote the expert's answer into a new, clearly-labeled
            # knowledge record. This is intentionally its own article (not
            # merged into an existing one) so it can later expire or be
            # reviewed without touching vendor content -- the brief warns an
            # expert answer "may be specific to one customer's situation."
            resolved_article_id = f"expert-{escalation_id[:8]}"
            parsed = ParsedArticle(
                article_id=resolved_article_id,
                url=f"internal://escalations/{escalation_id}",
                title=f"Expert answer: {row['question'][:80]}",
                category="Expert Answers",
                folder="Human-Reviewed",
                sections=[ParsedSection(heading=None, text=req.expert_answer)],
                images=[],
                raw_text_hash_input=req.expert_answer,
            )
            embedder = _embedder or _load_embedder()
            ingest_article(conn, parsed, embedder)
            conn.commit()
            rebuild_embeddings(conn, embedder)
            conn.commit()
            get_index(refresh=True)

        conn.execute(
            "UPDATE escalations SET status='resolved', expert_answer=?, expert_sources=?, "
            "resolved_at=?, resolution_article_id=? WHERE escalation_id=?",
            (
                req.expert_answer,
                __import__("json").dumps(req.expert_sources),
                dt.datetime.utcnow().isoformat(),
                resolved_article_id,
                escalation_id,
            ),
        )
        conn.commit()

        row = conn.execute("SELECT * FROM escalations WHERE escalation_id = ?", (escalation_id,)).fetchone()
    finally:
        conn.close()

    return EscalationOut(
        escalation_id=row["escalation_id"], question=row["question"], status=row["status"],
        expert_answer=row["expert_answer"], created_at=row["created_at"], resolved_at=row["resolved_at"],
    )


# ---------------------------------------------------------------------------
# Ingestion: POST /ingestion/run, GET /ingestion/status
# ---------------------------------------------------------------------------
@app.post("/ingestion/run", response_model=IngestionStatus)
async def run_ingestion(req: IngestionRunRequest) -> IngestionStatus:
    """Kicks off a crawl against the live sitemap. In this sandbox (no
    outbound network to the help center) this will fail fast with a clear
    error -- see README. Against a normal network it runs the real crawler
    from ingestion/crawler.py."""
    global _ingestion_state
    from ingestion.crawler import PoliteCrawler

    _ingestion_state = IngestionStatus(state="running", started_at=dt.datetime.utcnow().isoformat())
    try:
        crawler = PoliteCrawler()
        outcomes = await crawler.crawl(max_pages=req.max_pages, full=req.full)
        embedder = _embedder or _load_embedder()
        conn = get_connection()
        changed = failed = new = 0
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
        get_index(refresh=True)
        _ingestion_state = IngestionStatus(
            state="completed",
            started_at=_ingestion_state.started_at,
            finished_at=dt.datetime.utcnow().isoformat(),
            pages_total=len(outcomes), pages_new=new, pages_changed=changed, pages_failed=failed,
        )
    except Exception as exc:  # noqa: BLE001
        _ingestion_state = IngestionStatus(
            state="failed", started_at=_ingestion_state.started_at,
            finished_at=dt.datetime.utcnow().isoformat(), last_error=str(exc),
        )
    return _ingestion_state


@app.get("/ingestion/status", response_model=IngestionStatus)
def ingestion_status() -> IngestionStatus:
    return _ingestion_state


# ---------------------------------------------------------------------------
# GET /health
# ---------------------------------------------------------------------------
@app.get("/health", response_model=HealthStatus)
def health() -> HealthStatus:
    conn = get_connection()
    try:
        articles = conn.execute("SELECT COUNT(*) c FROM articles WHERE status='active'").fetchone()["c"]
        open_esc = conn.execute("SELECT COUNT(*) c FROM escalations WHERE status='open'").fetchone()["c"]
    finally:
        conn.close()
    index = get_index()
    return HealthStatus(
        status="ok" if index.size > 0 else "degraded",
        articles_indexed=articles,
        chunks_indexed=index.size,
        open_escalations=open_esc,
        embedding_backend=settings.embedding_backend,
    )
