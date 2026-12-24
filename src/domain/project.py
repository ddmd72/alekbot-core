"""The vocabulary of project channels (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §4, §5.2, §5.3, §5.5).

Waived on purpose (one concept, several small types): `Project` is the record a project's code needs (one per user and
slug), `ProjectExecutionSetting` its fixed provider, tier and thinking effort, `ProjectSessionState` the state of its
session (generation, the turns of the current generation, seq allocation, the owner-turn marks), `PendingFold` the
stored output of a fold that has not committed yet, `TurnKind` / `ProjectTurnDraft` / `ProjectTurn` one turn of the
session, `ProjectSession` a project with the turns of its current generation and its state snapshot, `SessionCut` what
a fold commits (with `FoldBaseline`, the registry texts a cut left), `AttachedModule` a module attached to the project
(`ModuleAttach` what the store's attach came to, `ModuleDetach` what its detach came to), `ProjectArchive` the owner's
close of the project (`ProjectArchiving` what the store's close came to), `NamesChange` what setting its title and
aliases came to, `ModeChange` what appending a mode came to, `modes` the append-only mode history (`ProjectModeEntry`, in `project_mode.py`; never rewritten), and `RequestFrame` the request of the last owner turn the fold resends. The large texts (the state
snapshot, a pending fold's output, the frame) are stored apart from the record, so the record stays small.

A project may have a family of subprojects (`domain.subproject`): its children are entries on this record
(`subprojects`, each with one fold-owned state file), never projects of their own, so nothing that lists or runs
projects meets a child; `structure` is the append-only list of the family's confirmed changes, one event each, logged
by the folds past `ProjectSessionState.structure_logged`. Every other per-project resource serves the whole family.

The project history has its own id, `project:{user_id}:{slug}` (`project_session_id`), carried in the turn context
under `HISTORY_SESSION_ID_KEY`; `message.context["session_id"]` keeps naming the channel's own session (§5.2).
"""
import hashlib
import json
import re
import pydantic
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from pydantic import (BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, field_validator, model_serializer,
                      model_validator)

from .turn_note import TurnNote
from .llm import Message, MessagePart, NativeItems
from .project_fold_task_keys import FoldTrigger
from .project_mode import ProjectModeEntry, modes_problem
from .project_thread_note import thread_note_message
from .subproject import StructureEvent, Subproject, children_problem
from .turn_hints import turn_hints_message
from .user import PerformanceTier

PROJECT_SESSION_PREFIX = "project:"
HISTORY_SESSION_ID_KEY = "history_session_id"   # context key: where the turn's history is read and written
HISTORY_WINDOW_KEY = "history_window"           # context key: how much of the history is sent
# Context key, set only by `notify` when it runs a project's own background work (a project reminder, PROJECT_INBOX_RFC
# §4.2): the project's slug, also where the run has no workroom and fires in the main chat. The spend tag reads it when
# `history_session_id` names no project, so such a run is that project's `turn` spend.
PROJECT_RUN_SLUG_KEY = "project_run_slug"
HISTORY_WINDOW_FULL = "full"                    # no cut by count, no history tier
UNANSWERED_FALLBACK = "fallback"                # an owner turn whose reply was the fallback's: stored with no answer
# An owner turn run as a long turn that failed, was cancelled or was lost: his words are his turn, with no answer (the
# failure line is the system's, never stored as an answer and never the place his words are kept).
UNANSWERED_LONG_TURN = "long_turn"
UNANSWERED_REASONS = frozenset({UNANSWERED_FALLBACK, UNANSWERED_LONG_TURN})
OWN_WORDS_JOIN = "\n\n"   # between the parts of an owner's message in its stored `text` (`owner_words`)

MAX_SLUG_LENGTH = 64
# One Firestore commit holds at most 10 MiB: a cut stores the state snapshot and the registry baseline in one
# transaction, so together they stay under this (the record, the fold and the metadata fit in the rest). The store
# refuses past it; the fold task checks the same number before it stores anything.
MAX_CUT_BYTES = 9 * 1024 * 1024
# The workspace path segment rule (`parse_workspace_path`), narrowed to lower-case letters, digits and hyphens (§5.6):
# a slug never holds ":", so the record id and the session id split unambiguously.
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def is_valid_slug(slug: object) -> bool:
    """True for a lower-case slug of letters, digits and hyphens, starting with a letter or digit, at most 64 long."""
    return isinstance(slug, str) and len(slug) <= MAX_SLUG_LENGTH and _SLUG.fullmatch(slug) is not None


def project_record_id(user_id: str, slug: str) -> str:
    """The project record's document id, `"{user_id}:{slug}"` (§4)."""
    return f"{user_id}:{slug}"


def project_session_id(user_id: str, slug: str) -> str:
    """The project history's id, `"project:{user_id}:{slug}"` (§5.2)."""
    return f"{PROJECT_SESSION_PREFIX}{user_id}:{slug}"


