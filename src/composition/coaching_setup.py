"""The coaching types' wiring (COACHING_PLATFORM_RFC §4.1, §6.2): what a type package brings to the host, built here,
the one place outside the types that imports them. `COACHING_TYPES` is the list: a type in it is registered
(`project_setup.REGISTERED_COACHING_TYPES`), its new projects are courses, and with the list empty every part below
gives nothing. Learning is the only type.

A type package imports from the kernel only its api (wall rule 2), never the hooks' shapes: the small adapters here
turn Learning's own parts into the hooks' callables (`domain/coaching_hooks.py`), each built where the host service
that calls it is built.

| Function | What it gives | Host service |
|---|---|---|
| `learning_packs` | Learning's course packs, parsed from the plain text the loader carries (`TypePackage.pack_files`; §6.2 rows 1, 10, 24), for a graph built without the packs of the store (tests); the main service's come from `language_pack_start.py` | `build_project_basis`, when it is given no packs |
| `programme_lifecycle` | hook 5's kernel part: a new project of a registered type gets its programme's root, and a project without one is not reopened; the no-op with no type registered. It is joined before Learning's | `ProjectCommandService` |
| `learning_lifecycle` | hook 5: a close releases the voice tutor's binding to the project, whatever its type (owner decision R3) | `ProjectCommandService` |
| `learning_services` | Learning's services from the host ports (`LearningServices`: its facts, its words ledger, the stage mirror) | its `TypeEntry` |
| `learning_fold` | Learning's half of the fold: the typical mistakes with their ids, the places to look and the rules of what may be written (`LearningFold`) | its `TypeEntry` |
| `learning_call_course` | what a tutor call takes from its course (P16g): the kernel's small read of the programme, turned into Learning's `CallCourse`; None while Learning is not registered | `build_tutor_calls` |
| `learning_call_mark` | how a sent call stands whose review failed (`call_unread.py`), for one the learner sends again; no call is marked while Learning is not registered | `build_tutor_calls` |
| `learning_course_cutoff` | the hour the day of a sent call's course ends at (P16g), None for a project that is no course; None itself while Learning is not registered | `TutorCallReviewTask` |
| `learning_call_language` | the language of a sent call's course, for the reader that marks the call | `tutor_call_setup.build_course_calls` |
| `build_words_ledger` | `learner_record`'s writes and reads (`WordsLedgerService`), over the workspace store and the registry guard | Learning's tool handler (hook 1) |
| `learning_run_hooks` | hooks 1 and 2: `learner_record`'s declaration for a project with Learning's registries; its handler bound to the run (the voice tutor's binding on the owner's turn, a spoken turn's word results refused) and a spoken turn's note as the summary | Smart (`ProjectRunHooks`) |
| `learning_feed` | hook 6: a tutor call bound to an open Learning project gets the project's block, its opening and, for a course, its three lists as call-local tools | `VoiceCallSetupService` |
| `build_coaching_kernel` | the kernel's registry over `COACHING_TYPES`: each type's descriptor built by its factory from its package's own text and packs (`TypeData`: `coaching/`, the packs read from the store or, without them, the text of `packs/`, the YAML loader) and validated (§5.5.10) against the system skills scoped to the type; any problem refuses startup (§7.5) | `build_project_basis` |
| `build_coaching_store` | the kernel's store (`FirestoreCoachingStore`, §5.2) over the registry's vocabularies | `build_project_basis` |
| `coaching_run_hooks` | hooks 1 and 2's kernel part (P11): the `coaching` tool declared for a registered type's project and its handler bound to the run, over the write service, the sitting service's `settle` and the after-write dispatch (each type's `TypeServices`, from `build_coaching_services`; a fact name its vocabulary does not declare refuses startup); the inbound contact and the status mirror (P13); joined before Learning's part | Smart (`ProjectRunHooks`) |
| `build_coaching_services` | each registered type's I/O half (`TypeServices`) by package id, built once from the host ports a type may use (`ServicesDeps`). The one mapping every consumer holds | `coaching_engine_setup.build_coaching_reads` |
| `coaching_kernel` | the same, with `settle` and the status mirror kept for the day task (one instance of each, P13), and the sittings for a type's own tools (P16f) | `coaching_engine_setup` |
| `learning_lessons` | what `learner_record` keeps a course's lesson with (P16f); None while Learning is not registered | `learning_run_hooks` |
| `coaching_prompt_parts` | hook 7: the `client/` root a programme's project block names (`PromptPartsReader`); the no-op with no type registered | `ProjectPromptService` |
| `coaching_fold_records` | hook 8: what the programme's records hold at a fold, and the day code puts on the Handoff section (`FoldRecordsReader`); the no-op with no type registered | `ProjectFoldTask` |
| `coaching_folds`, `coaching_fold_writes` | hook 9: the halves of the types that write their records at the fold (`TypeEntry.fold`), built once, and what writes the items of a fold's answer through them (`FoldWriter`); the no-op without a half | `coaching_engine_setup`, `ProjectFoldTask` |
| `coaching_export` | the data export's twelfth source (§5.7): each programme's root and records under their stored names, one at a time; a project with no root yields nothing | `UserDataExportService` |
"""
import asyncio
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial
from typing import (Any, AsyncIterator, Awaitable, Callable, Dict, Iterable, List, Mapping, NamedTuple, NoReturn, Optional,
                    Sequence, Tuple)

