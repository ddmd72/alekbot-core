"""
PromptBuilderPort — abstract interface for prompt assembly.

Justification for port promotion:
- v1 (PromptBuilder) and v3 (PromptAssemblyService) already co-exist.
- Agents must not depend on a concrete service class.
- Future implementations: stripped-down prompt builder, test double.
"""
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from ..domain.agent import RoutingMetadata
from ..domain.llm import ProviderCapabilities


class PromptBuilderPort(ABC):
    """Abstract interface for prompt assembly services."""

    @abstractmethod
    async def preload_components(self) -> None:
        """Preload all system prompt components (warm-up cache)."""

    @abstractmethod
    async def build_for_agent(
        self,
        agent_type: str,
        user_id: Optional[str] = None,
        account_id: Optional[str] = None,
        routing_metadata: Optional[RoutingMetadata] = None,
        capabilities: Optional[ProviderCapabilities] = None,
        biographical_facts: Optional[List[Dict[str, Any]]] = None,
        conversation_history: Optional[List[Dict[str, Any]]] = None,
        include_biographical: bool = True,
        include_directives: bool = True,
        include_location: bool = True,
        kb_preamble: bool = False,
        agent_notes: Optional[List[Dict[str, Any]]] = None,
        extra_static_blocks: Optional[List[str]] = None,
        include_datetime: bool = False,
        skills_catalog: Optional[str] = None,
        open_projects: Optional[str] = None,
        session_key: Optional[str] = None,
        turn_parts_out: Optional[List[str]] = None,
        template_out: Optional[List[str]] = None,
    ) -> str:
        """
        Build complete system prompt string for the given agent type.

        `open_projects`: the pre-rendered board of the owner's open projects (PROJECT_INBOX_RFC §4.9), placed after the
        cache marker next to the reminders; None = no block.
        `session_key`: the orchestrator's key for this attempt (SYSTEM_TURN_FINGERPRINT_RFC §4.2); None = no
        `session_key` block.
        `turn_parts_out`: a project request's empty list (PROJECT_CHANNELS_RFC §5.3); the per-turn parts (reminders,
        date, query-specific context, blueprint tail) are appended to it instead of the prompt. None: unchanged.
        `template_out`: a project request's empty list (decisions/project_prefix_frozen_per_generation.md); the static
        template the prompt was built from (the prompt tokens' text: no fact, directive, location, skill or extra
        block) is appended to it, from the assembly's own cache. None: nothing appended.

        Returns:
            Fully formatted system prompt string.
        """

    @abstractmethod
    def merge_enriched_context_with_biographical(
        self,
        enriched_context: Optional[Dict[str, Any]],
        cached_biographical: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Merge router enriched facts with cached biographical facts."""

    @abstractmethod
    def invalidate_cache(self, component_key: Optional[str] = None) -> None:
        """Invalidate one or all cache entries."""

    def invalidate_agent_prompt(
        self, agent_type: str, account_id: Optional[str] = None, user_id: Optional[str] = None
    ) -> None:
        """Drop the one cached assembly of this agent / account / user key, leaving every other entry. A builder
        with nothing cached keeps this no-op."""

    @abstractmethod
    def invalidate_biographical_cache(self, user_id: str) -> None:
        """Invalidate biographical cache for a specific user."""

    @abstractmethod
    def get_cache_stats(self) -> Dict[str, Any]:
        """Return cache statistics for monitoring."""
