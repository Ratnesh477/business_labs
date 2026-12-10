"""
Typed request/response contracts for the Knowledge Brain API.

This file IS the documentation Tasks 2 and 3 build against -- another
developer should be able to write a client from this file alone (that claim
is tested: task2's knowledge-client and task3's feasibility agent only ever
import the shapes described here, never Task 1's internals).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SourceRef(BaseModel):
    article_id: str
    title: str
    url: str
    relevance: float = Field(ge=0, le=1)
    matched_heading: str | None = None


class ImageRef(BaseModel):
    image_id: str
    article_id: str
    caption: str
    description: str | None = None


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    # Optional context a caller (Task 2 / Task 3) already has, e.g. the
    # customer's plan or the product area the question is about. Not used to
    # change *what* is true, only to bias retrieval toward the right section.
    context_hint: str | None = None


class QueryResponse(BaseModel):
    answer: str
    status: Literal["answered", "insufficient_evidence", "escalated"]
    sources: list[SourceRef] = Field(default_factory=list)
    images: list[ImageRef] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human: bool
    escalation_id: str | None = None


class EscalationCreate(BaseModel):
    question: str
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    reason: str = "insufficient_evidence"


class EscalationResolve(BaseModel):
    expert_answer: str
    expert_sources: list[str] = Field(default_factory=list)
    # If true, the answer is written back as a new, versioned knowledge chunk
    # that future queries can retrieve. If false, it only closes the ticket
    # (e.g. because the answer was specific to one customer's situation).
    publish_to_knowledge_base: bool = True
    expires_at: str | None = None


class EscalationOut(BaseModel):
    escalation_id: str
    question: str
    status: Literal["open", "resolved"]
    expert_answer: str | None = None
    created_at: str
    resolved_at: str | None = None


class IngestionRunRequest(BaseModel):
    full: bool = False  # false = incremental (sitemap diff), true = re-check everything
    max_pages: int | None = None  # cap for a bounded test run


class IngestionStatus(BaseModel):
    state: Literal["idle", "running", "completed", "failed"]
    started_at: str | None = None
    finished_at: str | None = None
    pages_total: int = 0
    pages_new: int = 0
    pages_changed: int = 0
    pages_removed: int = 0
    pages_failed: int = 0
    last_error: str | None = None


class HealthStatus(BaseModel):
    status: Literal["ok", "degraded"]
    articles_indexed: int
    chunks_indexed: int
    open_escalations: int
    embedding_backend: str
