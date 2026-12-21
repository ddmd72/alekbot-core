"""
Service Container
=================

Composition root for shared (singleton-per-worker) services.

Creates all infrastructure adapters and shared services once and provides
them to UserAgentFactory as typed ports. Owns the session store and the
overflow-callback's deferred factory reference.
"""

import os
from typing import Any, Callable, Dict, List, Optional

from ..config.environment import EnvironmentConfig
from . import cipher_setup
from .operations_setup import build_quota_service
from ..ports.account_repository import AccountRepository
from ..ports.cipher_port import CipherPort
from ..ports.llm_port import LLMPort
from ..adapters.gemini_adapter import GeminiAdapter
from ..adapters.claude_adapter import ClaudeAdapter
from ..adapters.gemini_embedding_adapter import GeminiEmbeddingAdapter
from ..adapters.firestore_confirmed_people_repo import FirestoreConfirmedPeopleRepository
from ..adapters.firestore_profile_answer_repo import FirestoreProfileAnswerRepository
from ..adapters.firestore_repo import FirestoreFactRepository
from ..adapters.firestore_session_store import FirestoreSessionStore
from ..adapters.firestore_system_config_store import FirestoreSystemConfigStore
from ..adapters.firestore_user_repo import FirestoreUserRepository
from ..adapters.fact_management_adapter import FactManagementAdapter
from ..adapters.in_memory_provider_resilience import InMemoryProviderResilience
from .built_in_config import build_built_in_config
from ..domain.drive_transcript_plan import effective_monthly_cap
from ..services.configuration_service import ConfigurationService
from ..services.consolidation_window_resolver import ConsolidationWindowResolver
from ..services.biographical_context_service import BiographicalContextService
from ..services.fact_write_service import FactWriteService
from ..services.provider_registry import ProviderRegistry
from ..services.agent_context_builder import AgentContextBuilder
from ..services.alerting_llm_proxy import AlertingLLMProxy
from ..services.provider_breaker_alerter import ProviderBreakerAlerter
from ..services.caching_llm_proxy import CachingLLMProxy
from ..services.prompt_cache_strategy import PromptCacheStrategy
from ..services.search_enrichment_service import SearchEnrichmentService
from ..services.email_search_service import EmailSearchService
from .email_search_setup import build_email_card_search
from ..services.email_indexing_service import EmailIndexingService
from ..services.email_review_service import EmailReviewService
from ..services.prompt_builder import PromptBuilder
from ..adapters.firestore_indexed_email_repo import FirestoreIndexedEmailRepository
from ..adapters.firestore_credential_store import FirestoreCredentialStore
from .connector_registry import GMAIL, GOOGLE_DRIVE, MICROSOFT_ONEDRIVE, MICROSOFT_TODO, ConnectorRegistry
from .oauth_connect_setup import build_oauth_edges
from ..adapters.gmail_provider_adapter import GmailProviderAdapter
from ..adapters.firestore_email_job_repo import FirestoreEmailJobRepository
from ..adapters.firestore_email_exclusions_adapter import FirestoreEmailExclusionsAdapter
# GoogleTasksAdapter frozen — deactivated in favour of MicrosoftToDoAdapter
# from ..adapters.google_tasks_adapter import GoogleTasksAdapter
from ..adapters.dateutil_recurrence_adapter import DateutilRecurrenceAdapter
from ..adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from ..adapters.firestore_task_config_repository import FirestoreTaskConfigRepository
from ..adapters.firestore_task_search_index import FirestoreTaskSearchIndex
from ..adapters.google.google_drive_adapter import GoogleDriveAdapter
from ..adapters.microsoft import OneDriveAdapter
from ..adapters.microsoft.todo_adapter import MicrosoftToDoAdapter
from ..ports.drive_index_repository import DriveIndexRepository
from ..ports.drive_mirror_repository import DriveMirrorRepository
from ..ports.drive_note_repository import DriveNoteRepository
from ..ports.task_queue import TaskQueue
from ..ports.user_drive_port import UserDrivePort
from ..services.user_drive_service import UserDriveService
from ..services.drive_search_service import DeletedSource, DriveSearchService
from .drive_connection_setup import build_drive_connection_repository
from .drive_provider_router import DriveProviderRouter
from ..ports.drive_connection_repository import DriveConnectionRepository
from ..services.drive_connection_service import DriveConnectionService
from .agent_services import AgentServices
from .deploy_topology import DeployTopology
from .drive_indexing_setup import build_drive_index_repository, build_drive_mirror_repository, build_drive_task_queue
from .drive_note_setup import (
    DRIVE_NOTES_ENABLED_ENV, build_drive_note_deleted_source, build_drive_note_repository, build_drive_note_service,
    drive_notes_switch_on,
)
from ..services.drive_note_service import DriveNoteService
from ..services.task_indexing_service import TaskIndexingService
from ..adapters.gcs_file_storage_adapter import GcsFileStorageAdapter
from ..adapters.gcs_workspace_adapter import GcsWorkspaceAdapter
from ..adapters.gcs_media_adapter import GcsMediaAdapter
from ..adapters.bigquery_prompt_content_adapter import BigQueryPromptContentAdapter
from ..adapters.firestore_transcript_cache import FirestoreTranscriptCache
from ..adapters.firestore_skill_repository import FirestoreSkillRepository
from ..adapters.filesystem_skill_loader import load_system_skill_bundle, SYSTEM_SKILLS_ROOT
from ..adapters.security.composite_adapter import CompositeAdapter
from ..adapters.security.regex_adapter import RegexSecurityAdapter
from ..services.skill_service import SkillService
from ..services.memory_fact_service import MemoryFactService
from ..services.project_registry_guard import ProjectRegistryGuard
from ..adapters.firestore_memory_fact_draft_repository import FirestoreMemoryFactDraftRepository
from ..adapters.firestore_fact_lifecycle_counters import FirestoreFactLifecycleCounters
from ..adapters.firestore_fact_review_store import FirestoreFactReviewStore
from ..ports.fact_lifecycle_counters_port import FactLifecycleCountersPort
from ..ports.fact_review_store import FactReviewStore
from ..services.skill_file_resolver import SkillFileResolver
from ..services.document_service import DocumentService
from ..services.file_conversion_service import FileConversionService
from .document_service_setup import DocumentBackends, build_document_service
from .workspace_service_setup import build_workspace_service
from .email_card_setup import attach_email_card_step
from .email_classifier_runner import EmailClassifierRunner
from .fact_profiler_runner import FactProfilerRunner, profiler_model
from ..ports.user_repository import UserRepository
from ..utils.logger import logger



