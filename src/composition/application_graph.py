"""The application graph: every non-web object `main()` serves, built in one place.

`main()` keeps the I/O it starts with (telemetry, settings, the Firestore client and its warm-up) and the web layer
(blueprints, voice, MCP, `/worker`, hypercorn); composition/ must not import `src.web`. Everything between is built here.
"""
import asyncio
import os
from functools import partial
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, List, Optional, Tuple

from telegram import Bot

from src.adapters.claude_deep_research_adapter import ClaudeDeepResearchAdapter
from src.adapters.cloud_run_jobs_adapter import CloudRunJobsAdapter
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_dedup_store import FirestoreDedupStore
from src.adapters.firestore_quota_service import FirestoreQuotaService
from src.adapters.firestore_task_claim_store import FirestoreTaskClaimStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.firestore_whitelist_repo import FirestoreWhitelistRepository
from src.adapters.gcp_task_queue import GcpTaskQueue
from src.adapters.gcs_media_adapter import GcsMediaAdapter
from src.adapters.grok_image_adapter import GrokImageAdapter
from src.adapters.grok_video_adapter import GrokVideoAdapter
from src.adapters.slack.http_adapter import HTTPModeAdapter
from src.adapters.slack.webhook_adapter import SlackWebhookAdapter
from src.adapters.telegram.media_adapter import TelegramMediaAdapter
from src.adapters.telegram.response_channel import TelegramResponseChannel
from src.adapters.telegram.webhook_adapter import TelegramWebhookAdapter
from src.services.rich_content_service import RichContentService
from src.agents.infrastructure.billing_agent import BillingAgent
from src.composition.agents_setup import Agents, build_agents
from src.composition.background_jobs_setup import BackgroundJobs, build_background_jobs
from src.composition.boot_setup import BootChecks, build_boot_checks
from src.composition.config_admin_setup import build_config_admin
from src.domain.project_draft_event import DRAFT_EVENT_MARK_TTL_S
from src.domain.provider_catalogue import ProviderCatalogue
from src.services.config_admin_service import ConfigAdminService
from src.composition.external_task_setup import build_external_task_service, build_task_files, wake_own_hosts
from src.composition.companion_inbox_setup import build_companion_inbox
from src.composition.companion_setup import Companions
from src.services.coaching.plan_check_task import PlanChecker
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.talk_read_task import AskModel
from src.services.coaching_types.learning.tutor_call_service import TutorCallService
from src.domain.coaching_hooks import FeedHook, no_fold_writes, no_talk_leaves
from src.services.coaching_types.learning.course_choice_service import CourseChoiceService
from src.services.voice_bound_project import VoiceBoundProject
from src.composition.coaching_checker_setup import build_plan_checker, build_talk_reader
from src.composition.coaching_engine_setup import CoachingEngine, build_coaching_reads, build_coaching_wiring
from src.composition.coaching_setup import StoredPacks, coaching_export, coaching_fold_records, coaching_fold_writes, learning_feed, with_client_root
from src.composition.file_delivery_setup import FileDelivery, build_file_delivery
from src.composition.geoip_setup import build_geoip
from src.composition.identity_setup import Identity, build_device_auth, build_identity
from src.composition.integrations_setup import Integrations, build_integrations
from src.composition.language_setup import Languages, build_languages
from src.composition.memory_inbox_setup import MemoryInbox
from src.composition.owner_inbox_setup import OwnerInbox
from src.services.owner_inbox_chat import OwnerInboxChat
from src.composition.memory_search_setup import build_memory_search
from src.composition.memory_setup import Memory, build_memory
from src.composition.confirm_command_setup import build_command_confirmations
from src.composition.notification_setup import Notifications, build_notifications
from src.composition.operations_setup import Operations, build_billing_agent, build_operations
from src.composition.project_fold_setup import ProjectFold, build_project_fold
from src.composition.project_keepalive_setup import ProjectKeepalive, build_project_keepalive
from src.composition.playbook_pilot_setup import coaching_signal_cards, install_playbook_pilot, playbook_skill_source
from src.composition.project_setup import (
    ProjectBasis,
    Projects,
    batch_size_source,
    build_project_commands,
    build_project_basis,
    build_project_awaiting_answers,
    build_projects,
    main_setting_source,
    project_registries_source,
)
from src.services.project_close_reminders import ProjectCloseReminders
from src.services.project_command_service import ProjectCommandService
from src.services.project_fold_scheduler import ProjectFoldScheduler
from src.services.project_keepalive_scheduler import ProjectKeepaliveScheduler
from src.services.project_prompt_service import ProjectPromptService
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget
from src.composition.project_draft_setup import ProjectManagementDeps, build_draft_events, build_project_drafts
from src.services.project_draft_save_choice import ProjectDraftSaveChoice
from src.services.project_draft_service import ProjectDraftService
from src.composition.session_routing_setup import SessionRouting, build_session_routing
from src.composition.companion_extractor_runner import CompanionExtractorRunner
from src.composition.fact_profile_setup import LazyAtlas
from src.composition.document_service_setup import DocumentBackends, build_document_backends
from src.composition.drive_note_setup import command_drive_note_service
from src.services.drive_note_service import DriveNoteService
from src.composition.service_container import ServiceContainer
from src.composition.chat_services import ChatServices
from src.composition.platform_kit import PlatformKit, register_late_platform
from src.composition.slack_adapter_factory import SlackAdapterFactory
from src.composition.telegram_adapter_factory import TelegramAdapterFactory
from src.composition.tutor_call_setup import build_kept_calls
from src.composition.user_agent_factory import UserAgentFactory
from src.composition.geo_mark_setup import build_geo_mark_service
from src.composition.user_data_export_setup import build_user_data_export, build_user_data_import
from src.composition.worker_setup import build_worker_tasks
from src.config.auth import AuthConfig
from src.config.environment import EnvironmentConfig, validate_telegram_config
from src.handlers.agent_worker_handler import AgentWorkerHandler
from src.handlers.worker_handler import WorkerHandler
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS
from src.infrastructure.agent_registry import AgentRegistry
from src.ports.cipher_port import CipherPort
from src.ports.project_store_port import ProjectStorePort
from src.ports.html_renderer_port import HtmlRendererPort
from src.services.agent_fallback_service import AgentFallbackService
from src.services.authentication_service import AuthenticationService
from src.services.auth_provider_registry import AuthProviderRegistry
from src.services.cabinet_fact_service import CabinetFactService
from src.services.account_lock_service import AccountLockService
from src.services.device_session_service import DeviceSessionService
from src.services.external_task_service import ExternalTaskService
from src.services.facts_pin_service import FactsPinService
from src.services.channel_link_service import ChannelLinkService
from src.services.inactive_user_check import InactiveUserCheck
from src.services.native_sign_in_service import NativeSignInService
from src.services.passkey_service import PasskeyService
from src.services.call_text_file_service import CallTextFileService
from src.services.fact_answer_service import FactAnswerService
from src.services.file_access_token_service import FileAccessTokenService
from src.services.invite_code_service import InviteCodeService
from src.services.language_preference_service import LanguagePreferenceService
from src.services.language_resolver import LanguageResolver
from src.services.localization_service import LocalizationService as _LocalizationService
from src.services.provider_registry import ProviderRegistry
from src.services.session_service import SessionService
from src.services.short_link_service import ShortLinkService
from src.services.task_dispatch_service import TaskDispatchService
from src.services.task_setup_service import TaskSetupService
from src.composition.deploy_topology import DeployTopology
from src.ports.fact_search_port import FactSearchPort
from src.ports.ranker_port import RankerPort
from src.services.credential_revocation_service import CredentialRevocationService
from src.services.drive_disconnect_service import DriveDisconnectService
from src.services.geo_mark_service import GeoMarkService
from src.services.oauth_connect_service import OAuthConnectService
from src.services.user_data_export_service import UserDataExportService
from src.services.user_data_import_service import UserDataImportService
from src.services.integration_reconnect_service import IntegrationReconnectService
from src.services.data_purge_window_service import DataPurgeWindowService
from src.services.user_notification_service import UserNotificationService
from src.utils.logger import logger