from ..adapters.filesystem_project_template_loader import load_yaml_text
from ..adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from ..adapters.firestore_coaching_store import FirestoreCoachingStore
from ..config.environment import EnvironmentConfig
from ..domain.coaching.descriptor import TypeDescriptor
from ..domain.coaching.bound_programme import BoundProgramme
from ..domain.coaching.extension.fold import TypeFold
from ..domain.coaching.extension.services import ProgrammeRef, TypeServices
from ..domain.coaching.extension.views import PAGE_READ_LIMIT
from ..domain.coaching.extension.vocabulary import EvidenceKind
from ..domain.coaching.facts import Facts
from ..domain.coaching.names import FRAME, RECORD_COLLECTIONS, RecordKind
from ..domain.coaching.store_calls import stored_data
from ..domain.coaching.store_schema import StoreSchema
from ..domain.coaching.stored_pack import StoredPack
from ..domain.coaching.registry import CoachingRegistry, TypeRegistration
from ..domain.coaching.run import CoachingRun
from ..domain.coaching.sitting_interface import SittingInterface
from ..domain.coaching.type_data import TypeData
from ..domain.coaching.validation import TypeAssets, page_ledgers, services_problems
from ..domain.coaching.write_call import WriteAnswer
from ..domain.coaching_hooks import (
    CLIENT_ROOT,
    ClientPages,
    ReadRoot,
    Feed,
    FeedHook,
    FoldRecordsHook,
    FoldWritesHook,
    LifecycleEvent,
    LifecycleHook,
    LifecycleRefusal,
    ProjectRun,
    ProjectRunHooks,
    ProjectView,
    PromptPartsHook,
    RunStart,
    ToolHandler,
    no_feed,
    no_fold_records,
    no_fold_writes,
    no_lifecycle,
    no_prompt_parts,
)
from ..domain.coaching_types.learning.boxes import LESSON
from ..domain.coaching_types.learning.assessment import assessment_going_on
from ..domain.coaching_types.learning.call_course import CALL_ATTRIBUTES, PHRASES_PART, CallCourse, call_course
from ..domain.coaching_types.learning.call_evidence import RECORDED_FIELD, held_pieces
from ..domain.coaching_types.learning.call_steps import steps_in_force
from ..domain.coaching_types.learning.descriptor import descriptor as learning_descriptor
from ..domain.coaching_types.learning.kept_call import SHEET_OPENED, TASK_FIELD, CallTask, opened_from
from ..domain.coaching_types.learning.learner_record_texts import (LEARNER_RECORD_TOOL, SPOKEN_TURN_FACTS,
                                                                     SPOKEN_TURN_NOTE, tutor_binding_line)
from ..domain.coaching_types.learning.course_name import CourseSummary
from ..domain.coaching_types.learning.fold_gaps import Shelf
from ..domain.coaching_types.learning.lesson_rule import CourseThings
from ..domain.coaching_types.learning.lesson_sheet import CallsOf
from ..domain.coaching_types.learning.pack import LEVELS
from ..domain.coaching_types.learning.lesson_texts import SPOKEN_LESSON_NOTE
from ..domain.coaching_types.learning.course_pack import AnyPack, parse_packs
from ..domain.coaching_types.learning.strands import voice_tutor
from ..domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from ..domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD
from ..domain.coaching_types.learning.typical_mistakes import TYPICAL_MISTAKES_PAGE, for_the_fold
from ..domain.coaching_types.learning.vocabulary import CALL_RESULT, GAP_ANSWER, ITEM_LABEL, LANGUAGE, OTHER
from ..domain.project import Project, ProjectExecutionSetting
from ..domain.project_packages import ProjectPackages
from ..domain.project_turn_keys import RUN_FILE_KEY, run_file_of
from ..domain.project_template import COACHING_CLASS, ProjectType, TemplateError
from ..domain.skill import Skill
from ..domain.user import PerformanceTier
from ..domain.voice_language_pair import LANGUAGE_NAMES
from ..domain.voice_mode import VoiceMode
from ..infrastructure.coaching.coaching_tool import build_coaching_declaration, make_coaching_handler
from ..infrastructure.coaching_types.learning.learner_tool import (
    build_learner_record_declaration,
    make_learner_record_handler,
    spoken_learning_turn,
    tutor_bind,
)
from ..infrastructure.project_flags import lessons_read_enabled
from ..ports.coaching_store_port import CoachingStorePort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.coaching.after_write import AfterWriteDispatch
from ..services.coaching.call_reader import CallReader
from ..services.coaching.client_pages import ClientPagesService
from ..services.coaching.contact_service import ContactService
from ..services.coaching.at_run_end import AtRunEnd, PlanAhead, PlanHeld
from ..services.coaching.fold_ends import FoldEnds
from ..services.coaching.fold_records import FoldRecordsReader
from ..services.coaching.fold_writes import FoldWriter, KernelWrite
from ..services.coaching.held_reads import latest_epoch
from ..services.coaching.kernel_hooks import KernelRunHooks
from ..services.coaching.on_message import OnMessage
from ..services.coaching.page_reads import Once, read_page_extra
from ..services.coaching.programme_lifecycle import ProgrammeLifecycle
from ..services.coaching.programme_reader import ProgrammeReader
from ..services.coaching.prompt_parts import PromptPartsReader
from ..services.coaching.sitting_service import SittingService
from ..services.coaching.status_mirror import PassportWriter, StatusMirror
from ..services.coaching.write_service import CoachingWriteService, OnCheck
from ..services.workspace_service import WorkspaceService
from ..services.coaching_types.learning.call_desk import CallDesk
from ..services.coaching_types.learning.course_choice_service import SummaryOf
from ..services.coaching_types.learning.fact_provider import LearningFacts
from ..services.coaching_types.learning.fold_writes import LearningFold, Mistakes, ReadShelf
from ..services.coaching_types.learning.lesson_desk import LessonDesk
from ..services.coaching_types.learning.tutor_binding_service import TutorBindingService
from ..services.coaching_types.learning.tutor_call_record import call_mark
from ..services.coaching_types.learning.tutor_call_service import CourseOf, MarkOf, none_marked, TutorCallService
from ..services.coaching_types.learning.type_services import LearningServices, MirrorMode
from ..services.coaching_types.learning.words_ledger_service import WordsLedgerService
from ..services.project_registry_guard import ProjectRegistryGuard
from ..utils.logger import logger


