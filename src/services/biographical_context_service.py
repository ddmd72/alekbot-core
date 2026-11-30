"""
Biographical Context Service (Session 2026-02-16 - Priority-Based Refactored).

Direct Repository query with context_priority-based selection.
No semantic search - consolidation already classified facts.

Session: 2026-02-16 - Deliberate Fact Management Integration
RFC: docs/10_rfcs/DELIBERATE_FACT_MANAGEMENT_RFC.md

Architecture:
- PORTS: FactRepository (direct query)
- NO SearchEnrichmentService (biographical cache is stable, not dynamic)
- Priority-based selection: CRITICAL → HIGH → MEDIUM → LOW
- CRITICAL facts always included (over limit if necessary)
"""

from typing import TYPE_CHECKING, List, Dict, Optional

from ..ports.biographical_cache_port import BiographicalCacheRefresher
from ..ports.repository import FactRepository
from ..domain.fact_lifecycle import is_directive
from ..domain.settings import SearchConfig
from ..utils.logger import logger
from ..domain.account_log_id import short_account_id

if TYPE_CHECKING:
    from .configuration_service import ConfigurationService


class BiographicalContextService(BiographicalCacheRefresher):
    """
    Biographical context cache refresh via priority-based direct query.
    
    Refactored (2026-02-16 - Deliberate Fact Management Integration):
    - NO SearchEnrichmentService (biographical cache is stable, not dynamic)
    - Direct Repository query: get_active_facts(account_id)
    - Filter SUPERSEDED facts
    - Group by context_priority: CRITICAL → HIGH → MEDIUM → LOW
    - CRITICAL facts always included (over limit if necessary)
    
    Philosophy:
    - Consolidation already classified facts with context_priority
    - No semantic search needed - facts are already curated
    - Simple, predictable, fast
    
    Original complexity: ~150 lines (search-based)
    Current complexity: ~100 lines (priority-based, 33% simpler)
    """

    def __init__(
        self,
        repository: FactRepository,
        config_service: "Optional[ConfigurationService]" = None,
    ):
        """
        Args:
            repository: Fact repository for fetching facts (DI)
            config_service: resolves the account's limits (`effective_for_account`: ACCOUNT → SYSTEM → built-in);
                None: the code's built-in limits
        """
        self._repo = repository
        self._config_service = config_service

        logger.debug("📚 [BiographicalContext] Initialized with priority-based selection")

    async def refresh_cache(
        self,
        owner_id: str,
        facts_limit: Optional[int] = None,
        principles_limit: Optional[int] = None,
    ) -> None:
        """Select the account's context (refresh_context) and save it as its cache (BiographicalCacheRefresher)."""
        try:
            context = await self.refresh_context(owner_id, facts_limit=facts_limit, principles_limit=principles_limit)
            await self._repo.save_biographical_context_cache(owner_id, context)
            logger.info(
                f"✅ [BiographicalContext] Cached {len(context['facts'])} facts + "
                f"{len(context['principles'])} principles for {owner_id[:8]}"
            )
        except Exception as e:
            logger.error(
                f"❌ [BiographicalContext] Failed to refresh biographical cache for {owner_id[:8]}: {e}",
                exc_info=True,
            )

    async def refresh_context(
        self,
        account_id: str,
        facts_limit: Optional[int] = None,
        principles_limit: Optional[int] = None,
    ) -> Dict[str, List[Dict]]:
        """
        Refresh biographical context using priority-based direct query.
        
        Session 2026-02-16: Priority-based selection (no semantic search).
        
        Process:
        1. Resolve the account's limits via ConfigurationService (ACCOUNT → SYSTEM → built-in)
        2. Get ALL CURRENT facts from Repository (direct query)
        3. Filter out SUPERSEDED facts
        4. Group by context_priority (CRITICAL/HIGH/MEDIUM/LOW)
        5. Build lists: ALL CRITICAL + HIGH until limit + MEDIUM until limit + LOW if space
        6. Separate into facts vs principles
        
        Args:
            account_id: Account ID to refresh cache for
            facts_limit: Explicit facts limit; wins over the resolved one (None = resolve)
            principles_limit: Explicit principles limit; wins over the resolved one (None = resolve)
            
        Returns:
            Dict with keys:
                - "facts": List of biographical fact dicts (priority-sorted)
                - "principles": List of principle dicts (priority-sorted)
        """
        # ========================================================================
        # STEP 1: Resolve the account's limits (ACCOUNT → SYSTEM → built-in; a failed read resolves the SYSTEM
        # level over the built-in inside effective_for_account)
        # ========================================================================
        if self._config_service is not None:
            effective = await self._config_service.effective_for_account(account_id)
            resolved_facts_limit = effective.biographical_cache_limit
            resolved_principles_limit = effective.principles_cache_limit
        else:
            search_config = SearchConfig()
            resolved_facts_limit = search_config.DEFAULT_BIOGRAPHICAL_CACHE_LIMIT
            resolved_principles_limit = search_config.DEFAULT_PRINCIPLES_CACHE_LIMIT

        # Explicit limits (a caller that passes its own) win.
        if facts_limit is None:
            facts_limit = resolved_facts_limit
        if principles_limit is None:
            principles_limit = resolved_principles_limit
        
        logger.info(
            f"🔄 [BiographicalContext] Refreshing cache for account {short_account_id(account_id)}... "
            f"facts_limit={facts_limit}, principles_limit={principles_limit}"
        )
        
        # ========================================================================
        # STEP 2: Fetch facts — the identity block first (profile `user_identity == true`,
        # FACT_PROFILE_RFC §6 row 1), fill from all non-directive facts if needed.
        # Uses context_priority_rank for efficient ORDER BY in Firestore (no Python sort).
        # ========================================================================
        identity_facts = await self._repo.get_active_facts_ordered(
            account_id, identity_only=True, limit=facts_limit
        )

        # Standing directives: fetched separately, NEVER subject to facts_limit eviction —
        # they render as the binding standing_directives block (STANDING_DIRECTIVES_RFC).
        # The consolidator caps the rulebook itself (soft cap ~12). The read's condition is the flag
        # `is_directive` reads (FACT_PROFILE_RFC §6 row 15).
        directive_facts = await self._repo.get_active_facts_ordered(
            account_id,
            directive_only=True,
            limit=SearchConfig().DEFAULT_DIRECTIVES_CACHE_LIMIT,
        )

        current_facts = list(identity_facts)
        if len(current_facts) < facts_limit:
            remaining = facts_limit - len(current_facts)
            identity_ids = {f.id for f in current_facts}
            all_ordered = await self._repo.get_active_facts_ordered(account_id, limit=facts_limit)
            fill = [
                f for f in all_ordered
                if f.id not in identity_ids and not is_directive(f)
            ][:remaining]
            current_facts.extend(fill)
            logger.debug(
                f"📊 [BiographicalContext] Loaded {len(identity_facts)} identity + {len(fill)} fill facts"
            )
        else:
            logger.debug(
                f"📊 [BiographicalContext] Loaded {len(identity_facts)} identity facts (limit reached)"
            )

        selected_facts = current_facts

        # ========================================================================
        # STEP 3: Separate into facts vs principles + convert to dict format
        # Facts are already in priority order from Firestore — no Python sorting needed.
        # Principle = any fact with "mindset" tag (domain irrelevant).
        # ========================================================================
        biographical_facts = []
        principles_list = []

        def _to_dict(fact) -> Dict:
            return {
                "id": fact.id,
                "text": fact.text,
                "directive": fact.directive,
                # Profile fields the formatter sections and Lelik's voice filter read (None while unprofiled).
                "primary_domain": fact.primary_domain,
                "sensitivity": fact.sensitivity,
                "tags": fact.tags,
                "context_priority": fact.context_priority.value if fact.context_priority else "medium",
                "created_at": fact.created_at.isoformat() if fact.created_at else None,
            }

        for fact in selected_facts:
            fact_dict = _to_dict(fact)
            if "mindset" in fact.tags:
                if len(principles_list) < principles_limit:
                    principles_list.append(fact_dict)
            else:
                biographical_facts.append(fact_dict)

        directives_list = [_to_dict(fact) for fact in directive_facts]

        logger.info(
            f"✅ [BiographicalContext] Cache refreshed for {short_account_id(account_id)}: "
            f"{len(biographical_facts)} facts, {len(principles_list)} principles, "
            f"{len(directives_list)} directives"
        )

        return {
            "facts": biographical_facts,
            "principles": principles_list,
            "directives": directives_list,
        }