@dataclass
class ApplicationGraph:
    """What `build_application_graph` built: the handlers `main()` serves, what its blueprints take, and what to start and stop."""

    container: ServiceContainer
    agent_factory: UserAgentFactory
    coordinator: AgentCoordinator
    worker_handler: WorkerHandler
    agent_worker_handler: AgentWorkerHandler
    slack_adapter: HTTPModeAdapter
    telegram_adapter: Optional[TelegramWebhookAdapter]
    notification_service: UserNotificationService
    # consumed by main()'s blueprint calls and its voice, MCP, file-access, short-link and landing wiring
    user_repo: FirestoreUserRepository
    whitelist_repo: FirestoreWhitelistRepository
    account_repo: FirestoreAccountRepository
    invite_service: InviteCodeService
    cabinet_facts: CabinetFactService
    fact_answers: Optional[FactAnswerService]
    quota_service: FirestoreQuotaService
    alert_sink: Optional[SlackWebhookAdapter]
    session_service: SessionService
    device_sessions: DeviceSessionService    # revocable Cabinet sessions (CABINET_DEVICE_SESSIONS_RFC §7.1)
    passkeys: PasskeyService                 # passkey enrolment and sign-in (CABINET_DEVICE_SESSIONS_RFC §7.3)
    native_sign_in: NativeSignInService      # the native call app's one-time sign-in code (NATIVE_CALL_APP_RFC §5.2)
    facts_pin: FactsPinService               # the opt-in facts PIN and duress code (§7.7); routes in web/facts_pin_app.py
    account_lock: AccountLockService         # what follows the account lock (§7.8); fired by facts_pin
    channel_links: ChannelLinkService        # the fresh proof and facts PIN a Cabinet channel link needs (§7.3, §7.7)
    inactive_users: InactiveUserCheck        # the account-lock check main() gives /worker and the voice routes (§7.8)
    auth_service: AuthenticationService
    auth_registry: AuthProviderRegistry
    auth_config: AuthConfig
    deploy_topology: DeployTopology
    # the integration connect flow and the Cabinet's credential removal (MULTI_DRIVE_RFC §4.3, §5.2)
    connect_service: OAuthConnectService
    credential_revocation: CredentialRevocationService
    drive_disconnect_service: Optional[DriveDisconnectService]    # the Cabinet's drive disconnect (REQ-ARCH-34)
    task_setup_service: Optional[TaskSetupService]
    reconnect_service: IntegrationReconnectService
    purge_windows: DataPurgeWindowService      # the 24-hour deletion windows (decisions/disconnect_purge_24h.md)
    twilio_verify_client: Any
    task_dispatch: Optional[TaskDispatchService]
    file_token_service: FileAccessTokenService
    media_storage: Optional[GcsMediaAdapter]
    short_link_service: Optional[ShortLinkService]
    companion_extractor_runner: CompanionExtractorRunner
    call_text_files: CallTextFileService    # the web call's "keep as a file" (VOICE_CALL_LIVE_TEXT_RFC §4.11)
    tutor_calls: Optional[TutorCallService]  # a tutor call on its bound Learning project's words; None without the workspace
    call_feed: FeedHook     # hook 6 for the web call's setup: Learning's tutor call render (`coaching_setup.learning_feed`)
    call_bound_project: VoiceBoundProject   # what hook 6 is asked about: the open project the voice binding names
    tutor_courses: Optional[CourseChoiceService]    # the courses a tutor call can name; None without the projects' workspace
    geo_marks: Optional[GeoMarkService]     # the `$geo` page's routes (GEO_MARKS_RFC §4.5); None without a task queue
    external_tasks: Optional[ExternalTaskService]    # the external task queue (EXTERNAL_TASK_QUEUE_RFC); None without a task queue
    config_admin: ConfigAdminService         # the administration area's write service (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7)
    provider_catalogue: ProviderCatalogue    # the system page's read-only providers and tier models, shown beside the service's view
    user_data_export: UserDataExportService  # the GDPR export behind GET /api/user/export (facts-PIN guarded)
    user_data_import: UserDataImportService  # the index restore behind POST /api/user/import (facts-PIN guarded)
    memory_inbox: Optional[MemoryInbox]      # the memory inbox (MCP_MEMORY_SUBMISSIONS_RFC); None without a task queue
    owner_inbox: Optional[OwnerInbox]        # the owner inbox (VOICE_NOTES_RFC); None without a task queue
    language_service: LanguageResolver
    language_preferences: LanguagePreferenceService
    localization: _LocalizationService
    # the stored-secrets cipher and the verify-only digest key (SECRETS_AT_REST_RFC §2.6), consumed by main()'s MCP wiring
    cipher: CipherPort
    digest_key: bytes
    # needed by start() and shutdown()
    agent_task_queue: Optional[GcpTaskQueue]
    billing_agent: BillingAgent
    html_renderer: Optional[HtmlRendererPort]
    # the fact search (FACT_PROFILE_RFC §5); no caller yet
    fact_search: FactSearchPort
    projects: Projects    # project channels: store, session, history reader, type/module packages (§5.2, §5.7)
    # The voice MCP token kind's key (LELIK_VOICE_MCP_RFC §5.2), validated before anything else is built; consumed by
    # main()'s voice and MCP wiring. None: no key, every voice token refused. Never in a repr.
    voice_mcp_signing_key: Optional[str] = field(default=None, repr=False)
    # The one place atlas, loaded by start() so the first memory search does not pay for it.
    place_atlas: Optional[LazyAtlas] = None
    # The memory search's ranker (MEMORY_SEARCH_RANKING_RFC §3.6), warmed by start(); None without a Gemini key.
    search_ranker: Optional[RankerPort] = None

    async def start(self) -> None:
        """Create the agent-task queue if there is one, then start the billing agent and the agent factory.
        The place table is loaded first (about 6 s), so the first search of a new instance does not time out; beside it
        the search ranker makes its cold first call (seconds on a new instance; a failure is only logged)."""
        warm_ups: List[Awaitable[None]] = [self.place_atlas.warm()] if self.place_atlas is not None else []
        if self.search_ranker is not None:
            warm_ups.append(self.search_ranker.warm())
        await asyncio.gather(*warm_ups)
        if self.agent_task_queue is not None:
            await self.agent_task_queue.create_queue_if_not_exists()
            logger.info(f"📬 Agent task queue initialized: {self.agent_task_queue.queue_name}")
        await self.billing_agent.start()
        await self.agent_factory.start()

    async def shutdown(self) -> None:
        """Drain the session store's background tasks, then stop the factory, the billing agent and the renderer."""
        logger.info("🛑 Draining background tasks...")
        session_store = self.container.session_store
        if session_store._pending_tasks:
            await asyncio.gather(*list(session_store._pending_tasks), return_exceptions=True)
        await self.agent_factory.shutdown()
        await self.billing_agent.shutdown()
        if self.html_renderer:
            await self.html_renderer.stop()


