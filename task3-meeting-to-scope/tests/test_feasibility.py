from app.knowledge_client import KnowledgeEvidence
from app.models import FeasibilityStatus, Requirement
from agents.feasibility import _clean_question, assess_requirement, assess_requirements


class FakeKB:
    """Canned Knowledge Brain stand-in so feasibility tests never depend on
    a live Task 1 server."""

    def __init__(self, response: KnowledgeEvidence):
        self.response = response
        self.last_question: str | None = None

    def query(self, question: str) -> KnowledgeEvidence:
        self.last_question = question
        return self.response


def _req(title: str, detail: str, req_id: str = "R1") -> Requirement:
    return Requirement(req_id=req_id, title=title, client_statement=detail, detail=detail)


def test_clean_question_strips_business_specific_asides_and_contractions():
    cleaned = _clean_question("We want our own domain -- meridianfitness.directory -- instead of the subdomain we're on now.")
    assert "meridianfitness" not in cleaned
    assert "we are" in cleaned


def test_existing_setting_when_kb_answers_confidently():
    req = _req("Custom domain", "We want our own domain instead of the subdomain we are on now.")
    kb = FakeKB(KnowledgeEvidence(answer="Use Domain Manager.", sources=[{"title": "How to Connect a Domain"}], confidence=0.87, status="answered"))
    result = assess_requirement(req, kb)
    assert result.status == FeasibilityStatus.EXISTING_SETTING
    assert result.kb_confidence == 0.87


def test_definitely_custom_overrides_a_weak_kb_match():
    req = _req("Member leaderboard", "We want a gamified member leaderboard with points for reviews.")
    kb = FakeKB(KnowledgeEvidence(answer="", sources=[], confidence=0.0, status="insufficient_evidence"))
    result = assess_requirement(req, kb)
    assert result.status == FeasibilityStatus.CUSTOM_BUILD


def test_definitely_custom_downgrades_to_partial_if_kb_finds_something_strong():
    req = _req("Native mobile app", "We want a native iOS and Android app for members.")
    kb = FakeKB(KnowledgeEvidence(answer="There's a mobile-responsive web view setting.", sources=[{"title": "Mobile view"}], confidence=0.6, status="answered"))
    result = assess_requirement(req, kb)
    assert result.status == FeasibilityStatus.PARTIAL_SETTING


def test_unclear_when_kb_escalates():
    req = _req("Vague ask", "We want it to be smarter somehow.")
    kb = FakeKB(KnowledgeEvidence(answer="Escalated.", sources=[], confidence=0.0, status="escalated"))
    result = assess_requirement(req, kb)
    assert result.status == FeasibilityStatus.UNCLEAR


def test_unclear_when_kb_has_no_confident_match_and_nothing_looks_custom():
    req = _req("Vague ask", "We want it to be smarter somehow.")
    kb = FakeKB(KnowledgeEvidence(answer="", sources=[], confidence=0.05, status="insufficient_evidence"))
    result = assess_requirement(req, kb)
    assert result.status == FeasibilityStatus.UNCLEAR


def test_assess_requirements_runs_over_a_list():
    reqs = [_req("A", "We want A.", "R1"), _req("B", "We want a native iOS and Android app.", "R2")]
    kb = FakeKB(KnowledgeEvidence(answer="", sources=[], confidence=0.0, status="insufficient_evidence"))
    results = assess_requirements(reqs, kb)
    assert [r.req_id for r in results] == ["R1", "R2"]
    assert results[1].status == FeasibilityStatus.CUSTOM_BUILD
