"""Structured, typed artifacts passed between agents. Every agent hands off
a pydantic model to the next one -- never free-text -- so the pipeline is
inspectable and testable at each stage, and so a human reviewer (the
required approval gate) is reviewing a concrete, structured thing rather
than prose.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FeasibilityStatus(str, Enum):
    EXISTING_SETTING = "existing_setting"   # the platform already does this
    PARTIAL_SETTING = "partial_setting"      # a setting covers part of it; some custom work remains
    CUSTOM_BUILD = "custom_build"            # genuinely new engineering
    UNCLEAR = "unclear"                      # Knowledge Brain couldn't say either way -- needs a human call


class Requirement(BaseModel):
    """One discrete, atomic client ask, pulled out of loose meeting talk.
    "Make the search better" is NOT atomic -- the Transcript Analyst's job
    is to turn that into one or more Requirements like this one."""

    req_id: str
    title: str
    client_statement: str = Field(description="What the client actually said, as close to verbatim as practical.")
    detail: str = Field(description="The consultant's clarified restatement of what's actually being asked for.")
    is_in_scope_candidate: bool = True
    open_questions: list[str] = Field(default_factory=list)


class FeasibilityResult(BaseModel):
    req_id: str
    status: FeasibilityStatus
    rationale: str
    kb_answer: Optional[str] = None
    kb_sources: list[str] = Field(default_factory=list)
    kb_confidence: Optional[float] = None


class ScopeItem(BaseModel):
    req_id: str
    title: str
    description: str
    feasibility: FeasibilityStatus
    included_in_scope: bool
    exclusion_reason: Optional[str] = None


class ScopeOfWork(BaseModel):
    client_name: str
    meeting_ids: list[str]
    generated_at: str = Field(default_factory=_now_iso)
    in_scope: list[ScopeItem]
    out_of_scope: list[ScopeItem]
    assumptions: list[str]
    open_questions: list[str]


class EstimateLine(BaseModel):
    req_id: str
    title: str
    complexity: str  # "simple" | "medium" | "complex"
    hours_low: float
    hours_high: float
    basis: str  # why this many hours -- existing-setting config vs custom engineering, etc.


class TaskEstimate(BaseModel):
    client_name: str
    lines: list[EstimateLine]
    total_hours_low: float
    total_hours_high: float
    hourly_rate_usd: float
    total_cost_low_usd: float
    total_cost_high_usd: float
    notes: list[str] = Field(default_factory=list)


class ApprovalStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"


class Proposal(BaseModel):
    client_name: str
    meeting_ids: list[str]
    generated_at: str = Field(default_factory=_now_iso)
    summary: str
    scope_markdown: str
    estimate_markdown: str
    timeline_note: str
    budget_note: str
    status: ApprovalStatus = ApprovalStatus.DRAFT
    full_markdown: str = ""


class ScopeDiffEntry(BaseModel):
    req_id: str
    title: str
    change: str  # "new" | "removed" | "modified" | "unchanged"
    detail: str
    billable_extra: bool = False


class ScopeDiff(BaseModel):
    client_name: str
    baseline_meeting_ids: list[str]
    new_meeting_id: str
    entries: list[ScopeDiffEntry]
    narrative: str


class ApprovalRecord(BaseModel):
    artifact_type: str  # "scope" | "estimate" | "proposal"
    client_name: str
    meeting_ids: list[str]
    status: ApprovalStatus
    reviewer_note: Optional[str] = None
    decided_at: str = Field(default_factory=_now_iso)