def build_application_graph(config: dict, db_client: Any, packs: Optional[StoredPacks] = None) -> ApplicationGraph:
    """Build every non-web object of the main service from the settings, the Firestore client and the types' packs, as
    `main()` read them from the store (None: those of the packages' folders, for tests); starts nothing.
    One bundle per subsystem, in dependency order: a bundle a builder takes is a bundle built before it."""
    env_config = config["ENVIRONMENT_CONFIG"]
    boot = build_boot_checks(config, env_config)    # refuses the start before anything touches the database
    identity = build_identity(config, db_client, env_config, auth_config=boot.auth_config, digest_key=boot.digest_key,
                              cabinet_url=boot.deploy_topology.cabinet_url)
    ops = build_operations(config, topology=boot.deploy_topology)
    routing = build_session_routing(db_client, env_config, task_queue=ops.task_queue)
    documents = build_document_backends(config, parser=boot.parse_adapter)
    project_basis = build_project_basis(db_client, env_config, packs)   # the workspace checks registry lines with its guard
    logger.info("🏭 Initializing Service Container...")
    container = ServiceContainer(
        config=config, db_client=db_client, env_config=env_config, deploy_topology=boot.deploy_topology,
        account_repo=identity.account_repo, overflow_callback=routing.overflow_callback,
        alert_webhook=ops.alert_sink, cipher=boot.cipher,
        user_repo=identity.user_repo,      # the email classifier reads the user's configuration per batch
        bill_usage=True,                   # the one quota service, which bills the indexing job's account too
        document_backends=documents, registry_guard=project_basis.registry_guard)
    billing_agent = build_billing_agent(container.quota_service)
    projects = build_projects(db_client, env_config, session_store=container.session_store, users=identity.user_repo,
                              whitelist=identity.whitelist_repo, task_queue=ops.task_queue, basis=project_basis)
    coaching_reads = build_coaching_reads(project_basis, container.workspace_store)   # the types' services, once, and the programme reader over them (none until a type registers)
    container.history_reader, container.project_awaiting_answers, container.workspace_service = projects.history_reader, build_project_awaiting_answers(projects, container.notes_adapter), with_client_root(container.workspace_service, project_basis.coaching_registry, project_basis.coaching_store, coaching_reads.services, coaching_reads.reader)   # hook 3's `client/` (none until a type registers); hooks 1-2 after the project commands
    pilot = install_playbook_pilot(container, sessions=projects.sessions, gemini_api_key=config["GEMINI_API_KEY"], fallback_llm=container.claude_service if config.get("ANTHROPIC_API_KEY") else None, signal_cards=coaching_signal_cards(project_basis.coaching_registry))   # PROJECT_PLAYBOOK_PILOT, read once; off (None): every path as without it
    if container.workspace_store is not None:   # a project's rules live in the workspace
        container.project_prompts = ProjectPromptService(projects.store, container.workspace_store,  # §5.3: keyed
            playbook_skill_source(pilot, projects.packages), nonce_key=boot.digest_key, prefixes=projects.prefixes, registries=project_registries_source(projects.packages), prompt_parts=project_basis.prompt_parts, keeps_mode=projects.packages.keeps_mode)
    coordinator = _build_coordinator(container, ops, billing_agent)
    job_registry, image_registry, video_registry = _build_generation_registries(config, boot.deploy_topology, ops.task_queue)
    delivery = build_file_delivery(config, db_client, env_config, token_secret=boot.auth_config.oauth_session_secret,
                                   service_url=boot.deploy_topology.service_url)
    geoip = build_geoip(config, delivery.media_storage)   # the sign-in place (decisions/signin_location_geolite.md)
    languages = build_languages(config, user_repo=identity.user_repo, account_repo=identity.account_repo)
    notifications = build_notifications(config, db_client, env_config, coordinator=coordinator,
                                        session_store=container.session_store, media_storage=delivery.media_storage,
                                        link_service=delivery.link_service, languages=languages,
                                        inactive_users=identity.inactive_users,
                                        project_target=ProjectSessionTarget(routing.channel_binding_adapter, projects.sessions, identity.user_repo, keepalive=projects.keepalive_scheduler))
    main_setting = main_setting_source(container.config_service, container.context_builder)
    draft_events = build_draft_events(ops.task_queue, languages.localization_port, projects)
    project_commands = build_project_commands(
        projects, workspace=container.workspace_service, workspace_store=container.workspace_store,
        bindings=routing.channel_binding_service, session_store=container.session_store, users=identity.user_repo,
        route=routing.overflow_callback, batch_size=batch_size_source(container.config_service), events=draft_events,
        notification_state=notifications.state_repo, slack_client=notifications.slack_app.client,
        main_setting=main_setting, basis=project_basis, catalogue=container.config_service.built_in.catalogue)
    kept_calls = build_kept_calls(db_client, env_config, project_basis, identity.user_repo)   # with the owner inbox's one store
    container.project_run_hooks, coaching_engine = build_coaching_wiring(project_basis, coaching_reads, projects, identity.user_repo, project_commands, ops.task_queue, kept_calls.of)   # hooks 1-2 (the kernel's part, then Learning's) and the engine (COACHING_PLATFORM_RFC §5.4, §5.7), after the commands: the status mirror writes through their Passport writer
    drafts = build_project_drafts(
        db_client, env_config, projects, workspace=container.workspace_service,
        workspace_store=container.workspace_store, security=container.shared_security_port,
        events=draft_events,
        management=ProjectManagementDeps(commands=project_commands, bindings=routing.channel_binding_service,
                                         notification_state=notifications.state_repo,
                                         catalogue=container.config_service.built_in.catalogue,
                                         main_setting=main_setting,
                                         close_reminders=ProjectCloseReminders(
                                             notes=container.notes_adapter, users=identity.user_repo,
                                             recurrence=container.recurrence_adapter,
                                             notifier=notifications.service)))
    container.project_texts, container.project_management, container.project_structure = (
        drafts.texts, drafts.management, drafts.structure)
    device_auth = build_device_auth(db_client, env_config, session_service=identity.session_service,
                                    notification_service=notifications.service,
                                    oauth_redirect_uri=boot.auth_config.oauth_redirect_uri, cipher=boot.cipher,
                                    digest_key=boot.digest_key, geo=geoip.locator)
    jobs = build_background_jobs(container=container, coordinator=coordinator,
                                 notification_service=notifications.service, task_queue=ops.task_queue,
                                 delivery=delivery, user_repo=identity.user_repo, languages=languages)
    memory_search = build_memory_search(db_client, env_config, container=container, gemini_api_key=config["GEMINI_API_KEY"])
    external_tasks = build_external_task_service(
        db_client, env_config, task_queue=ops.task_queue, user_repo=identity.user_repo,
        inactive_users=identity.inactive_users, digest_key=boot.digest_key, cipher=boot.cipher,
        own_hosts=wake_own_hosts(config, boot.auth_config, boot.deploy_topology.service_url),
        effective_config=container.config_service.effective_for,
        files=build_task_files(container.file_conversion_service, delivery.media_storage))
    agents = build_agents(
        config, db_client, env_config, container=container, coordinator=coordinator, boot=boot, identity=identity, ops=ops,
        job_registry=job_registry, image_registry=image_registry, video_registry=video_registry, project_spend=projects.store, languages=languages,
        notification_service=notifications.service, memory_search=memory_search, external_tasks=external_tasks, projects=projects.sessions)
    coordinator.set_agent_factory(agents.factory)  # Enable lazy agent instantiation
    calls = build_companion_inbox(
        db_client, env_config, container=container, boot=boot, identity=identity, ops=ops, documents=documents, delivery=delivery,
        languages=languages, notifications=notifications, device_auth=device_auth, agents=agents, projects=projects, basis=project_basis,
        key_version=config.get("VOICE_NOTE_KMS_KEY_VERSION"), kept=kept_calls, coaching=coaching_engine)
    companions, owner_inbox = calls.companions, calls.owner_inbox
    config_admin = build_config_admin(container=container, identity=identity, device_auth=device_auth, agents=agents.factory)
    drive_notes = command_drive_note_service(container.drive_note_service, container.drive_notes_enabled)
    integrations = build_integrations(db_client, env_config, container=container, boot=boot, ops=ops,
                                      user_repo=identity.user_repo, notification_service=notifications.service,
                                      languages=languages, ensure_agents=agents.factory.ensure_agents_for_user)
    memory = build_memory(db_client, env_config, container=container, coordinator=coordinator,
                          agent_factory=agents.factory, identity=identity, ops=ops, routing=routing,
                          memory_search=memory_search, notifications=notifications, languages=languages,
                          external_tasks=external_tasks, owner_inbox_choices=owner_inbox.choices if owner_inbox is not None else (), confirmations=build_command_confirmations(container, drive_notes, notifications.project_target),
                          project_save_choice=(ProjectDraftSaveChoice(drafts.service, projects.store,
                                                                      languages.resolver, languages.localization_port)
                                               if drafts.service is not None else None))
    user_data_export = build_user_data_export(db_client, env_config, container=container, user_repo=identity.user_repo,
                                              account_repo=identity.account_repo,
                                              projects=projects.store, inbox=projects.inbox, awaiting_answers=projects.awaiting_answers, coaching=coaching_export(project_basis.coaching_store))
    user_data_import = build_user_data_import(db_client, env_config, container=container, user_repo=identity.user_repo)
    chat, slack_adapter = _build_slack(config, db_client, container=container, coordinator=coordinator, boot=boot,
                                       identity=identity, ops=ops, routing=routing, documents=documents,
                                       delivery=delivery, languages=languages, notifications=notifications,
                                       agents=agents, memory=memory, device_sessions=device_auth.sessions,
                                       facts_pin=device_auth.facts_pin, drive_notes=drive_notes, external_tasks=external_tasks,
                                       projects=projects.sessions, project_folds=projects.fold_scheduler,
                                       project_keepalive=projects.keepalive_scheduler,
                                       project_commands=project_commands, project_drafts=drafts.service, owner_inbox=owner_inbox.chat if owner_inbox is not None else None)
    talk_reader = build_talk_reader(agents.factory, container.prompt_content_store)
    worker_handler = _build_worker_handler(
        db_client, env_config, container=container, identity=identity, ops=ops, delivery=delivery,
        notifications=notifications, jobs=jobs, companions=companions, agents=agents, integrations=integrations,
        memory=memory, video_registry=video_registry, languages=languages, slack_adapter=slack_adapter,
        external_tasks=external_tasks, owner_inbox=owner_inbox, project_fold=_project_fold_task(container, projects, agents, project_basis, coaching_reads.reader, coaching_engine, talk_reader),
        project_store=projects.store, project_keepalive=build_project_keepalive(projects=projects, factory=agents.factory), geoip_download=geoip.download, coaching=coaching_engine, plan_checker=build_plan_checker(agents.factory, container.skill_file_resolver, container.prompt_content_store), talk_reader=talk_reader)
    telegram_adapter = _build_telegram(db_client, env_config, chat=chat, container=container, identity=identity,
                                       ops=ops, languages=languages, notifications=notifications,
                                       worker_handler=worker_handler)
    return ApplicationGraph(
        container=container, agent_factory=agents.factory, coordinator=coordinator, worker_handler=worker_handler,
        agent_worker_handler=jobs.agent_worker_handler, slack_adapter=slack_adapter, telegram_adapter=telegram_adapter,
        notification_service=notifications.service,
        user_repo=identity.user_repo, whitelist_repo=identity.whitelist_repo, account_repo=identity.account_repo,
        invite_service=identity.invite_service, cabinet_facts=memory.cabinet_facts, fact_answers=memory.fact_answers,
        quota_service=container.quota_service, alert_sink=ops.alert_sink, session_service=identity.session_service,
        device_sessions=device_auth.sessions, passkeys=device_auth.passkeys, facts_pin=device_auth.facts_pin,
        account_lock=device_auth.account_lock, channel_links=device_auth.channel_links, inactive_users=identity.inactive_users,
        auth_service=identity.auth_service, auth_registry=identity.auth_registry, auth_config=boot.auth_config,
        deploy_topology=boot.deploy_topology, native_sign_in=device_auth.native_sign_in,
        connect_service=integrations.connect, credential_revocation=integrations.credential_revocation,
        drive_disconnect_service=integrations.drive_disconnect, task_setup_service=integrations.task_setup,
        reconnect_service=integrations.reconnect, purge_windows=integrations.purge_windows,
        twilio_verify_client=identity.twilio_verify_client,
        task_dispatch=jobs.task_dispatch, file_token_service=delivery.file_token_service,
        media_storage=delivery.media_storage, short_link_service=delivery.short_link_service,
        companion_extractor_runner=companions.extractor_runner, call_text_files=companions.call_text_files,
        tutor_calls=companions.tutor_calls, call_feed=learning_feed(companions.tutor_calls), call_bound_project=VoiceBoundProject(identity.user_repo, projects.store), tutor_courses=companions.courses, geo_marks=chat.geo_mark_service,
        external_tasks=external_tasks, user_data_export=user_data_export, user_data_import=user_data_import,
        memory_inbox=memory.memory_inbox, owner_inbox=owner_inbox,
        config_admin=config_admin, provider_catalogue=container.config_service.built_in.catalogue,
        language_service=languages.resolver, language_preferences=agents.language_preferences,
        localization=languages.localization, cipher=boot.cipher, digest_key=boot.digest_key,
        agent_task_queue=ops.task_queue, billing_agent=billing_agent,
        html_renderer=notifications.html_renderer, fact_search=memory_search.fact_search,
        place_atlas=memory_search.place_atlas, search_ranker=memory_search.ranker,
        voice_mcp_signing_key=boot.voice_mcp_signing_key, projects=projects,
    )