def parse_project_session_id(session_id: object) -> Optional[Tuple[str, str]]:
    """`(user_id, slug)` of a project history id, or None for any other id (a channel session id included). The slug
    is the part after the last ":"; an empty user id or an invalid slug is not a project id."""
    if not isinstance(session_id, str) or not session_id.startswith(PROJECT_SESSION_PREFIX):
        return None
    user_id, sep, slug = session_id[len(PROJECT_SESSION_PREFIX):].rpartition(":")
    if not sep or not user_id or not is_valid_slug(slug):
        return None
    return user_id, slug


class TurnKind(str, Enum):
    """Who a turn belongs to: the project's owner (answered by Smart), another member of the channel (stored, never
    answered), or a background run into the project session (a reminder)."""
    OWNER = "owner"
    MEMBER = "member"
    BACKGROUND = "background"


class ProjectExecutionSetting(BaseModel):
    """The project's model setting, fixed for a session (§5.4): a provider's tier and the thinking effort; the model is
    the one the provider serves at that tier when a session runs.

    `model` pins an exact model of that provider in the tier's place (None: the tier's own). It comes only from a
    project type's default (`ProjectPackages.execution_on`): the owner and the specialist choose a provider and a tier.
    The tier stays the setting's tier for everything else (the turn's clock, the cost row, a rotation to another
    provider). A setting without a pin is written without the field, so a stored record says what it said before."""
    provider: str
    tier: PerformanceTier
    thinking_effort: Optional[str] = None
    model: Optional[str] = None

    @model_serializer(mode="wrap")
    def _without_an_empty_pin(self, handler: SerializerFunctionWrapHandler) -> Dict[str, Any]:
        data: Dict[str, Any] = handler(self)
        if data.get("model") is None:
            data.pop("model", None)
        return data


class ProjectSessionState(BaseModel):
    """The state of the project session (§5.2).

    The current generation is the kept turns of earlier generations (`kept_seqs`, all below `active_from_seq`) and
    every turn from `active_from_seq` to `next_seq - 1`. Seqs start at 1 and are allocated by the store, never reused.

    Owner activity (§5.5, the idle fold): `last_owner_turn_started_at` is set when an owner turn starts;
    `last_finished_owner_turn_started_at` is the start mark of the latest-started owner turn that was stored, and
    `last_owner_seq` its seq. Both marks only move forward. The state snapshot (`state.md` as it was at the start of the
    generation, §5.3) is stored apart and read with the session (`ProjectSession.state_snapshot`)."""
    model_config = ConfigDict(extra="forbid")
    generation: int = 0
    active_from_seq: int = 1
    kept_seqs: List[int] = Field(default_factory=list)
    next_seq: int = 1
    last_owner_turn_started_at: Optional[datetime] = None
    last_finished_owner_turn_started_at: Optional[datetime] = None
    last_owner_seq: Optional[int] = None
    # The provenance key of this generation (§5.3): drawn when the project is created and again at every cut, so a key
    # that leaked into a prompt record or a log is valid for one generation only. "" on a record written before the
    # field existed: `Project.provenance_key` (generation 0's key) stands in until the first cut.
    generation_key: str = Field(default="", repr=False)
    # Bumped each time this generation's snapshot is replaced between folds (`ProjectStorePort.replace_state_snapshot`:
    # the close's status line). Not part of the project block's stamp: the block is held per generation.
    snapshot_revision: int = 0
    # Where the conversation stopped when the previous generation was cut: the fold's `thread`, written by the cut
    # that started this generation (every cut writes it, "" when the fold wrote none), rendered as the first message
    # of this generation's history (`generation_history`, `project_thread_note`). No turn: no seq, no owner mark.
    thread: str = ""
    # When the fold that started this generation was stored (its cut writes it): the date of the generation's state
    # snapshot as the last fold left it. None: generation 0 (the starting skeleton) or a record from before the field.
    folded_at: Optional[datetime] = None
    # What raised the fold whose cut started this generation (its cut writes it): `$new`, `$project off`, the owner's
    # quiet, the prompt size, the close. None: generation 0, or a record from before the field. Code-only: the lesson
    # card reads it (`restarted_since_owner_turn`), since a cut the owner asked for ends a lesson and a size cut does not.
    cut_by: Optional[FoldTrigger] = None
    # When the owner's `$new` command last cleared the project's turn note (`ProjectStorePort.clear_turn_note`). A run
    # that started before it writes no note after it (`ProjectStorePort.append_turn`). None: never cleared. A fold and
    # a model switch never set it.
    note_cleared_at: Optional[datetime] = None
    # How many entries of `Project.modes` the folds have written a `[mode]` line for (set only by a cut).
    modes_logged: int = 0
    # How many entries of `Project.structure` the folds have written a `[subproject]` line for (set only by a cut).
    structure_logged: int = 0

    def current_seqs(self) -> List[int]:
        """The seqs of the current generation in order: the kept turns, then `active_from_seq` .. `next_seq - 1`."""
        kept = sorted({s for s in self.kept_seqs if s < self.active_from_seq})
        return kept + list(range(self.active_from_seq, self.next_seq))

    def restarted_since_owner_turn(self) -> bool:
        """Whether the owner cut the session (`$new`, or `$project off` before an unbind) after the latest stored owner
        turn: this generation was started by such a cut and that turn sits below `active_from_seq`, so it was left in an
        earlier generation. A cut by the owner's quiet or by the prompt's size never counts; no stored owner turn: False."""
        return (self.cut_by in (FoldTrigger.NEW, FoldTrigger.UNBIND) and self.last_owner_seq is not None
                and self.last_owner_seq < self.active_from_seq)

    def owner_turn_in_progress(self, now: datetime, stale_after: timedelta) -> bool:
        """True when an owner turn started after the start of every stored owner turn, less than `stale_after` ago.
        A turn that died without being stored stops counting after `stale_after`. Two owner turns that overlap and
        finish in the reverse order of their starts read as finished once the later-started one is stored."""
        started = self.last_owner_turn_started_at
        if started is None or now - started >= stale_after:
            return False
        finished = self.last_finished_owner_turn_started_at
        return finished is None or started > finished


