"""Shared Anthropic client singleton + model constants, same pattern as
Task 2's knowledge-client/anthropicClient.ts."""
from __future__ import annotations

import os
from functools import lru_cache

from config import settings

MODEL_FAST = os.environ.get("MODEL_FAST", settings.model_fast)
MODEL_STRONG = os.environ.get("MODEL_STRONG", settings.model_strong)


@lru_cache(maxsize=1)
def get_client():
    import anthropic

    return anthropic.Anthropic()


def has_api_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))
