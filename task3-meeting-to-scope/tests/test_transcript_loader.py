from app.transcript_loader import chunk_transcript, reduce_transcript

SHORT_TEXT = "Owen: Hi.\n\nJess: Hello, we want a referral program."


def _long_synthetic_transcript(n_paragraphs: int = 60) -> str:
    """None of this repo's 3 real transcripts are long enough to need
    chunking on their own, so this builds a deliberately long synthetic one
    to exercise that code path directly (see app/transcript_loader.py's
    module docstring)."""
    paragraphs = []
    for i in range(n_paragraphs):
        paragraphs.append(
            f"Owen: Tell me more about topic {i}.\n\nJess: We want feature number {i} because it would "
            f"help our team a lot and we think about it often during busy weeks."
        )
    return "\n\n".join(paragraphs)


def test_short_transcript_is_not_chunked():
    chunks = chunk_transcript(SHORT_TEXT, max_chars=6000)
    assert len(chunks) == 1
    assert chunks[0].text == SHORT_TEXT


def test_long_transcript_is_split_into_multiple_chunks():
    long_text = _long_synthetic_transcript()
    assert len(long_text) > 6000
    chunks = chunk_transcript(long_text, max_chars=2000, overlap_chars=100)
    assert len(chunks) > 1
    # every chunk should individually be near or under the limit (overlap
    # text can push it slightly over, which is fine -- it's a carry-forward,
    # not a hard truncation)
    assert all(len(c.text) <= 2300 for c in chunks)


def test_chunking_preserves_all_paragraphs_somewhere():
    long_text = _long_synthetic_transcript(10)
    chunks = chunk_transcript(long_text, max_chars=500, overlap_chars=50)
    joined = "\n\n".join(c.text for c in chunks)
    assert "feature number 3" in joined
    assert "feature number 9" in joined


def test_reduce_transcript_is_a_passthrough_when_short():
    assert reduce_transcript(SHORT_TEXT) == SHORT_TEXT


def test_reduce_transcript_produces_traceable_chunk_summaries_when_long(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    # Comfortably past the chunking threshold with margin -- chunk_transcript
    # sums each paragraph's own length (not the "\n\n" joiners between them),
    # so the text's total character count runs a little ahead of that sum;
    # a wide margin avoids the test being sensitive to that small, harmless
    # discrepancy.
    long_text = _long_synthetic_transcript(80)
    reduced = reduce_transcript(long_text)
    assert len(reduced) < len(long_text)
    assert "[chunk 0]" in reduced
