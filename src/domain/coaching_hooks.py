"""The host seam of the coaching platform (COACHING_PLATFORM_RFC §4, §5.7): the hooks' callable signatures, their
answer shapes and their no-op defaults. Pure: stdlib and domain.

The host knows the kernel only through this module: outside composition, the kernel, the type packages and the tests,
a file imports from the kernel nothing else (the coaching wall, rule 6). Each hook is one callable, injected alone into
the one host service that calls it. Every hook here has a no-op default that answers as the host did before the seam,
so a host service built without the kernel behaves as it always has.

| # | Hook (alias) | Host call site | Answer |
|---|---|---|---|
| 1 | `run_start(project, run)` (`RunStartHook`) | Smart, before the prompt is built, before the pilot's turn | `RunStart` |
| 2 | `project_tools(project)` (`ProjectToolsHook`) | Smart, where the project's record tools join the tool list | declarations |
| 3 | `read_roots()` (`ReadRootsHook`) | `WorkspaceService._dispatch` | the read-only roots (`ReadRoot`) |
| 4 | `reminder_fire(note, now)` (`ReminderFireHook`) | `ExecuteReminderTask`, before `notify` | `GateAnswer` |
| 5 | `lifecycle(event, project)` (`LifecycleHook`) | `ProjectCommandService`: a create after the files and before the record (the record about to be stored), a close after its writes, a reopen before its write | `LifecycleRefusal` or None |
| 6 | `feed(project, name)` (`FeedHook`) | `VoiceCallSetupService.prepare`, before the session is built, for the open project the voice binding names | `Feed` or None |
| 7 | `prompt_parts(user_id, project)` (`PromptPartsHook`) | `ProjectPromptService.load`, when a generation's project block is built, never on a turn that finds it built | `PromptParts` |
| 8 | `fold_records(user_id, project, moment)` (`FoldRecordsHook`) | `ProjectFoldTask`, before the fold's one call | `FoldRecords` |
| 9 | `fold_writes(user_id, project, moment, writes)` (`FoldWritesHook`) | `ProjectFoldTask`, once the fold's files landed and before the archive and the cut, for a type that writes its records at the fold | `FoldWritten` |
| 10 | `talk_leaves(user_id, project, moment, numbers)` (`TalkLeavesHook`) | `ProjectFoldTask`, between the archive and the cut, for the same types | whether the type keeps the turns that leave |

Hooks 1 and 2 ride Smart as one `ProjectRunHooks` pair (RFC §5.7: Smart's former `tutor_binding` parameter, one for
one). Until the kernel lands (P9 on), composition injects the type's own parts (Learning's, `coaching_setup`) or the
no-op defaults. The pair also carries the keys a type adds to the answer object (`answer_fields`,
`domain/answer_field.py`), whose values `RunStart.finish` is told. A run the kernel's day task starts (the client's
daily message, §5.4.1) carries the run origin `COACHING_DAY_RUN_ORIGIN`, one its plan-run task starts (§5.4.8)
`COACHING_PLAN_RUN_ORIGIN`: the host stamps it from the notification's origin, and the kernel reads it to know the run.

This module holds the seam's shapes on purpose (one concept: the host seam), waiving the one-public-class rule (RFC
§4.1).

Public interface:
    COACHING_DAY_RUN_ORIGIN                       the run origin of the kernel's day run (`background:coaching_day`)
    COACHING_PLAN_RUN_ORIGIN                      the run origin of the kernel's plan run (`background:coaching_plan`)
    ProjectView(slug, project_type, registries)   what hooks 1 and 2 are told of the run's project
    ProjectRun(user_id, owner_present, context, skill_names, record, zone, run_origin, generation, serial, seq,
               skills_loaded, programme, hints_given, begins)
                                                  the run hook 1 starts (hook 1)
    RunStart(summary, cards, return_gap_days, handlers, finish, programme, summary_for, events, sitting_open, mode)  hook 1's answer
    RunEnd(skills_loaded, answers)                what the host tells `RunStart.finish` when the run ends
    ProjectRunHooks(run_start, project_tools, answer_fields)
                                                  the pair Smart carries (hooks 1 and 2) and the types' answer keys
    joined_run_hooks(first, second)               one pair answering as both (the kernel's part, a type's own)
    joined_lifecycle(first, second)               hook 5 told to both (the kernel's part, a type's own)
    ReadRoot(folder, tree, pages)                 one read-only root of the workspace (hook 3)
    ClientPages(read, texts, listing, history)    a root whose pages are rendered per read for the run's project
    GateAnswer                                    RUN | HOLD (hook 4)
    LifecycleEvent                                CREATED | CLOSED | REOPENED (hook 5)
    LifecycleRefusal(reason)                      hook 5's refusal: a reopen it refuses is not made (None: allowed)
    Feed(block, opening, tools, pace)              hook 6's answer
    PromptPart(name, about, text), PromptParts(parts, holds)
                                                  hook 7's answer: the keys the project block gets, and what they show
    FoldTurn(number, id, at, typed, words, answer)
                                                  one folded turn, as hooks 8 and 9 are told of it
    FoldMoment(now, since, zone, turns)           the fold hooks 8 and 9 are asked at
    FoldRecords(text, handoff)                    hook 8's answer: the fold request's `type_records`, and Handoff as stored
    FoldWrite(place, turn, kind, quote, why, fields)
                                                  one record the fold's answer asks for (an item of `type_writes`)
    FoldWritten(written, already, refused)        hook 9's answer: how many items came to what
    TalkLeavesHook                                hook 10: whether the type keeps the turns that leave, to read them
    ToolHandler, RecordWrite, RecordBinding, SerialBinding, RunStartHook, ProjectToolsHook, ReadRootsHook, ReminderFireHook,
    LifecycleHook, FeedHook, PromptPartsHook, FoldRecordsHook, FoldWritesHook      the signatures
    no_run_start, no_project_tools, no_read_roots, run_every_reminder, no_lifecycle, no_feed, no_prompt_parts, no_fold_records,
    no_fold_writes, no_talk_leaves                the no-op defaults
    with_read_root(roots, root) -> ReadRootsHook  `roots` with `root` served first, in place of one of its folder
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, FrozenSet, Iterable, Mapping, Optional, Tuple

from .agent_note import AgentNote
from .answer_field import AnswerField, AnswerOutcome, FieldAnswer, check_answer_fields
from .call_local_tool import CallLocalTool
from .code_signal import CodeSignal
from .playbook import Playbook, PlaybookEvent
from .project import Project
from .project_fold import FoldWrite as FoldWrite
from .project_template import LedgerFile
from .voice_pace import VoicePace

# The day run's origin: `notify` stamps `background:<origin_detail>`, and the day task passes `coaching_day`.
COACHING_DAY_RUN_ORIGIN = "background:coaching_day"
# The plan run's origin, of the plan-run task: a run that makes the next plan with the client away and posts nothing.
COACHING_PLAN_RUN_ORIGIN = "background:coaching_plan"

# A local tool's handler, as the delegation engine runs it (`LocalToolHandler`): a `ToolCall` in, its `ToolResult`
# out (both typed by the engine; `Any` here keeps the seam's imports to what it names).
ToolHandler = Callable[[Any], Awaitable[Any]]


@dataclass(frozen=True)
class ProjectView:
    """What hooks 1 and 2 are told of the run's project: its slug, its type and its composed template's registries."""

    slug: str
    project_type: str
    registries: Tuple[LedgerFile, ...] = ()


# A record write as the host's record tools make it (`WorkspaceService.catalogue_record`'s form): the run's
# `WorkspaceCall`, the project's slug, the tool's name, its arguments and the day the record belongs to, in; a
# `WorkspaceResult` out (both the host's types, so `Any` here).
RecordWrite = Callable[[Any, str, str, Mapping[str, Any], date], Awaitable[Any]]
# The host's binding of a record write to the run (its call, slug and day) and its workspace session (its lock, so the
# calls of one response land in the order the model wrote them, and the generations they wrote): the tool's handler.
RecordBinding = Callable[[RecordWrite], ToolHandler]


# The host's binding of a tool handler to the run's workspace session: the handler runs under the session's lock, so the
# calls of one response land in the order the model wrote them, a record write among the workspace commands included.
SerialBinding = Callable[[ToolHandler], ToolHandler]


@dataclass(frozen=True)
class ProjectRun:
    """The run hook 1 starts (RFC §5.7): its user, whether the owner is in it, its context (read, never written), the
    skill names visible in this generation, and `record`, the host's binding of a record write to this run (a type's
    own record tool writes through it); None when the run writes no record. What a handler bound to the run needs
    besides (RFC §5.5.8): the user's time zone, the run's origin, the project's generation, and `serial`, the host's
    binding of a handler to the run's workspace session (None: the run has none, and a handler runs as it comes).
    `skill_names` are the skills whose body the run's history shows in this generation (a coaching step's anchor line
    reads them, COACHING_PLATFORM_RFC §5.3.7), and `seq` the turn's place in the project's session: the seq the store
    gives the next turn, read with the run's history (0: unknown). `skills_loaded` answers, at any moment of the run,
    the skills whose body the run itself has loaded so far (`use_skill`): the kernel's note on a write whose step's text
    nobody read (§5.3.7) must not name one the coach loaded a call earlier. `programme` is what the kernel's part of hook 1
    answered under the same name, for the type's part that runs after it (`joined_run_hooks`); the host gives none.
    `hints_given` are the hint cards whose text the run's history shows, each with the instant the newest turn it came
    with was answered (`turn_hints.hints_given`; empty for a type whose hints do not stay in the talk). `begins` is the number
    of the generation's first own turn (`ProjectSessionState.active_from_seq`; 0: unknown)."""

    user_id: str
    owner_present: bool
    context: Mapping[str, Any] = field(default_factory=dict)
    skill_names: Tuple[str, ...] = ()
    record: Optional[RecordBinding] = None
    zone: str = "UTC"
    run_origin: str = ""
    generation: int = 0
    serial: Optional[SerialBinding] = None
    seq: int = 0
    skills_loaded: Callable[[], Iterable[str]] = tuple
    programme: Optional[Any] = None
    hints_given: Mapping[str, datetime] = field(default_factory=dict)
    begins: int = 0


