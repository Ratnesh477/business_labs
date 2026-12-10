"""Proposal Agent: turns a ScopeOfWork + TaskEstimate into a single,
client-ready markdown document, plus a sanity check a senior consultant
would actually do -- does the number we just calculated fit inside what the
client said they wanted to spend/when they wanted it live? If not, the
proposal says so explicitly instead of silently quoting a number the client
never agreed to.

Nothing produced here is final: `Proposal.status` starts at DRAFT and the
orchestrator/approval gate (see approval.py) is what moves it to APPROVED
before anything would reach a client -- per the brief's "nothing reaches
the client until a human approves it."
"""
from __future__ import annotations

import re

from app.models import Proposal, ScopeOfWork, TaskEstimate

_MONEY_RE = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)")
_WEEKS_RE = re.compile(r"(\d+)\s*weeks?\b", re.IGNORECASE)
_DAYS_RE = re.compile(r"(\d+)\s*days?\b", re.IGNORECASE)


def _extract_budget_timeline(raw_transcripts: list[str]) -> tuple[float | None, int | None]:
    """Returns (latest stated budget in USD, latest stated timeline in
    days), scanning transcripts in order so a later meeting's revised
    number wins over an earlier one -- exactly the "the second meeting
    changes some items" behavior the brief asks for, applied to numbers
    too."""
    budget: float | None = None
    timeline_days: int | None = None
    for text in raw_transcripts:
        for m in _MONEY_RE.finditer(text):
            budget = float(m.group(1).replace(",", ""))
        for m in _WEEKS_RE.finditer(text):
            timeline_days = int(m.group(1)) * 7
        for m in _DAYS_RE.finditer(text):
            timeline_days = int(m.group(1))
    return budget, timeline_days


def _scope_markdown(scope: ScopeOfWork) -> str:
    lines = [f"## Scope of Work -- {scope.client_name}\n"]
    lines.append("### In scope\n")
    for item in scope.in_scope:
        lines.append(f"- **{item.title}** ({item.feasibility.value.replace('_', ' ')}): {item.description}")
    if scope.out_of_scope:
        lines.append("\n### Out of scope (this phase)\n")
        for item in scope.out_of_scope:
            lines.append(f"- **{item.title}** -- {item.exclusion_reason}")
    if scope.assumptions:
        lines.append("\n### Assumptions\n")
        for a in scope.assumptions:
            lines.append(f"- {a}")
    if scope.open_questions:
        lines.append("\n### Open questions\n")
        for q in scope.open_questions:
            lines.append(f"- {q}")
    return "\n".join(lines)


def _estimate_markdown(estimate: TaskEstimate) -> str:
    lines = [f"## Task Estimate -- {estimate.client_name}\n"]
    lines.append("| Task | Complexity | Hours (low-high) | Basis |")
    lines.append("|---|---|---|---|")
    for line in estimate.lines:
        lines.append(f"| {line.title} | {line.complexity} | {line.hours_low:g}-{line.hours_high:g} | {line.basis} |")
    lines.append(
        f"\n**Total: {estimate.total_hours_low:g}-{estimate.total_hours_high:g} hours "
        f"(${estimate.total_cost_low_usd:,.0f}-${estimate.total_cost_high_usd:,.0f} at "
        f"${estimate.hourly_rate_usd:g}/hr)**"
    )
    if estimate.notes:
        lines.append("\n### Notes\n")
        for n in estimate.notes:
            lines.append(f"- {n}")
    return "\n".join(lines)


def build_proposal(scope: ScopeOfWork, estimate: TaskEstimate, raw_transcripts: list[str]) -> Proposal:
    stated_budget, stated_timeline_days = _extract_budget_timeline(raw_transcripts)

    if stated_budget is not None:
        if estimate.total_cost_low_usd > stated_budget:
            budget_note = (
                f"The client's most recently stated budget (${stated_budget:,.0f}) is below even the low end of "
                f"this estimate (${estimate.total_cost_low_usd:,.0f}). This should be raised with the client "
                f"explicitly before the proposal is sent, not quietly absorbed or silently dropped from scope."
            )
        else:
            budget_note = f"This estimate (${estimate.total_cost_low_usd:,.0f}-${estimate.total_cost_high_usd:,.0f}) fits within the client's stated budget (${stated_budget:,.0f})."
    else:
        budget_note = "No specific budget figure was stated in the transcript(s) on file."

    if stated_timeline_days is not None:
        # Rough capacity check: 1 person, ~6 billable hours/business day.
        business_days_available = stated_timeline_days * (5 / 7)
        hours_available = business_days_available * 6
        if estimate.total_hours_low > hours_available:
            timeline_note = (
                f"The client's stated timeline (~{stated_timeline_days} days) allows roughly "
                f"{hours_available:.0f} billable hours for one person -- below this estimate's low end "
                f"({estimate.total_hours_low:g} hours). Flag this explicitly rather than quietly over-committing."
            )
        else:
            timeline_note = f"This estimate fits within the client's stated timeline (~{stated_timeline_days} days)."
    else:
        timeline_note = "No specific timeline was stated in the transcript(s) on file."

    summary = (
        f"Proposal for {scope.client_name}: {len(scope.in_scope)} in-scope item(s)"
        + (f", {len(scope.out_of_scope)} explicitly deferred" if scope.out_of_scope else "")
        + f", estimated at {estimate.total_hours_low:g}-{estimate.total_hours_high:g} hours "
        + f"(${estimate.total_cost_low_usd:,.0f}-${estimate.total_cost_high_usd:,.0f})."
    )

    scope_md = _scope_markdown(scope)
    estimate_md = _estimate_markdown(estimate)
    full_md = (
        f"# Proposal -- {scope.client_name}\n\n{summary}\n\n"
        f"**Budget:** {budget_note}\n\n**Timeline:** {timeline_note}\n\n{scope_md}\n\n{estimate_md}\n"
    )

    return Proposal(
        client_name=scope.client_name,
        meeting_ids=scope.meeting_ids,
        summary=summary,
        scope_markdown=scope_md,
        estimate_markdown=estimate_md,
        timeline_note=timeline_note,
        budget_note=budget_note,
        full_markdown=full_md,
    )