@dataclass(frozen=True)
class ServicesDeps:
    """The host ports a type's services are built from (RFC §5.5.8): the one project store, the one workspace store
    (None: this deployment has no working files), the guard that knows each project's ledgers, and the kernel's mode
    mirror (`ModeMirror.mirror`) for a type that decides its project's mode (None: no mirror). `words` and `services` are
    what the graph has built once and a type's half of the fold uses too: the words ledger behind `learner_record`, and the
    types' services by package id (None, and none: the half builds its own). `records`: the kernel's store, from which the
    half reads a page for the fold (None: it gives the fold none)."""

    projects: ProjectStorePort
    workspace_store: Optional[WorkspaceStorePort]
    registry_guard: ProjectRegistryGuard
    mirror_mode: Optional[MirrorMode] = None
    words: Optional[WordsLedgerService] = None
    services: Mapping[str, TypeServices] = field(default_factory=dict)
    records: Optional[CoachingStorePort] = None


@dataclass(frozen=True)
class TypeEntry:
    """One coaching type as composition registers it (RFC §4.1: `TypeEntry("learning", descriptor,
    services)`): its package id, its descriptor factory, called with the package's own data, and its services factory,
    called once per process with the host ports (`ServicesDeps`; None: a type with no I/O of its own). A type's own
    tools are not here: they are declared for its projects whether or not it is registered (`learning_run_hooks`), and
    what of them needs the kernel is given to them there (`learning_lessons`). `execution` is the setting its new
    projects start on (None: every project's default, `project_setup.PROJECT_DEFAULT_EXECUTION`); `model` names the
    exact model its projects run on while they are on that setting's provider and tier (None: the tier's own), asked at
    every run (`type_model`).
    `fold` is the type's half of the fold, called once per process with the same ports and the type's descriptor, for a
    type whose descriptor says `writes_at_fold` (None, and a factory that answers None: nothing is written)."""

    package: str
    descriptor: Callable[[TypeData], TypeDescriptor]
    services: Optional[Callable[[ServicesDeps], TypeServices]] = None
    execution: Optional[ProjectExecutionSetting] = None
    model: Optional[Callable[[], str]] = None
    fold: Optional[Callable[[ServicesDeps, TypeDescriptor], Optional[TypeFold]]] = None


def learning_services(deps: ServicesDeps) -> TypeServices:
    """Learning's own half of the kernel (RFC §5.5.8), the services factory its `TypeEntry` names: the
    fact provider over the words ledger, and the stage mirror over the kernel's mode mirror."""
    return LearningServices(LearningFacts(deps.workspace_store, deps.registry_guard.catalogues), deps.mirror_mode)


def _course_things(descriptor: TypeDescriptor) -> CourseThings:
    """What the packs of the record layout teach, as Learning's descriptor holds it for a lesson's open points."""
    points = descriptor.box(LESSON).named.open_points
    return points.rests_on if points is not None and isinstance(points.rests_on, CourseThings) else CourseThings(())


def _mistakes_text(records: CoachingStorePort, descriptor: TypeDescriptor) -> Mistakes:
    """The text of the course's typical mistakes page, for the fold, which has the facts and can open none."""
    listed = next(p for p in descriptor.views.pages if p.name == TYPICAL_MISTAKES_PAGE)

    async def text(programme: ProgrammeRef, facts: Facts, answered: str) -> str:
        page = for_the_fold(listed, answered)
        return page.render(facts, await read_page_extra(records, None, programme, page.reads, facts, facts.day, Once()))
    return text


def _shelf(records: CoachingStorePort) -> ReadShelf:
    """The labels in force and the reasons for which gaps were left, which the fold's gaps are counted against."""

    async def read(programme: ProgrammeRef) -> Shelf:
        labels, answers = await asyncio.gather(*(records.values_by_key(
            programme.user_id, programme.slug, attribute, PAGE_READ_LIMIT) for attribute in (ITEM_LABEL, GAP_ANSWER)))
        return Shelf(labels.records, answers.records)
    return read


def _learning_type(data: TypeData) -> TypeDescriptor:
    """Learning's descriptor, with what this process does with a finished lesson (`COACHING_TALK_READ`): while lessons are read
    once more, its summary says who counts the marks of writing, and one card asks less."""
    return learning_descriptor(data, lessons_read=lessons_read_enabled())


def learning_fold(deps: ServicesDeps, descriptor: TypeDescriptor) -> Optional[TypeFold]:
    """Learning's half of the fold (RFC §5.7, hooks 8 and 9), the `fold` factory its `TypeEntry` names: over
    `learner_record`'s service, the words ledger, what the packs teach, the typical mistakes' page and the labels; None
    without a workspace."""
    words = deps.words or build_words_ledger(deps.workspace_store, deps.registry_guard)
    if words is None:
        return None
    services = deps.services.get(ProjectType.LEARNING.value) or learning_services(deps)
    return LearningFold(words.learner_record, services.ledger, _course_things(descriptor),
                        _mistakes_text(deps.records, descriptor) if deps.records is not None else None,
                        _shelf(deps.records) if deps.records is not None else None, lessons_read_enabled())


# What a new Learning project starts on (owner decision): Claude at
# PERFORMANCE with effort high, on LEARNING_MODEL and not on the one the tier names, which every user of the tier
# shares. The project's record keeps the setting alone: the model is asked at every run, so a deploy or the knob moves
# every course at once. A redelivered plan check and a later call reading run on their project's setting and type, so they
# follow.
LEARNING_EXECUTION = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
LEARNING_MODEL = "claude-opus-5-6"


def learning_model() -> str:
    """`LEARNING_PROJECT_MODEL` (a Claude model id, read at every run) or the model the code names."""
    return os.getenv("LEARNING_PROJECT_MODEL", "").strip() or LEARNING_MODEL