@dataclass(frozen=True)
class RunEnd:
    """What the host tells hook 1's `finish` when the run it started ends: the skills the run loaded (`use_skill` calls
    that brought a body), so the kernel's run line can say whether a named text was loaded, and what came of each
    answer key the project's type declares (`ProjectRunHooks.answer_fields`), read through `answer`. `finish` is told
    before the reply is stored or sent: a value belongs to a reply the run gave, not one the owner is known to have."""

    skills_loaded: Tuple[str, ...] = ()
    answers: Mapping[str, FieldAnswer] = field(default_factory=dict)

    def answer(self, name: str) -> FieldAnswer:
        """What came of the key `name`; a key this run's type does not declare was not asked for."""
        return self.answers.get(name, FieldAnswer(AnswerOutcome.NOT_ASKED))


RunFinish = Callable[[RunEnd], Awaitable[None]]
# (what the project block this run sends holds, `PromptParts.holds`) -> the summary's lines beside such a block
SummaryFor = Callable[[Tuple[str, ...]], Tuple[str, ...]]


async def _no_finish(end: RunEnd) -> None:
    return None


@dataclass(frozen=True)
class RunStart:
    """Hook 1's answer (RFC §5.7): the summary part's lines (code's text, shown to the model after the owner's words on
    a turn that ends with them, each in the system's voice, keyed and never stored), the cards the code-signal seam
    ranks, the owner's return gap in days (None: the host's), the type's handlers bound to this run, by tool
    name (a name the run's tools do not declare is never called), and `finish`, which the host awaits once when the
    run ends, with what it ran (`RunEnd`); a failure there is logged by the host and changes nothing. `programme` is the
    coaching programme the kernel bound to the run (`domain/coaching/bound_programme.py`), None when the project has none
    or its record could not be read; the host reads nothing in it. `summary_for` gives the summary's lines beside the
    project block the run sends: that block is frozen for a generation and may be behind the records, which the summary
    then says. The host asks `summary_beside` once the run's prefix is known, with what that prefix's block holds, and
    the answer takes the place of `summary` (None: the summary is the same beside any block). `events` are what the run
    was started for, in the playbook's words (`PlaybookEvent`): the host knows a day's message and a call's report only
    as runs without the owner, and which entry an event brings is the playbook's table, never said here. `sitting_open`:
    a sitting stood open when the run began, so the summary shows it with its plan; the ranker asks for the cards of a
    lesson's state only then. `mode`: the mode the run has in place of the project's stored one, by what is going on in the
    programme (`TypeDescriptor.mode_now`); None: the stored one."""

    summary: Tuple[str, ...] = ()
    cards: Tuple[CodeSignal, ...] = ()
    return_gap_days: Optional[int] = None
    handlers: Mapping[str, ToolHandler] = field(default_factory=dict)
    finish: RunFinish = _no_finish
    programme: Optional[Any] = None
    summary_for: Optional[SummaryFor] = None
    events: Tuple[PlaybookEvent, ...] = ()
    sitting_open: bool = False
    mode: Optional[str] = None

    def summary_beside(self, holds: Tuple[str, ...]) -> Tuple[str, ...]:
        return self.summary if self.summary_for is None else self.summary_for(holds)


