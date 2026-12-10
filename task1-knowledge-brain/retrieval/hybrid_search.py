"""
Combine semantic (embedding cosine) and keyword (BM25) retrieval into one
ranked list, then optionally rerank the top candidates.

Why hybrid, not just one: TF-IDF/semantic embeddings miss exact-token
matches that matter a lot in a product help center (a setting literally
named `cc_card_number`, an HTTP status code, a product name) -- BM25 is
very good at exactly those. Pure BM25 misses paraphrase ("end my plan" vs
"cancel subscription"). EVALS.md reports retrieval-quality numbers for all
three modes (semantic-only, keyword-only, hybrid) on the same 20 questions,
which is what justified picking hybrid as the default here.
"""
from __future__ import annotations

from dataclasses import dataclass

from config import settings
from retrieval.embeddings import Embedder
from retrieval.vector_store import InMemoryIndex, ScoredChunk


@dataclass
class RetrievalResult:
    chunks: list[ScoredChunk]
    mode: str
    grounded: bool = True  # see note on abstention below


_STOPWORDS = {
    "a", "an", "the", "is", "are", "do", "does", "did", "i", "my", "me", "you", "your",
    "to", "of", "in", "on", "for", "and", "or", "it", "this", "that", "with", "how",
    "can", "get", "have", "has", "what", "when", "where", "why", "please", "want",
}


def _content_words(text: str) -> set[str]:
    return {w for w in text.lower().replace("?", " ").split() if w not in _STOPWORDS and len(w) > 2}


def _normalize(scored: dict[int, float]) -> dict[int, float]:
    if not scored:
        return scored
    max_v = max(scored.values()) or 1.0
    return {k: v / max_v for k, v in scored.items()}


def retrieve(
    query: str,
    index: InMemoryIndex,
    embedder: Embedder,
    top_k: int = 5,
    mode: str = "hybrid",
) -> RetrievalResult:
    """mode: "semantic" | "keyword" | "hybrid". Candidate pool is widened
    (3x top_k) before fusing scores, then truncated, so a chunk that ranks
    #2 semantically but #40 lexically still has a chance to surface."""
    pool = max(top_k * 3, 10)

    semantic_scores: dict[int, float] = {}
    if mode in ("semantic", "hybrid") and index.size:
        q_vec = embedder.encode([query])[0]
        semantic_scores = dict(index.semantic_search(q_vec, pool))

    keyword_scores: dict[int, float] = {}
    if mode in ("keyword", "hybrid") and index.size:
        keyword_scores = dict(index.keyword_search(query, pool))

    semantic_scores = _normalize(semantic_scores)
    keyword_scores = _normalize(keyword_scores)

    combined: dict[int, float] = {}
    if mode == "semantic":
        combined = semantic_scores
    elif mode == "keyword":
        combined = keyword_scores
    else:
        all_idx = set(semantic_scores) | set(keyword_scores)
        for i in all_idx:
            combined[i] = (
                settings.hybrid_semantic_weight * semantic_scores.get(i, 0.0)
                + settings.hybrid_keyword_weight * keyword_scores.get(i, 0.0)
            )

    ranked = sorted(combined.items(), key=lambda kv: -kv[1])[:top_k]
    chunks = []
    for idx, score in ranked:
        c = index.get(idx)
        c.score = round(score, 4)
        chunks.append(c)

    # Abstention gate, layered on top of the raw similarity score.
    #
    # Why this exists: a cosine/BM25 score alone is a *relative* ranking
    # signal (the "best of what we have"), not an *absolute* one -- a
    # completely out-of-scope question ("can I migrate to Shopify?") still
    # scores 0.6-0.7 against this corpus purely from shared function words
    # like "site" and "account". That's a real, observed failure mode of the
    # TF-IDF/BM25 baseline (see EVALS.md's documented failure case), so we
    # add a second, cruder-but-absolute check: does the top chunk actually
    # share real content words with the question, not just a high relative
    # score? If not, we treat the evidence as insufficient regardless of
    # score. This does not fully solve the problem (see DESIGN.md's "what
    # we'd build next": an LLM-based groundedness judge is the real fix) but
    # it catches the clearest cases cheaply and for free.
    grounded = True
    if chunks:
        q_words = _content_words(query)
        top_text = chunks[0].text.lower()
        if q_words:
            overlap = sum(1 for w in q_words if w in top_text)
            grounded = (overlap / len(q_words)) >= 0.5
    else:
        grounded = False

    return RetrievalResult(chunks=chunks, mode=mode, grounded=grounded)