# ----------------------------------------------------------------------------------------------------------------------
# The steps kept in this module: the Registry pattern's and the router-factory cycle's calls are allowlisted here
# (late_wiring_calls_allowlist.txt), and the graph tests patch the chat and platform names in this module.

def _build_coordinator(container: ServiceContainer, ops: Operations, billing_agent: BillingAgent) -> AgentCoordinator:
    """The coordinator over every declared agent, with the container's file-ref resolver for specialist delegation and
    the billing agent registered; the agent factory is bound to it once built."""
    logger.info("🎯 Initializing Agent Registry and Coordinator...")
    agent_registry = AgentRegistry()
    for descriptor in ALL_DESCRIPTORS:
        agent_registry.register(descriptor)
    coordinator = AgentCoordinator(
        registry=agent_registry,
        task_queue=ops.task_queue,
        file_ref_resolver=(
            container.file_conversion_service.prefetch if container.file_conversion_service else None
        ),
        alert_sink=ops.alert_sink,
        effective_config=container.config_service.effective_for,
    )
    coordinator.register_agent(billing_agent)
    return coordinator


def _build_generation_registries(config: dict, topology: DeployTopology, task_queue: Optional[GcpTaskQueue]) -> Tuple[
        ProviderRegistry, ProviderRegistry, ProviderRegistry]:
    """The deep research, image and video provider registries.

    Deep research has one provider, "claude" (a Cloud Run Job); its adapter maps tier to model itself, and
    CLAUDE_DEEP_RESEARCH_MODEL pins a model. Image and video reuse the XAI_API_KEY of the
    Grok LLM adapter behind their own ports (IMAGE_GENERATION_RFC §3.6-3.7, VIDEO_GENERATION_RFC §3.5-3.6); the video
    adapter takes the raw task queue (adapters depend on ports only) to enqueue its first poll tick."""
    job_registry = ProviderRegistry()
    if config.get("ANTHROPIC_API_KEY") and config.get("GOOGLE_CLOUD_PROJECT"):
        cloud_jobs_adapter = CloudRunJobsAdapter(project=config["GOOGLE_CLOUD_PROJECT"], region=topology.region)
        job_registry.register("claude", ClaudeDeepResearchAdapter(
            job_runner=cloud_jobs_adapter,
            job_name=f"alek-research-job-{topology.queue_suffix}",
            model_override=os.getenv("CLAUDE_DEEP_RESEARCH_MODEL"),
        ))
        logger.info("🔬 Deep research adapter registered: provider=claude (Cloud Run Job)")

    image_registry = ProviderRegistry()
    video_registry = ProviderRegistry()
    if config.get("XAI_API_KEY"):
        image_registry.register("grok", GrokImageAdapter(api_key=config["XAI_API_KEY"]))
        video_registry.register("grok", GrokVideoAdapter(api_key=config["XAI_API_KEY"], task_queue=task_queue))
        logger.info("🎨 Image and video generation adapters registered: provider=grok")
    else:
        logger.info("ℹ️ Image and video generation not configured (XAI_API_KEY not set)")
    return job_registry, image_registry, video_registry


