from app.models import ApprovalStatus, FeasibilityStatus, ScopeItem, ScopeOfWork
from agents.estimation import estimate_scope
from agents.proposal import _extract_budget_timeline, build_proposal


def _scope():
    item = ScopeItem(req_id="R1", title="Custom domain", description="custom domain", feasibility=FeasibilityStatus.EXISTING_SETTING, included_in_scope=True)
    return ScopeOfWork(client_name="Test Co", meeting_ids=["m1"], in_scope=[item], out_of_scope=[], assumptions=[], open_questions=[])


def test_extracts_latest_budget_and_timeline_across_meetings():
    t1 = "Jess: Our budget is around $3,000 and we want it in 2 weeks."
    t2 = "Jess: Budget is now $6,000 and we can take 4 weeks instead."
    budget, days = _extract_budget_timeline([t1, t2])
    assert budget == 6000.0
    assert days == 28


def test_flags_budget_below_estimate():
    scope = _scope()
    # force a big estimate by adding an expensive custom item
    scope.in_scope.append(
        ScopeItem(req_id="R2", title="Native app", description="native iOS and Android app", feasibility=FeasibilityStatus.CUSTOM_BUILD, included_in_scope=True)
    )
    est = estimate_scope(scope)
    proposal = build_proposal(scope, est, ["Jess: our budget is $100 for everything."])
    assert "should be raised with the client" in proposal.budget_note


def test_does_not_flag_when_budget_covers_estimate():
    scope = _scope()
    est = estimate_scope(scope)
    proposal = build_proposal(scope, est, ["Jess: our budget is $100,000 for this."])
    assert "fits within the client's stated budget" in proposal.budget_note


def test_proposal_starts_as_draft():
    scope = _scope()
    est = estimate_scope(scope)
    proposal = build_proposal(scope, est, ["Jess: hello"])
    assert proposal.status == ApprovalStatus.DRAFT