# The coaching types composition registers.
COACHING_TYPES: Tuple[TypeEntry, ...] = (
    TypeEntry(ProjectType.LEARNING.value, _learning_type, learning_services, LEARNING_EXECUTION,
              model=learning_model, fold=learning_fold),)


def type_model(project_type: str, setting: ProjectExecutionSetting) -> Optional[str]:
    """The model a project of a registered type runs on in its tier's place (`AgentContextBuilder.type_model`): the
    type's own, while the project is on the provider and tier the type starts on, at whatever thinking effort; None for
    any other setting (the owner chose it) and any other type."""
    for entry in COACHING_TYPES:
        if entry.package == project_type and entry.model is not None and entry.execution is not None:
            if (setting.provider, setting.tier) == (entry.execution.provider, entry.execution.tier):
                return entry.model()
    return None


# The packs of the types that keep them in the store, by package id (`language_pack_start.load_language_packs`).
StoredPacks = Mapping[str, Tuple[StoredPack, ...]]


def _type_data(packages: ProjectPackages, package: str, packs: Optional[StoredPacks] = None) -> TypeData:
    """The `coaching/` text the host loaded for `package`, its packs and the YAML loader. With `packs` the type has those,
    and none when they name none for it; the text of its `packs/` folder is then not looked at. A package id maps to a
    `ProjectType` only here, at the host edge, so a type with no member (the toy) has no text."""
    project_type = next((t for t in packages.types if t.value == package), None)
    if project_type is None:
        return TypeData(coaching={}, packs={}, load=load_yaml_text)
    files = packages.types[project_type]
    return TypeData(coaching=files.coaching_files, load=load_yaml_text,
                    packs=files.pack_files if packs is None else packs.get(package, ()))


def type_assets(package: str, coaching: bool, skills: Iterable[Skill]) -> TypeAssets:
    """The skills a type's steps and boxes may name: the system skills scoped to the type, or to every coaching type
    (`project_types: [coaching]`) when it is one, as `SkillService` lists them in a project of the type. Its step and
    box texts are the same names: `use_skill` serves nothing else (RFC §5.3.7 item 4)."""
    scopes = {package, COACHING_CLASS} if coaching else {package}
    names = frozenset(skill.name for skill in skills if scopes & set(skill.project_types))
    return TypeAssets(skills=names, texts=names)


def _host_assets(packages: ProjectPackages, entries: Sequence[TypeEntry]) -> Dict[str, TypeAssets]:
    """Each entry's assets by package id, from the shipped system skills; no entry, nothing read."""
    if not entries:
        return {}
    skills, coaching = load_system_skills(SYSTEM_SKILLS_ROOT), packages.coaching_types()
    return {entry.package: type_assets(entry.package, entry.package in coaching, skills) for entry in entries}


def _refuse_startup(problems: Sequence[str]) -> NoReturn:
    logger.error("[Coaching] startup refused: %d problem(s) in the coaching types: %s", len(problems),
                 "; ".join(problems))
    raise TemplateError("coaching types refused: " + "; ".join(problems))


def _registration(entry: TypeEntry, packages: ProjectPackages, assets: TypeAssets,
                  packs: Optional[StoredPacks] = None) -> TypeRegistration:
    """One entry's descriptor, built from its package's data; text that does not parse refuses startup, by type."""
    try:
        return TypeRegistration(entry.descriptor(_type_data(packages, entry.package, packs)), assets)
    except ValueError as e:
        _refuse_startup([f"{entry.package}: {e}"])


def descriptor_check(packages: ProjectPackages, package: str) -> Callable[[TypeDescriptor], Tuple[str, ...]]:
    """What `build_coaching_kernel` would refuse a descriptor of the registered type `package` for: for who must know it
    before the start does (each stored pack, `language_pack_start.py`). The skills are read once, here."""
    assets = _host_assets(packages, [entry for entry in COACHING_TYPES if entry.package == package])[package]
    return lambda made: CoachingRegistry.build([TypeRegistration(made, assets)]).problems()


def build_coaching_kernel(packages: ProjectPackages,
                          types: Optional[Sequence[TypeEntry]] = None,
                          packs: Optional[StoredPacks] = None) -> CoachingRegistry:
    """The kernel's registry over `types` (default `COACHING_TYPES`), each descriptor built from its package's data and
    validated against the skills the host serves the type (RFC §5.5.10, §7.5). `packs` are those read from the store; None
    takes the text of the packages' own `packs/` folders. TemplateError (startup refused) naming every problem."""
    entries = COACHING_TYPES if types is None else tuple(types)
    assets = _host_assets(packages, entries)
    registry = CoachingRegistry.build([_registration(entry, packages, assets[entry.package], packs) for entry in entries])
    if registry.problems():
        _refuse_startup(registry.problems())
    return registry


def build_coaching_services(deps: ServicesDeps,
                            types: Optional[Sequence[TypeEntry]] = None) -> Mapping[str, TypeServices]:
    """Each type's services by package id, over `types` (default `COACHING_TYPES`): one instance per process, for
    every programme of the type. A type without a services factory has no entry. The mapping is shared as it is, never
    copied, so the readers, the dispatch and the pages cannot come to hold different services."""
    entries = COACHING_TYPES if types is None else tuple(types)
    return {entry.package: entry.services(deps) for entry in entries if entry.services is not None}


def _check_services(registry: CoachingRegistry, services: Mapping[str, TypeServices]) -> None:
    """Startup refused when a type's services do not fit its descriptor (RFC §5.5.10): a type that is not registered,
    a fact its vocabulary does not declare, a subscription to an unknown attribute, a page's ledger they do not name."""
    problems: List[str] = []
    for package, half in services.items():
        if not registry.is_coaching(package):
            problems.append(f"{package}: services of a type that is not registered")
        else:
            problems.extend(f"{package}: {p}" for p in services_problems(registry.entry(package).descriptor, half))
    for d in registry.descriptors():
        if d.package not in services and page_ledgers(d):
            problems.append(f"{d.package}: its pages read {', '.join(page_ledgers(d))} and it brings no services")
    if problems:
        _refuse_startup(problems)


