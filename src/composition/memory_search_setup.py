"""The one fact search (FACT_PROFILE_RFC §5) and what it shares with the profile step: the people cards (RFC §7) and the
one place atlas, which `ApplicationGraph.start()` loads before the instance serves, so the first search does not pay for it.

The search's ranker (MEMORY_SEARCH_RANKING_RFC §3.6): one Gemini Decisions client for every memory search, apart from
the chain ranking's (different budgets), warmed by `ApplicationGraph.start()` so a new instance's cold first call is not
paid inside a search. Without a Gemini key there is no ranker and every search is today's (one WARNING at boot)."""
from dataclasses import dataclass
from typing import Any, Optional

from ..adapters.firestore_person_card_repo import FirestorePersonCardRepository
from ..adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
from ..config.environment import EnvironmentConfig
from ..ports.ranker_port import RankerPort
from ..services.fact_search_service import FactSearchService
from ..utils.logger import logger
from .fact_profile_setup import LazyAtlas
from .fact_search_setup import build_fact_search_service

# The memory search ranking's name on its `prompt_content` rows and `llm.call` spans.
SEARCH_RANKER_AGENT = "memory_search_ranker"
# The prefix of this ranker's log lines; alert policy 7's first reaction reads them (docs/07_deployment/ALERTING.md).
SEARCH_RANKER_LOG_LABEL = "MemoryRanker"


@dataclass(frozen=True)
class MemorySearch:
    person_cards: FirestorePersonCardRepository
    place_atlas: LazyAtlas
    fact_search: FactSearchService
    ranker: Optional[RankerPort] = None


def build_memory_search(db_client: Any, env_config: EnvironmentConfig, *, container: Any,
                        gemini_api_key: str = "") -> MemorySearch:
    """The search over the container's fact repository and embedding adapter, ranked by one Decisions client when
    `gemini_api_key` is set; the agent factory hands it to the memory agent of every user."""
    person_cards = FirestorePersonCardRepository(db_client, env_config)
    atlas = LazyAtlas()
    ranker: Optional[RankerPort] = None
    if gemini_api_key:
        ranker = GeminiDecisionRankerAdapter(gemini_api_key, prompt_content_store=container.prompt_content_store,
                                             agent_type=SEARCH_RANKER_AGENT, log_label=SEARCH_RANKER_LOG_LABEL)
    else:
        logger.warning("[FactSearch] no GEMINI_API_KEY: memory searches are not ranked for their moment")
    return MemorySearch(
        person_cards=person_cards,
        place_atlas=atlas,
        fact_search=build_fact_search_service(container.repository, container.embedding_service, person_cards,
                                              atlas=atlas, ranker=ranker),
        ranker=ranker,
    )
