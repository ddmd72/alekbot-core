"""Project channels (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.2): the project store, the project session service and
the history reader that serves `project:` ids from it and every other id from the session store, and the project type
and module packages (§5.7), read from `src/skills/projects/` once at startup and never added to the skills catalog
(a package that does not compose fails startup), the fold's trigger scheduler (§5.5) and the prompt-cache keep-alive's
ping scheduler (decisions/project_cache_keepalive.md; both None without a task queue).
Built after the `ServiceContainer` (the reader takes its session store), from the store and the packages
`build_project_basis` builds before it: the container's workspace service checks a registry line when the agent writes
it, and which path is a registry is the project's (`ProjectRegistryGuard`). `build_project_commands` builds the `$project`
service (§5.6) once the notifications exist (it reads their state store and posts nothing); `project_skill_source` is
what the project block's procedure is read from (the type's `SKILL.md` and the modules' `AGENT.md`, §5.7)."""
import os
from dataclasses import dataclass, replace
from typing import Any, Awaitable, Callable, FrozenSet, List, Optional, Tuple, TypeVar, Union

from ..adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from ..adapters.firestore_coaching_store import FirestoreCoachingStore
from ..adapters.firestore_project_awaiting_answers import FirestoreProjectAwaitingAnswers
from ..adapters.firestore_project_inbox import FirestoreProjectInbox
from ..adapters.firestore_project_store import FirestoreProjectStore
from ..adapters.slack.channel_info_adapter import SlackChannelInfoAdapter
from ..config.environment import EnvironmentConfig
from ..domain.coaching.registry import CoachingRegistry
from ..domain.coaching_hooks import PromptPartsHook, joined_lifecycle, no_lifecycle
from ..domain.llm import Message
from ..domain.project import Project, ProjectExecutionSetting
from ..domain.project_packages import ProjectPackages
from ..domain.project_catalogue_write import record_tool_for
from ..domain.project_template import LedgerFile, ProjectType, TemplateError
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.user import PerformanceTier
from ..infrastructure.project_flags import cache_keepalive_enabled
from ..infrastructure.turn_key import draw_turn_key
from ..ports.notification_state_port import NotificationStatePort
from ..ports.session_store import SessionStore
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.channel_binding_service import ChannelBindingService
from ..services.channel_session_handoff import ChannelSessionHandoff
from ..services.project_command_service import (ProjectCommandEvents, ProjectCommandQueues, ProjectCommandService,
                                                TypeExecution, no_type_execution)
from ..services.project_fold_scheduler import DEFAULT_CEILING_TOKENS, ProjectFoldScheduler
from ..services.project_keepalive_scheduler import ProjectKeepaliveScheduler
from ..services.project_owner_access import ProjectOwnerAccess
from ..services.project_prompt_service import RegistrySource, SkillSource
from ..services.project_registry_guard import ProjectRegistryGuard
from ..services.project_prefix_service import ProjectPrefixService
from ..services.project_session_service import ProjectSessionService
from ..services.coaching_types.learning.tutor_binding_service import TutorBindingService
from ..services.workspace_service import WorkspaceService
from ..services.project_awaiting_answers_service import ProjectAwaitingAnswersService
from ..utils.logger import logger
from .coaching_setup import (COACHING_TYPES, StoredPacks, build_coaching_kernel, build_coaching_store, coaching_prompt_parts, learning_lifecycle,
                             learning_packs, programme_lifecycle)
from .project_history_reader import ProjectHistoryReader

FOLD_IDLE_ENV = "PROJECT_FOLD_IDLE_S"
FOLD_CEILING_ENV = "PROJECT_FOLD_CEILING_TOKENS"
_Default = TypeVar("_Default", int, None)


