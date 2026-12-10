"""Human-in-the-loop approval gate. Per the brief: "Nothing reaches the
client until a human approves it." This module is the one place in the
pipeline that is allowed to mark a Proposal as APPROVED, and it always
logs the decision to an append-only JSONL file -- nothing here silently
flips a status without a record.

Two ways to approve, same log format either way:
  - `request_approval()` for a real human: prints the proposal and reads a
    decision from stdin (used by orchestrator.py's CLI path).
  - `simulate_approval()` for demo/eval runs only, explicitly documented as
    such (same pattern as Task 2's `simulateReview`) -- deterministic and
    seeded, never `random`, so eval runs are reproducible.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.models import ApprovalRecord, ApprovalStatus, Proposal
from config import settings


def _append_record(record: ApprovalRecord, path: Path | None = None) -> None:
    path = path or settings.approvals_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(record.model_dump_json() + "\n")


def request_approval(proposal: Proposal, auto_reader=input) -> Proposal:
    """Real human-in-the-loop path: shows the proposal, asks for a decision.
    `auto_reader` is swappable (tests pass a canned iterator) so this isn't
    only exercisable interactively."""
    print(proposal.full_markdown)
    print("\n--- APPROVAL REQUIRED ---")
    decision = auto_reader("Approve this proposal before it can reach the client? [y/n/edit]: ").strip().lower()
    note = None
    if decision.startswith("y"):
        status = ApprovalStatus.APPROVED
    elif decision.startswith("e"):
        status = ApprovalStatus.CHANGES_REQUESTED
        note = auto_reader("What needs to change? ")
    else:
        status = ApprovalStatus.REJECTED
        note = auto_reader("Why? (optional) ")

    proposal.status = status
    _append_record(
        ApprovalRecord(
            artifact_type="proposal",
            client_name=proposal.client_name,
            meeting_ids=proposal.meeting_ids,
            status=status,
            reviewer_note=note,
        )
    )
    return proposal


def _seeded_fraction(key: str) -> float:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return (int(digest[:8], 16) % 10_000) / 10_000


def simulate_approval(proposal: Proposal) -> Proposal:
    """Deterministic stand-in reviewer for demo/eval runs, NOT production:
    approves outright unless the budget or timeline note flags a mismatch,
    in which case it requests changes -- a human would want to resolve a
    budget/timeline mismatch before anything goes out, not rubber-stamp
    it."""
    key = f"{proposal.client_name}|{'|'.join(proposal.meeting_ids)}"
    flagged = "should be raised with the client" in proposal.budget_note or "Flag this explicitly" in proposal.timeline_note
    if flagged:
        status = ApprovalStatus.CHANGES_REQUESTED
        note = "Simulated reviewer: budget/timeline mismatch flagged by the Proposal Agent needs resolving with the client first."
    else:
        frac = _seeded_fraction(key)
        status = ApprovalStatus.APPROVED if frac > 0.1 else ApprovalStatus.CHANGES_REQUESTED
        note = None if status == ApprovalStatus.APPROVED else "Simulated reviewer: minor wording tweak requested."

    proposal.status = status
    _append_record(
        ApprovalRecord(
            artifact_type="proposal",
            client_name=proposal.client_name,
            meeting_ids=proposal.meeting_ids,
            status=status,
            reviewer_note=note,
        )
    )
    return proposal
