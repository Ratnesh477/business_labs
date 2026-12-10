from agents.transcript_analyst import _mock_extract, _speaker_lines, analyze_transcript

SAMPLE = """MEETING: Test Co -- Discovery Call
DATE: 2026-01-01
ATTENDEES: Jess (Client), Owen (Consultant)

Owen: What's on your list today?

Jess: Sure. We want to add a referral program where members get credit for inviting friends.

Jess: We'd also like our listings to show up faster in search results.

Owen: Anything else?

Jess: One more -- we need a custom API integration with our internal CRM.

Jess: Sounds great, thank you.
"""


def test_header_lines_are_not_treated_as_speaker_turns():
    lines = _speaker_lines(SAMPLE)
    speakers = {s for s, _ in lines}
    assert "MEETING" not in speakers
    assert "DATE" not in speakers
    assert "ATTENDEES" not in speakers


def test_extracts_atomic_client_requirements():
    reqs, _ = _mock_extract(SAMPLE, "test-01")
    titles = " | ".join(r.detail for r in reqs)
    assert "referral program" in titles
    assert "custom API integration" in titles


def test_pure_acknowledgment_is_not_a_requirement():
    reqs, _ = _mock_extract(SAMPLE, "test-01")
    assert not any("sounds great" in r.detail.lower() for r in reqs)


def test_consultant_questions_become_open_questions():
    _, open_questions = _mock_extract(SAMPLE, "test-01")
    assert any("Anything else" in q for q in open_questions)


def test_analyze_transcript_uses_mock_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    reqs, _ = analyze_transcript(SAMPLE, "test-01")
    assert len(reqs) >= 2
    assert all(r.req_id.startswith("test-01-R") for r in reqs)