def fold_knob(name: str, default: _Default) -> Union[int, _Default]:
    """An optional fold knob (`os.getenv`, read once when the graph is built): a whole number of 0 or more; unset,
    empty, unparsable or negative is the default (the last two with one WARNING). `PROJECT_FOLD_IDLE_S` is read with
    the default None: unset, the idle fold's delay follows the cache schedule (`ProjectFoldScheduler.idle_delay_s`)."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("[ProjectFold] %s=%r is not a whole number; %s is used", name, raw, default)
        return default
    if value < 0:
        logger.warning("[ProjectFold] %s=%d is negative; %s is used", name, value, default)
        return default
    return value


# The coaching types whose programme is registered (COACHING_PLATFORM_RFC §5.7): a project of any other coaching type is
# refused at creation and at reopen (`ProjectPackages.coaching_refusal`). Read from `COACHING_TYPES`, so a type is never
# open for projects without its programme, nor the reverse.
REGISTERED_COACHING_TYPES: FrozenSet[ProjectType] = frozenset(ProjectType(entry.package) for entry in COACHING_TYPES)


@dataclass(frozen=True)
class ProjectBasis:
    """What the projects are built on and the workspace service needs first: the one project store, the packages and
    the registry guard over both."""
    store: FirestoreProjectStore
    packages: ProjectPackages
    registry_guard: ProjectRegistryGuard
    coaching_store: FirestoreCoachingStore      # the coaching kernel's store (hooks, day run and the data export)
    coaching_registry: CoachingRegistry         # the registered coaching types (`COACHING_TYPES`): hooks 1 and 2
    prompt_parts: PromptPartsHook               # hook 7, for the project prompt service (no-op with no type registered)


def build_project_basis(db_client: Any, env_config: EnvironmentConfig, packs: Optional[StoredPacks] = None) -> ProjectBasis:
    """`packs` are the coaching types' packs as read from the store; None takes those of the packages' folders."""
    store = FirestoreProjectStore(db_client, env_config.projects_collection, draw_key=draw_turn_key)
    packages = replace(
        load_project_packages(PROJECT_PACKAGES_ROOT), registered_coaching_types=REGISTERED_COACHING_TYPES,
        default_executions={ProjectType(e.package): e.execution for e in COACHING_TYPES if e.execution is not None},
        general_execution=PROJECT_DEFAULT_EXECUTION)
    if packs is None:
        learning_packs(packages)   # a type's own data is parsed by its code: a pack that does not parse refuses startup
    coaching = build_coaching_kernel(packages, packs=packs)   # the coaching types validated: any problem refuses startup (§7.5)
    coaching_store = build_coaching_store(db_client, env_config, coaching)
    return ProjectBasis(store=store, packages=packages, registry_guard=ProjectRegistryGuard(store, packages),
                        coaching_store=coaching_store, coaching_registry=coaching,
                        prompt_parts=coaching_prompt_parts(coaching, coaching_store))


@dataclass(frozen=True)
class Projects:
    store: FirestoreProjectStore
    sessions: ProjectSessionService
    history_reader: ProjectHistoryReader
    packages: ProjectPackages    # the type and module packages a project's template is composed from
    fold_scheduler: Optional[ProjectFoldScheduler] = None   # the fold's triggers; None without a task queue
    # The prompt-cache keep-alive's pings (kill switch PROJECT_CACHE_KEEPALIVE, read at each call); None without a queue.
    keepalive_scheduler: Optional[ProjectKeepaliveScheduler] = None
    # What other places hand to a project (PROJECT_INBOX_RFC), under each project's record; `sessions` holds it too.
    inbox: Optional[FirestoreProjectInbox] = None
    # The generation's one prefix (decisions/project_prefix_frozen_per_generation.md): the project prompt service hands
    # it to Smart with every project it loads.
    prefixes: Optional[ProjectPrefixService] = None
    # The project's awaiting-answers list (the bot's short-term memory of what it asked and waits on), under each project's record.
    awaiting_answers: Optional[FirestoreProjectAwaitingAnswers] = None
    # The voice tutor's one binding to a Learning project (the user's record); None without the user repository.
    tutor_binding: Optional[TutorBindingService] = None


def build_projects(db_client: Any, env_config: EnvironmentConfig, *, session_store: SessionStore,
                   users: Optional[UserRepository] = None,
                   whitelist: Optional[WhitelistRepository] = None,
                   task_queue: Optional[TaskQueue] = None, basis: Optional[ProjectBasis] = None) -> Projects:
    basis = basis if basis is not None else build_project_basis(db_client, env_config)
    store = basis.store
    # A member's message is stored only while the owner is active and whitelisted (read fresh, §5.1).
    access = ProjectOwnerAccess(users, whitelist) if users is not None and whitelist is not None else None
    inbox = FirestoreProjectInbox(db_client, env_config.projects_collection)
    sessions = ProjectSessionService(store, draw_key=draw_turn_key,
                                     owner_allowed=access.allowed if access is not None else None, inbox=inbox,
                                     hints_stay=basis.coaching_registry.hints_stay())
    awaiting_answers = FirestoreProjectAwaitingAnswers(db_client, env_config.projects_collection)
    return Projects(store=store, sessions=sessions, inbox=inbox, awaiting_answers=awaiting_answers, prefixes=ProjectPrefixService(store),
                    tutor_binding=TutorBindingService(users) if users is not None else None,
                    history_reader=ProjectHistoryReader(session_store, sessions),
                    packages=basis.packages,
                    fold_scheduler=ProjectFoldScheduler(
                        task_queue, store, idle_s=fold_knob(FOLD_IDLE_ENV, None),
                        ceiling_tokens=fold_knob(FOLD_CEILING_ENV, DEFAULT_CEILING_TOKENS),
                        keepalive_enabled=cache_keepalive_enabled)
                    if task_queue is not None else None,
                    keepalive_scheduler=(ProjectKeepaliveScheduler(task_queue, cache_keepalive_enabled)
                                         if task_queue is not None else None))


def build_project_awaiting_answers(projects: Projects, notes: Any) -> Optional[ProjectAwaitingAnswersService]:
    """The awaiting-answers list's service: the store and the owner's reminder notes (a check day sets one). None without the store."""
    if projects.awaiting_answers is None:
        return None
    return ProjectAwaitingAnswersService(store=projects.awaiting_answers, notes=notes)


def project_skill_source(packages: ProjectPackages) -> SkillSource:
    """The project block's procedure for a project: its type's skill text (a registered coaching type's with what its
    steps share), the common text and its modules' agent texts (the text is its own version, so an attach rebuilds the
    block). None when there is no text, or when the record names a type or module no package holds (logged at ERROR: the
    block then carries no procedure)."""
    def source(project: Project) -> Optional[Tuple[str, str]]:
        try:
            text = packages.skill_text(project.template, [m.name for m in project.modules])
        except TemplateError as e:
            logger.error("[ProjectPrompt] no procedure for %s: %s", project.record_id, e)
            return None
        return (text, text) if text.strip() else None
    return source


def project_registries_source(packages: ProjectPackages) -> RegistrySource:
    """The registries a project's record tools write, from its composed template (its catalogues, Learning's files):
    Smart declares the tools from them (decision project_catalogue_tool.md). None when the template does not compose
    (logged at ERROR, as the procedure's source does): the block then carries no procedure either, so a module's text
    that tells the agent to use a tool never ships without the tool."""
    def source(project: Project) -> Optional[Tuple[LedgerFile, ...]]:
        try:
            template = packages.compose(project.slug, project.template,
                                        [(m.name, m.composition_params()) for m in project.modules])
        except TemplateError as e:
            logger.error("[ProjectPrompt] no procedure and no record tools for %s: %s", project.record_id, e)
            return None
        return tuple(r for r in template.registries() if record_tool_for(r) is not None)
    return source


def main_setting_source(config_service: Any, context_builder: Any) -> Callable[[str], Awaitable[ProjectExecutionSetting]]:
    """The user's current main-agent setting (Smart's provider, tier and thinking effort): a new project's setting."""
    async def main_setting(user_id: str) -> ProjectExecutionSetting:
        effective = await config_service.effective_for(user_id)
        return ProjectExecutionSetting(provider=context_builder.resolve_provider_name("smart", effective),
                                       tier=effective.agent_tier("smart"),
                                       thinking_effort=effective.agent_thinking("smart"))
    return main_setting