RunStartHook = Callable[[ProjectView, ProjectRun], Awaitable[RunStart]]
# The type's own tool declarations for the project, from its type and template only (one tool list per generation).
ProjectToolsHook = Callable[[ProjectView], Tuple[Dict[str, Any], ...]]


async def no_run_start(project: ProjectView, run: ProjectRun) -> RunStart:
    """Hook 1 without the kernel and without a type's part: nothing added to the run."""
    return RunStart()


def no_project_tools(project: ProjectView) -> Tuple[Dict[str, Any], ...]:
    """Hook 2 without the kernel and without a type's part: no tool of the type's."""
    return ()


@dataclass(frozen=True)
class ProjectRunHooks:
    """Hooks 1 and 2, the pair Smart carries (RFC §5.7), and `answer_fields`: by project type, the keys its runs'
    answers carry besides the reply and the turn note (`domain/answer_field.py`). A table and not a callable, so that a
    key can come from nothing but the type, and a name declared twice refuses startup, where the pair is built. The
    kernel's part and a type's own may each fill it (`joined_run_hooks`), the kernel for its registry's types.
    `hints_stay`: the project types whose runs' hints stay in the talk (`domain/turn_hints.py`). `writes_at_fold`: those
    whose fold may write to their records (hook 9), and whose turns therefore keep how the owner's words came.
    `own_room`: those whose runs are a room of their own (decisions/course_own_room.md): Smart sends them the short start
    prompt (the profile `smart_course`, the hand-over tool, the type's own skills, no personal facts), whoever starts the
    run and whether or not the project pilot is on."""

    run_start: RunStartHook = no_run_start
    project_tools: ProjectToolsHook = no_project_tools
    answer_fields: Mapping[str, Tuple[AnswerField, ...]] = field(default_factory=dict)
    hints_stay: FrozenSet[str] = frozenset()
    writes_at_fold: FrozenSet[str] = frozenset()
    own_room: FrozenSet[str] = frozenset()

    def __post_init__(self) -> None:
        for fields in self.answer_fields.values():
            check_answer_fields(fields)


