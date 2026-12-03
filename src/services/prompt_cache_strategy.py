"""Default prompt cache strategy implementation.

Resolves prompt cache configuration based on agent type and provider capabilities.
Agents are completely unaware of this logic — they only declare their identity.

See: docs/10_rfcs/HEXAGONAL_PROMPT_CACHING_RFC.md
"""

from typing import Optional

from ..ports.prompt_cache_strategy_port import PromptCacheStrategyPort
from ..domain.llm import CacheLifetime
from ..ports.llm_port import ProviderCapabilities, PromptCacheConfig
from ..utils.logger import logger


class PromptCacheStrategy(PromptCacheStrategyPort):
    """Default prompt cache strategy.

    Business rules:
    - Consolidation, Smart, Quick, WebSearch agents benefit from caching
      (static/semi-static system prompts, multi-turn reuse).
    - Router does not benefit
      (short prompt, single-shot).
    - Provider must support context_caching
      (Claude yes, Gemini/Grok no).

    Multi-turn loop caching (cache_last_message):
    - Consolidation: guaranteed 2-6 turn loop within 60-90s, well under
      ephemeral TTL — second breakpoint amortizes on every subsequent turn.
    - Smart: empirically always ≥2 turns because the agent is forced to
      call the deliver_response terminal tool, and any non-trivial query
      first delegates to a specialist (search_memory etc.). Cache write
      reliably read at least once.
    - Quick: most calls are single-turn. It ends on `deliver_response` on
      Claude, but that is still one LLM call when nothing is delegated.
      Cache write would not be amortized → pay the +25% surcharge for nothing. Skipped.
    - WebSearch: single LLM call with native grounding, no follow-up.
    - Fact profiler: one call per fact over a ~30 k-character static prompt, the same for every fact; the parse retry and
      the next fact read the cached prefix (FACT_PROFILE_RFC §4.3). Single user turn: no last-message cache.
    - Drive specialist: multi-turn (search, then report); the prefix is ~8 k tokens and the cache holds across the
      several commissions of one Smart turn (DRIVE_SPECIALIST_RFC §5.1 cost check).
    - Projects specialist: multi-turn (a read or a proposal, then the note), over a 7-10 k token prefix of its prompt
      and its tools. The prefix holds no per-call part: the place, the open proposal, the catalogue and the cost table
      sit after the cache boundary (`ProjectsAgent._state`), the tools differ only by the kind of place.
    """

    CACHEABLE_AGENTS: frozenset = frozenset({"consolidation", "smart", "quick", "websearch", "drive", "fact_profiler",
                                             "projects"})
    MULTI_TURN_AGENTS: frozenset = frozenset({"consolidation", "smart", "drive", "projects"})

    def resolve(
        self,
        agent_type: str,
        capabilities: ProviderCapabilities,
        lifetime: CacheLifetime = CacheLifetime.STANDARD,
    ) -> Optional[PromptCacheConfig]:
        if not capabilities.context_caching:
            return None

        if agent_type not in self.CACHEABLE_AGENTS:
            return None

        cache_last = agent_type in self.MULTI_TURN_AGENTS

        logger.debug(
            "💾 [PromptCacheStrategy] Caching enabled for agent_type=%s "
            "(cache_last_message=%s)",
            agent_type, cache_last,
        )
        return PromptCacheConfig(enabled=True, cache_last_message=cache_last, lifetime=lifetime)
