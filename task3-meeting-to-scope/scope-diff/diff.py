"""Scope-diff: compares a baseline Scope of Work (from the first meeting,
or the last approved scope) against a follow-up meeting's newly extracted
requirements, and classifies every baseline item and every new item into
one of: unchanged, modified, removed, or new (billable extra) -- exactly
what the brief asks for: "Show what changed, what is new, and what falls
outside the agreed scope and should be quoted extra."

Reuses `agents.scope`'s content-word overlap and deferral-sentence
detection rather than re-implementing similar heuristics twice.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.scope import _content_words, _find_deferral_sentences  # noqa: E402
from app.models import Requirement, ScopeDiff, ScopeDiffEntry, ScopeOfWork  # noqa: E402

_MIN_OVERLAP_FOR_SAME_TOPIC = 3


def _best_match(req: Requirement, candidates: list[Requirement]) -> tuple[Requirement, int] | None:
    req_words = _content_words(f"{req.title} {req.detail}")
    best: tuple[Requirement, int] | None = None
    for cand in candidates:
        cand_words = _content_words(f"{cand.title} {cand.detail}")
        overlap = len(req_words & cand_words)
        if overlap >= _MIN_OVERLAP_FOR_SAME_TOPIC and (best is None or overlap > best[1]):
            best = (cand, overlap)
    return best


def diff_scope(
    client_name: str,
    baseline_scope: ScopeOfWork,
    baseline_requirements: list[Requirement],
    new_requirements: list[Requirement],
    new_transcript: str,
    new_meeting_id: str,
) -> ScopeDiff:
    removal_sentences = _find_deferral_sentences(new_transcript)
    consumed_new_ids: set[str] = set()
    entries: list[ScopeDiffEntry] = []

    # A new_requirement whose own text IS one of the removal announcements
    # (e.g. "Please take that off the list completely...") describes the
    # removal itself, not a fresh client ask -- without this, that sentence
    # would wrongly surface a second time as its own "new, billable" diff
    # entry on top of the baseline item it's explaining the removal of.
    for new_req in new_requirements:
        new_words = _content_words(f"{new_req.title} {new_req.detail}")
        for sentence in removal_sentences:
            if len(new_words & _content_words(sentence)) >= 3:
                consumed_new_ids.add(new_req.req_id)
                break

    for base_req in baseline_requirements:
        base_words = _content_words(f"{base_req.title} {base_req.detail}")

        # Require a higher bar here than agents.scope's own deferral check:
        # wrongly marking an already-agreed item "removed" is a costlier
        # mistake (losing billable scope the client never actually dropped)
        # than being conservative, so a single generic shared word (an
        # early version of this matched "domain" to "removed" purely via
        # the filler word "own", and SSL purely via the word "not") isn't
        # enough -- require at least 2 shared content words.
        removed_reason = None
        for sentence in removal_sentences:
            if len(base_words & _content_words(sentence)) >= 2:
                removed_reason = sentence
                break
        if removed_reason:
            entries.append(
                ScopeDiffEntry(
                    req_id=base_req.req_id,
                    title=base_req.title,
                    change="removed",
                    detail=f"Client removed this in the follow-up meeting: {removed_reason}",
                )
            )
            continue

        match = _best_match(base_req, [r for r in new_requirements if r.req_id not in consumed_new_ids])
        if match is not None:
            new_req, _overlap = match
            if new_req.detail.strip() == base_req.detail.strip():
                entries.append(
                    ScopeDiffEntry(req_id=base_req.req_id, title=base_req.title, change="unchanged", detail="Reconfirmed with no change in the follow-up meeting.")
                )
            else:
                entries.append(
                    ScopeDiffEntry(
                        req_id=base_req.req_id,
                        title=base_req.title,
                        change="modified",
                        detail=f"Updated per follow-up meeting: {new_req.detail}",
                    )
                )
            consumed_new_ids.add(new_req.req_id)
            continue

        entries.append(
            ScopeDiffEntry(req_id=base_req.req_id, title=base_req.title, change="unchanged", detail="Not revisited in the follow-up meeting -- assumed to still stand as originally scoped.")
        )

    for new_req in new_requirements:
        if new_req.req_id in consumed_new_ids:
            continue
        entries.append(
            ScopeDiffEntry(
                req_id=new_req.req_id,
                title=new_req.title,
                change="new",
                detail=new_req.detail,
                billable_extra=True,
            )
        )

    counts = {"new": 0, "removed": 0, "modified": 0, "unchanged": 0}
    for e in entries:
        counts[e.change] += 1
    narrative = (
        f"Follow-up meeting {new_meeting_id} vs. baseline: {counts['new']} new item(s) "
        f"(billable as additional scope), {counts['removed']} removed, {counts['modified']} modified, "
        f"{counts['unchanged']} unchanged."
    )

    return ScopeDiff(
        client_name=client_name,
        baseline_meeting_ids=baseline_scope.meeting_ids,
        new_meeting_id=new_meeting_id,
        entries=entries,
        narrative=narrative,
    )
