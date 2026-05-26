"""Model routing for cost-efficient LLM usage.

Routes sheets to appropriate model tiers based on complexity score:
- SKIP: Trivial sheets (score < 0.1) - heuristic detection is sufficient
- CHEAP: Simple sheets (score < 0.4) - use fast/cheap model
- EXPENSIVE: Complex sheets (score >= 0.4) - use full-capability model
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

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

    Args:
        complexity_score: Sheet complexity from 0.0 to 1.0
        user_model: Model explicitly chosen by user (overrides routing for non-skip)
        force_ai: If False, allows skip tier; if True, minimum tier is cheap

    Returns:
        Tuple of (decision: str, model_name: Optional[str])
        - ("skip", None) - no LLM needed
        - ("cheap", "model-name") - use cheap model
        - ("expensive", "model-name") - use expensive model
    """
    if complexity_score < SKIP_THRESHOLD and not force_ai:
        logger.info("Model router: SKIP (complexity=%.2f)", complexity_score)
        return (ModelDecision.SKIP, None)

    if complexity_score < CHEAP_THRESHOLD:
        model = CHEAP_MODEL if not user_model else user_model
        logger.info("Model router: CHEAP (complexity=%.2f, model=%s)", complexity_score, model)
        return (ModelDecision.CHEAP, model)

    model = user_model  # Let caller use its default expensive model
    logger.info("Model router: EXPENSIVE (complexity=%.2f, model=%s)", complexity_score, model)
    return (ModelDecision.EXPENSIVE, model)


def get_routing_stats() -> dict:
    """Return current routing configuration for health/observability."""
    return {
        "skip_threshold": SKIP_THRESHOLD,
        "cheap_threshold": CHEAP_THRESHOLD,
        "cheap_model": CHEAP_MODEL,
    }
