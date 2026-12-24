"""Composition of Lelik's manner that follows the talk (decisions/lelik_manner.md): whose calls follow it, and the service
behind POST /voice/manner with a Gemini Decisions client of its own (its own name on rows and spans, its own deadline)."""
import os
from typing import TYPE_CHECKING, Optional

from ..adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
from ..services.lelik_manner_service import LelikMannerService
from ..utils.logger import logger

if TYPE_CHECKING:
    from .application_graph import ApplicationGraph

# The ranking's name on its `prompt_content` rows and `llm.call` spans, and the prefix of its log lines.
MANNER_RANKER_AGENT = "lelik_manner"
MANNER_RANKER_LOG_LABEL = "LelikManner"
# The answer is for the next reply: a later one is of no use, and the manner in force simply stays.
_MANNER_TIMEOUT_S = 5.0


def lelik_manner_follows(user_id: str) -> bool:
    """LELIK_MANNER_USERS, an optional knob read here with os.getenv (not load_settings): `;`-separated ids of the users
    whose companion calls follow the talk. Empty or unset: nobody's do."""
    return user_id in {part.strip() for part in os.getenv("LELIK_MANNER_USERS", "").split(";") if part.strip()}


def build_lelik_manner(app: "ApplicationGraph", *, gemini_api_key: Optional[str]) -> Optional[LelikMannerService]:
    """The service over the graph's prompt content store and quota service (the ranking is billed to the caller's account). None without a Gemini key: the endpoint then answers 503 and every call keeps one manner."""
    if not gemini_api_key:
        logger.warning(f"[{MANNER_RANKER_LOG_LABEL}] no GEMINI_API_KEY: Lelik keeps one manner on every call")
        return None
    ranker = GeminiDecisionRankerAdapter(gemini_api_key, prompt_content_store=app.container.prompt_content_store,
                                         timeout_s=_MANNER_TIMEOUT_S, agent_type=MANNER_RANKER_AGENT,
                                         log_label=MANNER_RANKER_LOG_LABEL)
    return LelikMannerService(ranker, app.quota_service)