class PendingFold(BaseModel):
    """A fold's checked output, stored before its first write (§5.5); a retry re-applies it instead of a new call.

    `fold_id` is unique per fold run (a nonce the fold draws), never derived from the generation alone: two folds of
    one generation (idle, ceiling, `$new`, unbind each have their own dedup key) must be told apart. The first fold
    stored for a generation wins; every other fold of that generation re-applies the winner's output, and only the
    winner's id may commit the cut. `generation` is the generation the fold read.

    The folded range is part of the output: `active_from_seq` (the first turn the next generation keeps live) and
    `kept_seqs` are the cut the winner computed from the turns it read and archives. The cut commits only with exactly
    this range, so a fold that re-applies the output, or a redelivery that has read more turns since, never cuts turns
    the winner did not archive.

    A fold that re-applies a stored output acts as the stored fold: it stamps its workspace writes (`state.md`,
    `log.md`, the archive) with the STORED `fold_id`, never its own. Stamped with its own id, it would read the
    winner's landed `log.md` write as a foreign edit and append the lines a second time."""
    model_config = ConfigDict(extra="forbid")
    fold_id: str
    generation: int
    active_from_seq: int
    kept_seqs: List[int]
    output: Dict[str, Any]
    stored_at: datetime
    # What the stored output was computed from and what it has done so far (the fold task's re-apply, §5.5):
    # `run_inputs` maps every workspace path the fold read (`state.md`, `log.md`, each registry, each note it appends
    # to) to the generation it read (0: absent); `note_paths` the note files that existed; `log_lines` the log lines of
    # the base application (written LAST, after every other path); `paths` what each path's write came to.
    run_inputs: Dict[str, int] = Field(default_factory=dict)
    note_paths: List[str] = Field(default_factory=list)
    log_lines: List[str] = Field(default_factory=list)
    paths: Dict[str, "FoldPathRecord"] = Field(default_factory=dict)
    # The last fold of a project the owner closed (`Project.archived`): its status is the close's outcome. Once a
    # project is closed, the store keeps only such a fold's output (`ProjectStorePort.save_pending_fold`), so a fold
    # whose call began before the close never takes the generation in its place.
    closing: bool = False
    # The ids of the awaiting-answers entries the fold was shown: its outcomes naming any other id are dropped.
    awaiting_answers_shown: List[str] = Field(default_factory=list)
    # `len(Project.modes)` when the fold computed its lines (None: stored before modes; a re-apply writes no `[mode]` line).
    modes_through: Optional[int] = None
    # `len(Project.structure)` when the fold computed its lines (None: stored before subprojects).
    structure_through: Optional[int] = None
    # The children the fold folded: child id -> folded as closing.
    subprojects_folded: Dict[str, bool] = Field(default_factory=dict)

    def applied(self, path: str) -> bool:
        """True when the path's write landed or was skipped: a re-apply leaves it alone."""
        record = self.paths.get(path)
        return record is not None and record.applied


class FoldPathRecord(BaseModel):
    """What a pending fold's write to one workspace path came to (§5.5, the re-apply). `landed_generation` is the
    generation of the fold's own version; `skipped` a path the fold left as it was (an outside edit it could not
    re-apply over, a file deleted during the fold); `extra_log_lines` the log lines a re-applied computation of this
    path added to the base application's (written with `log.md`, last); `warning` the line the owner is told."""
    model_config = ConfigDict(extra="forbid")
    landed_generation: Optional[int] = None
    skipped: bool = False
    extra_log_lines: List[str] = Field(default_factory=list)
    warning: Optional[str] = None

    @property
    def applied(self) -> bool:
        return self.landed_generation is not None or self.skipped


class FoldBaseline(BaseModel):
    """The registry texts the last cut left (`seen` of the next fold): registry path -> text, for the generation it
    was stored with. Generation 0 with no texts before any cut."""
    model_config = ConfigDict(extra="forbid")
    generation: int
    texts: Dict[str, str] = Field(default_factory=dict)


class AttachedModule(BaseModel):
    """A module attached to a project (§5.7), with its parameters as stored (a list value for a list parameter)."""
    model_config = ConfigDict(extra="forbid")
    name: str
    params: Dict[str, Union[str, List[str]]] = Field(default_factory=dict)

    def composition_params(self) -> Dict[str, Union[str, Tuple[str, ...]]]:
        """The parameters as composition takes them (a list as a tuple)."""
        return {k: tuple(v) if isinstance(v, list) else v for k, v in self.params.items()}


