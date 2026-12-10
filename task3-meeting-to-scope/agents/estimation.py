"""Estimation Agent: turns a Scope of Work's in-scope items into a task
list with hour ranges, using a transparent, documented complexity rubric
rather than an opaque model guess -- a senior reviewer (or the live-review
panel in the capstone) can audit exactly why each number is what it is.

Rubric (hours are ranges, not single numbers, because that's how real
estimates work):
  - existing_setting -> "simple": pure configuration, 1-3 hours.
  - partial_setting   -> "medium": configuration plus some custom glue,
    4-10 hours.
  - unclear           -> "medium": feasibility isn't confirmed yet, so this
    is a holding estimate until a human resolves it -- flagged in `notes`,
    never silently treated as settled.
  - custom_build      -> "complex", but custom work isn't one size: a
    keyword-based size multiplier (see `_custom_size_hint`) separates "a
    small bespoke widget" from "an native iOS + Android app", which would
    otherwise both get the same generic custom-build number.
"""
from __future__ import annotations

from app.models import EstimateLine, FeasibilityStatus, ScopeOfWork, TaskEstimate

DEFAULT_HOURLY_RATE_USD = 125.0

_SIMPLE_RANGE = (1.0, 3.0)
_MEDIUM_RANGE = (4.0, 10.0)
_CUSTOM_SMALL_RANGE = (12.0, 24.0)
_CUSTOM_MEDIUM_RANGE = (24.0, 48.0)
_CUSTOM_LARGE_RANGE = (80.0, 160.0)

_LARGE_CUSTOM_SIGNALS = ("native ios", "native android", "ios and android", "mobile app")
_MEDIUM_CUSTOM_SIGNALS = ("leaderboard", "gamification", "scoring system", "verified attorney", "manual check")


def _custom_size_hint(title: str, description: str) -> tuple[str, tuple[float, float]]:
    text = f"{title} {description}".lower()
    if any(sig in text for sig in _LARGE_CUSTOM_SIGNALS):
        return "complex (large: full native app build)", _CUSTOM_LARGE_RANGE
    if any(sig in text for sig in _MEDIUM_CUSTOM_SIGNALS):
        return "complex (medium: new bespoke workflow, scope still needs definition)", _CUSTOM_MEDIUM_RANGE
    return "complex (small: custom logic, no new UI shell)", _CUSTOM_SMALL_RANGE


def estimate_scope(scope: ScopeOfWork, hourly_rate_usd: float = DEFAULT_HOURLY_RATE_USD) -> TaskEstimate:
    lines: list[EstimateLine] = []
    notes: list[str] = []

    for item in scope.in_scope:
        if item.feasibility == FeasibilityStatus.EXISTING_SETTING:
            complexity, (lo, hi) = "simple", _SIMPLE_RANGE
            basis = "Existing product setting -- pure configuration time, no custom code."
        elif item.feasibility == FeasibilityStatus.PARTIAL_SETTING:
            complexity, (lo, hi) = "medium", _MEDIUM_RANGE
            basis = "An existing setting covers most of this; remaining hours cover the custom piece beyond the default."
        elif item.feasibility == FeasibilityStatus.UNCLEAR:
            complexity, (lo, hi) = "medium", _MEDIUM_RANGE
            basis = "Feasibility wasn't confirmed by the Knowledge Brain -- holding estimate only, pending human confirmation."
            notes.append(f"{item.title}: feasibility unresolved, estimate should be revisited once confirmed.")
        else:  # CUSTOM_BUILD
            size_label, (lo, hi) = _custom_size_hint(item.title, item.description)
            complexity, basis = "complex", f"Genuinely custom engineering -- {size_label}."

        lines.append(
            EstimateLine(
                req_id=item.req_id,
                title=item.title,
                complexity=complexity,
                hours_low=lo,
                hours_high=hi,
                basis=basis,
            )
        )

    total_low = sum(l.hours_low for l in lines)
    total_high = sum(l.hours_high for l in lines)

    return TaskEstimate(
        client_name=scope.client_name,
        lines=lines,
        total_hours_low=total_low,
        total_hours_high=total_high,
        hourly_rate_usd=hourly_rate_usd,
        total_cost_low_usd=round(total_low * hourly_rate_usd, 2),
        total_cost_high_usd=round(total_high * hourly_rate_usd, 2),
        notes=notes,
    )