# The setting a project created by `$project` runs on (owner decision 2026-12-08): OpenAI at PERFORMANCE, thinking
# effort high. Configuration, not a model: the adapter's tier map names the model. The projects specialist proposes
# its own setting (a tool argument), starting from the same default by its prompt (COGNITIVE_PROCESS_PROJECTS).
PROJECT_DEFAULT_EXECUTION = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE,
                                                    thinking_effort="high")


def project_default_source(main_setting: Callable[[str], Awaitable[ProjectExecutionSetting]],
                           catalogue: ProviderCatalogue) -> Callable[[str], Awaitable[ProjectExecutionSetting]]:
    """A new project's setting: `PROJECT_DEFAULT_EXECUTION` where its provider is one Smart may run on and this
    deployment has models for, else the owner's main setting (`main_setting`), so a deployment without that provider
    still creates projects that run."""
    available = _runs_here(PROJECT_DEFAULT_EXECUTION, catalogue)

    async def project_default(user_id: str) -> ProjectExecutionSetting:
        return PROJECT_DEFAULT_EXECUTION if available else await main_setting(user_id)
    return project_default


def _runs_here(setting: ProjectExecutionSetting, catalogue: ProviderCatalogue) -> bool:
    """Smart may run on the setting's provider and this deployment has models for it."""
    return (setting.provider in catalogue.allowed_providers.get("smart", ())
            and bool(catalogue.models.get(setting.provider)))