def _build_slack(config: dict, db_client: Any, *, container: ServiceContainer, coordinator: AgentCoordinator,
                 boot: BootChecks, identity: Identity, ops: Operations, routing: SessionRouting,
                 documents: DocumentBackends, delivery: FileDelivery, languages: Languages,
                 notifications: Notifications, agents: Agents, memory: Memory,
                 device_sessions: DeviceSessionService,
                 facts_pin: FactsPinService, drive_notes: Optional[DriveNoteService],
                 external_tasks: Optional[ExternalTaskService] = None,
                 owner_inbox: Optional[OwnerInboxChat] = None,
                 projects: Optional[ProjectSessionService] = None,
                 project_folds: Optional[ProjectFoldScheduler] = None,
                 project_keepalive: Optional[ProjectKeepaliveScheduler] = None,
                 project_commands: Optional[ProjectCommandService] = None,
                 project_drafts: Optional[ProjectDraftService] = None) -> Tuple[ChatServices, HTTPModeAdapter]:
    """The ConversationHandler dependencies both platforms share, held once, and the Slack adapter over them and the
    notifications' Slack app. The fallback service (Smart failed or timed out → Quick → a synthetic apology) is built
    here for the chat handlers only."""
    logger.info("🔌 Initializing Slack Adapter...")
    _consolidation_service = memory.consolidation_service
    geo_marks = build_geo_mark_service(
        config, db_client, config["ENVIRONMENT_CONFIG"], digest_key=boot.digest_key,
        service_url=boot.deploy_topology.service_url, session_store=container.session_store,
        channel_factory=notifications.channel_factory, task_queue=ops.task_queue, user_repo=identity.user_repo,
        localization_port=languages.localization_port, inactive_users=identity.inactive_users)
    chat = ChatServices(
        coordinator=coordinator,
        agent_factory=agents.factory,
        consolidation_queue=routing.consolidation_queue,
        consolidation_config=config.get("CONSOLIDATION"),
        consolidation_service=_consolidation_service,
        audio_service=documents.transcriber,
        notification_service=notifications.service,
        localization=languages.localization,
        file_conversion_service=container.file_conversion_service,
        fallback_service=AgentFallbackService(coordinator=coordinator, alert_webhook=ops.alert_sink),
        short_link_service=delivery.short_link_service,
        skill_service=container.skill_service,
        skill_reader=container.skill_file_resolver,
        memory_fact_service=container.memory_fact_service,
        fact_answers=memory.fact_answers,
        drive_note_service=drive_notes,
        long_turn_service=agents.long_turn_service,
        doc_delivery_service=delivery.doc_delivery_service,
        geo_mark_service=geo_marks,
        device_sessions=device_sessions,
        facts_pin=facts_pin,
        external_tasks=external_tasks,
        task_send_buttons=memory.task_send_buttons,
        confirmations=memory.confirmations,   # the commands confirmed by code, shared with the confirm button
        accounts=identity.account_repo,
        guide_page_url=boot.deploy_topology.cabinet_guide_url,
        projects=projects,
        project_folds=project_folds,
        project_keepalive=project_keepalive,
        project_commands=project_commands,
        owner_inbox=owner_inbox,
        project_drafts=project_drafts,
    )
    slack_adapter = SlackAdapterFactory.create_adapter(
        app=notifications.slack_app,
        config=config,
        deploy_topology=boot.deploy_topology,
        chat=chat,
        iam_service=identity.iam_service,
        session_store=container.session_store,
        db_client=db_client,
        language_service=languages.resolver,
        channel_binding_service=routing.channel_binding_service,
        worker_queue=ops.task_queue,
        rich_content_service=notifications.slack_kit.rich_content,
    )
    slack_adapter.register_handlers()
    return chat, slack_adapter


