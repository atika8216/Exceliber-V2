"""Complexity-based model tier selection for cost-efficient LLM routing."""

import os
from typing import Optional

SKIP_THRESHOLD = 0.1
CHEAP_THRESHOLD = 0.4

CHEAP_MODEL = os.environ.get("EXCELIBER_CHEAP_MODEL", "databricks-claude-haiku-3-5")


class ModelDecision:
    SKIP = "skip"
    CHEAP = "cheap"
    EXPENSIVE = "expensive"


def select_model(
    complexity_score: float,
    user_model: Optional[str] = None,
    force_ai: bool = True,
) -> tuple[str, Optional[str]]:
    """Select the appropriate model tier based on complexity score.

    Returns tuple of (decision, model_name). Decision is one of
    "skip", "cheap", or "expensive".
    """
    if complexity_score < SKIP_THRESHOLD and not force_ai:
        return (ModelDecision.SKIP, None)

    if complexity_score < CHEAP_THRESHOLD:
        model = CHEAP_MODEL if not user_model else user_model
        return (ModelDecision.CHEAP, model)

    model = user_model
    return (ModelDecision.EXPENSIVE, model)


def get_routing_stats() -> dict:
    """Return current routing configuration for health/observability."""
    return {
        "skip_threshold": SKIP_THRESHOLD,
        "cheap_threshold": CHEAP_THRESHOLD,
        "cheap_model": CHEAP_MODEL,
    }