def joined_run_hooks(first: ProjectRunHooks, second: ProjectRunHooks) -> ProjectRunHooks:
    """One pair answering as both (the kernel's part and a type's own, each answering only for its projects): the
    declarations of `first`, then of `second`, and so each type's answer keys (a name both declare for one type is
    refused); hook 1 asks both, in that order, and joins their answers: the summary lines, the cards and the events in order, the
    first return gap given, the handlers of both (`first`'s for a tool both bind), the programme `first` bound
    (`second` is told of it as `ProjectRun.programme`), the summaries of both beside the run's block, and a `finish`
    that awaits both, in that order: a raising first one does not skip the second, and its error reaches the host (which
    logs it) after the second ran."""

    def project_tools(project: ProjectView) -> Tuple[Dict[str, Any], ...]:
        return tuple(first.project_tools(project)) + tuple(second.project_tools(project))

    async def run_start(project: ProjectView, run: ProjectRun) -> RunStart:
        a = await first.run_start(project, run)
        b = await second.run_start(project, run if a.programme is None else replace(run, programme=a.programme))
        async def finish(end: RunEnd) -> None:
            # Both run, whatever the first does; its error is raised after the second ran, for the host to log.
            try:
                await a.finish(end)
            finally:
                await b.finish(end)

        return RunStart(summary=a.summary + b.summary, cards=a.cards + b.cards,
                        return_gap_days=a.return_gap_days if a.return_gap_days is not None else b.return_gap_days,
                        handlers={**b.handlers, **a.handlers}, finish=finish, programme=a.programme,
                        summary_for=lambda holds: a.summary_beside(holds) + b.summary_beside(holds),
                        events=a.events + b.events, sitting_open=a.sitting_open or b.sitting_open,
                        mode=a.mode or b.mode)

    types = dict.fromkeys((*first.answer_fields, *second.answer_fields))
    fields = {t: (*first.answer_fields.get(t, ()), *second.answer_fields.get(t, ())) for t in types}
    return ProjectRunHooks(run_start=run_start, project_tools=project_tools, answer_fields=fields,
                           hints_stay=first.hints_stay | second.hints_stay,
                           writes_at_fold=first.writes_at_fold | second.writes_at_fold,
                           own_room=first.own_room | second.own_room)