def _build_worker_handler(db_client: Any, env_config: EnvironmentConfig, *, container: ServiceContainer,
                          identity: Identity, ops: Operations, delivery: FileDelivery, notifications: Notifications,
                          jobs: BackgroundJobs, companions: Companions, agents: Agents, integrations: Integrations,
                          memory: Memory, video_registry: ProviderRegistry, languages: Languages,
                          slack_adapter: HTTPModeAdapter,
                          external_tasks: Optional[ExternalTaskService],
                          project_fold: Optional[ProjectFold] = None,
                          project_store: Optional[ProjectStorePort] = None,
                          project_keepalive: Optional[ProjectKeepalive] = None,
                          owner_inbox: Optional[OwnerInbox] = None,
                          geoip_download: Optional[Callable[[], Awaitable[bytes]]] = None,
                          coaching: Optional[CoachingEngine] = None,
                          plan_checker: Optional[PlanChecker] = None, talk_reader: Optional[AskModel] = None) -> WorkerHandler:
    """`/worker`: Cloud Tasks is at-least-once, so claims keyed by task name stop a redelivered task from running twice
    (a claim whose attempt died is taken over by the retry; the 1 h TTL is garbage collection and the done-window, not
    the liveness rule). Built after the Slack adapter, whose queued-event entry it takes."""
    user_repo, ensure_agents = identity.user_repo, agents.factory.ensure_agents_for_user
    return WorkerHandler(
        task_claims=FirestoreTaskClaimStore(
            db_client=db_client,
            collection_name=env_config.worker_task_dedup_collection,
            ttl_seconds=3600,
        ),
        agent_worker_handler=jobs.agent_worker_handler,
        email_indexing_service=container.email_indexing_service,
        consolidation_service=memory.consolidation_service,
        agent_factory=agents.factory,
        user_repo=user_repo,
        task_dispatch=jobs.task_dispatch,
        task_setup=integrations.task_setup,
        task_indexing=container.task_indexing,
        reminders_service=jobs.reminders,
        drive_sync_scheduler=integrations.drive_sync_scheduler,
        fact_lifecycle_sweep=memory.fact_lifecycle_sweep,
        fact_review=memory.fact_review,
        interactive_choice=memory.interactive_choice,
        reconnect=integrations.reconnect,
        gmail_reconnect_flag=integrations.gmail_reconnect_flag,
        slack_worker=slack_adapter.handle_queued_event,
        tasks=build_worker_tasks(
            notes_port=container.notes_adapter, user_repo=user_repo, ensure_agents=ensure_agents,
            notification_service=notifications.service, alert_sink=ops.alert_sink,
            task_dispatch=jobs.task_dispatch, video_registry=video_registry, quota_service=container.quota_service,
            media_storage=delivery.media_storage, link_service=delivery.link_service,
            short_link_service=delivery.short_link_service, email_review=container.email_review_service,
            # One review per user per local date; 48 h outlives the 3 h window and the date edge.
            daily_review_marks=FirestoreDedupStore(
                db_client=db_client,
                collection_name=env_config.worker_task_dedup_collection,
                ttl_seconds=172800,
            ),
            gmail_reconnect_flag=integrations.gmail_reconnect_flag,
            language_service=languages.resolver, system_default_language=languages.system_default,
            account_repo=identity.account_repo, geo_mark_turn=slack_adapter.handle_geo_mark_turn,
            external_tasks=external_tasks, workspace=container.workspace_service,
            memory_inbox=memory.memory_inbox, effective_config=container.config_service.effective_for,
            project_fold=project_fold, project_store=project_store, workspace_store=container.workspace_store,
            # One turn per project draft and outcome; 7 days outlive the draft's own life.
            draft_event_marks=FirestoreDedupStore(
                db_client=db_client, collection_name=env_config.worker_task_dedup_collection,
                ttl_seconds=DRAFT_EVENT_MARK_TTL_S),
            project_keepalive=project_keepalive, owner_inbox=owner_inbox, geoip_download=geoip_download,
            coaching=coaching, plan_checker=plan_checker, talk_reader=talk_reader),
    )


