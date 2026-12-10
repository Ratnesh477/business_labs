from app.models import FeasibilityStatus, ScopeItem, ScopeOfWork
from agents.estimation import estimate_scope


def _item(req_id, title, feasibility, description=""):
    return ScopeItem(req_id=req_id, title=title, description=description or title, feasibility=feasibility, included_in_scope=True)


def test_existing_setting_is_cheap():
    scope = ScopeOfWork(client_name="X", meeting_ids=["m1"], in_scope=[_item("R1", "Domain", FeasibilityStatus.EXISTING_SETTING)], out_of_scope=[], assumptions=[], open_questions=[])
    est = estimate_scope(scope)
    assert est.lines[0].complexity == "simple"
    assert est.lines[0].hours_high <= 3


def test_native_app_is_estimated_much_larger_than_small_custom_feature():
    scope = ScopeOfWork(
        client_name="X",
        meeting_ids=["m1"],
        in_scope=[
            _item("R1", "Native app", FeasibilityStatus.CUSTOM_BUILD, "We want a native iOS and Android app."),
            _item("R2", "Small widget", FeasibilityStatus.CUSTOM_BUILD, "We want a small custom badge icon."),
        ],
        out_of_scope=[], assumptions=[], open_questions=[],
    )
    est = estimate_scope(scope)
    by_id = {l.req_id: l for l in est.lines}
    assert by_id["R1"].hours_low > by_id["R2"].hours_low


def test_unclear_feasibility_adds_a_note():
    scope = ScopeOfWork(client_name="X", meeting_ids=["m1"], in_scope=[_item("R1", "Mystery", FeasibilityStatus.UNCLEAR)], out_of_scope=[], assumptions=[], open_questions=[])
    est = estimate_scope(scope)
    assert len(est.notes) == 1


def test_totals_are_the_sum_of_lines():
    scope = ScopeOfWork(
        client_name="X", meeting_ids=["m1"],
        in_scope=[_item("R1", "A", FeasibilityStatus.EXISTING_SETTING), _item("R2", "B", FeasibilityStatus.PARTIAL_SETTING)],
        out_of_scope=[], assumptions=[], open_questions=[],
    )
    est = estimate_scope(scope)
    assert est.total_hours_low == sum(l.hours_low for l in est.lines)
    assert est.total_cost_low_usd == round(est.total_hours_low * est.hourly_rate_usd, 2)