def build_coaching_store(db_client: Any, env_config: EnvironmentConfig,
                         registry: CoachingRegistry) -> FirestoreCoachingStore:
    """The kernel's store over the projects collection and the client days, typed by the kernel's and every
    registered type's vocabularies (`StoreSchema`)."""
    return FirestoreCoachingStore(db_client, env_config.projects_collection,
                                  env_config.coaching_client_days_collection, StoreSchema.of(registry.descriptors()))


@dataclass(frozen=True)
class CoachingKernel:
    """The kernel's run parts, built once and shared by hook 1 and the day task: the hooks, `settle` (the one sitting
    service's), the sittings a type's own tools open and close through, the status mirror (None without the host's
    Passport writer), and the one write service's `write`, for what code itself records."""

    hooks: ProjectRunHooks
    sittings: SittingInterface
    settle: Callable[[CoachingRun], Awaitable[Any]]
    mirror: Optional[StatusMirror]
    write: Callable[[CoachingRun, Mapping[str, Any]], Awaitable[WriteAnswer]]


def coaching_kernel(registry: CoachingRegistry, store: CoachingStorePort,
                    services: Optional[Mapping[str, TypeServices]] = None,
                    reader: Optional[ProgrammeReader] = None,
                    clock: Optional[Callable[[], datetime]] = None, *,
                    passport_writer: Optional[PassportWriter] = None,
                    on_check: Optional[OnCheck] = None, plan_ahead: Optional[PlanAhead] = None,
                    plan_held: Optional[PlanHeld] = None) -> CoachingKernel:
    """Hooks 1 and 2's kernel part (COACHING_PLATFORM_RFC §5.3, §5.4.5, §5.7): the write service and the sitting
    service over the store, the types' after-write calls and fact providers (`services` by package id, the
    mapping of `build_coaching_services`), the programme reader the summary reads with (`reader`: the graph's one, shared with
    `client/`; else one over `store` and `services`), the inbound contact, the status mirror over the host's Passport
    writer (`passport_writer`; None: no mirror), the plan checker's queue (`on_check`; None: a pending check is
    written and not queued), the plan run's queue (`plan_ahead`; None: the chat plans, §5.4.8), whether a plan waits
    for a reading (`plan_held`; None: none does), and the
    kernel's hooks over them; `clock` (tests) is the services' and the hooks'. Dark while no type is
    registered: no project is a registered type's, so hook 2 declares nothing and hook 1 binds, writes and shows nothing. TemplateError (startup refused) when a type's services do not fit its
    descriptor (`_check_services`)."""
    services = services if services is not None else {}
    _check_services(registry, services)
    dispatch = AfterWriteDispatch(services)
    mirror = StatusMirror(passport_writer, store, registry) if passport_writer is not None else None

    async def replay(user_id: str, slug: str, package: str) -> None:
        await dispatch.replay(store, user_id, slug, package)

    timed = {"clock": clock} if clock is not None else {}
    on_spans = _mirror_after_spans(mirror, registry) if mirror is not None else None
    writes = CoachingWriteService(store, registry, dispatch.dispatch, on_spans=on_spans, on_check=on_check, **timed)
    sittings = SittingService(store, registry, replay, **timed)
    read = (reader or ProgrammeReader(store, registry, services)).read
    contact = ContactService(store, **timed)
    hooks = KernelRunHooks(registry, store, writes.write, sittings.settle, build_coaching_declaration,
                           make_coaching_handler, read, writes.recorded,
                           on_message=OnMessage(contact.record, sittings.heard),
                           mirror=mirror.mirror if mirror else None,
                           at_end=AtRunEnd(sittings.keep_state, plan_ahead, plan_held), **timed).hooks()
    return CoachingKernel(hooks=hooks, sittings=sittings, settle=sittings.settle, mirror=mirror, write=writes.write)


def _mirror_after_spans(mirror: StatusMirror,
                        registry: CoachingRegistry) -> Callable[[CoachingRun], Awaitable[None]]:
    """The write service's `on_spans`: the status of the run's client day mirrored after a span write."""
    async def on_spans(run: CoachingRun) -> None:
        await mirror.after_spans(run.user_id, run.slug, run.package,
                                 run.day(registry.entry(run.package).switches.day_cutoff_hour))

    return on_spans


def coaching_run_hooks(registry: CoachingRegistry, store: CoachingStorePort,
                       services: Optional[Mapping[str, TypeServices]] = None,
                       reader: Optional[ProgrammeReader] = None,
                       clock: Optional[Callable[[], datetime]] = None, *,
                       passport_writer: Optional[PassportWriter] = None) -> ProjectRunHooks:
    """The kernel's hooks 1 and 2 alone (`coaching_kernel`)."""
    return coaching_kernel(registry, store, services, reader, clock, passport_writer=passport_writer).hooks


def coaching_client_root(registry: CoachingRegistry, store: CoachingStorePort,
                         services: Optional[Mapping[str, TypeServices]] = None,
                         reader: Optional[ProgrammeReader] = None) -> Optional[ReadRoot]:
    """Hook 3's kernel part (RFC §5.3.3): the `client/` root over the pages service, reading with `reader` (the
    graph's one, shared with hook 1; else one over `store` and `services`). None while no type is registered (the
    workspace then serves no `client/` path, as before)."""
    if not registry.descriptors():
        return None
    pages = ClientPagesService(reader or ProgrammeReader(store, registry, services), store)
    return ReadRoot(CLIENT_ROOT, pages=ClientPages(
        read=pages.read, texts=pages.texts, listing=pages.listing, history=pages.history))