class ServiceContainer:
    """
    Owns all shared (singleton-per-worker) services and adapters.

    Accepts infrastructure primitives (config, db_client, env_config) plus
    collaborator ports (account_repo, overflow_callback) and produces typed
    service instances for injection into UserAgentFactory via agent_services().
    `bill_usage` (the main service): build the one quota service right after the configuration service, whose SYSTEM
    level its budget alert reads (`operations_setup.build_quota_service`); False (scripts, tests): `quota_service` None.
    `history_reader`: where the chat agents read history; None means the session store. The application graph sets
    the project history reader (PROJECT_CHANNELS_RFC §5.2), which serves `project:` ids and delegates every other id.
    """

    history_reader: Any = None
    # The project prompt service Smart reads a project turn's block, key and setting from (PROJECT_CHANNELS_RFC §5.3);
    # the application graph sets it, None elsewhere (no project channels).
    project_prompts: Any = None
    # The drafts of a project's owner texts and the owner's save (decision project_owner_texts_by_draft.md): Smart's
    # `propose_project_text`; the application graph sets it, None elsewhere.
    project_texts: Any = None
    project_awaiting_answers: Any = None   # the project's awaiting-answers list service (Smart's `awaiting_answers` tool); set by the graph
    tutor_binding: Any = None   # the voice tutor's binding (`TutorBindingService`: learner_record's bind_tutor); set by the graph
    # The projects specialist's service (alek-ops design project_conversational_management.md): Smart's offer of
    # `manage_project` and the specialist; the application graph sets it, None elsewhere.
    project_management: Any = None
    # The applier and proposals of a project's subprojects (`ProjectStructureService`): the projects specialist's
    # structure tools; the application graph sets it, None elsewhere.
    project_structure: Any = None
    # The project pilot's shared playbook engine (`playbook_pilot_setup.install_playbook_pilot`); None: the pilot is off.
    playbook_pilot: Any = None
    # The one reader of a Learning project's silence (`LearningSilenceReader`), built with the workspace service and read
    # by due_today; None without the projects or the user store. No reader of this attribute is left (COACHING_PLATFORM_RFC
    # §6.3 P5b1); P5b2 deletes it.
    learning_silence: Any = None
    # The writer of the journal rows code writes itself on a Learning project (`LearningJournalWriter`); None without
    # the workspace store. No reader of this attribute is left (§6.3 P5b1); P5b2 deletes it.
    learning_journal_writer: Any = None

    def __init__(
        self,
        config: dict,
        db_client: Any,
        env_config: EnvironmentConfig, deploy_topology: DeployTopology,
        account_repo: AccountRepository,
        overflow_callback: Optional[Callable] = None,
        alert_webhook: Optional[Any] = None,
        cipher: Optional[CipherPort] = None,
        user_repo: Optional[UserRepository] = None,
        bill_usage: bool = False,
        document_backends: Optional[DocumentBackends] = None,
        registry_guard: Optional[ProjectRegistryGuard] = None,
    ) -> None:
        # ------------------------------------------------------------------
        # LLM adapters
        # ------------------------------------------------------------------
        self.llm_port: LLMPort = GeminiAdapter(api_key=config["GEMINI_API_KEY"])
        self.claude_service: LLMPort = ClaudeAdapter(
            api_key=config.get("ANTHROPIC_API_KEY", "")
        )
        self.grok_service: Optional[LLMPort] = self._init_grok(config)
        self.openai_service: Optional[LLMPort] = self._init_openai(config)
        self.embedding_service = GeminiEmbeddingAdapter(api_key=config["GEMINI_API_KEY"])

        # Provider-level circuit breaker — process-local singleton.
        # Shared by all agents via AgentExecutionContext.resilience_port.
        # Replace with Redis/Firestore adapter when multi-instance deployment lands.
        # on_open escalates a tripped breaker to Slack: failover keeps users served
        # on transient faults, but a chronically-down provider would otherwise be
        # masked silently — the breaker trip is the "transient became chronic" signal.
        breaker_on_open = None
        if alert_webhook is not None:
            self.breaker_alerter = ProviderBreakerAlerter(alert_fn=alert_webhook.post)
            breaker_on_open = self.breaker_alerter.on_open
        self.resilience_port = InMemoryProviderResilience(on_open=breaker_on_open)

        # ------------------------------------------------------------------
        # Email search adapters (shared, stateless)
        # ------------------------------------------------------------------
        self.indexed_email_repo = FirestoreIndexedEmailRepository(db_client, env_config)
        # Credentials at rest (SECRETS_AT_REST_RFC §2.3): the graph passes its one cipher; a caller without one (an
        # owner-run script) gets the real KMS cipher from its own config, which refuses an empty key (I6). Never a no-op.
        # Every connector kind and its spec (MULTI_DRIVE_RFC §4.2): services take their spec from here, never a literal.
        # One OAuth edge per realm (§5.1), built once here from the existing client settings.
        self.connectors = ConnectorRegistry(edges={edge.realm: edge for edge in build_oauth_edges(config)})
        self.oauth_credentials = FirestoreCredentialStore(
            db_client, env_config,
            cipher=cipher if cipher is not None else cipher_setup.build_cipher(config.get("KMS_CRYPTO_KEY")))
        self.gmail_provider = GmailProviderAdapter(
            client_id=config.get("GOOGLE_OAUTH_CLIENT_ID", ""),
            client_secret=config.get("GOOGLE_OAUTH_CLIENT_SECRET", ""),
        )
        self.email_search_service = EmailSearchService(
            indexed_email_repo=self.indexed_email_repo,
            oauth_credentials=self.oauth_credentials,
            gmail_provider=self.gmail_provider,
            connector=self.connectors.get(GMAIL),
        )

        # Email indexing adapters (shared, stateless)
        self.email_job_repo = FirestoreEmailJobRepository(db_client, env_config)
        self.email_exclusions_repo = FirestoreEmailExclusionsAdapter(db_client, env_config)

        # GoogleTasksAdapter deactivated — MicrosoftToDoAdapter is the active provider
        self.google_tasks_provider = None

        # MS To Do adapters (always instantiated; functional only when OAuth credentials present)
        self.task_config_repo = FirestoreTaskConfigRepository(db_client, env_config)
        self.task_search_index = FirestoreTaskSearchIndex(db_client, env_config)
        self.ms_todo_adapter: Optional[MicrosoftToDoAdapter] = None
        if config.get("MICROSOFT_TODO_CLIENT_ID") and config.get("MICROSOFT_TODO_CLIENT_SECRET"):
            self.ms_todo_adapter = MicrosoftToDoAdapter(
                oauth_credentials=self.oauth_credentials,
                task_config=self.task_config_repo,
                client_id=config["MICROSOFT_TODO_CLIENT_ID"],
                client_secret=config["MICROSOFT_TODO_CLIENT_SECRET"],
                webhook_secret=config.get("MICROSOFT_TASKS_WEBHOOK_SECRET"),
                connector=self.connectors.get(MICROSOFT_TODO),
            )

        self.task_indexing: Optional[TaskIndexingService] = None
        if self.ms_todo_adapter:
            self.task_indexing = TaskIndexingService(
                embedding_service=self.embedding_service,
                search_index=self.task_search_index,
                tasks_provider=self.ms_todo_adapter,
            )

        # User drive — OneDrive App Folder (USER_DRIVE_RFC §4.2). Same app registration as To Do;
        # functional only once the user has connected it in the Cabinet. The adapter and the
        # service exist together or not at all: conversion reads and the agent's mutations hang
        # off this one pair.
        # The drive index (USER_DRIVE_INDEXING_RFC §4, §13) hangs off the same pair: its repository
        # (search, Cabinet counters, the fan-out) and the drive queue to the indexer service, which
        # carries the fan-out's ticks and UserDriveService's nudges. The queue is None until
        # DRIVE_INDEXER_URL is set (drive_indexing_setup.build_drive_task_queue).
        # Every drive call goes through one `DriveProviderRouter` over the registry's drive adapters (MULTI_DRIVE_RFC
        # §6, E6): each kind's adapter is built only when its OAuth client is configured (OneDrive: the Microsoft pair;
        # Google Drive: the Google pair, GOOGLE_DRIVE_RFC GE-31); the registry is rebuilt with them (same specs and
        # edges) and the drive stack exists when at least one is built (GE-25). A kind without an adapter stays
        # unregistered and its handles are refused as not connected.
        # `user_drive` is the router. Drive connections and the primary pointer: `drive_connection_service` (§4.4).
        self.user_drive: Optional[UserDrivePort] = None
        self.drive_connection_repo: Optional[DriveConnectionRepository] = None
        self.drive_connection_service: Optional[DriveConnectionService] = None
        self.user_drive_service: Optional[UserDriveService] = None
        self.drive_index_repo: Optional[DriveIndexRepository] = None
        self.drive_task_queue: Optional[TaskQueue] = None
        # The transcript mirror's roots and ledger (§27.9): the Step 1 guard, the deleted-files search and the open of
        # an archived transcript read them on the main service.
        self.drive_mirror_repo: Optional[DriveMirrorRepository] = None
        drive_adapters: Dict[str, UserDrivePort] = {}
        if config.get("MICROSOFT_TODO_CLIENT_ID") and config.get("MICROSOFT_TODO_CLIENT_SECRET"):
            drive_adapters[MICROSOFT_ONEDRIVE] = OneDriveAdapter(
                oauth_credentials=self.oauth_credentials,
                client_id=config["MICROSOFT_TODO_CLIENT_ID"],
                client_secret=config["MICROSOFT_TODO_CLIENT_SECRET"],
                connector=self.connectors.get(MICROSOFT_ONEDRIVE),
            )
        if config.get("GOOGLE_OAUTH_CLIENT_ID") and config.get("GOOGLE_OAUTH_CLIENT_SECRET"):
            drive_adapters[GOOGLE_DRIVE] = GoogleDriveAdapter(
                oauth_credentials=self.oauth_credentials,
                client_id=config["GOOGLE_OAUTH_CLIENT_ID"],
                client_secret=config["GOOGLE_OAUTH_CLIENT_SECRET"],
                connector=self.connectors.get(GOOGLE_DRIVE),
            )
        if drive_adapters:
            self.connectors = ConnectorRegistry(edges=self.connectors.edges(), drive_adapters=drive_adapters)
            self.user_drive = DriveProviderRouter(self.connectors.drive_adapters())
            self.drive_connection_repo = build_drive_connection_repository(db_client, env_config)
            self.drive_connection_service = DriveConnectionService(self.drive_connection_repo,
                                                                   self.oauth_credentials)
            self.drive_index_repo = build_drive_index_repository(db_client, env_config)
            self.drive_task_queue = build_drive_task_queue(config, deploy_topology)
            self.drive_mirror_repo = build_drive_mirror_repository(db_client, env_config)
            self.user_drive_service = UserDriveService(self.user_drive, self.drive_connection_service,
                                                       nudge_queue=self.drive_task_queue,
                                                       mirror_roots=self.drive_mirror_repo)

        # Drive search (USER_DRIVE_INDEXING_RFC §10.1): over the index, on the main service. The indexing switch is
        # the connection's (MULTI_DRIVE_RFC §4.4), read fresh through the connection service on every search.
        self.drive_search_service: Optional[DriveSearchService] = None
        # Owner notes (DRIVE_FILE_NOTES_RFC §4.4): one store, shared by the note service and the deleted-files source (§6.4)
        # the search takes at construction; a read, so built whatever DRIVE_NOTES_ENABLED says (§3.6).
        self.drive_note_repo: Optional[DriveNoteRepository] = None
        note_deleted_sources: List[DeletedSource] = []
        if self.user_drive is not None and self.drive_index_repo is not None \
                and self.drive_connection_service is not None:
            self.drive_note_repo = build_drive_note_repository(db_client, env_config)
            note_deleted_sources.append(build_drive_note_deleted_source(
                self.drive_note_repo, self.embedding_service, embedding_space=GeminiEmbeddingAdapter.EMBEDDING_SPACE,
                connections=self.drive_connection_service))
        # One stateless security port, shared by the note and skill services below and the project texts: built once.
        self.shared_security_port = CompositeAdapter(adapters=[RegexSecurityAdapter()], strategy="worst_case")
        # The transcription kill switch as the indexer sees it (os.getenv: an optional knob, not a secret): the Cabinet
        # shows the transcription disclosure only while it is on (same values as indexer_main.transcribe_enabled).
        self.drive_transcribe_switch_on: bool = (
            str(os.getenv("DRIVE_TRANSCRIBE_ENABLED") or "off").strip().lower() in ("1", "on", "true", "yes"))
        if self.user_drive is not None and self.drive_index_repo is not None \
                and self.drive_connection_service is not None:
            self.drive_search_service = DriveSearchService(
                repo=self.drive_index_repo, embeddings=self.embedding_service,
                drive=self.user_drive, connections=self.drive_connection_service,
                embedding_space=GeminiEmbeddingAdapter.EMBEDDING_SPACE,
                # the Cabinet shows the transcription cap the indexer applies: the optional knob only lowers it (T-R3)
                transcribe_cap_usd=effective_monthly_cap(os.getenv("DRIVE_TRANSCRIBE_USD_CAP")),
                mirror=self.drive_mirror_repo,
                transcribe_switch_on=self.drive_transcribe_switch_on,
                deleted_sources=note_deleted_sources,
            )

        # ------------------------------------------------------------------
        # Config + biographical context (shared; per-user limits resolved later)
        # ------------------------------------------------------------------
        # The text LLM registry first: the config service's built-in floor carries the catalogue of its tier models.
        self.registry = ProviderRegistry()
        self.registry.register("gemini", self.llm_port)
        self.registry.register("claude", self.claude_service)
        if self.grok_service:
            self.registry.register("grok", self.grok_service)
        if self.openai_service:
            self.registry.register("openai", self.openai_service)
        # The graph passes its user store; a container built without one (scripts, tests) reads users through a store
        # of its own over the same database.
        self.system_config_store = FirestoreSystemConfigStore(db_client, env_config.system_config_collection)
        self.config_service = ConfigurationService(
            user_repo=user_repo if user_repo is not None else FirestoreUserRepository(db_client, env_config, account_repo),
            account_repo=account_repo,
            built_in=build_built_in_config(config["CONSOLIDATION"], registry=self.registry),
            system_store=self.system_config_store,
        )
        self.quota_service = build_quota_service(account_repo, alert_webhook, self.config_service) if bill_usage else None

        # The note service: built whatever the kill switch says (off stops writes, reads answer, §3.6); not for memory (§1.4).
        self.drive_note_service: Optional[DriveNoteService] = None
        self.drive_notes_enabled: bool = drive_notes_switch_on(os.getenv(DRIVE_NOTES_ENABLED_ENV))
        if self.user_drive is not None and self.drive_index_repo is not None \
                and self.drive_connection_service is not None:
            self.drive_note_service = build_drive_note_service(
                db_client, env_config, notes=self.drive_note_repo, drive=self.user_drive, index=self.drive_index_repo,
                embeddings=self.embedding_service, connections=self.drive_connection_service,
                security_port=self.shared_security_port,
                nudge_queue=self.drive_task_queue, access=self.user_drive_service, quota=self.quota_service,
            )

        self.notes_adapter = FirestoreAgentNoteAdapter(db_client, env_config)
        self.recurrence_adapter = DateutilRecurrenceAdapter()

        self.repository = FirestoreFactRepository(
            db_client,
            env_config,
            embedding_service=self.embedding_service,
        )
        # Rebuilds the biographical cache over the repository; every fact-write path takes it as its refresher.
        self.biographical_context_service = BiographicalContextService(
            repository=self.repository,
            config_service=self.config_service,
        )

        # Shared fact write service (no per-user deps)
        self.fact_write_service = FactWriteService(embedding_service=self.embedding_service)

        # Context builder (over the provider registry built above) ----------
        self.cache_strategy = PromptCacheStrategy()
        # Alerting proxy factory — only when an alert sink (Slack webhook) is wired.
        # Wraps every agent's provider so any LLMClientError (4xx) pushes an alert.
        self.alert_webhook = alert_webhook
        alerting_proxy_factory = None
        if alert_webhook is not None:
            def alerting_proxy_factory(inner):
                return AlertingLLMProxy(inner, alert_fn=alert_webhook.post)
        self.context_builder = AgentContextBuilder(
            self.registry,
            resilience_port=self.resilience_port,
            cache_strategy=self.cache_strategy,
            caching_proxy_factory=CachingLLMProxy,
            alerting_proxy_factory=alerting_proxy_factory,
        )

        # ------------------------------------------------------------------
        # Prompt v3 design system (optional — graceful fallback to None)
        # ------------------------------------------------------------------
        self.assembly_service, self.profile_repo = self._init_assembly_service(config, db_client, env_config)

        self.prompt_content_store = self._init_prompt_content_store(config)

        # ------------------------------------------------------------------
        # Email classification + indexing pipeline
        # The classifier is built per batch for the user whose mail it is (their tier and model), billed to the
        # indexing job's account and recorded in prompt_content under it (EmailClassifierRunner).
        # ------------------------------------------------------------------
        self.email_classifier = EmailClassifierRunner(
            context_builder=self.context_builder,
            user_repo=user_repo,
            prompt_builder=PromptBuilder(repo=None, assembly_service=self.assembly_service),
            quota_service=self.quota_service,
            prompt_content_store=self.prompt_content_store,
            effective_config=self.config_service.effective_for,
        )
        # The owner-confirmed people list (FACT_PROFILE_RFC §4.5): on the container so every builder of the profile
        # step reads the same list; a step built without it would fingerprint facts without the entries they name.
        self.confirmed_people = FirestoreConfirmedPeopleRepository(db_client, env_config)
        # Email card search (email index v2): the email agent searches the cards. Built on the container's one
        # embedding adapter and confirmed-people list.
        self.email_card_search = build_email_card_search(db_client, env_config, self.embedding_service,
                                                         self.confirmed_people)
        # The owner's answers to profile questions (FACT_PROFILE_RFC §4.7): on the container beside the list, read by the
        # profile step; a step built without it would derive facts as if no point had been answered.
        self.profile_answers = FirestoreProfileAnswerRepository(db_client, env_config)
        # The fact profiler (FACT_PROFILE_RFC §4.1): one pinned model for every account, billed to the fact's account.
        # An optional knob: read here with os.getenv, never in load_settings().
        self.fact_profiler = FactProfilerRunner(
            context_builder=self.context_builder,
            prompt_builder=PromptBuilder(repo=None, assembly_service=self.assembly_service),
            model=profiler_model(os.getenv("FACT_PROFILER_MODEL")),
            quota_service=self.quota_service,
            prompt_content_store=self.prompt_content_store,
        )
        self.email_indexing_service = EmailIndexingService(
            gmail=self.gmail_provider,
            email_repo=self.indexed_email_repo,
            job_repo=self.email_job_repo,
            exclusions_repo=self.email_exclusions_repo,
            classifier=self.email_classifier,
            oauth=self.oauth_credentials,
            alert_sink=alert_webhook,
            connector=self.connectors.get(GMAIL),
        )
        self.email_review_service = EmailReviewService(
            email_provider=self.gmail_provider,
            oauth_credentials=self.oauth_credentials,
            connector=self.connectors.get(GMAIL),
        )

        # ------------------------------------------------------------------
        # Session store
        # ------------------------------------------------------------------
        consolidation_settings = config["CONSOLIDATION"]
        self.session_store = FirestoreSessionStore(
            db_client,
            env_config.sessions_collection,
            max_history_length=consolidation_settings.threshold,
            batch_size=consolidation_settings.batch_size,
            overflow_callback=overflow_callback,
            threshold_resolver=ConsolidationWindowResolver(self.config_service).resolve,
        )

        # ------------------------------------------------------------------
        # File storage
        # ------------------------------------------------------------------
        gcs_bucket = config.get("GCS_MEDIA_BUCKET", "")
        self.file_storage = GcsFileStorageAdapter(gcs_bucket) if gcs_bucket else None
        # MediaStoragePort for re-reading system-delivered documents (docs/,
        # email_review/, deep_research/) via open_file — see FileConversionService.
        self.media_storage = (
            GcsMediaAdapter(bucket_name=gcs_bucket)
            if gcs_bucket else None
        )
        # ------------------------------------------------------------------
        # Agent Skills (RFC §15) — built after file storage: skill files are
        # read through open_file (FileConversionService → SkillFileResolver),
        # and draft_skill's from_file copies an upload through the same service.
        # ------------------------------------------------------------------
        # System skills (and their text files) are read from git (src/skills/smart/)
        # once at startup. Deliberately NOT wrapped in try/except: a malformed skill
        # is a packaging bug that must fail the deploy, not silently vanish from
        # is_system() checks.
        skill_repository = FirestoreSkillRepository(db_client, env_config)
        # Agent workspace (AGENT_WORKSPACE_RFC §5): Smart's own working files in a dedicated versioned bucket.
        # Empty key → no adapter: no tool, workspace: refs refused, NotesAgent refuses workspace_file (§5.5).
        workspace_bucket = config.get("GCS_WORKSPACE_BUCKET", "")
        self.workspace_store = GcsWorkspaceAdapter(workspace_bucket) if workspace_bucket else None
        system_skills, system_skill_contents = load_system_skill_bundle(SYSTEM_SKILLS_ROOT)
        skill_file_resolver = self.skill_file_resolver = SkillFileResolver(   # `$skill NAME` reads through it too
            skill_repository, system_skills, system_skill_contents
        )
        # The document service (EXTERNAL_FILES_RFC §4.4): the graph's parse adapter and transcriber, the reader over this
        # context builder and the graph's one quota service. Only with file storage, like the conversion service over it;
        # the email card step reads attachments through it too.
        documents: Optional[DocumentService] = (
            build_document_service(
                context_builder=self.context_builder, users=user_repo, assembly_service=self.assembly_service,
                effective_config=self.config_service.effective_for,
                quota=self.quota_service, transcriber=document_backends.transcriber,
                transcript_cache=FirestoreTranscriptCache(db_client, env_config.audio_transcripts_collection),
                parser=document_backends.parser)
            if self.file_storage and document_backends is not None else None)
        self.file_conversion_service = (
            FileConversionService(
                storage=self.file_storage,
                media_storage=self.media_storage,
                skill_files=skill_file_resolver,
                drive=self.user_drive,
                workspace=self.workspace_store,
                connections=self.drive_connection_service,
                access=self.user_drive_service,
                email=self.email_search_service,
                documents=documents,
                # D13's ZIP macro facts, read by the same light service (U4b, owner decision O2)
                containers=document_backends.parser if documents is not None else None,
            )
            if self.file_storage else None
        )
        attach_email_card_step(self.email_indexing_service, self, documents, db_client, env_config, user_repo,
                               self.quota_service)
        # The shared stateless port (built with the drive wiring above), not the assembly service's: that one is a
        # local inside build_prompt_assembly_service and _init_assembly_service may return None — widening its
        # return for skills would couple two unrelated features.
        self.skill_service = SkillService(
            repository=skill_repository,
            security_port=self.shared_security_port,
            system_skills=system_skills,
            file_conversion=self.file_conversion_service,
            coaching_types=registry_guard.coaching_types if registry_guard is not None else (),
        )
        # Owner-confirmed memory facts (MEMORY_FACT_CONFIRMATION_RFC): drafts are
        # stored here, saved only by the owner's `$memory save <code>`.
        self.memory_fact_service = MemoryFactService(
            repository=FirestoreMemoryFactDraftRepository(db_client, env_config),
            security_port=CompositeAdapter(adapters=[RegexSecurityAdapter()], strategy="worst_case"),
            session_store=self.session_store,
        )

        # The fact lifecycle's per-day numbers (D10): the consolidator adds its expiry tool errors, the janitor its run.
        self.fact_lifecycle_counters: FactLifecycleCountersPort = FirestoreFactLifecycleCounters(db_client, env_config)
        # The memory review's questions and per-account state (Facts S4): the review, the owner's answers and the
        # question texts share this one store.
        self.fact_review_store: FactReviewStore = FirestoreFactReviewStore(db_client, env_config)

        # Built after FileConversionService: copy sources (uploads, delivered documents) go through it (§12).
        self.workspace_service, self.learning_silence, self.learning_journal_writer = build_workspace_service(
            store=self.workspace_store, file_conversion=self.file_conversion_service, registry_guard=registry_guard, users=user_repo)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def agent_services(self) -> AgentServices:
        """The shared services UserAgentFactory takes, as one typed bundle."""
        return AgentServices(
            session_store=self.session_store,
            embedding_service=self.embedding_service,
            repository=self.repository,
            config_service=self.config_service,
            biographical_context_service=self.biographical_context_service,
            context_builder=self.context_builder,
            assembly_service=self.assembly_service,
            fact_management_adapter_factory=self.create_fact_management_adapter,
            email_search_service=self.email_search_service,
            email_card_search=self.email_card_search,
            indexed_email_repo=self.indexed_email_repo,
            confirmed_people=self.confirmed_people,
            tasks_provider=self.ms_todo_adapter,
            task_indexing=self.task_indexing,
            notes_provider=self.notes_adapter,
            recurrence=self.recurrence_adapter,
            file_conversion_service=self.file_conversion_service,
            file_storage=self.file_storage,
            user_drive_service=self.user_drive_service,
            drive_search_service=self.drive_search_service,
            prompt_content_store=self.prompt_content_store,
            skill_service=self.skill_service,
            memory_fact_service=self.memory_fact_service,
            lifecycle_counters=self.fact_lifecycle_counters,
            workspace_service=self.workspace_service,
            drive_note_service=self.drive_note_service,
            drive_notes_enabled=self.drive_notes_enabled,
            history_reader=self.history_reader,
            project_prompts=self.project_prompts, project_texts=self.project_texts,
            project_management=self.project_management, project_structure=self.project_structure,
            playbook_pilot=self.playbook_pilot,
            project_awaiting_answers=self.project_awaiting_answers,
            tutor_binding=self.tutor_binding,
        )

    def create_fact_management_adapter(
        self, search_enrichment_service: SearchEnrichmentService
    ) -> FactManagementAdapter:
        """Create a per-user FactManagementAdapter with the given search service."""
        return FactManagementAdapter(
            repository=self.repository,
            embedding_service=self.embedding_service,
            fact_write_service=self.fact_write_service,
            search_enrichment_service=search_enrichment_service,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _init_grok(config: dict) -> Optional[LLMPort]:
        if not config.get("XAI_API_KEY"):
            logger.info("ℹ️ Grok not configured (XAI_API_KEY not set)")
            return None
        try:
            from ..adapters.grok_adapter import GrokAdapter
            service = GrokAdapter(api_key=config["XAI_API_KEY"])
            logger.info("✅ Grok adapter initialized")
            return service
        except Exception as e:
            logger.error(f"❌ Failed to initialize Grok adapter: {e}")
            logger.warning("🤖 Bot will continue without Grok support")
            return None

    @staticmethod
    def _init_openai(config: dict) -> Optional[LLMPort]:
        if not config.get("OPENAI_API_KEY"):
            logger.info("ℹ️ OpenAI not configured (OPENAI_API_KEY not set)")
            return None
        try:
            from ..adapters.openai_adapter import OpenAIAdapter
            service = OpenAIAdapter(api_key=config["OPENAI_API_KEY"])
            logger.info("✅ OpenAI adapter initialized")
            return service
        except Exception as e:
            logger.error(f"❌ Failed to initialize OpenAI adapter: {e}")
            logger.warning("🤖 Bot will continue without OpenAI support")
            return None

    @staticmethod
    def _init_prompt_content_store(config: dict) -> Optional[BigQueryPromptContentAdapter]:
        """The LLM prompt/response content store (BigQuery, 30-day TTL). DEBUG_PROMPTS is the GLOBAL capture switch: it
        gates whether the store is wired at all, so None propagates through the factory and BaseAgent skips the write.
        BIGQUERY_PROMPT_DATASET is required for the adapter (no dataset, nothing to write to)."""
        capture_enabled = config.get("DEBUG_PROMPTS", "false").lower() == "true"
        bq_dataset = config.get("BIGQUERY_PROMPT_DATASET", "")
        if not (capture_enabled and bq_dataset):
            return None
        return BigQueryPromptContentAdapter(
            dataset=bq_dataset,
            table=config.get("BIGQUERY_PROMPT_TABLE", "prompt_content"),
            project=config.get("GOOGLE_CLOUD_PROJECT", "") or "",
        )

    @staticmethod
    def _init_assembly_service(
        config: dict, db_client: Any, env_config: EnvironmentConfig
    ) -> tuple:
        """Returns (assembly_service, profile_repo). Both None on failure."""
        logger.info("🔐 Initializing Prompt Design System v3 (optional)...")
        try:
            from .prompt_assembly_setup import build_prompt_assembly_service

            service, profile_repo = build_prompt_assembly_service(db_client, env_config)
            logger.info("✅ Prompt Design System v3 initialized successfully")
            return service, profile_repo
        except ImportError as e:
            logger.warning(f"⚠️ Prompt Design System v3 not available: {e}")
            return None, None
        except Exception as e:
            logger.error(f"❌ Failed to initialize Prompt Design System v3: {e}", exc_info=True)
            return None, None