class ModuleAttach(str, Enum):
    """What attaching a module to a stored project came to (`ProjectStorePort.attach_module`): attached; no such
    project; refused while a fold's output is stored (the fold re-applies it over the attach); or refused because the
    module list changed since the caller read it."""
    ATTACHED = "attached"
    NO_PROJECT = "no_project"
    FOLD_PENDING = "fold_pending"
    CHANGED = "changed"


class ModuleDetach(str, Enum):
    """What removing a module from a stored project came to (`ProjectStorePort.detach_module`): detached; no such
    project; refused while a fold's output is stored (the fold was computed with the module); or refused because the
    module list is not the one the caller read (the module is gone, or another change landed)."""
    DETACHED = "detached"
    NO_PROJECT = "no_project"
    FOLD_PENDING = "fold_pending"
    CHANGED = "changed"


class SnapshotReplace(str, Enum):
    """What replacing the current generation's state snapshot came to (`ProjectStorePort.replace_state_snapshot`):
    replaced; no such project; refused while a fold's output is stored (its cut writes the snapshot from the live
    `state.md`); or not applied (no snapshot of the current generation, or the edit found nothing to replace)."""
    REPLACED = "replaced"
    NO_PROJECT = "no_project"
    FOLD_PENDING = "fold_pending"
    NOT_APPLIED = "not_applied"


class ProjectArchive(BaseModel):
    """The owner closed the project (an owner action, never automatic): `outcome` is the status it closed with, one
    of its type's `close_statuses` (a Goal: reached or dropped; an Area: closed), `archived_at` when. A closed project
    has no channel, is left out of the active lists and is never bound as it is; its files stay where they are and
    stay readable, and its name stays taken. Reopening it (binding it again) clears this."""
    model_config = ConfigDict(extra="forbid")
    outcome: str
    archived_at: datetime


class ProjectArchiving(str, Enum):
    """What closing a stored project came to (`ProjectStorePort.archive_project`): closed now; closed before (the
    stored close stands and is returned, so a repeated save finishes the steps after it); no such project; or refused
    while a fold's output is stored (that fold was computed without the close and would take the generation)."""
    ARCHIVED = "archived"
    ALREADY_ARCHIVED = "already_archived"
    NO_PROJECT = "no_project"
    FOLD_PENDING = "fold_pending"


class NamesChange(str, Enum):
    """What setting a stored project's title, aliases and description came to (`ProjectStorePort.set_names`): set; no
    such project; the project is closed (its names are frozen with it); or its names or description are not the ones
    the caller read (another rename landed since)."""
    SET = "set"
    NO_PROJECT = "no_project"
    ARCHIVED = "archived"
    CHANGED = "changed"


class ModeChange(str, Enum):
    """What appending a mode entry to a stored project's history came to (`ProjectStorePort.append_mode`): set; no
    such project; the project is closed (its history is frozen with it); the current mode is not the one the caller
    read (another change landed since); or the mode is not one of the project's type."""
    SET = "set"
    NO_PROJECT = "no_project"
    ARCHIVED = "archived"
    CHANGED = "changed"
    WRONG_TYPE = "wrong_type"


PendingFold.model_rebuild()   # `paths` names FoldPathRecord, defined after it


# Fields a stored project record may still carry after their model line was removed (`Project._drop_retired_fields`):
# `model_notice` (the model line), `clock` (the Learning PoC's clock: its round, call and message days and its old
# signal raises, COACHING_PLATFORM_RFC §6.3 P5a) and `learning_session` (the Learning PoC's open session: its kind,
# item, why, plan and the learner's latest turn, §6.3 P5b1).
_RETIRED_FIELDS: Tuple[str, ...] = ("model_notice", "clock", "learning_session")