CLIENT_ROOT = "client/"     # the coaching kernel's read root (RFC §5.3.3)
# (user id, project slug, path under the root) -> the page's text; raises `WorkspaceRefused` for no such page
PageRead = Callable[[str, str, str], Awaitable[str]]
# (user id, project slug, path under the root, a folder too) -> (path, text) of every page it names, for one search
PageTexts = Callable[[str, str, str], Awaitable[Tuple[Tuple[str, str], ...]]]
# (user id, project slug, folder under the root, "" for the root) -> the paths it holds (a folder ends with `/`)
PageListing = Callable[[str, str, str], Awaitable[Tuple[str, ...]]]
# (user id, project slug, page, pattern) -> the page's history: how the values it shows changed, newest first
PageHistory = Callable[[str, str, str, str], Awaitable[str]]


@dataclass(frozen=True)
class ClientPages:
    """A root whose pages are rendered on every read for the run's project (the coaching kernel's `client/`, RFC
    §5.3.3): its page, every page a path names (one call, so what they share is read once), its folder listings and a
    page's history. Each refuses with `WorkspaceRefused` (a project with no programme, a path that is no page) and
    raises on a store failure."""

    read: PageRead
    texts: PageTexts
    listing: PageListing
    history: PageHistory


@dataclass(frozen=True)
class ReadRoot:
    """One read-only top-level root the workspace serves beside the account's files (RFC §5.3.3, §5.7 hook 3): its
    folder, with its trailing slash (`playbook/`), and either the tree of files it serves (the playbook) or the pages
    it renders per read for the run's project (`pages`, the kernel's `client/`). `view` and `grep` read it (and
    `history` a page of `pages`); every other command naming one of its paths is refused."""

    folder: str
    tree: Optional[Playbook] = None
    pages: Optional[ClientPages] = None


class GateAnswer(str, Enum):
    """Hook 4's answer for one reminder fire (RFC §5.4.7): run it, or hold it (the fire ends silent, stamped as
    delivered)."""

    RUN = "run"
    HOLD = "hold"


class LifecycleEvent(str, Enum):
    """What hook 5 is told happened to a project (RFC §5.7)."""

    CREATED = "created"
    CLOSED = "closed"
    REOPENED = "reopened"
    BOUND = "bound"         # an open project that exists already is about to be given another channel


@dataclass(frozen=True)
class LifecycleRefusal:
    """Hook 5's refusal (RFC §5.7 row 5: "a reopen of a coaching project without a root is refused"): `reason`, one
    sentence the host shows the owner as the refusal's reason. The host stops a reopen or a bind it answers; at a create and a
    close the RFC names no refusal, so the host logs it and goes on."""

    reason: str