def _project_fold_task(container: ServiceContainer, projects: Projects, agents: Agents, basis: ProjectBasis,
                       reader: ProgrammeReader, engine: Optional[CoachingEngine] = None, talk_reader: Optional[AskModel] = None) -> Optional[ProjectFold]:
    """The `project_fold` runner's parts, with hook 8 over the graph's programme reader and hook 9 over the engine's write; hook 10 keeps a talk only when `talk_reader` is there to read it; None without a workspace (the task then answers 501)."""
    if container.workspace_service is None or container.workspace_store is None:
        return None
    writing = {"folds": engine.folds} if engine is not None and engine.folds else {}      # none: hook 8 alone, as before
    return build_project_fold(projects=projects, workspace=container.workspace_service,
                              workspace_store=container.workspace_store, factory=agents.factory,
                              texts=container.project_texts, awaiting_answers=container.project_awaiting_answers,
                              records=coaching_fold_records(basis.coaching_registry, basis.coaching_store, reader, **writing),
                              writes=coaching_fold_writes(basis.coaching_registry, basis.coaching_store, reader, engine.write, engine.folds, engine.fold_ends) if engine is not None else no_fold_writes,
                              writes_at_fold=frozenset(writing.get("folds", ())),
                              talk_leaves=engine.talk_reads.talk_leaves if engine is not None and engine.talk_reads is not None and talk_reader is not None else no_talk_leaves,
                              handoff_anew=frozenset(d.package for d in basis.coaching_registry.descriptors()))