class Project(BaseModel):
    """One project of one user (§4): the record code needs. Its files live in the workspace under `projects/<slug>/`."""
    model_config = ConfigDict(extra="forbid")
    user_id: str
    slug: str
    template: str          # the project's type (a type package's name, §5.7)
    created_at: datetime
    bound_channel: Optional[str] = None    # the channel id the project is bound to, or None
    execution: ProjectExecutionSetting
    session: ProjectSessionState = Field(default_factory=ProjectSessionState)
    provenance_key: str = Field(repr=False)  # generation 0's key, drawn at create; Smart reads `current_key` (§5.3)
    pending_fold_id: Optional[str] = None  # the fold whose output is stored for the current generation, if any
    modules: List[AttachedModule] = Field(default_factory=list)   # attached modules, in attach order (§5.7)
    # A fresh model switch waiting for its fold (the owner's «Switch and start fresh»): the fold runs on `execution`,
    # its cut makes this the execution; a fold that fails finally drops it.
    pending_execution: Optional[ProjectExecutionSetting] = None
    # The owner closed the project (`ProjectArchive`); None while it is active.
    archived: Optional[ProjectArchive] = None
    # What the owner calls the project (`domain.project_names`): the title, shown first, and the short names it also
    # answers to. The slug stays its id; a project made before titles has none and is shown and found by its slug.
    title: Optional[str] = None
    aliases: List[str] = Field(default_factory=list)
    # One sentence in the owner's language on what the project is about (`domain.project_names`), shown on each line of
    # the projects specialist's list. Written only by the owner's save of a proposal; a project made before it has None.
    description: Optional[str] = None
    # The mode history, oldest first, append-only: a change appends (`ProjectStorePort.append_mode`), nothing is ever
    # rewritten, and a mode change starts no generation. `[]`: a record made before modes (unmigrated).
    modes: List[ProjectModeEntry] = Field(default_factory=list)
    # The family (`domain.subproject`): every child ever opened, closed ones included (ids are never reused), and the
    # append-only list of the family's confirmed structure changes, one event each. `[]`: a project without children.
    subprojects: List[Subproject] = Field(default_factory=list)
    structure: List[StructureEvent] = Field(default_factory=list)
    # The project's latest turn note: the three parts the bot's latest reply carried, with the run that wrote it and the
    # latest later run whose reply came without one (`domain.turn_note`). None: no reply carried a note yet. Written only in the append transaction of the reply's turn
    # (`ProjectStorePort.append_turn`) and removed only by the owner's `$new` (`ProjectStorePort.clear_turn_note`); code-only, never a workspace file, never rendered into the stored history.
    turn_note: Optional[TurnNote] = None

    @model_validator(mode="before")
    @classmethod
    def _drop_retired_fields(cls, data: Any) -> Any:
        """A record stored before a field was removed still carries it (`_RETIRED_FIELDS`); it loads, the field
        is gone. Nothing rewrites the stored record: the store's writes are field updates, so the old value stays where
        it was, read by nothing."""
        if isinstance(data, dict) and any(name in data for name in _RETIRED_FIELDS):
            return {key: value for key, value in data.items() if key not in _RETIRED_FIELDS}
        return data

    @model_validator(mode="after")
    def _modes_fit_the_type(self) -> "Project":
        problem = modes_problem(self.template, self.modes)
        if problem is not None:
            raise ValueError(problem)
        return self

    @model_validator(mode="after")
    def _children(self) -> "Project":
        problem = children_problem(self.subprojects)
        if problem is not None:
            raise ValueError(problem)
        return self

    @property
    def open_subprojects(self) -> List[Subproject]:
        """The children not closed, in record order."""
        return [child for child in self.subprojects if child.is_open]

    def subproject(self, sid: str) -> Optional[Subproject]:
        """The child with this id, open or closed, or None."""
        return next((child for child in self.subprojects if child.id == sid), None)

    @property
    def mode(self) -> Optional[str]:
        """The current mode: the last entry of the history, None for a record without one."""
        return self.modes[-1].mode if self.modes else None

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        if not is_valid_slug(value):
            raise ValueError(f"invalid project slug: {value!r}")
        return value

    @field_validator("user_id")
    @classmethod
    def _user(cls, value: str) -> str:
        if not value:
            raise ValueError("a project needs a user id")
        return value

    @property
    def record_id(self) -> str:
        return project_record_id(self.user_id, self.slug)

    @property
    def current_key(self) -> str:
        """The provenance key of the current generation: rotated at every cut, so it bounds a leak to one generation."""
        return self.session.generation_key or self.provenance_key

    @property
    def session_id(self) -> str:
        return project_session_id(self.user_id, self.slug)


