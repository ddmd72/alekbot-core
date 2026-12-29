"""
User Agent Factory
==================

Creates per-user agent instances and registers them with the AgentCoordinator.

All shared services (LLM adapters, repositories, prompt infrastructure) are
received as ports via constructor injection from ServiceContainer — no adapter
instantiation happens here.
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Set

from .agent_services import AgentServices
from .sandbox_client_setup import docx_runner_factory, pdf_runner_factory
from .deploy_topology import DeployTopology
from .voice_mcp_setup import voice_mcp_servers
from ..adapters.claude_adapter import ClaudeAdapter
from ..adapters.mcp.mcp_client import MCPClient
from ..adapters.mcp.mcp_maps_adapter import MCPMapsAdapter
from .consolidation_model_setup import consolidation_context as build_consolidation_context
from ..domain.config_resolution import EffectiveConfig
from ..domain.agent import AgentConfig
from ..domain.exceptions import UnsupportedProviderError
from ..domain.language import LanguageCode
from ..domain.project_fold_request import FoldAnswerCheck
from ..domain.user import UserProfile
from ..domain.voice_provider_profile import (
    DEFAULT_VOICE_PROVIDER,
    VOICE_PROVIDER_PROFILES,
    VoiceProviderProfile,
    resolve_voice_profile,
)
from ..ports.alert_sink import AlertSinkPort
from ..ports.quota_service import QuotaService
from ..domain.consolidation import consolidation_agent_id
from ..domain.consolidation_pass_stats import stats_alerts_enabled
from ..ports.user_repository import UserRepository
from ..ports.video_duration_port import VideoDurationPort
from ..ports.fact_search_port import FactSearchPort
from ..ports.session_store import SessionStore
from ..services.prompt_builder import UserPromptBuilder
from ..services.search_enrichment_service import SearchEnrichmentService
from ..services.lelik_persona_service import LelikPersonaService
from ..services.provider_registry import ProviderRegistry
from ..ports.llm_port import AgentExecutionContext
from ..infrastructure.agent_config import (
    MEMORY_SEARCH as MEMORY_SEARCH_CFG,
    WEB_SEARCH as WEB_SEARCH_CFG,
    EMAIL_SEARCH as EMAIL_SEARCH_CFG,
    CONSOLIDATION as CONSOLIDATION_CFG,
    MAPS_SEARCH as MAPS_SEARCH_CFG,
    COMPUTE as COMPUTE_CFG,
    DEEP_RESEARCH as DEEP_RESEARCH_CFG,
    CLAUDE_DEEP_RESEARCH_RUNNER as CLAUDE_DEEP_RESEARCH_RUNNER_CFG,
    NOTES as NOTES_CFG,
    TASKS as TASKS_CFG,
    DOC_PLANNER as DOC_PLANNER_CFG,
    DOC_GENERATOR as DOC_GENERATOR_CFG,
    PDF_GENERATOR as PDF_GENERATOR_CFG,
    HTML_PAGE_GENERATOR as HTML_PAGE_GENERATOR_CFG,
    DOMAIN_RESEARCHER as DOMAIN_RESEARCHER_CFG,
    WEB_SEARCH_LIGHT as WEB_SEARCH_LIGHT_CFG,
    IMAGE_GENERATION as IMAGE_GENERATION_CFG,
    VIDEO_GENERATION as VIDEO_GENERATION_CFG,
    EXTERNAL_TASKS as EXTERNAL_TASKS_CFG,
    PROJECTS as PROJECTS_CFG,
)
from ..agents.agent_runtime import AgentRuntime
from ..agents.core.quick_response_agent import create_quick_response_agent
from ..agents.core.smart_response_agent import create_smart_response_agent
from ..agents.coaching_plan_checker_agent import CoachingPlanCheckerAgent, ReadAnswer, create_coaching_plan_checker_agent
from ..agents.coaching_call_reader_agent import CallReading, CoachingCallReaderAgent, create_coaching_call_reader_agent
from ..agents.coaching_talk_reader_agent import CoachingTalkReaderAgent, create_coaching_talk_reader_agent
from ..agents.project_fold_agent import ProjectFoldAgent, create_project_fold_agent
from ..agents.project_keepalive_agent import ProjectKeepaliveAgent, create_project_keepalive_agent
from ..infrastructure.task_execution_resolver import TaskExecutionResolver
from ..services.history_summary_service import HistorySummaryService
from ..agents.core.router_agent import create_router_agent
from ..agents.fact_query_slots_agent import FactQuerySlotsAgent
from .fact_query_slots_setup import build_search_slots_agent, search_slots_model
from .lelik_manner_setup import lelik_manner_follows
from .playbook_pilot_setup import user_playbook_pilot
from ..agents.memory_search_agent import FactsMemoryAgent
from ..agents.web_search_agent import WebSearchAgent
from ..agents.web_search_light_agent import WebSearchLightAgent
from ..agents.email_search_agent import EmailSearchAgent
from ..agents.consolidation_agent import ConsolidationAgent
from ..agents.maps_search_agent import MapsSearchAgent
from ..agents.compute_agent import ComputeAgent
from ..agents.deep_research_agent import DeepResearchAgent
from ..agents.claude_deep_research_runner_agent import ClaudeDeepResearchRunnerAgent
from ..agents.tasks_agent import TasksAgent
from ..agents.notes_agent import NotesAgent
from ..agents.doc_planner_agent import DocPlannerAgent
from ..agents.doc_generator_agent import DocGeneratorAgent
from ..agents.pdf_generator_agent import PdfGeneratorAgent
from ..agents.html_page_generator_agent import HtmlPageGeneratorAgent
from ..agents.help_agent import HelpAgent
from ..agents.file_management_agent import FileManagementAgent
from ..agents.drive_agent import DriveAgent
from ..agents.external_task_agent import ExternalTaskAgent
from ..agents.projects_agent import ProjectsAgent
from ..infrastructure.agent_manifest import EXTERNAL_TASKS, PROJECTS
from ..infrastructure.drive_operations import DriveOperations
from .drive_specialist_build import build_drive_specialist
from ..agents.domain_researcher_agent import DomainResearcherAgent
from ..agents.image_generation_agent import ImageGenerationAgent
from ..agents.video_generation_agent import VideoGenerationAgent
from ..agents.lelik_agent import LelikAgent
from ..agents.alek_gateway_agent import ASK_ALEK_TIMEOUT_MS, AlekGatewayAgent
from ..adapters.unsplash_adapter import UnsplashAdapter
from ..adapters.twilio_telephony_adapter import TwilioTelephonyAdapter
from ..ports.task_queue import TaskQueue
from ..ports.email_memory_batches import EmailMemoryBatches
from ..ports.agent_factory_port import AgentFactoryPort
from ..ports.long_turn_registry import LongTurnRegistry
from ..utils.logger import logger
from ..domain.account_log_id import short_account_id

if TYPE_CHECKING:
    from ..infrastructure.agent_coordinator import AgentCoordinator
    from ..services.localization_service import LocalizationService
    from ..services.project_session_service import ProjectSessionService
    from ..ports.language_service_port import LanguageServicePort


# A build overtaken by an eviction is redone this many times at most; the last one is kept (a reset storm must not leave
# the user without agents) and a later reset or the TTL sweep replaces it. A lazy build that finds its entry evicted
# rebuilds the entry as many times before it gives up.
_MAX_BUILD_ATTEMPTS = 3

# The cache entry keys of its two clocks (`UserAgentFactory._build_stamped`): when its build started (the maximum age
# counts from it) and when it was last used (the idle TTL counts from it).
_BUILT_AT = "built_at"
_LAST_USED = "last_used"


def _voice_profile_for(user_id: str, settings: EffectiveConfig) -> VoiceProviderProfile:
    """The profile of the user's resolved voice provider (USER → ACCOUNT → SYSTEM → built-in)."""
    provider = settings.voice_provider
    if provider and provider not in VOICE_PROVIDER_PROFILES:
        # A stale value must not fail the user's calls; the default takes over.
        logger.error(f"[UserAgentFactory] Unknown voice_provider {provider!r} for user "
                     f"{user_id}, using {DEFAULT_VOICE_PROVIDER}")
    return resolve_voice_profile(provider)


