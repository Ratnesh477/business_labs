from app.models import FeasibilityResult, FeasibilityStatus, Requirement
from agents.scope import build_scope

TRANSCRIPT = (
    "Owen: What's on your list?\n\n"
    "Jess: We want a native iOS and Android app for our members.\n\n"
    "Owen: That's a big, separate future phase -- let's treat the mobile app as a separate future phase "
    "and focus this scope on the rest.\n\n"
    "Jess: That's fair.\n\n"
    "Jess: We also want a custom domain for our site.\n"
)


def _req(req_id, title, detail):
    return Requirement(req_id=req_id, title=title, client_statement=detail, detail=detail)


def test_deferred_item_is_excluded_from_scope_via_strong_anchor_word():
    reqs = [
        _req("R1", "Native app", "We want a native iOS and Android app for our members."),
        _req("R2", "Custom domain", "We also want a custom domain for our site."),
    ]
    feas = [
        FeasibilityResult(req_id="R1", status=FeasibilityStatus.CUSTOM_BUILD, rationale="x"),
        FeasibilityResult(req_id="R2", status=FeasibilityStatus.EXISTING_SETTING, rationale="x"),
    ]
    scope = build_scope("Test Co", ["m1"], reqs, feas, [TRANSCRIPT], [])
    out_ids = {i.req_id for i in scope.out_of_scope}
    in_ids = {i.req_id for i in scope.in_scope}
    assert "R1" in out_ids
    assert "R2" in in_ids


def test_generic_shared_word_alone_does_not_defer_an_unrelated_item():
    # Regression test for a real false-positive found while building this:
    # a filler sentence sharing only one generic word ("honestly") with a
    # deferral sentence must NOT be excluded from scope.
    transcript = (
        "Owen: What's on your list?\n\n"
        "Jess: We want a native iOS and Android app for our members.\n\n"
        "Owen: Let's treat the mobile app as a separate future phase and focus this scope on the rest.\n\n"
        "Jess: We'd need to define it together, honestly.\n"
    )
    reqs = [
        _req("R1", "Native app", "We want a native iOS and Android app for our members."),
        _req("R2", "Filler", "We'd need to define it together, honestly."),
    ]
    feas = [
        FeasibilityResult(req_id="R1", status=FeasibilityStatus.CUSTOM_BUILD, rationale="x"),
        FeasibilityResult(req_id="R2", status=FeasibilityStatus.UNCLEAR, rationale="x"),
    ]
    scope = build_scope("Test Co", ["m1"], reqs, feas, [transcript], [])
    in_ids = {i.req_id for i in scope.in_scope}
    assert "R2" in in_ids


def test_unsubscribe_request_is_not_confused_with_scope_removal():
    # "get off the list" (unsubscribe) must not trip the scope-removal
    # signal, which only fires on the more specific removal phrasing.
    transcript = (
        "Owen: Anything else?\n\n"
        "Jess: Two people couldn't figure out how to get off the list, so fix unsubscribing.\n"
    )
    reqs = [_req("R1", "Unsubscribe", "Two people couldn't figure out how to get off the list, so fix unsubscribing.")]
    feas = [FeasibilityResult(req_id="R1", status=FeasibilityStatus.EXISTING_SETTING, rationale="x")]
    scope = build_scope("Test Co", ["m1"], reqs, feas, [transcript], [])
    assert len(scope.in_scope) == 1
    assert len(scope.out_of_scope) == 0


def test_assumptions_reflect_feasibility_status():
    reqs = [_req("R1", "Domain", "custom domain")]
    feas = [FeasibilityResult(req_id="R1", status=FeasibilityStatus.EXISTING_SETTING, rationale="x")]
    scope = build_scope("Test Co", ["m1"], reqs, feas, ["Owen: hi\n"], [])
    assert any("existing product setting" in a for a in scope.assumptions)