class ProjectTurnDraft(BaseModel):
    """A turn before the store gives it a seq (§5.2).

    `text` is the owner's or member's message (or a background run's prompt); `tool_activity` the turn's tool calls
    and results in full; `answer` the answer's full text; `prompt_text` what goes back into the prompt as the turn's
    model message (for a member turn, its one user message), kept apart from the full tool activity so trimming a
    result changes the prompt text only. `prompt_tokens` is the prompt size of the turn's last LLM call. A member turn
    carries its author; an owner turn carries the start mark it set (`started_at`)."""
    model_config = ConfigDict(extra="forbid")
    kind: TurnKind
    created_at: datetime
    text: str = ""
    tool_activity: str = ""
    answer: str = ""
    prompt_text: str = ""
    prompt_tokens: Optional[int] = None
    author_user_id: Optional[str] = None
    author_display_name: Optional[str] = None
    started_at: Optional[datetime] = None
    # An owner turn stored with no assistant part (the reply was the fallback's, never the assistant's answer): the
    # reason, one of `UNANSWERED_REASONS`. Only an owner turn may be unanswered; the history shows the owner's message
    # alone. None (every turn stored before this field): answered.
    unanswered: Optional[str] = None
    # The instant the turn's live user message was stamped with (the time the model reads in front of the owner's
    # words). The history renders the stored message with it, so the next turn re-sends the same bytes and reads the
    # provider cache through them (PROJECT_CHANNELS_RFC §5.3). None (turns stored before this field, turns whose live
    # message is not known): `created_at` stands in.
    message_at: Optional[datetime] = None
    # The owner's own words as the parts the live message sent them in, when there were several (the text, a geo note,
    # each attachment's label, an alert about a file or a voice message that did not arrive): the history re-sends
    # them with the same part boundaries, which the adapters send as separate content blocks, so the next turn's
    # prefix holds through this message (§5.3). `text` is these parts joined (`owner_words`) and is what every
    # other reader reads. Empty: one part, which is `text` (and every turn stored before this field).
    text_parts: List[str] = Field(default_factory=list)
    # A background turn's user message exactly as its live run sent it (`notify`'s `[System: …]` frame with its
    # framing suffix; for an alert whose history form differs, the history form, which the run sent as its own words):
    # the history re-sends it, so the next owner turn's prefix holds through it (§5.3). `text` stays the bare alert every
    # other reader reads. Empty: `text` stands in (every turn stored before this field, and every other kind).
    sent_text: str = ""
    # The seq the store would have given the next turn when the owner turn's history was read (`GenerationHistory
    # .next_seq`, returned by Smart): the turns that request sent are exactly those below it. The history places the
    # owner turn right after them and before every turn stored while it ran, whatever seq the store gave it at the
    # end, so the next request's history up to these own words is this request's (`history_order`). None: an owner
    # turn stored without it (an unanswered one, every turn stored before this field) and every other kind, which keep
    # their seq's place.
    history_mark: Optional[int] = None
    # The turn as its provider took it, after the owner's own words (NATIVE_TURN_HISTORY_RFC §4.2): kept next to
    # `prompt_text` for an answered owner turn whose run one model served alone, on a model whose adapter writes
    # native items (`LLMPort.native_items`). The history replays it to that model (`turns_to_history`); every other
    # reader and request reads the text. None: text only (every other turn, and every turn stored before this field).
    native: Optional[NativeItems] = None
    # Whether the owner's words of the turn came as a voice note (a machine's transcript) or were typed: kept only in a
    # project whose type writes to its records at the fold, which may take only typed words for how the owner writes.
    # False only when `text` is what was typed and nothing else (no file's text, no geo note). None: not known, and then
    # the field is not written at all, so every other project's turns stay readable by a revision that has no such field.
    spoken: Optional[bool] = None

    @pydantic.model_serializer(mode="wrap")
    def _without_an_unknown_spoken(self, handler: pydantic.SerializerFunctionWrapHandler) -> Dict[str, Any]:
        data: Dict[str, Any] = handler(self)
        if data.get("spoken") is None:
            data.pop("spoken", None)
        return data

    @model_validator(mode="after")
    def _by_kind(self) -> "ProjectTurnDraft":
        if self.text_parts and (len(self.text_parts) < 2 or owner_words(self.text_parts) != (self.text, self.text_parts)):
            raise ValueError("text_parts holds two or more non-empty parts and `text` is them joined")
        if self.unanswered is not None and (self.kind is not TurnKind.OWNER or self.unanswered not in UNANSWERED_REASONS):
            raise ValueError("only an owner turn may be unanswered, for one of the known reasons")
        if self.kind is TurnKind.MEMBER and not (self.author_user_id and self.author_display_name):
            raise ValueError("a member turn carries its author's user id and display name")
        if self.kind is TurnKind.OWNER and self.started_at is None:
            raise ValueError("an owner turn carries the start mark it set")
        if self.history_mark is not None and self.kind is not TurnKind.OWNER:
            raise ValueError("only an owner turn carries the history mark of its request")
        if self.sent_text and self.kind is not TurnKind.BACKGROUND:
            raise ValueError("only a background turn keeps the text its run sent apart from its text")
        if self.native is not None and (self.kind is not TurnKind.OWNER or self.unanswered is not None):
            raise ValueError("only an answered owner turn keeps its native items")
        if self.spoken is not None and self.kind is not TurnKind.OWNER:
            raise ValueError("only an owner turn says how its words came")
        return self


class ProjectTurn(ProjectTurnDraft):
    """A stored turn: the draft plus the seq the store allocated and the caller's turn id it was stored under (a
    retried append with the same id returns this turn instead of storing a second one)."""
    seq: int
    turn_id: str = ""
    # The reply's note and the hints the turn's request carried, as every later request of the generation sends them after its answer (keyed,
    # `domain/turn_hints.py`). In memory only, put there by `ProjectSessionService.load_session` for a type that keeps
    # them: never dumped and never a field of the stored turn, so no other reader of the turns meets them.
    hints: Optional[str] = Field(default=None, exclude=True, repr=False)


class ProjectSession(BaseModel):
    """A project with the turns of its current generation, in order, and the generation's state snapshot (§5.2,
    §5.3)."""
    project: Project
    turns: List[ProjectTurn] = Field(default_factory=list)
    state_snapshot: str = ""
    # Child id -> its state snapshot of the current generation (written by the cut).
    subproject_snapshots: Dict[str, str] = Field(default_factory=dict)