def type_default_source(packages: ProjectPackages, catalogue: ProviderCatalogue) -> TypeExecution:
    """The setting a project the command creates starts on when its type has one of its own
    (`ProjectPackages.default_execution`), where its provider runs here; None otherwise: the command then takes
    `project_default_source`."""
    def type_default(project_type: str) -> Optional[ProjectExecutionSetting]:
        setting = packages.default_execution(project_type)
        return setting if setting is not None and _runs_here(setting, catalogue) else None
    return type_default


def batch_size_source(config_service: Any) -> Callable[[], Awaitable[int]]:
    """The consolidation batch size, read at each hand-off (the chunk of a bound channel's session)."""
    async def batch_size() -> int:
        return int((await config_service.effective_for_system()).consolidation_batch_size)
    return batch_size


VISIBILITY_CHECK_KNOB = "PROJECT_CHANNEL_VISIBILITY_CHECK"


def build_project_commands(projects: Projects, *, workspace: Optional[WorkspaceService],
                           workspace_store: Optional[WorkspaceStorePort], bindings: ChannelBindingService,
                           session_store: SessionStore, route: Callable[[str, str, List[Message]], Awaitable[None]],
                           batch_size: Callable[[], Awaitable[int]], notification_state: NotificationStatePort,
                           slack_client: Any = None,
                           main_setting: Callable[[str], Awaitable[ProjectExecutionSetting]],
                           users: Optional[UserRepository] = None,
                           events: Optional[ProjectCommandEvents] = None,
                           basis: Optional[ProjectBasis] = None,
                           catalogue: Optional[ProviderCatalogue] = None) -> Optional[ProjectCommandService]:
    """The `$project` service; None without working files (a project's files live there). `main_setting` is the owner's
    main setting. With the `catalogue` of what runs here, a project the command creates runs on its type's own setting
    (`type_default_source`), else on the default for project work (`project_default_source`); without it, on
    `main_setting`. With the `basis` and the `users`, hook 5 has the kernel's part (`programme_lifecycle`), told before
    Learning's. The channel-visibility check (`conversations.info`) is built but off: the Slack adapter is wired only
    when `PROJECT_CHANNEL_VISIBILITY_CHECK` is "1" (owner decision: out of project scope; a general channel-visibility
    feature will follow)."""
    if workspace is None or workspace_store is None:
        return None
    channel_info = (SlackChannelInfoAdapter(slack_client)
                    if os.getenv(VISIBILITY_CHECK_KNOB) == "1" and slack_client is not None else None)
    programme = (programme_lifecycle(basis.coaching_registry, basis.coaching_store, users)
                 if basis is not None and users is not None else no_lifecycle)
    return ProjectCommandService(
        store=projects.store, sessions=projects.sessions, packages=projects.packages, bindings=bindings,
        workspace=workspace, workspace_store=workspace_store,
        queues=ProjectCommandQueues(folds=projects.fold_scheduler, events=events,
                                    lifecycle=joined_lifecycle(programme, learning_lifecycle(projects.tutor_binding)),
                                    type_execution=(type_default_source(projects.packages, catalogue)
                                                    if catalogue is not None else no_type_execution)),
        handoff=ChannelSessionHandoff(session_store, route, batch_size, users), notification_state=notification_state,
        channel_info=channel_info, main_setting=(
            project_default_source(main_setting, catalogue) if catalogue is not None else main_setting))