def coaching_prompt_parts(registry: CoachingRegistry, store: CoachingStorePort) -> PromptPartsHook:
    """Hook 7 (RFC §5.7): what a programme puts into the project block; the no-op while no type is registered."""
    return PromptPartsReader(store, registry).parts if registry.descriptors() else no_prompt_parts


def coaching_fold_records(registry: CoachingRegistry, store: CoachingStorePort,
                          reader: ProgrammeReader, folds: Optional[Mapping[str, TypeFold]] = None) -> FoldRecordsHook:
    """Hook 8 (RFC §5.7) over the graph's one programme reader, with the places to look each half of `folds` finds; the
    no-op while no type is registered."""
    return FoldRecordsReader(store, registry, reader.read, folds).records if registry.descriptors() else no_fold_records


def coaching_folds(registry: CoachingRegistry, deps: ServicesDeps,
                   types: Optional[Sequence[TypeEntry]] = None) -> Mapping[str, TypeFold]:
    """The half of each registered type that writes its records at the fold (`TypeDescriptor.writes_at_fold`), by package
    id, over `types` (default `COACHING_TYPES`): one instance per process. A type that says so and brings no half, or the
    other way round, writes nothing and is logged."""
    halves = {entry.package: entry.fold for entry in (COACHING_TYPES if types is None else types) if entry.fold is not None}
    said = registry.writes_at_fold()
    for package in sorted(said ^ halves.keys()):
        logger.warning("[Coaching] %s writes nothing at the fold: its descriptor and its entry do not agree", package)
    built = {package: build(deps, registry.entry(package).descriptor) for package, build in halves.items() if package in said}
    return {package: half for package, half in built.items() if half is not None}


def coaching_fold_writes(registry: CoachingRegistry, store: CoachingStorePort, reader: ProgrammeReader,
                         write: KernelWrite, folds: Mapping[str, TypeFold], ends: Optional[FoldEnds] = None) -> FoldWritesHook:
    """Hook 9 (RFC §5.7) over the kernel's one write and the types' halves; the no-op without a half. `ends`: what closes a
    sitting nobody ended (None: a fold ends none)."""
    return FoldWriter(store, registry, reader.read, write, folds, ends).write if folds else no_fold_writes


def with_client_root(workspace: Optional[WorkspaceService], registry: CoachingRegistry, store: CoachingStorePort,
                     services: Optional[Mapping[str, TypeServices]] = None,
                     reader: Optional[ProgrammeReader] = None) -> Optional[WorkspaceService]:
    """The workspace service that also serves the `client/` root, or `workspace` as it is while no type is registered
    (or there is no workspace)."""
    root = coaching_client_root(registry, store, services, reader)
    return workspace.with_root(root) if workspace is not None and root is not None else workspace


CoachingExport = Callable[[str, str], AsyncIterator[Tuple[str, Dict[str, Any]]]]


def coaching_export(store: CoachingStorePort) -> CoachingExport:
    """The data export's coaching source (RFC §5.7, §12.2: a plain callable, no protocol): for one project, its
    programme root and then every record the store can read, each as `(path, data)`, the path under the project
    record (`coaching_values/val-3`) and the data under its stored names. A project with no root is no programme and
    yields nothing; a failed read raises, as every read of the export does."""

    async def records(user_id: str, slug: str) -> AsyncIterator[Tuple[str, Dict[str, Any]]]:
        root = await store.read_root(user_id, slug)
        if root is None:
            return
        yield "coaching_programme/root", stored_data(root)
        async for record in store.programme_records(user_id, slug):
            collection = RECORD_COLLECTIONS[RecordKind(record.envelope.kind)]
            yield f"{collection}/{record.envelope.id}", stored_data(record)

    return records


def learning_packs(packages: ProjectPackages) -> Tuple[AnyPack, ...]:
    """Learning's course packs, parsed from its package's `packs/` text; none when no Learning package is loaded.
    TemplateError (startup refused) when a pack does not parse or two claim one name."""
    package = packages.types.get(ProjectType.LEARNING)
    return parse_packs(package.pack_files, load_yaml_text) if package is not None else ()


def programme_lifecycle(registry: CoachingRegistry, store: CoachingStorePort, users: UserRepository) -> LifecycleHook:
    """Hook 5's kernel part (RFC §5.7 row 5): the programme's root at a create, the refusal of a reopen without one
    (`ProgrammeLifecycle`); the no-op while no type is registered."""
    return ProgrammeLifecycle(registry, store, users).lifecycle if registry.descriptors() else no_lifecycle


def learning_lifecycle(binding: Optional[TutorBindingService]) -> LifecycleHook:
    """Hook 5's Learning part: a close releases the voice tutor's binding to the closed project (`release` never
    raises); a create and a reopen do nothing; it refuses nothing. The no-op default without the binding service (no user repository)."""
    if binding is None:
        return no_lifecycle

    async def lifecycle(event: LifecycleEvent, project: Project) -> Optional[LifecycleRefusal]:
        if event is LifecycleEvent.CLOSED:      # the voice tutor's binding goes with its project (owner, R3)
            await binding.release(project.user_id, project.slug)
        return None

    return lifecycle


def learning_feed(tutor_calls: Optional[TutorCallService]) -> FeedHook:
    """Hook 6's Learning part: a tutor call (`name`: the call's mode) bound to an open Learning project is a lesson, fed
    the project's block (appended to the instructions as data), its opening (the slug and the must-say list, kept on
    the call-kind record under `OPENING_FIELD` for the call's end) and, when the project is a course, its three lists as
    call-local tools (the relay declares and answers them from the config) and the pace its block names. The host asks it
    with the open project the voice binding names (`VoiceBoundProject`); any other call, a project of another type,
    and a project the block cannot be built for (`call_context` None, its failures included) get nothing. The no-op
    default without the tutor call service (no workspace)."""
    if tutor_calls is None:
        return no_feed

    async def feed(project: Project, name: str) -> Optional[Feed]:
        if name != VoiceMode.TUTOR.value or project.template != ProjectType.LEARNING.value:
            return None
        tutor = await tutor_calls.call_context(project)
        if tutor is None:
            return None
        return Feed(block=tutor.block, opening={OPENING_FIELD: tutor.opening.to_record()}, pace=tutor.pace,
                    tools=tutor.course_tools)

    return feed


