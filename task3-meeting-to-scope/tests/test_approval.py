import json

from app.models import ApprovalStatus
from agents.estimation import estimate_scope
from agents.proposal import build_proposal
from app.models import FeasibilityStatus, ScopeItem, ScopeOfWork
from approval import request_approval, simulate_approval


def _proposal(budget_ok: bool):
    item = ScopeItem(req_id="R1", title="Custom domain", description="custom domain", feasibility=FeasibilityStatus.EXISTING_SETTING, included_in_scope=True)
    scope = ScopeOfWork(client_name="Test Co", meeting_ids=["m1"], in_scope=[item], out_of_scope=[], assumptions=[], open_questions=[])
    est = estimate_scope(scope)
    budget_line = "Jess: our budget is $100,000." if budget_ok else "Jess: our budget is $1."
    return build_proposal(scope, est, [budget_line])


def test_simulate_approval_requests_changes_on_budget_mismatch():
    proposal = _proposal(budget_ok=False)
    result = simulate_approval(proposal)
    assert result.status == ApprovalStatus.CHANGES_REQUESTED


def test_request_approval_logs_a_record(tmp_path, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "approvals_path", tmp_path / "approvals.jsonl")
    proposal = _proposal(budget_ok=True)
    answers = iter(["y"])
    result = request_approval(proposal, auto_reader=lambda _prompt: next(answers))
    assert result.status == ApprovalStatus.APPROVED
    lines = (tmp_path / "approvals.jsonl").read_text().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["status"] == "approved"


def test_request_approval_rejection_is_logged(tmp_path, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "approvals_path", tmp_path / "approvals.jsonl")
    proposal = _proposal(budget_ok=True)
    answers = iter(["n", "too expensive"])
    result = request_approval(proposal, auto_reader=lambda _prompt: next(answers))
    assert result.status == ApprovalStatus.REJECTED
