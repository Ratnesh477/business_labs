"""
Vision step: for every non-decorative screenshot, produce a short, honest
description of what it shows, tied to the article text immediately around
it (ingestion/parser.py already captured that surrounding text).

Two backends:
  - "claude": calls the real Claude vision API (requires ANTHROPIC_API_KEY
    and the image bytes). This is what production uses.
  - "mock": deterministic, offline. Builds the description from the
    surrounding text and alt attribute instead of actually looking at
    pixels, and is clearly labeled low_confidence=True so nothing downstream
    mistakes a guess for a verified reading.

The capstone brief is explicit that an unclear screenshot should be recorded
as uncertain rather than have a label invented for it -- that's the
`low_confidence` flag, and it is threaded all the way through to the
chatbot's citations.
"""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass

VISION_PROMPT = (
    "This screenshot is from a software product's help-center article. "
    "The surrounding article text is: {context!r}. "
    "Describe concretely what UI element, setting, or screen the image shows "
    "(button names, field labels, menu paths if visible). Do not guess at "
    "text you cannot actually read. One or two sentences."
)


@dataclass
class ImageDescription:
    description: str
    confidence: float
    low_confidence: bool
    backend: str


def _mock_describe(alt: str, surrounding_text: str) -> ImageDescription:
    base = alt.strip() or surrounding_text.strip()
    if not base:
        return ImageDescription(
            description="Screenshot with no alt text or nearby caption; contents not verified.",
            confidence=0.2,
            low_confidence=True,
            backend="mock",
        )
    # Deterministic, no invented UI labels beyond what the article already says.
    desc = f"Likely shows the UI described nearby: \"{base[:180]}\". Not independently verified from pixels."
    return ImageDescription(description=desc, confidence=0.45, low_confidence=True, backend="mock")


def _claude_describe(image_bytes: bytes, media_type: str, surrounding_text: str) -> ImageDescription:
    import anthropic  # local import: optional dependency path

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    from config import settings

    b64 = base64.b64encode(image_bytes).decode("ascii")
    resp = client.messages.create(
        model=settings.vision_model,
        max_tokens=200,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": b64}},
                {"type": "text", "text": VISION_PROMPT.format(context=surrounding_text[:400])},
            ],
        }],
    )
    text = "".join(block.text for block in resp.content if block.type == "text").strip()
    return ImageDescription(description=text, confidence=0.85, low_confidence=False, backend="claude")


def describe_image(
    *,
    alt: str,
    surrounding_text: str,
    image_bytes: bytes | None = None,
    media_type: str = "image/png",
) -> ImageDescription:
    if image_bytes is not None and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return _claude_describe(image_bytes, media_type, surrounding_text)
        except Exception:  # noqa: BLE001 - never let a vision hiccup break ingestion
            pass
    return _mock_describe(alt, surrounding_text)