class SessionCut(BaseModel):
    """What a fold commits by compare-and-set on `generation`, on the stored pending fold's id and on its range (§5.5
    step 4): the next generation starts at `active_from_seq` and keeps `kept_seqs` verbatim, with a new `state.md`
    snapshot. The range must equal the stored pending fold's. `registry_baseline` (registry path -> the text the fold
    left it at) becomes the next generation's baseline, the `seen` of the next fold; a registry left out of it is new
    to the next fold."""
    model_config = ConfigDict(extra="forbid")
    fold_id: str
    expected_generation: int
    active_from_seq: int
    kept_seqs: List[int] = Field(default_factory=list)
    state_snapshot: str = ""
    registry_baseline: Dict[str, str] = Field(default_factory=dict)
    # The next generation's note on where the conversation stopped (`ProjectSessionState.thread`); "" for none.
    thread: str = ""
    # When the fold's output was stored (`PendingFold.stored_at`); becomes the next generation's `folded_at`.
    folded_at: Optional[datetime] = None
    # The trigger of the fold that cuts; becomes the next generation's `cut_by` (None: not known).
    cut_by: Optional[FoldTrigger] = None
    # The watermark `ProjectSessionState.modes_logged` becomes (None: unchanged).
    modes_logged: Optional[int] = None
    # The watermark `ProjectSessionState.structure_logged` becomes (None: unchanged).
    structure_logged: Optional[int] = None
    # Child id -> its snapshot for the next generation (None: the cut leaves child snapshots alone — a caller from
    # before subprojects).
    subproject_snapshots: Optional[Dict[str, str]] = None
    # The closed children whose closing this fold applied to their files: the cut sets their `SubprojectClose.folded`.
    closed_folded: List[str] = Field(default_factory=list)


class RequestFrame(BaseModel):
    """The request of the last owner turn (§5.5): what the fold resends so its prefix matches the session's cache.
    `owner_seq` is the seq of the owner turn it belongs to (0 on the frame Smart returns: the handler stamps the stored
    turn's seq before saving it).

    `generation` is the session generation the turn ran in and `generation_key` the provenance key that generation's
    system prompt carries (§5.3): the fold keys its final message with it, never with the record's current key, which a
    cut may have rotated since. The key is stored with the frame because the record keeps only the current
    generation's key; it adds no exposure, the stored system prompt already holds it verbatim. Both are absent on a
    frame stored before the fields existed (None / "")."""
    owner_seq: int
    provider: str
    model: str
    thinking_effort: Optional[str] = None
    system_prompt: str = Field(repr=False)
    tools: List[Dict[str, Any]] = Field(default_factory=list)
    response_schema: Optional[Dict[str, Any]] = None
    saved_at: datetime
    generation: Optional[int] = None
    generation_key: str = Field(default="", repr=False)
    # The provider's cache keep-alive interval for this request's model and cache lifetime (`LLMPort.cache_keepalive_s`;
    # decisions/project_cache_keepalive.md): the owner turn schedules its pings with it. None: no keep-alive (the
    # provider offers none, or a frame stored before the field).
    keepalive_s: Optional[int] = None
    # What the prefix was built from (decisions/project_prefix_frozen_per_generation.md): the stamp of the project block
    # (`ProjectPromptContext.stamp`: the generation; a frame stored under the earlier, longer stamp no longer
    # matches and is rebuilt once) and the code's `PREFIX_VERSION` (`project_prefix_service`). With the generation, the provider, the model and the
    # thinking effort they make the prefix's key (`prefix_key`). "" / 0: a frame stored before the fields.
    block_stamp: str = ""
    prefix_version: int = 0
    # The digest of the prompt tokens' text the system prompt was built from (`text_digest` of the assembly's static
    # template: the token text alone, no fact, directive, location, skill or project block), so an uploaded token
    # reaches an open project at its next request. "": a frame stored before the field, or a template not known.
    template_digest: str = ""
    # Whether this owner turn sent the turn anchor (`USER_TURN_SYSTEM_ANCHOR`) after the owner's words. A turn the
    # playbook pilot runs sends none (its standing rules replace it), and OpenAI and Grok lift the anchor into the
    # request's leading developer item: a keep-alive or a fold that added it to a turn sent without it would differ
    # from the first input item on and read nothing from the cache. So they send it exactly when the turn did. Per
    # turn, never part of the prefix key; True on a frame stored before the field (every turn then sent it).
    turn_anchor: bool = True
    # What the project block in `system_prompt` holds of the type's records (`coaching_hooks.PromptParts.holds`), so a
    # later turn of the generation knows what the frozen block shows without reading its text. Never part of the
    # prefix key: a record that moved on is told under the message and reaches the block at the next generation. Empty:
    # a frame stored before the field, a project with no such records; its block holds none.
    block_holds: Tuple[str, ...] = ()


