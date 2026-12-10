"""Orchestrator: runs the full Meeting-to-Scope-of-Work pipeline for one
client, end to end --

  transcript(s) -> Transcript Analyst -> Feasibility Agent (calls Task 1) ->
  Scope Agent -> Estimation Agent -> Proposal Agent -> (if a baseline scope
  already exists for this client) Scope-Diff -> human approval gate

-- and persists the baseline scope per client so a later follow-up meeting
can be diffed against it. This is the file the one-command run / CLI calls.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "scope-diff"))

from agents.estimation import estimate_scope
from agents.feasibility import assess_requirements
from agents.proposal import build_proposal
from agents.scope import build_scope
from agents.transcript_analyst import analyze_transcript
from app.knowledge_client import KnowledgeBrainClient
from app.models import ApprovalStatus, Proposal, Requirement, ScopeDiff, ScopeOfWork
from app.transcript_loader import load_transcript, reduce_transcript
from approval import request_approval, simulate_approval
from config import settings
from diff import diff_scope  # noqa: E402


def _client_slug(client_name: str) -> str:
    return client_name.lower().replace(" ", "-")


def _baseline_path(client_name: str) -> Path:
    return settings.baselines_dir / f"{_client_slug(client_name)}.json"


def _save_baseline(client_name: str, scope: ScopeOfWork, requirements: list[Requirement], raw_transcripts: list[str]) -> None:
    payload = {
        "scope": scope.model_dump(),
        "requirements": [r.model_dump() for r in requirements],
        "raw_transcripts": raw_transcripts,
    }
    _baseline_path(client_name).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_baseline(client_name: str) -> tuple[ScopeOfWork, list[Requirement], list[str]] | None:
    path = _baseline_path(client_name)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    scope = ScopeOfWork.model_validate(data["scope"])
    requirements = [Requirement.model_validate(r) for r in data["requirements"]]
    return scope, requirements, data["raw_transcripts"]


def run_meeting(
    client_name: str,
    meeting_id: str,
    transcript_path: str | Path,
    kb: KnowledgeBrainClient | None = None,
    approve: str = "none",
) -> tuple[Proposal, ScopeDiff | None]:
    """`approve`: "none" (default -- produces a DRAFT only; nothing is
    approved, matching "nothing reaches the client until a human approves
    it" by simply not approving anything unless asked to), "human" (real
    interactive approval via stdin), or "simulate" (deterministic stand-in
    reviewer, demo/eval only -- see approval.py)."""
    kb = kb or KnowledgeBrainClient()
    raw_transcript = load_transcript(transcript_path)
    reduced = reduce_transcript(raw_transcript)

    requirements, open_questions = analyze_transcript(reduced, meeting_id)
    feasibility = assess_requirements(requirements, kb)

    baseline = _load_baseline(client_name)
    scope_diff: ScopeDiff | None = None
    all_raw_transcripts: list[str]

    if baseline is not None:
        baseline_scope, baseline_requirements, baseline_raw_transcripts = baseline
        scope_diff = diff_scope(
            client_name, baseline_scope, baseline_requirements, requirements, raw_transcript, meeting_id
        )
        # Fold the diff back into one combined requirement/scope view: keep
        # every baseline requirement not explicitly removed, plus every
        # genuinely new one, so the Estimation/Proposal agents see the
        # *current* state of scope, not just this one meeting in isolation.
        removed_ids = {e.req_id for e in scope_diff.entries if e.change == "removed"}
        surviving_baseline = [r for r in baseline_requirements if r.req_id not in removed_ids]
        new_only_ids = {e.req_id for e in scope_diff.entries if e.change == "new"}
        combined_requirements = surviving_baseline + [r for r in requirements if r.req_id in new_only_ids]

        # Only the brand-new items need a fresh KB feasibility check;
        # surviving baseline items keep whatever verdict they already have
        # (see the ScopeItem carried through baseline_scope.in_scope below)
        # rather than re-querying the Knowledge Brain for something that
        # didn't change.
        new_feasibility = assess_requirements([r for r in requirements if r.req_id in new_only_ids], kb)
        all_raw_transcripts = baseline_raw_transcripts + [raw_transcript]

        # Deliberately NOT re-running build_scope's deferral-detection over
        # the full combined transcript history here: that heuristic (see
        # agents/scope.py) needs a low match threshold to catch a single-
        # meeting deferral reliably, but applying that same low threshold
        # across an ever-growing multi-meeting transcript corpus causes
        # false "deferred" matches on unrelated, already-settled baseline
        # items (observed directly while building this: surviving domain/
        # SSL/payment items got wrongly re-excluded this way). Each
        # requirement's in/out-of-scope status is instead decided exactly
        # once, by the agent call scoped to the transcript it actually came
        # from: survivors keep their ORIGINAL baseline ScopeItem verdict
        # untouched, and only the brand-new items from *this* meeting go
        # through build_scope's deferral check, against *this* meeting's
        # transcript alone.
        surviving_items_by_id = {item.req_id: item for item in baseline_scope.in_scope if item.req_id not in removed_ids}
        new_scope_for_new_items = build_scope(
            client_name, [meeting_id], [r for r in requirements if r.req_id in new_only_ids],
            new_feasibility, [raw_transcript], open_questions,
        )
        new_scope = ScopeOfWork(
            client_name=client_name,
            meeting_ids=baseline_scope.meeting_ids + [meeting_id],
            in_scope=list(surviving_items_by_id.values()) + new_scope_for_new_items.in_scope,
            # Removed items aren't carried forward here at all -- the scope
            # diff (scope_diff.entries with change == "removed") is the
            # record of what was dropped and why; duplicating that into the
            # new scope's own out_of_scope list would double up the same
            # information in two places.
            out_of_scope=[item for item in baseline_scope.out_of_scope if item.req_id not in removed_ids]
            + new_scope_for_new_items.out_of_scope,
            assumptions=new_scope_for_new_items.assumptions,
            open_questions=list(dict.fromkeys(open_questions)),
        )
    else:
        all_raw_transcripts = [raw_transcript]
        new_scope = build_scope(client_name, [meeting_id], requirements, feasibility, all_raw_transcripts, open_questions)
        combined_requirements = requirements

    estimate = estimate_scope(new_scope)
    proposal = build_proposal(new_scope, estimate, all_raw_transcripts)

    _save_baseline(client_name, new_scope, combined_requirements, all_raw_transcripts)

    if approve == "human":
        proposal = request_approval(proposal)
    elif approve == "simulate":
        proposal = simulate_approval(proposal)
    # approve == "none": proposal.status stays ApprovalStatus.DRAFT, which
    # is the whole point -- nothing is approved unless this is explicitly
    # asked for, so a DRAFT file is never mistaken for something that
    # cleared the human-in-the-loop gate.

    out_dir = settings.output_dir / _client_slug(client_name)
    out_dir.mkdir(parents=True, exist_ok=True)
    status_suffix = "APPROVED" if proposal.status == ApprovalStatus.APPROVED else "DRAFT"
    (out_dir / f"{meeting_id}-proposal.{status_suffix}.md").write_text(proposal.full_markdown, encoding="utf-8")
    if scope_diff is not None:
        (out_dir / f"{meeting_id}-scope-diff.md").write_text(
            scope_diff.narrative + "\n\n" + "\n".join(f"- [{e.change}] {e.title}: {e.detail}" for e in scope_diff.entries),
            encoding="utf-8",
        )

    return proposal, scope_diff


def _cli() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Run the Meeting-to-Scope-of-Work pipeline for one meeting transcript.")
    parser.add_argument("client_name")
    parser.add_argument("meeting_id")
    parser.add_argument("transcript_path")
    parser.add_argument("--approve", choices=["none", "human", "simulate"], default="none")
    args = parser.parse_args()

    kb = KnowledgeBrainClient()
    if not kb.health():
        print(f"Warning: Knowledge Brain not reachable at {kb.base_url} -- feasibility checks will be marked unclear.", file=sys.stderr)

    proposal, scope_diff = run_meeting(args.client_name, args.meeting_id, args.transcript_path, kb=kb, approve=args.approve)
    print(f"\n{proposal.summary}")
    print(f"Status: {proposal.status.value}")
    if scope_diff is not None:
        print(scope_diff.narrative)
    print(f"\nWritten to: {settings.output_dir / _client_slug(args.client_name)}")


if __name__ == "__main__":
    _cli()
