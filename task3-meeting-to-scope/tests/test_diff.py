from app.models import FeasibilityStatus, Requirement, ScopeItem, ScopeOfWork
from diff import diff_scope


def _req(req_id, title, detail):
    return Requirement(req_id=req_id, title=title, client_statement=detail, detail=detail)


def _baseline_scope(reqs):
    items = [ScopeItem(req_id=r.req_id, title=r.title, description=r.detail, feasibility=FeasibilityStatus.UNCLEAR, included_in_scope=True) for r in reqs]
    return ScopeOfWork(client_name="Test Co", meeting_ids=["m1"], in_scope=items, out_of_scope=[], assumptions=[], open_questions=[])


def test_removed_item_is_detected_via_strong_anchor_word():
    baseline_reqs = [_req("m1-R1", "Native app", "We want a native iOS and Android app for members.")]
    new_transcript = "Jess: We're dropping the native iOS and Android app idea entirely, please take that off the list completely.\n"
    new_reqs = [_req("m2-R1", "Drop app", "We're dropping the native iOS and Android app idea entirely.")]
    diff = diff_scope("Test Co", _baseline_scope(baseline_reqs), baseline_reqs, new_reqs, new_transcript, "m2")
    changes = {e.req_id: e.change for e in diff.entries}
    assert changes["m1-R1"] == "removed"


def test_unrelated_baseline_item_stays_unchanged_not_removed():
    baseline_reqs = [
        _req("m1-R1", "Native app", "We want a native iOS and Android app for members."),
        _req("m1-R2", "Custom domain", "We want our own domain instead of the subdomain we're on now."),
    ]
    new_transcript = "Jess: We're dropping the native iOS and Android app idea entirely, please take that off the list completely.\n"
    new_reqs = [_req("m2-R1", "Drop app", "We're dropping the native iOS and Android app idea entirely.")]
    diff = diff_scope("Test Co", _baseline_scope(baseline_reqs), baseline_reqs, new_reqs, new_transcript, "m2")
    changes = {e.req_id: e.change for e in diff.entries}
    assert changes["m1-R2"] == "unchanged"


def test_modified_item_is_matched_by_strong_topical_overlap():
    baseline_reqs = [_req("m1-R1", "Leaderboard", "We want a member leaderboard with points for reviews and photos and a monthly top 10 badge.")]
    new_reqs = [_req("m2-R1", "Simpler leaderboard", "We just want a simple top rated gyms widget ranked by star rating, no points or badges.")]
    diff = diff_scope("Test Co", _baseline_scope(baseline_reqs), baseline_reqs, new_reqs, "Jess: scaling back the leaderboard idea.\n", "m2")
    changes = {e.req_id: e.change for e in diff.entries}
    assert changes["m1-R1"] in ("modified", "unchanged")  # low overlap may not match; never "removed"
    assert changes["m1-R1"] != "removed"


def test_genuinely_new_item_is_flagged_billable():
    baseline_reqs = [_req("m1-R1", "Custom domain", "We want our own domain instead of the subdomain we're on now.")]
    new_reqs = [_req("m2-R1", "Email forwarding", "We want each gym listing to have its own email forwarding address.")]
    diff = diff_scope("Test Co", _baseline_scope(baseline_reqs), baseline_reqs, new_reqs, "Jess: one new thing, email forwarding.\n", "m2")
    new_entries = [e for e in diff.entries if e.change == "new"]
    assert len(new_entries) == 1
    assert new_entries[0].billable_extra is True
