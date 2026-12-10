"""Scope Agent: turns (Requirement, FeasibilityResult) pairs into a formal
Scope of Work -- what's in, what's explicitly out (and why), and the
assumptions/open questions a client-ready document needs to state.

The tricky part: a requirement the client asked for isn't necessarily still
in scope by the end of the meeting -- in meridian-01-kickoff.txt, the
*consultant* (not the client) proposes deferring the native mobile apps to
a separate future phase, and the client agrees. That decision lives in the
dialogue, not as its own Requirement object (the Transcript Analyst only
extracts client asks). So this agent re-scans the raw transcript for
deferral/exclusion language and matches it back to a requirement by shared
keywords, rather than assuming every extracted Requirement is automatically
in scope.
"""
from __future__ import annotations

import re

from app.models import FeasibilityResult, FeasibilityStatus, Requirement, ScopeItem, ScopeOfWork

_DEFERRAL_SENTENCE_RE = re.compile(r"[^.]*\.(?=\s|$)")

_DEFERRAL_SIGNALS = (
    "separate future phase", "future phase", "separate project",
    "out of scope", "later phase", "not worth it right now", "dropping the",
    # Deliberately NOT the bare phrase "off the list": that also means
    # "unsubscribe from a mailing list" (a real client ask in
    # northpeak-01-kickoff.txt -- "figure out how to get off the list" --
    # that got wrongly excluded from scope by this exact signal during
    # testing). Only the more specific phrasing actually used for dropping
    # a scope item counts.
    "take that off the list", "off the list completely", "off the list entirely",
)

_STOPWORDS = {
    "a", "an", "the", "is", "are", "to", "of", "in", "on", "for", "and", "or",
    "it", "this", "that", "with", "we", "our", "your", "i", "you", "want",
    "need", "would", "like", "one", "all", "be", "as", "at", "so", "but",
    # generic meta-commentary words that show up in both a deferral
    # sentence and an unrelated requirement's wording, without actually
    # meaning the two are about the same thing (discovered via a real
    # false-positive match on "We'd need to define it together, honestly"
    # against a deferral sentence that only shared the word "honestly").
    "honestly", "rather", "scope", "focus", "promise", "deliver", "instead",
    "treat", "revisit", "together", "define", "upfront", "sit", "assumption",
    "now", "right", "worth", "year", "years", "least", "good", "new",
    "own", "take", "taking", "off",
}

# Unambiguous, low-polysemy feature nouns: sharing just ONE of these between
# a requirement and a deferral sentence is strong enough evidence on its
# own (this is what correctly flags the native-app deferral, which shares
# only the single word "app" with the consultant's deferral sentence).
# Anything else needs >=2 shared content words -- a single generic word
# ("own", "take", "honestly") turned out to false-match unrelated items
# when this was looser (see the two false positives this docstring/tests
# caught: a "define it together" filler line, and a brand-new item in a
# *different* meeting that merely shared "own" with a deferral sentence
# about something else entirely).
_STRONG_ANCHOR_WORDS = {"app", "apps", "mobile", "ios", "android", "native", "leaderboard", "gamification"}


def _content_words(text: str) -> set[str]:
    return {w.strip(".,\"'()-") for w in text.lower().split() if w.strip(".,\"'()-") not in _STOPWORDS and len(w) > 2}


def _find_deferral_sentences(transcript: str) -> list[str]:
    sentences = _DEFERRAL_SENTENCE_RE.findall(transcript.replace("\n", " "))
    return [s.strip() for s in sentences if any(sig in s.lower() for sig in _DEFERRAL_SIGNALS)]


def _is_deferred(requirement: Requirement, deferral_sentences: list[str]) -> str | None:
    req_words = _content_words(f"{requirement.title} {requirement.detail}")
    for sentence in deferral_sentences:
        sentence_words = _content_words(sentence)
        overlap = req_words & sentence_words
        if len(overlap) >= 2 or (overlap & _STRONG_ANCHOR_WORDS):
            return sentence.strip()
    return None


def build_scope(
    client_name: str,
    meeting_ids: list[str],
    requirements: list[Requirement],
    feasibility: list[FeasibilityResult],
    raw_transcripts: list[str],
    open_questions: list[str],
) -> ScopeOfWork:
    feasibility_by_id = {f.req_id: f for f in feasibility}
    deferral_sentences: list[str] = []
    for t in raw_transcripts:
        deferral_sentences.extend(_find_deferral_sentences(t))

    in_scope: list[ScopeItem] = []
    out_of_scope: list[ScopeItem] = []
    assumptions: list[str] = []

    for req in requirements:
        fr = feasibility_by_id.get(req.req_id)
        status = fr.status if fr else FeasibilityStatus.UNCLEAR
        deferral_reason = _is_deferred(req, deferral_sentences)

        item = ScopeItem(
            req_id=req.req_id,
            title=req.title,
            description=req.detail,
            feasibility=status,
            included_in_scope=deferral_reason is None,
            exclusion_reason=deferral_reason,
        )
        if deferral_reason:
            out_of_scope.append(item)
        else:
            in_scope.append(item)

        if status == FeasibilityStatus.EXISTING_SETTING:
            assumptions.append(f"{req.title}: covered by an existing product setting; no custom engineering assumed.")
        elif status == FeasibilityStatus.UNCLEAR:
            assumptions.append(f"{req.title}: feasibility is unresolved -- treated as a candidate custom build for estimation purposes until a human confirms otherwise.")

    return ScopeOfWork(
        client_name=client_name,
        meeting_ids=meeting_ids,
        in_scope=in_scope,
        out_of_scope=out_of_scope,
        assumptions=assumptions,
        open_questions=list(dict.fromkeys(open_questions)),  # de-dupe, keep order
    )