@dataclass(frozen=True)
class Feed:
    """Hook 6's answer, the type's render for a call (RFC §5.7): the block appended to the call's instructions as data,
    the opening's fields kept on the call-kind record for the call's end, the call-local tools the relay answers
    from the call config (`call_local_tool`), and how fast the voice is to speak (None: the type says nothing of it). The
    block tells the model the same pace in words."""

    block: str
    opening: Mapping[str, Any] = field(default_factory=dict)
    tools: Tuple[CallLocalTool, ...] = ()
    pace: Optional[VoicePace] = None


@dataclass(frozen=True)
class PromptPart:
    """One key of the project block given by the project's type: its name, the block's comment on it (one line: what it
    is for the reader) and its text, code's rendering of the project's records."""

    name: str
    about: str
    text: str


@dataclass(frozen=True)
class PromptParts:
    """Hook 7's answer: the block's keys, in order, and `holds`, one opaque name for each state of the records they
    show. The host keeps `holds` beside the block's bytes, in the generation's stored prefix, reads nothing in it, and
    hands it back to `RunStart.summary_beside`: that is how code knows on a later turn what a frozen block holds.
    `read_root`: the read-only root this project has beside its folder (`CLIENT_ROOT`), named by the block's folder
    line; "" for a project that has none."""

    parts: Tuple[PromptPart, ...] = ()
    holds: Tuple[str, ...] = ()
    read_root: str = ""


@dataclass(frozen=True)
class FoldTurn:
    """One folded turn, as the type's half is told of it: its `number` as the fold's request shows it, the caller's turn
    `id` its records are kept under, the instant of the message (`at`; of the answer, for a turn stored without the
    other), the owner's own `words`, the `answer` that was sent and the turn's tool calls with their results (`tools`),
    since a file sent with an answer is named there alone. `typed` is True only for words known to have been typed, all
    of them: a voice note's transcript is a machine's spelling, a quoted line is somebody else's, and of a turn stored
    before that was kept nobody knows, so these are False and prove nothing. A turn nobody wrote (a reminder, the day's message) has no words and is not typed;
    another member's message is no turn here."""

    number: int
    id: str
    at: datetime
    typed: bool = False
    words: str = ""
    answer: str = ""
    tools: str = ""


@dataclass(frozen=True)
class FoldMoment:
    """The fold hooks 8 and 9 are asked at: `now`, when it was made, `since`, when the fold before it was made (None:
    there was none, so the folded session is the project's first), the owner's time zone, and the folded `turns` in order,
    the ones the fold before kept among them (none for a type that writes nothing at the fold). `quiet`: the fold was raised by
    the owner's silence, they have not written since, and what it asks for will be written; False says nothing of them."""

    now: datetime
    since: Optional[datetime] = None
    zone: str = "UTC"
    turns: Tuple[FoldTurn, ...] = ()
    quiet: bool = False


@dataclass(frozen=True)
class FoldWritten:
    """Hook 9's answer: how many items were written, how many stood on record already, how many were refused; `broken`: how many of
    the refused were so because something failed. The fold lets them go like the others; a talk read once more is read again."""

    written: int = 0
    already: int = 0
    refused: int = 0
    broken: int = 0


# (the Handoff section as state.md holds it, the one the fold wrote) -> the one that is stored
HandoffAsStored = Callable[[str, str], str]


@dataclass(frozen=True)
class FoldRecords:
    """Hook 8's answer. `text`: what the type's records hold at the fold, code's rendering, which the request shows as the
    block `type_records` ("": no block); what the fold is to make of it stands in the type's `FOLD.md`. `handoff`: how the
    section that says what was in flight is stored, for a type that dates it by code; the host applies it to the fold's
    answer before the checks and before the answer is stored, so a fold applied again writes the same bytes, and so does a
    revision that has no such hook (None: as the fold wrote it)."""

    text: str = ""
    handoff: Optional[HandoffAsStored] = None