def text_digest(text: str) -> str:
    """A short digest of `text` for a prefix key: 32 hex characters of its SHA-256."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def prefix_base_key(frame: RequestFrame) -> str:
    """The part of the prefix key a request knows even when an account read failed: the generation, the block stamp,
    the provider, the model, the thinking effort and the prefix version. A request whose facts or skills could not be
    read sends the stored prefix of the same base key, whatever its content (`ProjectPrefixService.prefix_for`)."""
    return json.dumps([frame.generation, frame.block_stamp, frame.provider, frame.model, frame.thinking_effort,
                       frame.prefix_version], ensure_ascii=False)


def prefix_key(frame: RequestFrame) -> str:
    """What decides whether a stored frame is the prefix of a request (decisions/project_prefix_frozen_per_generation.md):
    the base key (`prefix_base_key`) and one digest of what the code and the tokens put in the prefix: the token
    template's digest, the tools and the response schema. Two frames with one key send the same system prompt, tools
    and schema up to the account's parts, which stay frozen, the owner's own fact removals included (they reach a
    project at its next fold); the key holds no secret (the generation key is left out: one generation has one key)."""
    content = json.dumps([frame.template_digest, frame.tools, frame.response_schema], ensure_ascii=False,
                         sort_keys=True)
    return json.dumps([json.loads(prefix_base_key(frame)), text_digest(content)], ensure_ascii=False)


def children_digest(project: Project) -> str:
    """The digest of the project's children list as a proposal read it: a structure change made against another list
    is refused."""
    blob = json.dumps([child.model_dump(mode="json") for child in project.subprojects], sort_keys=True,
                      ensure_ascii=False)
    return text_digest(blob)


def message_instant(timestamp: float) -> datetime:
    """The aware UTC instant of a live message's `created_at`, rounded to the microsecond exactly as the stamp renderer
    rounds it (`local_moment`): a value a microsecond before a minute ends renders the next minute live, and must render
    it again when the stored turn is read back."""
    return datetime.fromtimestamp(timestamp, tz=timezone.utc)


def owner_words(parts: Sequence[str]) -> Tuple[str, List[str]]:
    """The stored form of the owner's own words that the live message sent as `parts` (its text parts in order; an
    empty one is skipped, as the adapters skip it): the text, the parts joined by a blank line, which every reader but
    the history reads, and the parts the turn keeps for the history, none when there is one (the text is that part)."""
    kept = [part for part in parts if part]
    return OWN_WORDS_JOIN.join(kept), (kept if len(kept) > 1 else [])


class GenerationHistory(List[Message]):
    """A generation's history as messages (`generation_history`) with `next_seq`: the seq the store would give the next
    turn, read with these turns. An owner turn stores it as its `history_mark` (§5.3); 0 when unknown."""

    def __init__(self, messages: Sequence[Message] = (), next_seq: int = 0) -> None:
        super().__init__(messages)
        self.next_seq = next_seq


def history_order(turns: Sequence[ProjectTurn]) -> List[ProjectTurn]:
    """The turns in the order every request of the generation sends them (§5.3). A turn keeps its seq's place, except
    an owner turn that carries the history mark of its request (`history_mark`): it goes right after the turns below its
    mark (the ones its request sent) and before every turn with a seq at or past it (stored while it ran, before it was
    stored itself). Without concurrent writes this is seq order."""
    def place(turn: ProjectTurn) -> Tuple[int, int, int]:
        if turn.kind is TurnKind.OWNER and turn.history_mark is not None and turn.history_mark <= turn.seq:
            return turn.history_mark, 0, turn.seq
        return turn.seq, 1, turn.seq
    return sorted(turns, key=place)


def generation_history(thread: str, turns: List[ProjectTurn]) -> List[Message]:
    """The history of a generation as every request of it sends it (Smart, the fold, the keep-alive): the note on where
    the conversation stopped (`thread`, the generation's `ProjectSessionState.thread`) first, when there is one, then
    the turns in history order (`history_order`, `turns_to_history`). The note is no turn: it is never stored, numbered
    or read as the owner's words."""
    note = thread_note_message(thread)
    return ([note] if note is not None else []) + turns_to_history(history_order(turns))


def turns_to_history(turns: List[ProjectTurn]) -> List[Message]:
    """The session's turns as conversation messages, in the given order: an owner or background turn is one user
    message (its text, as the parts it was sent in when it kept them: `text_parts`; a background turn's `sent_text` when
    it kept the text its run sent) and one model message (its prompt text), an unanswered owner turn the user message alone; a member turn is one user message (its prompt text).
    Nothing else is added: no anchor, no note, no key (§5.3), but the hints an answered turn holds (`ProjectTurn.hints`,
    a type that keeps them in the talk), as one message of code's after the answer (`turn_hints_message`). A user message carries the instant its live message was
    stamped with when the turn stored one (`message_at`), else the turn's `created_at`. A turn that kept its native
    items carries them on its model message (`Message.native`): the adapter that wrote them sends them to the same
    model, every other request the text (NATIVE_TURN_HISTORY_RFC §4.3)."""
    messages: List[Message] = []
    for turn in turns:
        at = turn.created_at.timestamp()
        said = turn.message_at.timestamp() if turn.message_at is not None else at
        if turn.kind is TurnKind.MEMBER:
            messages.append(Message(role="user", parts=[MessagePart(text=turn.prompt_text)], created_at=said))
            continue
        said_parts = [MessagePart(text=text) for text in
                      ([turn.sent_text] if turn.sent_text else (turn.text_parts or [turn.text]))]
        messages.append(Message(role="user", parts=said_parts, created_at=said))
        if turn.unanswered is None:
            messages.append(Message(role="model", parts=[MessagePart(text=turn.prompt_text)], created_at=at,
                                    native=turn.native))
            if turn.hints:
                messages.append(turn_hints_message(turn.hints))
    return messages