async def _nothing() -> Tuple[Any, ...]:
    return ()


async def _intake_so_far(store: CoachingStorePort, user_id: str, slug: str) -> Tuple[int, str]:
    """Of the intake under way, which the latest epoch began with: how many of its calls were read, by their results (a call
    that is still being read is not among them), and the task the coach wrote last for them. The meetings are read whole,
    since a text may stand on one of any day: from before a long pause, or told of later (`call_steps.py`)."""
    epoch = await latest_epoch(store, user_id, slug, date.min)
    if epoch is None:
        return 0, ""
    began = epoch.envelope
    results, sittings = await asyncio.gather(store.evidence_since(user_id, slug, began.on, (CALL_RESULT,)),
                                             store.sittings_since(user_id, slug, date.min))
    return (sum((r.envelope.on, r.envelope.at) > (began.on, began.at) for r in results.records),
            steps_in_force([s for s in sittings.records if s.box == LESSON], began.at))


async def _no_intake() -> Tuple[int, str]:
    return 0, ""


def learning_call_course(registry: CoachingRegistry, store: CoachingStorePort,
                         calls: Optional[CallsOf] = None) -> Optional[CourseOf]:
    """What a tutor call takes from its course, once Learning is a registered coaching type; None before (a call then
    reads nothing of the kernel's). A project with no programme record answers None after one read. `calls`: how the calls
    stand that no review has brought in (`KeptCalls`)."""
    package = ProjectType.LEARNING.value
    if not registry.is_coaching(package):
        return None
    reader = CallReader(store, registry)
    things = _course_things(registry.entry(package).descriptor)

    async def course(user_id: str, slug: str, zone: str) -> Optional[CallCourse]:
        now = await reader.read(user_id, slug, package, zone, LESSON, CALL_ATTRIBUTES)
        if now is None:
            return None
        coming = (now.coming.at, now.coming.fields) if now.coming is not None else None
        phrases, held, (intake_calls, intake_steps) = await asyncio.gather(
            reader.part(user_id, slug, now.facts, PHRASES_PART) if coming is not None and coming[1].get("items") else _nothing(),
            calls(user_id, slug) if calls is not None else _nothing(),
            _intake_so_far(store, user_id, slug) if assessment_going_on(now.facts) else _no_intake())
        return call_course(now.facts, now.active, coming, now.sittings, held, running=now.running, phrase_records=phrases,
                           spent=(now.spent.entry, now.spent.outline) if now.spent is not None else None,
                           named={**dict(things.index(now.facts, LEVELS[-1])), **things.tasks(now.facts)}, versions=now.versions,
                           intake_calls=intake_calls, intake_steps=intake_steps)

    return course


def learning_course_summary(registry: CoachingRegistry, store: CoachingStorePort) -> SummaryOf:
    """What a course's records say of it where the learner chooses one: its language, and the level it works towards now
    (the frame). None for a project with no programme, and for every project before Learning is a registered coaching type."""
    coaching = registry.is_coaching(ProjectType.LEARNING.value)

    async def summary(user_id: str, slug: str) -> Optional[CourseSummary]:
        if not coaching:
            return None
        root, read = await asyncio.gather(store.read_root(user_id, slug),
                                          store.read_projection(user_id, slug, (LANGUAGE, FRAME)))
        if root is None:
            return None
        fields = {name.attribute: value.fields for name, doc in read.docs.items() for value in doc.values}
        language, frame = fields.get(LANGUAGE, {}), fields.get(FRAME, {})
        return CourseSummary(language=str(language.get("value") or ""), own_name=str(language.get("name") or ""),
                             level=str(frame.get("value") or ""))

    return summary


def learning_call_mark(registry: CoachingRegistry, store: CoachingStorePort) -> MarkOf:
    """How a sent call stands whose review failed, for a call the learner sends again; before Learning is a registered
    coaching type no call is marked."""
    return partial(call_mark, store.evidence_since) if registry.is_coaching(ProjectType.LEARNING.value) else none_marked


def learning_course_cutoff(registry: CoachingRegistry,
                           store: CoachingStorePort) -> Optional[Callable[[str, str], Awaitable[Optional[int]]]]:
    """The hour a Learning course's day ends at, for the review of a sent call; None for a project that is no coaching
    programme (one read of its root). None itself before Learning is a registered coaching type: nothing is asked then."""
    package = ProjectType.LEARNING.value
    if not registry.is_coaching(package):
        return None
    hour = registry.entry(package).switches.day_cutoff_hour

    async def cutoff(user_id: str, slug: str) -> Optional[int]:
        return hour if await store.read_root(user_id, slug) is not None else None

    return cutoff


def learning_call_language(registry: CoachingRegistry, store: CoachingStorePort) -> Callable[[str, str], Awaitable[str]]:
    """The language a course teaches, by its English name, for the reader of a sent call; "" where no programme says."""
    summary = learning_course_summary(registry, store)

    async def language(user_id: str, slug: str) -> str:
        course = await summary(user_id, slug)
        if course is None:
            return ""
        return course.own_name if course.language == OTHER else LANGUAGE_NAMES.get(course.language, course.language)

    return language


def build_words_ledger(store: Optional[WorkspaceStorePort],
                       registry_guard: Optional[ProjectRegistryGuard]) -> Optional[WordsLedgerService]:
    """`learner_record`'s service, over the workspace store, the composed templates and the project's mode, as the
    workspace service read them before the cut (P8); None without the store or the projects."""
    if store is None or registry_guard is None:
        return None
    return WordsLedgerService(store, registry_guard.catalogues, project_mode=registry_guard.mode_of)