ReadRootsHook = Callable[[], Tuple[ReadRoot, ...]]
ReminderFireHook = Callable[[AgentNote, datetime], Awaitable[GateAnswer]]
# (event, the project: at a create the record about to be stored) -> a refusal, or None (allowed)
LifecycleHook = Callable[[LifecycleEvent, Project], Awaitable[Optional[LifecycleRefusal]]]
# (the open project the user's voice binding names, the call's name: its mode)
FeedHook = Callable[[Project, str], Awaitable[Optional[Feed]]]
# (user id, the project's record); a failed read raises; the host then builds a block without the parts, for one turn
PromptPartsHook = Callable[[str, Project], Awaitable[PromptParts]]
# (user id, the project's record, the fold); one that raises is logged, and the fold goes on as without the hook
FoldRecordsHook = Callable[[str, Project, FoldMoment], Awaitable[FoldRecords]]
# (user id, the project's record, the fold, its items); never raises: an item that does not hold is refused and logged,
# and the fold goes on. The same items may come again (a fold applied again): what stands on record is not written twice
FoldWritesHook = Callable[[str, Project, FoldMoment, Tuple[FoldWrite, ...]], Awaitable[FoldWritten]]


# (user id, the project's record, the fold with every folded turn, the numbers of those that leave the session) -> True: the
# type keeps them and deletes them itself once it has read them; False: the host deletes them. Asked before the cut, so the
# same fold may ask again; one that raises, or takes too long, is a False
TalkLeavesHook = Callable[[str, Project, FoldMoment, Tuple[int, ...]], Awaitable[bool]]


async def no_lifecycle(event: LifecycleEvent, project: Project) -> Optional[LifecycleRefusal]:
    """Hook 5 without the kernel and without a type's part: nothing more happens, nothing is refused."""
    return None


def joined_lifecycle(first: LifecycleHook, second: LifecycleHook) -> LifecycleHook:
    """Both parts of hook 5 (the kernel's, then a type's own), told in that order. A reopen or a bind `first` refuses is
    not told to `second`: it is not made. At a create and a close both are told, and the first refusal is answered."""
    async def lifecycle(event: LifecycleEvent, project: Project) -> Optional[LifecycleRefusal]:
        refusal = await first(event, project)
        if refusal is not None and event in (LifecycleEvent.REOPENED, LifecycleEvent.BOUND):
            return refusal
        own = await second(event, project)
        return refusal if refusal is not None else own
    return lifecycle


async def no_feed(project: Project, name: str) -> Optional[Feed]:
    """Hook 6 without the kernel and without a type's part: the call gets nothing."""
    return None


async def no_prompt_parts(user_id: str, project: Project) -> PromptParts:
    """Hook 7 without the kernel: the block holds nothing of the type's records."""
    return PromptParts()


async def no_fold_records(user_id: str, project: Project, moment: FoldMoment) -> FoldRecords:
    """Hook 8 without the kernel: the fold reads the session and the files alone."""
    return FoldRecords()


async def no_fold_writes(user_id: str, project: Project, moment: FoldMoment,
                         writes: Tuple[FoldWrite, ...]) -> FoldWritten:
    """Hook 9 without the kernel: nothing is written."""
    return FoldWritten()


async def no_talk_leaves(user_id: str, project: Project, moment: FoldMoment, numbers: Tuple[int, ...]) -> bool:
    """Hook 10 without the kernel: the turns that leave are deleted."""
    return False


def no_read_roots() -> Tuple[ReadRoot, ...]:
    """Hook 3 without the kernel and without the playbook pilot: no read-only root."""
    return ()


async def run_every_reminder(note: AgentNote, now: datetime) -> GateAnswer:
    """Hook 4 without the kernel: every reminder fires."""
    return GateAnswer.RUN


def with_read_root(roots: ReadRootsHook, root: ReadRoot) -> ReadRootsHook:
    """`roots` with `root` served first; a root of `roots` under the same folder gives way to it."""

    def read_roots() -> Tuple[ReadRoot, ...]:
        return (root, *(r for r in roots() if r.folder != root.folder))

    return read_roots