def _lelik_xai_native_search() -> bool:
    """The LELIK_XAI_NATIVE_SEARCH switch, an optional knob read here with os.getenv (not load_settings).
    "on": xAI calls get xAI's own web_search/x_search in place of the delegated search_web_light.
    Anything else, or unset: off, the delegated search only."""
    return os.getenv("LELIK_XAI_NATIVE_SEARCH", "").strip().lower() == "on"


@dataclass
class _UserContext:
    """Per-user shared context cached for lazy agent creation."""
    user_profile: UserProfile
    prompt_builder: UserPromptBuilder
    # The user's resolved configuration of this snapshot (EffectiveConfig): every lazy agent's model settings.
    model_settings: EffectiveConfig
    history_summary_service: Optional[HistorySummaryService] = None
    # The user's one DriveOperations (DRIVE_SPECIALIST_RFC §5.5): FileManagement and the drive specialist share its
    # per-user mutation lock, shielded tasks and late-failure notices. Built on first use by _drive_operations().
    drive_operations: Optional[DriveOperations] = None


class UserAgentFactory(AgentFactoryPort):
    """
    Factory for per-user agent instances.

    Creates and caches agents per user to ensure isolation while reusing
    instances within a worker process. All shared services are injected
    via constructor — this class owns only per-user lifecycle logic.
    """

    # The clock that ages a cache entry; a test replaces it on the instance.
    _clock: Callable[[], float] = staticmethod(time.time)
    # The absolute maximum age of a cache entry, counted from the start of its build (the profile read) and never
    # refreshed by use: an older entry is rebuilt on its next use, so an edit made outside the administration area (a
    # console write, a script) reaches an active user within this age. It never tears down an entry in use: only the
    # idle TTL (`_cache_ttl`) sweeps. The value is the idle TTL's (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S6, no tuning).
    _max_age: float = 3600

    def __init__(
        self,
        *,
        config: dict,
        deploy_topology: DeployTopology,
        coordinator: AgentCoordinator,
        user_repo: UserRepository,
        services: AgentServices,
        fact_search: FactSearchPort,
        notification_service: Optional[object] = None,
        job_registry: Optional[ProviderRegistry] = None,
        image_registry: Optional[ProviderRegistry] = None,
        video_registry: Optional[ProviderRegistry] = None,
        task_queue: Optional[TaskQueue] = None,
        anthropic_client: Optional[object] = None,
        quota_service: Optional[QuotaService] = None,
        long_turn_registry: Optional[LongTurnRegistry] = None,
        localization: Optional["LocalizationService"] = None,
        language_service: Optional["LanguageServicePort"] = None,
        alert_sink: Optional[AlertSinkPort] = None,
        video_duration: Optional[VideoDurationPort] = None,
    ) -> None:
        # Resolved once: the sandbox runner (or the degraded one when SANDBOX_RENDER_URL is empty) is built once and shared by all users.
        self._docx_runner_factory = docx_runner_factory()
        self._pdf_runner_factory = pdf_runner_factory()
        self.config = config
        self.deploy_topology = deploy_topology
        self.coordinator = coordinator
        self.user_repo = user_repo
        self.session_store = services.session_store
        self.history_reader = services.history_reader or services.session_store
        self.project_prompts = services.project_prompts
        self.project_texts = services.project_texts
        self.project_awaiting_answers = services.project_awaiting_answers
        self.project_run_hooks = services.project_run_hooks
        self.project_management = services.project_management
        self.project_structure = services.project_structure
        self.playbook_pilot = services.playbook_pilot   # the project pilot's shared engine; None: off
        self.embedding_service = services.embedding_service
        self.fact_search = fact_search
        self.repository = services.repository
        self.config_service = services.config_service
        self.biographical_context_service = services.biographical_context_service
        self.context_builder = services.context_builder
        self.assembly_service = services.assembly_service
        self.fact_management_adapter_factory = services.fact_management_adapter_factory
        self.email_search_service = services.email_search_service
        self.email_card_search = services.email_card_search
        self.indexed_email_repo = services.indexed_email_repo
        self.confirmed_people = services.confirmed_people
        self.tasks_provider = services.tasks_provider
        self.task_indexing = services.task_indexing
        self.notes_provider = services.notes_provider
        self.recurrence = services.recurrence
        self.notification_service = notification_service
        self.job_registry: Optional[ProviderRegistry] = job_registry
        self.image_registry: Optional[ProviderRegistry] = image_registry
        self.video_registry: Optional[ProviderRegistry] = video_registry
        self.task_queue = task_queue
        self.anthropic_client = anthropic_client
        self.file_conversion_service = services.file_conversion_service
        self.file_storage = services.file_storage
        self.prompt_content_store = services.prompt_content_store
        self.quota_service = quota_service
        self.project_spend = services.project_spend
        self.skill_service = services.skill_service
        self.memory_fact_service = services.memory_fact_service
        self.workspace_service = services.workspace_service
        self.external_tasks = services.external_tasks
        self.drive_note_service = services.drive_note_service
        self.drive_notes_enabled = services.drive_notes_enabled
        self.long_turn_registry = long_turn_registry
        self.user_drive_service = services.user_drive_service
        self.drive_search_service = services.drive_search_service
        self.alert_sink = alert_sink
        self.lifecycle_counters = services.lifecycle_counters
        self.video_duration = video_duration
        self.localization = localization
        self.language_service = language_service

        unsplash_key = os.getenv("UNSPLASH_ACCESS_KEY")
        self._image_search = UnsplashAdapter(unsplash_key) if unsplash_key else None

        # Voice companion (RFC VOICE_COMPANION_RFC.md §4.13) — Twilio credentials are
        # optional at this layer (Slice 1, dev-only): a deployment without them simply
        # never builds a LelikAgent (_build_lelik returns None), same guard shape as
        # self._image_search above.
        twilio_sid = self.config.get("TWILIO_ACCOUNT_SID")
        twilio_token = self.config.get("TWILIO_AUTH_TOKEN")
        self._telephony = (
            TwilioTelephonyAdapter(twilio_sid, twilio_token) if twilio_sid and twilio_token else None
        )

        self._cache: Dict[str, Dict[str, object]] = {}
        # The idle TTL: an entry unused this long is swept (refreshed on every use); the maximum age is `_max_age`.
        self._cache_ttl = 3600
        self._creation_locks: Dict[str, asyncio.Lock] = {}  # Per-user locks
        # Per-user eviction counter. `_evict_user` runs without the per-user lock (a reset, the TTL sweep), so a build in
        # progress under the lock cannot see an eviction through the entry (it has not written one yet): the build
        # compares the counter before and after and drops a build an eviction overtook.
        self._generations: Dict[str, int] = {}
        self._sweep_task: Optional[asyncio.Task] = None
        self._warmups: Set["asyncio.Task[None]"] = set()  # strong refs: a bare task can be collected mid-run

    # ------------------------------------------------------------------
    # ARCHITECTURE FIX: Law of Demeter facade
    # Previously ConversationHandler accessed self.agent_factory.assembly_service.invalidate_cache()
    # — two levels deep + hasattr() guard. Now callers use this single method.
    # ------------------------------------------------------------------
    def invalidate_prompt_cache(self) -> None:
        """Invalidate prompt assembly caches. Facade hiding assembly_service internals."""
        if self.assembly_service and hasattr(self.assembly_service, "invalidate_cache"):
            self.assembly_service.invalidate_cache()

    def invalidate_user_prompt_cache(self, user_id: str) -> None:
        """Drop the user's assembled prompt templates (every agent type); other users' stay. Facade like
        invalidate_prompt_cache."""
        if self.assembly_service and hasattr(self.assembly_service, "invalidate_user"):
            self.assembly_service.invalidate_user(user_id)

    def invalidate_user_cache(self, user_id: str) -> None:
        """Drop a user's cached profile + agents, forcing a fresh Firestore read next request.

        Unregisters the agents too: the coordinator routes by agent_id, so an agent left
        registered keeps serving with the old config snapshot while its replacement is refused
        registration ("already registered") — which made `$admin_cache_reset` a no-op until restart.
        """
        self._evict_user(user_id)

    # Eagerly-built agents a cache entry holds; lazy ones are tracked in "_lazy_agent_ids".
    _EAGER_AGENT_KEYS = (
        "router_agent", "quick_agent", "smart_agent", "memory_agent", "web_agent",
        "email_search_agent", "maps_agent", "compute_agent", "tasks_agent", "notes_agent",
        "consolidation_agent", "help_agent",
    )

    def _evict_user(self, user_id: str) -> bool:
        """Remove a user's cache entry and unregister every agent it built (eager and lazy).
        THE single eviction path — used by the TTL sweep and by invalidate_user_cache.

        Bumps the user's generation even when there is no entry: a build in progress has not written its entry yet,
        and the bump is how `ensure_agents_for_user` learns that the profile it read was reset."""
        self._bump_generation(user_id)
        entry = self._cache.pop(user_id, None)
        if entry is None:
            return False
        for key in self._EAGER_AGENT_KEYS:
            agent = entry.get(key)
            if agent is not None and hasattr(agent, "agent_id"):
                self.coordinator.unregister_agent(agent.agent_id)
        for agent_id in entry.get("_lazy_agent_ids", []):
            self.coordinator.unregister_agent(agent_id)
        return True

    def _generation(self, user_id: str) -> int:
        return self._generations.get(user_id, 0)

    def _bump_generation(self, user_id: str) -> None:
        self._generations[user_id] = self._generations.get(user_id, 0) + 1

    async def ensure_agents_for_user(self, user_id: str) -> Dict[str, object]:
        # Fast path: check cache without acquiring a lock
        cached = self._cache.get(user_id)
        if cached and self._is_fresh(cached):
            cached[_LAST_USED] = self._clock()
            return cached

        # Slow path: per-user lock prevents duplicate agent creation on concurrent requests
        lock = self._creation_locks.setdefault(user_id, asyncio.Lock())
        async with lock:
            # Re-check: another coroutine may have populated the cache while we waited
            cached = self._cache.get(user_id)
            if cached and self._is_fresh(cached):
                cached[_LAST_USED] = self._clock()
                return cached
            # An entry can be expired but not yet swept (the sweep lags between requests).
            # Rebuilding without evicting it leaves the stale agents registered, so every new
            # registration is refused ("already registered") and the coordinator keeps routing
            # to the old config snapshot.
            self._evict_user(user_id)
            return await self._build_unless_overtaken(user_id)

    async def _build_unless_overtaken(self, user_id: str) -> Dict[str, object]:
        """Build the user's agents and keep the build only if no eviction ran while it awaited. Called under the
        per-user lock. An eviction during the build (`$admin_cache_reset`) found no entry to drop, so without this
        check the build would cache and keep routing to the profile read before the reset."""
        for _ in range(_MAX_BUILD_ATTEMPTS - 1):
            generation = self._generation(user_id)
            cached = await self._build_stamped(user_id)
            if self._generation(user_id) == generation:
                return cached
            logger.info("[UserAgentFactory] user %s was evicted during the build; rebuilding", user_id[:8])
            self._evict_user(user_id)
        generation = self._generation(user_id)
        cached = await self._build_stamped(user_id)
        if self._generation(user_id) != generation:
            logger.warning(
                "[UserAgentFactory] user %s was evicted during each of %d builds; keeping the last one",
                user_id[:8], _MAX_BUILD_ATTEMPTS,
            )
        return cached

    async def _build_stamped(self, user_id: str) -> Dict[str, object]:
        """One build, its entry stamped with the time the build started (its age counts from the profile read, so a
        slow build does not extend the life of what it read) and used now."""
        started = self._clock()
        cached = await self._create_and_cache_agents(user_id)
        cached[_BUILT_AT] = started
        cached[_LAST_USED] = self._clock()
        return cached

    def _is_idle(self, entry: Dict[str, object]) -> bool:
        """Whether the entry has gone unused for the idle TTL (or carries no use stamp)."""
        last_used = entry.get(_LAST_USED)
        return not isinstance(last_used, (int, float)) or self._clock() - last_used >= self._cache_ttl

    def _is_fresh(self, entry: Dict[str, object]) -> bool:
        """Whether a use may take the entry as it is: younger than the maximum age and not idle (an idle entry the
        sweep has not reached yet is expired all the same). An entry without a build stamp is never fresh."""
        built_at = entry.get(_BUILT_AT)
        return (isinstance(built_at, (int, float)) and self._clock() - built_at < self._max_age
                and not self._is_idle(entry))

    async def _create_and_cache_agents(self, user_id: str) -> Dict[str, object]:
        """Create all agents for a user and store them in the cache. Called under per-user lock."""
        user_profile = await self._load_user_profile(user_id)

        # Ensure repository is initialized (pre-computes bio query vector once)
        await self.repository.initialize()

        prompt_builder = UserPromptBuilder(
            repo=self.repository,
            user_id=user_id,
            config=user_profile.config,
            assembly_service=self.assembly_service,
        )
        await prompt_builder.preload_components()

        # The user's configuration, resolved once per agent build (USER → ACCOUNT → SYSTEM → built-in; RFC §4.4): the
        # models group and the memory and context limits (the biographical ones ACCOUNT-level: the consolidator passes
        # the same values every other cache rebuild resolves).
        effective = await self.config_service.effective_for(user_id)
        router_context = self.context_builder.build("router", effective)
        quick_context = self.context_builder.build("quick", effective)
        smart_context = self.context_builder.build("smart", effective)
        consolidation_context = build_consolidation_context(self.context_builder, effective)
        self._validate_anthropic_key(quick_context, user_profile.user_id)
        self._validate_anthropic_key(smart_context, user_profile.user_id)
        postprocessing_context = self.context_builder.build("postprocessing", effective)
        history_summary_service = HistorySummaryService(
            llm_port=postprocessing_context.provider,
            model_name=postprocessing_context.model_name,
        )

        semantic_limit = effective.semantic_search_limit
        subject_confidence = effective.memory_search_subject_confidence   # the memory search ranking's depth
        facts_limit = effective.biographical_cache_limit
        principles_limit = effective.principles_cache_limit
        history_recent_full_turns = effective.history_recent_full_turns
        chat_history_window = effective.chat_history_window   # SYSTEM-only; None = the whole session

        logger.info(
            f"🔍 [UserAgentFactory] Creating agents for user {user_id[:8]}... "
            f"semantic_limit={semantic_limit}, subject_confidence={subject_confidence}, facts_limit={facts_limit}, "
            f"principles_limit={principles_limit}, "
            f"history_recent_full_turns={history_recent_full_turns}, "
            f"chat_history_window={chat_history_window or 'session'}"
        )

        from ..domain.settings import SearchConfig
        search_config = SearchConfig()

        search_enrichment_service = SearchEnrichmentService(
            repository=self.repository,
            embedding_service=self.embedding_service,
            keyword_limit=search_config.DEFAULT_KEYWORD_LIMIT,
            phrase_one_limit=search_config.DEFAULT_PHRASE_ONE_LIMIT,
            phrase_two_limit=search_config.DEFAULT_PHRASE_TWO_LIMIT,
            total_limit=semantic_limit,
        )

        user_timezone = user_profile.config.timezone

        quick_agent = create_quick_response_agent(
            execution_context=quick_context,
            session_store=self.history_reader,
            prompt_builder=prompt_builder,
            repository=self.repository,
            embedding_service=self.embedding_service,
            coordinator=self.coordinator,
            user_id=user_id,
            model_name=quick_context.model_name,
            history_recent_full_turns=history_recent_full_turns,
            chat_history_window=chat_history_window,
            history_summary_service=history_summary_service,
            user_timezone=user_timezone,
        )

        smart_agent = create_smart_response_agent(
            execution_context=smart_context,
            session_store=self.history_reader,
            prompt_builder=prompt_builder,
            resolver=TaskExecutionResolver(self.context_builder),
            user_config=effective,
            repository=self.repository,
            embedding_service=self.embedding_service,
            coordinator=self.coordinator,
            user_id=user_id,
            model_name=smart_context.model_name,
            history_recent_full_turns=history_recent_full_turns,
            chat_history_window=chat_history_window,
            history_summary_service=history_summary_service,
            user_timezone=user_timezone,
            thinking_effort=effective.agent_thinking("smart"),
            skill_service=self.skill_service,
            memory_fact_service=self.memory_fact_service,
            workspace_service=self.workspace_service,
            long_turn_registry=self.long_turn_registry, external_tasks_enabled=effective.external_tasks_enabled,
            project_prompts=self.project_prompts, project_texts=self.project_texts, project_management=self.project_management,
            project_awaiting_answers=self.project_awaiting_answers, project_run_hooks=self.project_run_hooks,
            playbook_pilot=user_playbook_pilot(
                self.playbook_pilot, self.context_builder, effective, prompt_builder, user_id,
                AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                             quota_service=self.quota_service, project_spend=self.project_spend)),
        )

        notes_agent = None
        if self.notes_provider and self.recurrence:
            notes_context = self.context_builder.build("notes", effective)
            notes_agent = NotesAgent(
                config=AgentConfig(
                    agent_id=f"notes_agent_{user_id}",
                    agent_type="notes",
                    timeout_ms=NOTES_CFG.timeout_ms,
                    capabilities=["note_management"],
                ),
                execution_context=notes_context,
                notes_port=self.notes_provider,
                recurrence=self.recurrence,
                prompt_builder=prompt_builder,
                user_timezone=user_profile.config.timezone,
                workspace_enabled=self.workspace_service is not None,
            )

        router_slots_agent = FactQuerySlotsAgent(
            AgentConfig(agent_id=f"fact_query_slots_router_{user_id}", agent_type="fact_query_slots"),
            execution_context=router_context,
            prompt_builder=prompt_builder,
            user_timezone=user_profile.config.timezone,
        )
        router_agent = create_router_agent(
            execution_context=router_context,
            coordinator=self.coordinator,
            quick_agent_id=quick_agent.agent_id,
            smart_agent_id=smart_agent.agent_id,
            user_id=user_id,
            session_store=self.history_reader,
            repository=self.repository,
            embedding_service=self.embedding_service,
            fact_search=self.fact_search,
            slots=router_slots_agent,
            user_location=user_profile.config.location or "",
            prompt_builder=prompt_builder,
            notes_port=self.notes_provider,
            prefetch_limit=semantic_limit,
            subject_confidence=subject_confidence,
        )

        account_id = user_profile.account_id

        slots_agent = build_search_slots_agent(
            context_builder=self.context_builder, user_config=user_profile.config, model_settings=effective,
            prompt_builder=prompt_builder, user_id=user_id, model=search_slots_model(os.getenv("FACT_QUERY_SLOTS_MODEL")),
        )
        memory_agent = FactsMemoryAgent(
            config=AgentConfig(
                agent_id=f"facts_memory_agent_{user_id}",
                agent_type="facts_memory",
                timeout_ms=MEMORY_SEARCH_CFG.timeout_ms,
                capabilities=["personal_data_retrieval", "fact_search"],
            ),
            fact_search=self.fact_search,
            slots=slots_agent,
            account_id=account_id,
            user_id=user_id,
            user_location=user_profile.config.location or "",
            subject_confidence=subject_confidence,
        )

        web_search_context = self.context_builder.build("web_search", effective)
        web_agent = WebSearchAgent(
            config=AgentConfig(
                agent_id=f"web_search_agent_{user_id}",
                agent_type="web_search",
                timeout_ms=WEB_SEARCH_CFG.timeout_ms,
                capabilities=["web_search", "current_events"],
            ),
            execution_context=web_search_context,
            prompt_builder=prompt_builder,
            user_id=user_id,
        )

        email_search_context = self.context_builder.build("email_search", effective)
        email_search_agent = EmailSearchAgent(
            config=AgentConfig(
                agent_id=f"email_search_agent_{user_id}",
                agent_type="email_search",
                timeout_ms=EMAIL_SEARCH_CFG.timeout_ms,
                capabilities=["email_search", "email_retrieval"],
            ),
            execution_context=email_search_context,
            prompt_builder=prompt_builder,
            email_search_service=self.email_search_service,
            user_id=user_id,
            file_conversion=self.file_conversion_service,
            user_timezone=user_profile.config.timezone,
            card_search=self.email_card_search,
        )

        maps_search_context = self.context_builder.build("maps_search", effective)
        mcp_client = MCPClient(
            base_url="https://mapstools.googleapis.com/mcp",
            api_key=self.config.get("GOOGLE_SEARCH_API_KEY", ""),
        )
        maps_agent = MapsSearchAgent(
            config=AgentConfig(
                agent_id=f"maps_search_agent_{user_id}",
                agent_type="maps_search",
                timeout_ms=MAPS_SEARCH_CFG.timeout_ms,
                capabilities=["location_search", "place_search", "routing", "weather"],
            ),
            execution_context=maps_search_context,
            maps_port=MCPMapsAdapter(mcp_client),
            prompt_builder=prompt_builder,
            account_id=account_id,
            user_id=user_id,
        )

        compute_context = self.context_builder.build("compute", effective)
        compute_agent = ComputeAgent(
            config=AgentConfig(
                agent_id=f"compute_agent_{user_id}",
                agent_type="compute",
                timeout_ms=COMPUTE_CFG.timeout_ms,
                capabilities=["computation", "math", "finance"],
            ),
            execution_context=compute_context,
            prompt_builder=prompt_builder,
            user_id=user_id,
        )

        tasks_agent = None
        if self.tasks_provider and self.task_indexing:
            tasks_context = self.context_builder.build("tasks", effective)
            tasks_agent = TasksAgent(
                config=AgentConfig(
                    agent_id=f"tasks_agent_{user_id}",
                    agent_type="tasks",
                    timeout_ms=TASKS_CFG.timeout_ms,
                    capabilities=["task_management"],
                ),
                execution_context=tasks_context,
                prompt_builder=prompt_builder,
                tasks_provider=self.tasks_provider,
                task_indexing=self.task_indexing,
                user_id=user_id,
                user_timezone=user_profile.config.timezone,
            )

        fact_management_adapter = self.fact_management_adapter_factory(search_enrichment_service)

        consolidation_agent = ConsolidationAgent(
            config=AgentConfig(
                agent_id=consolidation_agent_id(user_id),
                agent_type="consolidation",
                timeout_ms=CONSOLIDATION_CFG.timeout_ms,
                capabilities=["fact_consolidation", "synthesis", "deduplication"],
            ),
            execution_context=consolidation_context,
            repository=self.repository,
            embedding_service=self.embedding_service,
            fact_management_port=fact_management_adapter,
            fact_updates=fact_management_adapter,  # the adapter is both ports
            bio_cache=self.biographical_context_service,
            prompt_builder=prompt_builder,
            facts_limit=facts_limit, principles_limit=principles_limit,
            indexed_email_repo=self.indexed_email_repo,
            # Stage 3 reads mail with its card; a repository without those reads skips email triage
            email_memory_batches=(
                self.indexed_email_repo if isinstance(self.indexed_email_repo, EmailMemoryBatches) else None
            ),
            confirmed_people=self.confirmed_people,
            alert_sink=self.alert_sink,
            lifecycle_counters=self.lifecycle_counters,
            # TEMPORARY knob (Sonnet 5.5 stall monitoring, 2026-10-20): optional, so os.getenv,
            # not load_settings(); default on. Remove once consolidation's model is settled.
            stats_alerts=stats_alerts_enabled(os.getenv("CONSOLIDATION_STATS_ALERTS", "1")),
        )

        help_agent = HelpAgent(
            config=AgentConfig(
                agent_id=f"help_agent_{user_id}",
                agent_type="help",
                timeout_ms=5_000,
                capabilities=["system_help"],
            ),
            guide_page_url=self.deploy_topology.cabinet_guide_url,
        )

        agents_to_register = [
            router_agent,
            quick_agent,
            smart_agent,
            memory_agent,
            web_agent,
            email_search_agent,
            maps_agent,
            compute_agent,
            consolidation_agent,
            help_agent,
        ]
        if notes_agent:
            agents_to_register.append(notes_agent)
        if tasks_agent:
            agents_to_register.append(tasks_agent)
        # Inject coordinator, prompt-content store and quota service into all agents so billing and
        # capture work universally. Before registration: once registered an agent is routable, and a
        # request that reaches it during the awaits below must be billed and captured.
        # Quick/Smart/Router already set self.coordinator in their constructors;
        # overwriting with the same value is harmless.
        # The query-slots agents are helpers of the router and the memory agent, never routable, so
        # they are wired here but not registered: their LLM calls are billed and recorded like any other.
        runtime = AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                               quota_service=self.quota_service, project_spend=self.project_spend)
        for agent in [*agents_to_register, router_slots_agent, slots_agent]:
            if agent is not None:
                agent.bind_runtime(runtime)
        await self._register_and_preload(agents_to_register, account_id, user_id)

        cached = {
            "_user_context": _UserContext(
                user_profile=user_profile, prompt_builder=prompt_builder, model_settings=effective,
                history_summary_service=history_summary_service,
            ),
            "_lazy_agent_ids": [],  # tracks lazy agents for eviction
            "search_enrichment": search_enrichment_service,
            "router_agent": router_agent,
            "quick_agent": quick_agent,
            "smart_agent": smart_agent,
            "memory_agent": memory_agent,
            "web_agent": web_agent,
            "email_search_agent": email_search_agent,
            "maps_agent": maps_agent,
            "compute_agent": compute_agent,
            "notes_agent": notes_agent,
            "tasks_agent": tasks_agent,
            "consolidation_agent": consolidation_agent,
            "help_agent": help_agent,
        }
        self._cache[user_id] = cached
        self._start_search_warmup(account_id)
        return cached

    async def _register_and_preload(self, agents_to_register: List[object], account_id: str, user_id: str) -> None:
        """Register the eager agents, then warm the prompt cache.

        Between registration and the cache write (the caller's) a cancel or any error would leave agents the entry does
        not list: `_evict_user` could not unregister them and the next build's registrations would be refused as
        duplicates. So on any exception exactly the agents this call registered are unregistered, then it re-raises.
        """
        registered_ids = self._register_agents(agents_to_register)
        try:
            # Preload prompt assembly cache (warm-up optimization, non-critical)
            if self.assembly_service and hasattr(self.assembly_service, "preload_cache"):
                try:
                    await asyncio.gather(*(
                        self.assembly_service.preload_cache(agent_type, account_id, user_id)
                        for agent_type in self._preload_agent_types()
                    ))
                except Exception as e:
                    logger.warning(f"Failed to preload prompt cache for user {user_id[:8]}: {e}")
        except BaseException:
            for agent_id in registered_ids:
                self.coordinator.unregister_agent(agent_id)
            raise

    def _start_search_warmup(self, account_id: str) -> None:
        """Load the account's fact-search snapshot in the background (it took 5 s on a fresh instance). Never awaited:
        this runs inside a request and the warm-up must not delay its response. Cloud Run throttles the CPU once the
        response is sent, so the load may stall until the next request; a search that needs it meanwhile waits on the
        service's own per-account lock instead of starting a second load."""
        task = asyncio.create_task(self._warm_search(account_id))
        self._warmups.add(task)
        task.add_done_callback(lambda t: self._warmup_done(t, account_id))

    async def _warm_search(self, account_id: str) -> None:
        await self.fact_search.warm(account_id)

    def _warmup_done(self, task: "asyncio.Task[None]", account_id: str) -> None:
        self._warmups.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error(f"[UserAgentFactory] search snapshot warm-up failed for account {short_account_id(account_id)}: "
                         f"{type(exc).__name__}: {exc}", exc_info=exc)

    def _preload_agent_types(self) -> List[str]:
        """The prompts warmed when a user's agents are built. The drive specialist is lazy, but Smart uses the drive
        often (DRIVE_SPECIALIST_RFC §1), so its prompt is warmed with Smart's wherever a drive path exists."""
        types = ["quick", "smart"]
        if self.notes_provider:
            types.append("notes")
        if self.file_conversion_service is not None:
            types.append("drive")
        return types

    async def _load_user_profile(self, user_id: str) -> UserProfile:
        user_profile = await self.user_repo.get_user(user_id)
        if not user_profile:
            raise ValueError(f"User {user_id} not found")
        if not user_profile.is_active:
            raise PermissionError(f"User {user_id} is not active")
        return user_profile

    def _register_agents(self, agents: List[object]) -> List[str]:
        """Register `agents`; returns the ids this call registered (a duplicate refused is not one of them)."""
        registered: List[str] = []
        for agent in agents:
            try:
                self.coordinator.register_agent(agent)
                registered.append(agent.agent_id)  # type: ignore[attr-defined]
            except ValueError:
                # Every eviction unregisters, so a duplicate means a stale instance survived
                # somewhere — and it, not this new agent, is what the coordinator will route to.
                logger.error(
                    "❌ [AgentFactory] %s already registered — the existing (possibly stale) "
                    "instance stays in service", getattr(agent, "agent_id", agent),
                )
        return registered

    # ------------------------------------------------------------------
    # Lazy agent instantiation (AgentFactoryPort implementation)
    # ------------------------------------------------------------------

    async def create_agent_on_demand(self, agent_type: str, user_id: str) -> bool:
        """
        Create a single lazy agent on first delegation.

        Looks up user's cached context, constructs the agent, registers it
        with the coordinator, and tracks it for later eviction.
        Returns True if the agent was created or already existed.
        """
        builder = self._LAZY_BUILDERS.get(agent_type)
        if builder is None:
            logger.warning(
                "[UserAgentFactory] No lazy builder for agent_type='%s'", agent_type,
            )
            return False

        lock = self._creation_locks.setdefault(user_id, asyncio.Lock())
        for _ in range(_MAX_BUILD_ATTEMPTS):
            if self._cache.get(user_id) is None:
                # Eager agents not yet created (or evicted) — caller should have called
                # ensure_agents_for_user() first. Do it now as safety net. Outside the
                # per-user lock: ensure_agents_for_user takes it, and it is not re-entrant.
                await self.ensure_agents_for_user(user_id)

            # Per-user lock prevents duplicate instantiation on concurrent delegations
            async with lock:
                # Re-read under the lock: an eviction (it takes no lock) may have dropped the entry while this call
                # waited. Building from the detached entry would register an agent that no entry tracks, so no later
                # eviction would unregister it; the entry is rebuilt on the next attempt instead.
                cached = self._cache.get(user_id)
                if cached is None:
                    continue
                ctx: _UserContext = cached["_user_context"]

                # Check if already registered in coordinator (idempotent)
                expected_id = f"{self._LAZY_AGENT_IDS[agent_type]}_{user_id}"
                if self.coordinator.get_agent(expected_id) is not None:
                    return True

                agent = builder(self, user_id, ctx)
                if agent is None:
                    return False

                agent.bind_runtime(AgentRuntime(coordinator=self.coordinator,
                                                prompt_content_store=self.prompt_content_store,
                                                quota_service=self.quota_service, project_spend=self.project_spend))
                try:
                    self.coordinator.register_agent(agent)
                except ValueError:
                    return True  # already registered by concurrent call

                cached["_lazy_agent_ids"].append(agent.agent_id)
                logger.info(
                    "🦥 [AgentFactory] Lazy-created %s for user %s",
                    agent_type, user_id[:8],
                )
                return True

        logger.warning(
            "[UserAgentFactory] user %s was evicted during each of %d attempts to build %s; not built",
            user_id[:8], _MAX_BUILD_ATTEMPTS, agent_type,
        )
        return False

    async def restore_agents_for_user(self, user_id: str) -> bool:
        """Rebuild the user's eager agents after an eviction unregistered them (AgentFactoryPort): a turn that was
        delegating when `$admin_cache_reset` or the TTL sweep evicted the user reaches a rebuilt specialist instead of
        "Unknown recipient". Raises what the build raises (the coordinator logs it)."""
        await self.ensure_agents_for_user(user_id)
        return True

    async def build_project_fold_agent(self, user_id: str, sessions: ProjectSessionService,
                                       check: Optional[FoldAnswerCheck] = None) -> ProjectFoldAgent:
        """A fold agent for the user's project fold (PROJECT_CHANNELS_RFC §5.5), for the `project_fold` worker task,
        which passes the graph's project session service (`ApplicationGraph.projects.sessions`) and the checks the
        fold's answer must pass (`check`, the task's `apply_fold` over the inputs it read). Never routed: not
        registered and not cached (one per fold), bound to the runtime so its call is billed and recorded. Built from
        the user's cached context (the profile read and the active check of `ensure_agents_for_user`), with Smart's
        resolver and the user's settings: the fold resolves its provider as Smart's project turn does. Raises when the
        user is unknown or inactive."""
        cached = await self.ensure_agents_for_user(user_id)
        ctx: _UserContext = cached["_user_context"]  # type: ignore[assignment]
        agent = create_project_fold_agent(
            user_id=user_id,
            execution_context=self.context_builder.build("smart", ctx.model_settings),
            prompt_builder=ctx.prompt_builder,
            resolver=TaskExecutionResolver(self.context_builder),
            user_config=ctx.model_settings,
            sessions=sessions,
            user_timezone=ctx.user_profile.config.timezone,
            check=check,
        )
        agent.bind_runtime(AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                                        quota_service=self.quota_service, project_spend=self.project_spend))
        return agent

    async def build_coaching_plan_checker_agent(self, user_id: str, read_answer: ReadAnswer,
                                                response_schema: Dict[str, Any]) -> CoachingPlanCheckerAgent:
        """A plan checker for one check of a coaching programme (COACHING_PLATFORM_RFC §5.3.6), for the
        `coaching_plan_check` worker task. Like the fold agent: never routed, not cached, bound to the runtime so its
        call is billed (to the account) and recorded, with Smart's resolver and the user's settings, since it runs on
        the project's execution setting. Raises when the user is unknown or inactive."""
        cached = await self.ensure_agents_for_user(user_id)
        ctx: _UserContext = cached["_user_context"]  # type: ignore[assignment]
        agent = create_coaching_plan_checker_agent(
            user_id=user_id, execution_context=self.context_builder.build("smart", ctx.model_settings),
            prompt_builder=ctx.prompt_builder, resolver=TaskExecutionResolver(self.context_builder),
            user_config=ctx.model_settings, read_answer=read_answer, response_schema=response_schema)
        agent.bind_runtime(AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                                        quota_service=self.quota_service, project_spend=self.project_spend))
        return agent

    async def build_coaching_talk_reader_agent(self, user_id: str) -> CoachingTalkReaderAgent:
        """A talk reader for one reading of a coaching sitting, for the `coaching_talk_read` worker task. Built as the
        plan checker is (`build_coaching_plan_checker_agent`): never routed, not cached, bound to the runtime, with
        Smart's resolver and the user's settings. Raises when the user is unknown or inactive."""
        cached = await self.ensure_agents_for_user(user_id)
        ctx: _UserContext = cached["_user_context"]  # type: ignore[assignment]
        agent = create_coaching_talk_reader_agent(
            user_id=user_id, execution_context=self.context_builder.build("smart", ctx.model_settings),
            prompt_builder=ctx.prompt_builder, resolver=TaskExecutionResolver(self.context_builder),
            user_config=ctx.model_settings)
        agent.bind_runtime(AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                                        quota_service=self.quota_service, project_spend=self.project_spend))
        return agent

    async def build_coaching_call_reader_agent(self, user_id: str, reading: CallReading) -> CoachingCallReaderAgent:
        """A reader of one call with the voice partner, for the `coaching_call_read` worker task. Built as the talk reader is
        (`build_coaching_talk_reader_agent`); its instruction comes with `reading`. Raises when the user is unknown or inactive."""
        cached = await self.ensure_agents_for_user(user_id)
        ctx: _UserContext = cached["_user_context"]  # type: ignore[assignment]
        agent = create_coaching_call_reader_agent(
            user_id=user_id, execution_context=self.context_builder.build("smart", ctx.model_settings),
            resolver=TaskExecutionResolver(self.context_builder), user_config=ctx.model_settings, reading=reading)
        agent.bind_runtime(AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                                        quota_service=self.quota_service, project_spend=self.project_spend))
        return agent

    async def build_project_keepalive_agent(self, user_id: str,
                                            sessions: ProjectSessionService) -> ProjectKeepaliveAgent:
        """A keep-alive agent for one ping of a project's prompt cache (decisions/project_cache_keepalive.md), for the
        `project_keepalive` worker task. Built as the fold agent is (`build_project_fold_agent`): never routed, not
        cached, bound to the runtime so its call is billed and recorded under `agent_type = project_keepalive`, with
        Smart's resolver and the user's settings. Raises when the user is unknown or inactive."""
        cached = await self.ensure_agents_for_user(user_id)
        ctx: _UserContext = cached["_user_context"]  # type: ignore[assignment]
        agent = create_project_keepalive_agent(
            user_id=user_id,
            execution_context=self.context_builder.build("smart", ctx.model_settings),
            resolver=TaskExecutionResolver(self.context_builder),
            user_config=ctx.model_settings,
            sessions=sessions,
            user_timezone=ctx.user_profile.config.timezone,
        )
        agent.bind_runtime(AgentRuntime(coordinator=self.coordinator, prompt_content_store=self.prompt_content_store,
                                        quota_service=self.quota_service, project_spend=self.project_spend))
        return agent

    # -- Builder methods: one per lazy agent type -----------------------

    def _build_doc_generator(self, user_id: str, ctx: _UserContext) -> DocGeneratorAgent:
        execution_context = self.context_builder.build("doc_generator", ctx.model_settings)
        return DocGeneratorAgent(
            config=AgentConfig(
                agent_id=f"doc_generator_agent_{user_id}",
                agent_type="doc_generator",
                timeout_ms=DOC_GENERATOR_CFG.timeout_ms,
                capabilities=["docx_code_generation"],
            ),
            execution_context=execution_context,
            docx_runner=self._docx_runner_factory(),
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
        )

    def _build_doc_planner(self, user_id: str, ctx: _UserContext) -> DocPlannerAgent:
        execution_context = self.context_builder.build("doc_planner", ctx.model_settings)
        return DocPlannerAgent(
            config=AgentConfig(
                agent_id=f"doc_planner_agent_{user_id}",
                agent_type="doc_planner",
                timeout_ms=DOC_PLANNER_CFG.timeout_ms,
                capabilities=["document_creation"],
            ),
            execution_context=execution_context,
            coordinator=self.coordinator,
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
        )

    def _build_pdf_generator(self, user_id: str, ctx: _UserContext) -> PdfGeneratorAgent:
        execution_context = self.context_builder.build("pdf_generator", ctx.model_settings)
        return PdfGeneratorAgent(
            config=AgentConfig(
                agent_id=f"pdf_generator_agent_{user_id}",
                agent_type="pdf_generator",
                timeout_ms=PDF_GENERATOR_CFG.timeout_ms,
                capabilities=["pdf_generation"],
            ),
            execution_context=execution_context,
            pdf_runner=self._pdf_runner_factory(),
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
        )

    def _build_html_page(self, user_id: str, ctx: _UserContext) -> HtmlPageGeneratorAgent:
        execution_context = self.context_builder.build("html_page", ctx.model_settings)
        return HtmlPageGeneratorAgent(
            config=AgentConfig(
                agent_id=f"html_page_generator_agent_{user_id}",
                agent_type="html_page",
                timeout_ms=HTML_PAGE_GENERATOR_CFG.timeout_ms,
                capabilities=["html_page_generation"],
            ),
            execution_context=execution_context,
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
            image_search=self._image_search,
        )

    def _build_deep_research(
        self, user_id: str, ctx: _UserContext,
    ) -> Optional[DeepResearchAgent]:
        if not self.job_registry:
            return None
        try:
            job_port, tier, _ = self.context_builder.resolve_async_context(
                "deep_research", self.job_registry, ctx.model_settings
            )
        except UnsupportedProviderError as exc:
            logger.error(
                "[UserAgentFactory] Deep research refused for user %s: agent_providers['deep_research']=%r "
                "is not a supported provider; the request fails until the user's config is fixed",
                user_id[:8], exc.provider,
            )
            return None
        except ValueError:
            logger.warning(
                "[UserAgentFactory] Deep research provider not registered, skipping"
            )
            return None
        return DeepResearchAgent(
            config=AgentConfig(
                agent_id=f"deep_research_agent_{user_id}",
                agent_type="deep_research",
                timeout_ms=DEEP_RESEARCH_CFG.timeout_ms,
                capabilities=["deep_research"],
            ),
            job_port=job_port,
            tier=tier,
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
            second_pass=ctx.user_profile.config.deep_research_second_pass,
        )

    def _build_claude_runner(
        self, user_id: str, ctx: _UserContext,
    ) -> Optional[ClaudeDeepResearchRunnerAgent]:
        if not self.anthropic_client:
            return None
        return ClaudeDeepResearchRunnerAgent(
            config=AgentConfig(
                agent_id=f"claude_deep_research_runner_{user_id}",
                agent_type="claude_deep_research_runner",
                timeout_ms=CLAUDE_DEEP_RESEARCH_RUNNER_CFG.timeout_ms,
                capabilities=["execute_deep_research_claude"],
            ),
            anthropic_client=self.anthropic_client,
            adaptive_thinking=ClaudeAdapter.takes_adaptive_thinking,
        )

    def _build_web_search_light(self, user_id: str, ctx: _UserContext) -> WebSearchLightAgent:
        return WebSearchLightAgent(
            config=AgentConfig(
                agent_id=f"web_search_light_agent_{user_id}",
                agent_type="web_search_light",
                timeout_ms=WEB_SEARCH_LIGHT_CFG.timeout_ms,
                capabilities=["web_search"],
            ),
            execution_context=self.context_builder.build("web_search_light", ctx.model_settings),
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
        )

    def _drive_operations(self, ctx: _UserContext) -> Optional[DriveOperations]:
        """The user's one DriveOperations, built on first use and memoised in the user's context (§5.5). Every builder
        that touches the drive reads it here; builders run under the user's creation lock, so it is built once. None
        when the deployment has no file conversion (no chat files, no drive)."""
        if ctx.drive_operations is None and self.file_conversion_service is not None:
            ctx.drive_operations = DriveOperations(
                conversion_service=self.file_conversion_service,
                drive_service=self.user_drive_service,
                drive_search=self.drive_search_service,
                notification=self.notification_service,
                localization=self.localization,
                language_service=self.language_service,
                drive_notes=self.drive_note_service,
            )
        return ctx.drive_operations

    def _build_file_management(
        self, user_id: str, ctx: _UserContext,
    ) -> Optional[FileManagementAgent]:
        if not (self.file_conversion_service and self.file_storage):
            return None
        return FileManagementAgent(
            config=AgentConfig(
                agent_id=f"file_management_agent_{user_id}",
                agent_type="file_management",
                timeout_ms=120_000,  # drive operations (USER_DRIVE_RFC §4.13)
                capabilities=["file_storage"],
            ),
            conversion_service=self.file_conversion_service,
            storage=self.file_storage,
            notification=self.notification_service,
            drive_service=self.user_drive_service,
            localization=self.localization,
            language_service=self.language_service,
            drive_search=self.drive_search_service,
            drive_operations=self._drive_operations(ctx),
        )

    def _build_drive(self, user_id: str, ctx: _UserContext) -> Optional[DriveAgent]:
        """The drive specialist (DRIVE_SPECIALIST_RFC §5.1), on the user's shared DriveOperations (§5.5). None when the
        deployment has no file conversion: then FileManagement is not built either. With conversion but no drive
        service, the specialist is built and answers "The drive is not configured." with no LLM call (§7.2)."""
        operations = self._drive_operations(ctx)
        if operations is None:
            logger.info("[UserAgentFactory] No file conversion configured, skipping the drive specialist")
            return None
        return build_drive_specialist(
            user_id,
            context_builder=self.context_builder,
            prompt_builder=ctx.prompt_builder,
            user_config=ctx.user_profile.config,
            model_settings=ctx.model_settings,
            operations=operations,
            alert_sink=self.alert_sink,   # the ops sink consolidation gets: a turn-cap exit posts one 🚨 line
            notes=self.drive_note_service,
            notes_enabled=self.drive_notes_enabled,
        )

    def _build_external_tasks(self, user_id: str, ctx: _UserContext) -> ExternalTaskAgent:
        """The task specialist (EXTERNAL_TASK_QUEUE_RFC §5.3). Built with the queue's service or without it: a deployment
        with no task queue gets an agent that answers "not available here" with no LLM call, never an unknown
        recipient."""
        return ExternalTaskAgent(
            config=AgentConfig(
                agent_id=f"{EXTERNAL_TASKS.agent_id}_{user_id}",
                agent_type=EXTERNAL_TASKS.agent_type,
                timeout_ms=EXTERNAL_TASKS_CFG.timeout_ms,
                capabilities=["external_tasks"],
            ),
            execution_context=self.context_builder.build(EXTERNAL_TASKS.agent_type, ctx.model_settings),
            service=self.external_tasks,
            prompt_builder=ctx.prompt_builder,
            thinking=ctx.model_settings.agent_thinking(EXTERNAL_TASKS.agent_type),
            notifications=self.notification_service,
        )

    def _build_projects(self, user_id: str, ctx: _UserContext) -> ProjectsAgent:
        """The projects specialist (alek-ops design project_conversational_management.md). Built with the projects
        service or without it: a deployment with no projects gets an agent that answers "not available here" with no
        LLM call, never an unknown recipient."""
        return ProjectsAgent(
            config=AgentConfig(
                agent_id=f"{PROJECTS.agent_id}_{user_id}",
                agent_type=PROJECTS.agent_type,
                timeout_ms=PROJECTS_CFG.timeout_ms,
                capabilities=["projects"],
            ),
            execution_context=self.context_builder.build(PROJECTS.agent_type, ctx.model_settings),
            service=self.project_management,
            prompt_builder=ctx.prompt_builder,
            thinking=ctx.model_settings.agent_thinking(PROJECTS.agent_type),
            structure=self.project_structure,
        )

    def _build_domain_researcher(self, user_id: str, ctx: _UserContext) -> DomainResearcherAgent:
        execution_context = self.context_builder.build("domain_researcher", ctx.model_settings)
        return DomainResearcherAgent(
            config=AgentConfig(
                agent_id=f"domain_researcher_agent_{user_id}",
                agent_type="domain_researcher",
                timeout_ms=DOMAIN_RESEARCHER_CFG.timeout_ms,
                capabilities=["domain_research"],
            ),
            execution_context=execution_context,
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
            user_timezone=ctx.user_profile.config.timezone,
        )

    async def get_memory_search(self, user_id: str) -> Optional[FactsMemoryAgent]:
        """The user's FactsMemoryAgent: the one memory entry point of the connector and the Router's callers."""
        cached = await self.ensure_agents_for_user(user_id)
        agent = cached.get("memory_agent") if cached else None
        return agent if isinstance(agent, FactsMemoryAgent) else None

    async def get_lelik(self, user_id: str) -> Optional[LelikAgent]:
        """The user's LelikAgent, built on first use like any lazy agent. The voice
        webhooks and /voice/delegate reach it here; the coordinator never routes to it."""
        # Refreshes last_used so the idle sweep cannot unregister the Router/gateway mid-call; an entry past its
        # maximum age is rebuilt here, before this turn uses it.
        await self.ensure_agents_for_user(user_id)
        if not await self.create_agent_on_demand("lelik", user_id):
            return None
        return self.coordinator.get_agent(f"{self._LAZY_AGENT_IDS['lelik']}_{user_id}")

    def _build_lelik(self, user_id: str, ctx: _UserContext) -> Optional[LelikAgent]:
        if not self._telephony:
            logger.info("[UserAgentFactory] No Twilio credentials configured, skipping lelik")
            return None
        from_number = self.config.get("TWILIO_PHONE_NUMBER")
        if not from_number:
            logger.info("[UserAgentFactory] TWILIO_PHONE_NUMBER not configured, skipping lelik")
            return None
        if not self.notification_service:
            logger.warning("[UserAgentFactory] No notification_service, skipping lelik")
            return None
        return LelikAgent(
            config=AgentConfig(agent_id=f"lelik_agent_{user_id}", agent_type="lelik",
                               timeout_ms=10_000, capabilities=[]),
            telephony=self._telephony,
            from_number=from_number,
            status_callback_url=f"{self.deploy_topology.service_url}/voice/status",
            prompt_builder=ctx.prompt_builder,
            persona=LelikPersonaService(
                fact_repository=self.repository,
                session_store=self.session_store,
                notification_service=self.notification_service,
                config=ctx.user_profile.config,
                settings=ctx.model_settings,
            ),
            voice_profile=_voice_profile_for(user_id, ctx.model_settings),
            native_web_search=_lelik_xai_native_search(),
            manner_follows_talk=lelik_manner_follows(user_id),
            mcp_servers=voice_mcp_servers(self.config),
            user_config=ctx.user_profile.config,
            system_default_language=LanguageCode.from_str(
                self.config.get("SYSTEM_DEFAULT_LANGUAGE", "en"), default=LanguageCode.EN),
        )

    def _build_alek_gateway(self, user_id: str, ctx: _UserContext) -> Optional[AlekGatewayAgent]:
        if not self.notification_service:
            logger.warning("[UserAgentFactory] No notification_service, skipping alek gateway")
            return None
        return AlekGatewayAgent(
            config=AgentConfig(agent_id=f"alek_agent_{user_id}", agent_type="alek",
                               timeout_ms=ASK_ALEK_TIMEOUT_MS, capabilities=["ask_alek"]),
            notification_service=self.notification_service,
        )

    def _build_image_generation(
        self, user_id: str, ctx: _UserContext,
    ) -> Optional[ImageGenerationAgent]:
        if not self.image_registry:
            logger.info(
                "[UserAgentFactory] No image_registry configured, skipping image_generation"
            )
            return None
        try:
            execution_context = self.context_builder.build("image_generation", ctx.model_settings)
            image_port, _ = self.context_builder.resolve_image_generation_context(
                "image_generation", self.image_registry, ctx.model_settings
            )
        except ValueError:
            logger.warning(
                "[UserAgentFactory] Image generation provider not registered, skipping"
            )
            return None
        return ImageGenerationAgent(
            config=AgentConfig(
                agent_id=f"image_generation_agent_{user_id}",
                agent_type="image_generation",
                timeout_ms=IMAGE_GENERATION_CFG.timeout_ms,
                capabilities=["generate_image", "edit_image"],
            ),
            execution_context=execution_context,
            image_port=image_port,
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
            file_conversion=self.file_conversion_service,
        )

    def _build_video_generation(
        self, user_id: str, ctx: _UserContext,
    ) -> Optional[VideoGenerationAgent]:
        if not self.video_registry:
            logger.info(
                "[UserAgentFactory] No video_registry configured, skipping video_generation"
            )
            return None
        if self.video_duration is None:
            logger.error("[UserAgentFactory] No video duration probe wired, skipping video generation")
            return None
        try:
            execution_context = self.context_builder.build("video_generation", ctx.model_settings)
            video_port, _ = self.context_builder.resolve_video_generation_context(
                "video_generation", self.video_registry, ctx.model_settings
            )
        except ValueError:
            logger.warning(
                "[UserAgentFactory] Video generation provider not registered, skipping"
            )
            return None

        # RFC §3.11 decision #10 — the cap resolved with the agent build (USER → ACCOUNT → SYSTEM → built-in,
        # CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5), not per request; an admin change evicts the snapshot.
        max_duration_s = ctx.model_settings.max_video_duration_s

        return VideoGenerationAgent(
            config=AgentConfig(
                agent_id=f"video_generation_agent_{user_id}",
                agent_type="video_generation",
                timeout_ms=VIDEO_GENERATION_CFG.timeout_ms,
                capabilities=["generate_video", "edit_video"],
            ),
            execution_context=execution_context,
            video_port=video_port,
            video_duration=self.video_duration,
            prompt_builder=ctx.prompt_builder,
            user_id=user_id,
            file_conversion=self.file_conversion_service,
            max_duration_s=max_duration_s,
        )

    # -- Dispatch table: agent_type → builder method + base agent_id ----

    _LAZY_BUILDERS: Dict[str, Callable] = {
        "doc_generator": _build_doc_generator,
        "doc_planner": _build_doc_planner,
        "pdf_generator": _build_pdf_generator,
        "html_page": _build_html_page,
        "deep_research": _build_deep_research,
        "claude_deep_research_runner": _build_claude_runner,
        "file_management": _build_file_management,
        "drive": _build_drive,
        "external_tasks": _build_external_tasks,
        "projects": _build_projects,
        "domain_researcher": _build_domain_researcher,
        "image_generation": _build_image_generation,
        "video_generation": _build_video_generation,
        "lelik": _build_lelik,
        "alek": _build_alek_gateway,
        "web_search_light": _build_web_search_light,
    }

    _LAZY_AGENT_IDS: Dict[str, str] = {
        "doc_generator": "doc_generator_agent",
        "doc_planner": "doc_planner_agent",
        "pdf_generator": "pdf_generator_agent",
        "html_page": "html_page_generator_agent",
        "deep_research": "deep_research_agent",
        "claude_deep_research_runner": "claude_deep_research_runner",
        "file_management": "file_management_agent",
        "drive": "drive_agent",
        "external_tasks": "external_task_agent",
        "projects": "projects_agent",
        "domain_researcher": "domain_researcher_agent",
        "image_generation": "image_generation_agent",
        "video_generation": "video_generation_agent",
        "lelik": "lelik_agent",
        "alek": "alek_agent",
        "web_search_light": "web_search_light_agent",
    }

    # ------------------------------------------------------------------
    # Lifecycle: start / shutdown / TTL sweep
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start background cache sweep. Call after the event loop is running."""
        self._sweep_task = asyncio.create_task(self._evict_expired_cache())

    async def shutdown(self) -> None:
        """Cancel background sweep."""
        if self._sweep_task and not self._sweep_task.done():
            self._sweep_task.cancel()
            try:
                await self._sweep_task
            except asyncio.CancelledError:
                logger.debug("Cache sweep task cancelled during shutdown")

    async def _evict_expired_cache(self) -> None:
        """Periodically evict expired user-agent sets to bound memory usage."""
        while True:
            await asyncio.sleep(300)  # sweep every 5 minutes
            self._sweep_expired()

    def _sweep_expired(self) -> None:
        """One sweep: evict every idle entry (through `_evict_user`, the single eviction path). An entry past its
        maximum age but in use is left alone: its next use rebuilds it, so no turn or call loses its agents."""
        expired = [uid for uid, c in list(self._cache.items()) if self._is_idle(c)]
        for uid in expired:
            if self._evict_user(uid):
                logger.info("♻️ [AgentFactory] Evicted expired cache for user %s", uid[:8])

    # ------------------------------------------------------------------
    # Provider validation
    # ------------------------------------------------------------------

    def _validate_anthropic_key(self, context: AgentExecutionContext, user_id: str) -> None:
        """Raise if context resolved to a Claude model but ANTHROPIC_API_KEY is absent."""
        if context.model_name.startswith("claude") and not self.config.get("ANTHROPIC_API_KEY"):
            raise ValueError(
                f"User {user_id} resolved to ANTHROPIC provider "
                "but ANTHROPIC_API_KEY is missing"
            )

    def get_session_store(self) -> SessionStore:
        return self.session_store
