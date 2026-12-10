"""Typed client for Task 1's Knowledge Brain API. Mirrors Task 2's
knowledge-client/client.ts: same contract, same "KB unreachable means a
clearly-labeled unavailable result, never a crash" behavior, same
retry-with-backoff. Task 3 only ever talks to Task 1 through this HTTP
client and its documented API -- never by importing Task 1's internals,
per the brief's rule that tasks 2 and 3 must only call Task 1 through its
API."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import httpx

from config import settings

logger = logging.getLogger("meeting_to_scope.knowledge_client")


class KnowledgeBrainUnavailableError(Exception):
    pass


@dataclass
class KnowledgeEvidence:
    answer: str
    sources: list[dict] = field(default_factory=list)
    confidence: float = 0.0
    status: str = "insufficient_evidence"  # mirrors Task 1's QueryResponse.status


def unavailable_evidence(reason: str) -> KnowledgeEvidence:
    return KnowledgeEvidence(
        answer=f"Knowledge Brain unavailable: {reason}",
        sources=[],
        confidence=0.0,
        status="insufficient_evidence",
    )


class KnowledgeBrainClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None, max_retries: int | None = None):
        self.base_url = (base_url or settings.knowledge_brain_url).rstrip("/")
        self.timeout = timeout if timeout is not None else settings.knowledge_brain_timeout_seconds
        self.max_retries = max_retries if max_retries is not None else settings.knowledge_brain_max_retries

    def health(self) -> bool:
        try:
            resp = httpx.get(f"{self.base_url}/health", timeout=self.timeout)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def query(self, question: str) -> KnowledgeEvidence:
        """Ask Task 1 whether an existing product setting already covers
        `question`. Retries with backoff on transient failures; on final
        failure, returns a clearly-labeled "unavailable" result rather than
        raising -- a down Knowledge Brain degrades the Feasibility Agent to
        "assume custom build, flag for human review", it never crashes the
        pipeline."""
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = httpx.post(
                    f"{self.base_url}/query",
                    json={"question": question},
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                data = resp.json()
                return KnowledgeEvidence(
                    answer=data.get("answer", ""),
                    sources=data.get("sources", []),
                    confidence=data.get("confidence", 0.0),
                    status=data.get("status", "insufficient_evidence"),
                )
            except httpx.HTTPError as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(0.3 * (attempt + 1))
        logger.warning("Knowledge Brain query failed after retries: %s", last_err)
        return unavailable_evidence(str(last_err))