class LessonParts(NamedTuple):
    """What `learner_record` keeps a course's lesson with: the kernel's sittings, the evidence a lesson takes, and the ids
    of what the packs teach, which a lesson's plan may work on beside the unit's own and its call may look for."""

    sittings: SittingInterface
    evidence_kinds: Tuple[EvidenceKind, ...]
    course_ids: Tuple[str, ...] = ()
    mistakes: Tuple[str, ...] = ()              # named in a plan or a sheet, and answered by nothing


def learning_lessons(registry: CoachingRegistry, sittings: SittingInterface) -> Optional[LessonParts]:
    """The lesson's parts, once Learning is a registered coaching type; None before (the tool then has no lesson)."""
    if not registry.is_coaching(ProjectType.LEARNING.value):
        return None
    d = registry.entry(ProjectType.LEARNING.value).descriptor
    box = d.box(LESSON)
    return LessonParts(sittings, tuple(k for k in d.vocabulary.evidence_kinds if k.id in box.evidence_kinds),
                       _course_things(d).ids, _course_things(d).mistakes)


def _lesson_desk(lessons: LessonParts, words: WordsLedgerService, programme: BoundProgramme, slug: str,
                 run: ProjectRun) -> LessonDesk:
    """The run's lesson desk: a sent call's review judges the lesson the call is of (`CallDesk`), with the lines, the sheet
    the call opened with, an older file's task and what an earlier review left, as the review task gave them to the run; any
    other run keeps the chat's. A lesson's plan and the sheet of its call may work on what the packs teach and on the
    learner's words, in both."""
    async def known() -> Tuple[str, ...]:
        return (*lessons.course_ids, *await words.word_ids(run.user_id, slug))

    if run.run_origin != TUTOR_CALL_RUN_ORIGIN:
        return LessonDesk(lessons.sittings, programme, run.owner_present, known, lessons.mistakes)
    file = run_file_of(run.context.get(RUN_FILE_KEY))
    if file is None:
        return CallDesk(lessons.sittings, programme, "", known=known, named_beside=lessons.mistakes)
    return CallDesk(lessons.sittings, programme, file.text, opened=opened_from(file.about.get(SHEET_OPENED)),
                    task=CallTask.from_record(file.about.get(TASK_FIELD)), held=held_pieces(file.about.get(RECORDED_FIELD)),
                    known=known, named_beside=lessons.mistakes)


def learning_run_hooks(words: Optional[WordsLedgerService], binding: Optional[TutorBindingService],
                       lessons: Optional[LessonParts] = None, calls: Optional[CallsOf] = None) -> ProjectRunHooks:
    """Hooks 1 and 2's Learning part (COACHING_PLATFORM_RFC §5.7, §6.2 row 4).

    Hook 2 declares `learner_record` for a project whose composed template has Learning's words or blocks registries
    (from the template alone: one tool list per generation), and nothing without the words ledger's writer (the host
    declares every tool hook 2 returns). Hook 1, for any project: a Learning project's owner turn that came as a voice
    note gets its note as the summary; when the run writes records, `learner_record`'s handler writes through `words`
    inside the run's workspace session, binds the voice tutor on the owner's turn (with the binding service), and
    refuses a word's result on a spoken turn that shows no tutor call's account.

    With `lessons` (Learning registered as a coaching type) the tool also keeps the lesson: its declaration carries the op
    `lesson`, and in a run the kernel bound to a course (`ProjectRun.programme`) the run's lesson desk writes it (a sent
    call's review by the call's own rules, `CallDesk`), and a
    spoken turn's note says what a spoken answer of a lesson is worth; the learner's turn is told whether the voice tutor is
    bound to the project, with what the records and `calls` say of its calls (`strands.voice_tutor`); and the cap of three new phrases of a block a day is
    lifted, since each lesson's plan says how much it holds. Without it nothing of this is there."""

    def project_tools(project: ProjectView) -> Tuple[Dict[str, Any], ...]:
        if words is None:       # no workspace store: no writer, so no tool (the host declares what this returns)
            return ()
        declaration = build_learner_record_declaration(
            project.registries, lessons.evidence_kinds if lessons is not None else ())
        return (declaration,) if declaration is not None else ()

    async def run_start(project: ProjectView, run: ProjectRun) -> RunStart:
        spoken, results_refused = spoken_learning_turn(project.project_type, run.owner_present, run.context)
        handlers: Dict[str, ToolHandler] = {}
        programme: Optional[BoundProgramme] = run.programme
        desk = (_lesson_desk(lessons, words, programme, project.slug, run)
                if lessons is not None and words is not None and programme is not None
                and project.project_type == ProjectType.LEARNING.value else None)
        note = SPOKEN_TURN_FACTS + SPOKEN_LESSON_NOTE if desk is not None else SPOKEN_TURN_NOTE
        if run.record is not None and words is not None:
            # Only the learner binds the voice tutor, on a turn of their own (owner decision R3).
            bind = (tutor_bind(binding.bind, run.user_id, project.slug)
                    if run.owner_present and binding is not None else None)
            handlers[LEARNER_RECORD_TOOL] = make_learner_record_handler(
                run.record(partial(words.learner_record, desk=desk, capped=lessons is None)), bind, spoken=results_refused)
        bound = (await binding.holds(run.user_id, project.slug)
                 if desk is not None and run.owner_present and binding is not None else None)
        tutor: Tuple[str, ...] = ()
        if bound is not None and programme is not None:
            held = await calls(run.user_id, project.slug) if calls is not None else ()
            tutor = (tutor_binding_line(bound, *voice_tutor(programme.facts, held)),)
        lines = (*((note,) if spoken else ()), *tutor)
        return RunStart(summary=lines, handlers=handlers)

    return ProjectRunHooks(run_start=run_start, project_tools=project_tools)