def _build_telegram(db_client: Any, env_config: EnvironmentConfig, *, chat: ChatServices, container: ServiceContainer,
                    identity: Identity, ops: Operations, languages: Languages, notifications: Notifications,
                    worker_handler: WorkerHandler) -> Optional[TelegramWebhookAdapter]:
    """Telegram, when configured. All or nothing (owner ruling): the adapter and its media adapter are built first; the
    late platform binding (notifications, channels, the worker's queued-update entry) runs only after both exist, so it
    is built last. A failure is logged and the bot runs without Telegram."""
    telegram_config = validate_telegram_config()
    if not telegram_config:
        logger.info("ℹ️ Telegram not configured (TELEGRAM_BOT_TOKEN not set)")
        return None
    logger.info("🤖 Initializing Telegram adapter...")
    try:
        dedup_store = FirestoreDedupStore(db_client=db_client, collection_name=env_config.event_dedup_collection)
        # One Bot, one media adapter, one RichContentService: shared by the chat handler and the notification service
        telegram_media_adapter = TelegramMediaAdapter(bot=Bot(telegram_config["token"]))
        telegram_rich_content = RichContentService(media_port=telegram_media_adapter,
                                                   html_renderer=notifications.html_renderer)
        telegram_adapter = TelegramAdapterFactory.create_adapter(
            token=telegram_config["token"],
            webhook_secret=telegram_config["webhook_secret"],
            dedup_store=dedup_store,
            session_store=container.session_store,
            chat=chat,
            iam_service=identity.iam_service,
            language_service=languages.resolver,
            task_queue=ops.task_queue,
            rich_content_service=telegram_rich_content,
        )
    except Exception as e:
        logger.error(f"❌ Failed to initialize Telegram adapter: {e}", exc_info=True)
        logger.warning("🤖 Bot will continue without Telegram support")
        return None
    register_late_platform(
        PlatformKit(
            platform="telegram",
            media=telegram_media_adapter,
            rich_content=telegram_rich_content,
            channel=partial(_make_telegram_channel, telegram_adapter),
        ),
        notifications=notifications.service,
        channels=notifications.channel_factory,
        worker=worker_handler,
        queued_update=telegram_adapter.handle_queued_update,
    )
    return telegram_adapter


def _make_telegram_channel(adapter, channel_id):
    try:
        return TelegramResponseChannel(
            bot=adapter.bot,
            chat_id=int(channel_id),
        )
    except (ValueError, TypeError) as e:
        logger.error(
            f"[NotificationFactory] Invalid Telegram chat_id "
            f"'{channel_id}': {e}"
        )
        return None
