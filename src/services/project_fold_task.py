"""The `project_fold` `/worker` task: one fold of a project session (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5).

Public interface:
    ProjectFoldTask(store, files, packages, run_fold, user_repo, notifications, agent_budget_s, side, ..., alert_sink)
        __call__(payload, headers) -> (body, status)        # a WorkerTask
    FoldAgentUnavailable                                    # raised by `run_fold` when no fold agent can be built
    FoldSideServices(texts, awaiting_answers, records, handoff_anew, hints_stay, writes, writes_at_fold, writes_on,
                     passes, after_cut)      # the optional services beside the files a fold reads or reaches
    RunFold = (user_id, account_id, slug, seqs, blocks, live_state, check) -> AgentResponse

What a fold does. The session's turns since the last fold are condensed into the project's files — a new `state.md`,
edited registries, appended notes and `log.md` lines — and archived; the session then starts a new generation from the
state file and the few turns the fold keeps. One model call (`ProjectFoldAgent`) proposes the edits; code applies and
checks them (`project_fold.apply_fold`). Everything the fold writes comes from ONE stored answer, so the files, the
archive and the cut always agree, whatever Cloud Tasks redelivers.

The flow (the card's steps): payload (400) -> user (`skipped`) -> project (`no_project`) -> generation (`stale`) -> an
idle fold superseded by a later owner turn (`superseded`) -> the template (`failed`) -> a pending fold of this
generation is re-applied without a call -> the session (`empty` with no new turn) -> the inputs and the registry
baseline (`failed` + owner notice without one) -> the one call, budget-guarded (`stale_frame`, `failed`, or 503 while
deliveries remain) -> the checks (`failed` when any fails) -> the size pre-check (`failed` + notice) -> the answer stored
as the pending fold -> the writes -> the passes -> the archive -> the cut with the registry baseline -> the folded turns
deleted and the warnings told to the owner (`folded`).

The heavy call is asked again only from the cache (decisions/project_fold_cached_retry.md). The fold call re-reads the
whole session on the session's model. The task gives the agent its checks (`check`: `apply_fold` over the inputs it
read, the closing outcome applied as below), so one judge sees every answer: a rejected answer is asked for again in
the same request, at most twice, only when the first call read at least 80% of its input from cache and the agent's
budget holds another call; the agent decides that from measured usage. A redelivery never re-makes the call for what
an answer said: an answer still rejected (`fold_invalid_output`), or one the task's own check after the call refuses,
ends the delivery `failed` (200) with one ops alert (`alert_sink`; a failed post is logged and swallowed); the next
trigger folds afresh. Only a provider error, a timeout or a missing budget before the call asks Cloud Tasks for another
delivery (503). What can be held in code is: the model gives structured fields and code renders every strict line
(`project_fold`).

Each delivery runs inside one `project_fold.delivery` span (the fold's model calls are its children), with ERROR status
when it ends `failed`.

The writes (from the stored pending fold only). The base application is recomputed from the inputs at the generations
the fold read (`PendingFold.run_inputs`), never from the live files: after `state.md` landed the live file already holds
the fold's adds. Order: `state.md`, each edited registry, each note appended to, `log.md` LAST — its lines are the base
application's plus every path's extra lines, so a crash before it never leaves a log line without its edit, and a line
is never written twice. Each path is written once, stamped with the fold id, under the generation read, and recorded on
the pending fold when it lands. A generation conflict: the fold's own version found in the path's history counts as
landed; a file gone since it was read is skipped and never recreated; another writer's version is re-applied over (an
append appends onto it; a replace is recomputed from the live text and re-checked). A failed re-check abandons the fold
while nothing landed (the next trigger calls afresh) and otherwise keeps the outside edit, skips the path and warns.
There is no three-way merge: the other writers of `state.md` are the module attach (C2), which refuses while a fold
is pending, and the owner's save of the Brief (`ProjectTextService`), which replaces only the owner-only section the
merge never touches, so a re-apply over its version keeps it; the model never writes it (`workspace.is_fold_owned_path`).

Where the owner is told. Every notice of a fold (warnings, a stuck fold, a project that cannot fold) and every owner
text the fold proposes (`owner_drafts`, drafted and posted after the cut with a Save button) go to the project's bound
channel, read with the record; only a project with no channel (an unbind fold) reaches the owner's main chat.

The mode lines. The mode history of the record is append-only and `session.modes_logged` counts its entries a fold
has logged. A fold writes one `[mode]` line (code, never the model) for each entry from the watermark up to
`len(modes)` read once with the record, stored on the pending fold as `modes_through`; a re-apply rebuilds the same
lines from the stored value, and the cut sets the watermark to it. An entry appended while the fold's call runs lies
beyond `modes_through` and is the next fold's. A mode set at creation has no press frame; it is logged the same way.

The cut stores the registry baseline: the next fold's `seen`, never derived from version history (the bucket expires
old versions). A written registry is stored as written; a skipped one keeps the previous baseline (the next fold then
applies this session's changes to it once); an untouched one as read, or, its version gone, the previous baseline or
the live text. A live registry is never left out; a deleted one is (the next fold treats a recreated file as new).

A stored output that fails its checks on the inputs found now: abandoned while nothing landed; after a path landed, the
files whose input version is gone are skipped when every violation is about them, else the fold fails. A fold that
cannot finish (that failure, or leaving turns still missing at the delivery cap) tells the owner once per stored
output. `log.md` is composed from the path records as stored at that moment, without a line about a skipped file.

A closed project (`Project.archived`) folds once more, on its `close` trigger only; every other trigger answers
`archived` before any call. The close's fold is told the outcome (the `session` block's `closing:` line), its status is
set to it by code whatever the model proposed, and it proposes no owner text (`project_fold.as_closing`); its stored
output is marked `closing`, the only kind the store keeps for a closed project, so a fold whose call began before the
close never takes the generation.

A fresh model switch (`Project.pending_execution`) waits for a `new` fold: the cut applies it (`commit_cut`); a `new`
fold with nothing to fold applies it at once; a `new` fold that ends `failed` or `stale_frame` drops it and tells the
owner, in the project's channel, that the model did not switch (`_settle_switch`).

What the checks read besides the files. A decision's quoted basis is checked against the owner turns of the folded
session (the session read for the call; on a re-apply, the folded turns loaded for the archive). A `workspace:` ref of
a catalogue record is checked against the live files of the project's folder, listed when the template holds a
catalogue with a `ref` field (the materials catalogue) - at the call and again at a re-apply, so a file removed in
between fails the re-apply's base check like any other changed input.

The awaiting-answers list. With the awaiting-answers list service set, `_fold` reads the open entries once after the session and gives them to the
fold as the `awaiting_answers` block; a read that raises is logged as a WARNING and folds with no block and no sweep, since the
list is not a project record and a fold never fails over it. The fold's `awaiting_answers_outcomes` live in its stored output.
After `log.md` landed and before the cut, the applier hands them to `settle` (a close fold also closes every entry left
open); `settle` is idempotent, so a re-applied stored fold settles again as a no-op. A `settle` that raises is a retry
(503): the next delivery re-applies from the stored output. Nothing of the list is written into the project's files.

What the type's records hold. A type that keeps records of its own beside the files (a coaching programme) is asked once,
after the session is read, what they hold now (`records`, hook 8 of `domain/coaching_hooks.py`; the default gives
nothing). Its text is the request's `type_records` block, and its `handoff` says how the Handoff section is stored: the
type dates by code what the section says, which no wording can hold. That is applied to every answer before the checks,
so the size check counts what is written, and to the output before it is stored, so a re-apply by any revision writes the
same bytes and nothing new is stored. A hook that raises is logged as an ERROR and the fold goes on without it.
Such a type has Handoff written anew at every fold by design (`handoff_anew`, its packages), so a Handoff much shorter
than the last is no loss there and the owner gets no notice of it; every other section, and every other type, is
watched as before. It goes by the package and not by the hook's answer, so a re-apply says the same.

What the fold writes to the type's records. A type may let the fold write to its records (`writes_at_fold`, its packages;
hook 9, `writes`). Its hook 8 is then told the folded turns (`FoldMoment.turns`), and the items of the answer's
`type_writes`, those that rest on a turn and those that name what is on record, are handed to `writes` after the files and the list landed and before the cut, so a delivery that ends
between the two hands over the same items again, which the hook answers as already on record. A record is never worth a
fold: an item of another shape, a refused one, a hook that raises or takes longer than `TYPE_WRITES_TIMEOUT_S` is
logged, the cut follows, and nothing is asked or tried again. `PROJECT_FOLD_TYPE_WRITES=off` keeps the writing off and
changes nothing of what is stored; the request then says that the fold is asked for no end of a sitting. A type may have the
fold end what the owner's silence left open, so both hooks are told whether the fold came of that silence
(`FoldMoment.quiet`); hook 9 is told it anew, from the project's record, right before the items. In every other project the items are dropped before the answer is stored.

The passes. A folded session may be read for more than the fold's own answer: `passes` asks it again over the prefix the fold's
call has just read, once everything of that answer is written and before the archive and the cut
(`services/project_fold_passes.py`). It is the last moment the cache holds the session and the turns are still stored. No pass
holds the cut: what it fails at is logged. The time left for the model is counted as for the fold's own call.

After the cut the type is told of it (`after_cut`, hook 10), for whatever waited for the session to be folded; one that raises
or takes longer than `AFTER_CUT_TIMEOUT_S` is logged, and a delivery that died before it does not ask again.

The family. A project with subprojects folds in one call: the output carries a part for every child the fold folds
(`subprojects`), code applies the project's part to `state.md` and each child's part to its own fold-owned file
`subprojects/<id lowercased>.md` (`subproject_fold.apply_family_fold`). The folded set is every open child and every closed child
whose close no fold has applied yet (folded as closing: its file ends with the outcome); it is stored on the pending
fold (`subprojects_folded`), and a re-apply rebuilds exactly that set, never reads a fresh one, so a child opened
after the output was stored is not in it. A fold that folds a closing child also rewrites `subprojects/closed.md`
whole from the record. The structure lines (`[subproject]`, one per `Project.structure` event past the session's
`structure_logged`) are code-written like the `[mode]` lines and bounded by the stored `structure_through`. The cut stores
a snapshot of every child still open, marks the closing ones folded and moves the structure watermark. A project
without children folds exactly as before.

The fold applies the structure. The owner's press of a structure proposal writes the record only; the fold applies the
events past the watermark, in code, before it builds the model's inputs (`subproject_moves.apply_structure`): a folded
child whose file holds nothing yet starts from its skeleton with the Brief of its OPENED event, and each MOVED item's
line is put into its target and taken out of its source, in memory, its id kept for the same prefix and otherwise the
next free id of the family at this fold. The model reads the files as they are after the moves; the application starts
from them too, so the moves reach storage through the fold's own writes, and a re-apply from the stored inputs makes the
same moves. A press after the inputs were read is past `structure_through` and is applied by the next fold.

One `[ProjectFold]` line per delivery (ids and counts, never file text).

`FoldSideServices` lives here with the one task it feeds (the constructor stays within the arity cap), waived on purpose
from the one-public-class rule.
"""
from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, FrozenSet, List, Mapping, NoReturn, Optional, Sequence, Set, Tuple

from ..domain.agent import AgentResponse, AgentStatus
from ..domain.cloud_task_delivery import CloudTaskDelivery
from ..domain.exceptions import (
    ProjectContentTooLarge,
    ProjectSessionOvertaken,
    ProjectDraftRejected,
    WorkspaceConflict,
    WorkspaceRefused,
)
from ..domain.project import (
    MAX_CUT_BYTES,
    FoldBaseline,
    PendingFold,
    Project,
    ProjectTurn,
    SessionCut,
    TurnKind,
)
from ..domain.coaching_hooks import (
    AfterCutHook, FoldMoment, FoldRecords, FoldRecordsHook, FoldWritesHook, no_after_cut, no_fold_records,
    no_fold_writes)
from ..domain.project_archive import archive_base, render_archive
from ..domain.project_awaiting_answers import AskEntry
from ..domain.project_checks import FoldCheck, FoldViolation
from ..domain.project_composition import HANDOFF_HEADING
from ..domain.project_draft import DraftOrigin
from ..domain.project_draft_receipt import draft_data, render_model
from ..domain.project_fold import (
    REF_FIELD,
    FoldApplication,
    FoldOutput,
    apply_fold,
    as_closing,
    check_state,
    code_views,
    parse_fold_output,
    parse_thread,
    section_body,
    with_section,
    without_type_writes,
)
from ..domain.project_fold_inputs import (
    archive_turns,
    render_subprojects_block,
    extra_log_lines,
    fold_turns,
    lines_not_naming,
    next_free_ids,
    passport_heading,
    project_file_path,
    render_fold_rules,
    render_log_append,
    render_pre_fold_views,
    render_awaiting_answers_block,
    render_registry_lines,
    render_rules_block,
    render_session_block,
    render_template_block,
    retired_ids_from_log,
    session_heading,
    session_seqs_for,
    violation_file,
)
from ..domain.project_fold_pass import FoldOvertaken, PassedFold
from ..domain.project_fold_request import (
    FOLD_BAD_INPUT,
    FOLD_INVALID_OUTPUT,
    FOLD_NO_FRAME,
    FOLD_NO_PROJECT,
    FOLD_STALE_FRAME,
    FOLD_TURNS_MISSING,
    FoldAnswerCheck,
    FoldCallResult,
    violation_codes,
)
from ..domain.project_fold_task_keys import (
    FOLD_DEADLINE_S,
    MAX_FOLD_DELIVERIES,
    MAX_PATH_EXTRA_LOG_BYTES,
    OWNER_TURN_STALE,
    FoldTrigger,
)
from ..domain.project_owner_text import OwnerTextProposal, OwnerTextTarget
from ..domain.project_prompt import project_rules_path
from ..domain.project_packages import ProjectPackages
from ..domain.project_registry import RegistryInput, check_registry, read_registry
from ..domain.project_mode import mode_line
from ..domain.project_template import LOG_FILE, STATE_FILE, ProjectTemplate, RegistryRole, SectionClass, TemplateError
from ..domain.ui_messages import UIMessage
from ..domain.subproject import (
    SUBPROJECTS_FOLDER,
    StructureEvent,
    StructureEventKind,
    Subproject,
    subproject_file_name,
    subproject_state_path,
)
from ..domain.subproject_moves import FamilyStructure, apply_structure, child_skeleton
from ..domain.subproject_fold import CLOSED_SUBPROJECTS_FILE, FoldChild, apply_family_fold, render_closed_subprojects
from ..domain.workspace import BackgroundWrite
from ..ports.alert_sink import AlertSinkPort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger
from ..utils.telemetry import mark_span_error, start_span

if TYPE_CHECKING:
    from .project_awaiting_answers_service import ProjectAwaitingAnswersService
    from .project_fold_files import LiveFiles, ProjectFoldFiles
    from .project_fold_passes import ProjectFoldPasses
    from .project_text_service import ProjectTextService
    from .user_notification_service import UserNotificationService

# (user_id, account_id, slug, seqs, blocks, live_state, check): `check` is the task's checks of an answer, which the
# agent runs on every answer before it accepts one (None: the parse alone).
RunFold = Callable[[str, Optional[str], str, Sequence[int], Mapping[str, str], Optional[str], Optional[FoldAnswerCheck]],
                   Awaitable[AgentResponse]]

# Answers (the `status` of the 200 body; RETRY is the 503 that asks Cloud Tasks for another delivery).
SKIPPED, NO_PROJECT, STALE, SUPERSEDED, EMPTY = "skipped", "no_project", "stale", "superseded", "empty"
ARCHIVED = "archived"     # a closed project: only its `close` fold folds
STALE_FRAME, FAILED, FOLDED, DONE, ABANDONED, RETRY = "stale_frame", "failed", "folded", "done", "abandoned", "retry"
# Kept free of the dispatch deadline for what follows the call (the writes, the archive, the cut).
DEADLINE_RESERVE_S = 210
# The longest the type's records may hold back the cut; within the reserve above. An item is one record read, one commit and
# one read of the evidence after it; planned at half a second an item, the eighty items a fold may bring (`TYPE_WRITES_MAX`, `RECORD_WRITES_MAX`) take
# forty seconds: a third of this.
TYPE_WRITES_TIMEOUT_S = 120.0
# The longest who waited for the cut may take to be told of it: the folded turns are deleted after it.
AFTER_CUT_TIMEOUT_S = 15.0
_AGENT_FAILED_PREFIX = "Agent failed. Last error: "
_MAX_NOTICE_LINES = 20
_SLACK = "slack"      # a project's channel is a Slack channel (`$project` binds Slack channels only)
_EDIT_PREFIX = re.compile(r"^([A-Z]+)\d")
_BLOCKED = {"baseline": UIMessage.PROJECT_FOLD_BLOCKED_BASELINE, "size": UIMessage.PROJECT_FOLD_BLOCKED_SIZE,
            "workspace": UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE}


class FoldAgentUnavailable(Exception):
    """`run_fold` could not build the fold agent (the user is gone or inactive): nothing to retry."""


@dataclass(frozen=True)
class FoldSideServices:
    """What a fold reads or reaches beside the files, each optional: the drafter of the owner texts it proposes
    (`texts`), the awaiting-answers list it reads and settles (`awaiting_answers`), and what the records of the project's
    type hold (`records`, module docstring). `handoff_anew`: the project types that have Handoff written anew at every
    fold, where its shrinking is not told to the owner. `hints_stay`: those whose turns have hints
    beside them (`TypeDescriptor.hints_stay`), deleted with the folded turns; for any other type nothing
    looks for them. `writes`: what writes the answer's `type_writes` to the records of the types `writes_at_fold`,
    while `writes_on`, asked at each fold, says so. `passes`: what else the folded session is read for (None: nothing);
    `after_cut`: who is told that it is cut."""
    texts: Optional["ProjectTextService"] = None
    awaiting_answers: Optional["ProjectAwaitingAnswersService"] = None
    records: FoldRecordsHook = no_fold_records
    handoff_anew: FrozenSet[str] = frozenset()
    hints_stay: FrozenSet[str] = frozenset()
    writes: FoldWritesHook = no_fold_writes
    passes: Optional["ProjectFoldPasses"] = None
    after_cut: AfterCutHook = no_after_cut
    writes_at_fold: FrozenSet[str] = frozenset()
    writes_on: Callable[[], bool] = lambda: True


class _Answer(Exception):
    """Ends the delivery with this status (and HTTP code)."""

    def __init__(self, status: str, code: int = 200) -> None:
        super().__init__(status)
        self.status = status
        self.code = code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _nonce() -> str:
    return secrets.token_hex(8)


def _utc_day(moment: datetime) -> date:
    return (moment.astimezone(timezone.utc) if moment.tzinfo is not None else moment).date()


@dataclass
class _Run:
    """One delivery."""
    user_id: str
    slug: str
    generation: int
    trigger: FoldTrigger
    seq: int
    retry_count: int
    started: float
    account_id: Optional[str] = None
    channel: Optional[str] = None     # the project's bound channel, read with the record: where its notices go
    calls: int = 0
    skipped_paths: int = 0
    zone: str = "UTC"                 # the owner's time zone, as their profile says it now


@dataclass
class _Fold:
    """What one fold's computation is made of; the same for the first application and every re-apply."""
    project: Project
    template: ProjectTemplate
    baseline: FoldBaseline
    seqs: List[int]
    fold_date: date
    session_start: date
    note_paths: List[str]          # relative to the project folder
    dropped: FrozenSet[str] = frozenset()   # the headings modules bring (a detached module's sections leave the state)
    owner_turns: Mapping[int, str] = field(default_factory=dict)   # the folded owner turns' texts by number (a
    # decision's basis points at one; code copies its words)
    project_paths: Optional[List[str]] = None   # the live files of the project folder; None: no ref is checked
    closing: bool = False                   # the fold that follows the owner's close: its status is the outcome
    modes_through: Optional[int] = None     # `len(project.modes)` this fold logs up to (None: no `[mode]` line)
    children: Tuple[FoldChild, ...] = ()    # the subprojects this fold folds (module docstring, "The family")
    structure_through: Optional[int] = None  # `len(project.structure)` this fold logs up to (None: no structure line)
    child_starts: Mapping[str, str] = field(default_factory=dict)   # the text a child with no file starts from

    @property
    def mode_lines(self) -> Tuple[Tuple[date, str], ...]:
        """The `[mode]` lines: the history entries from the record's watermark up to `modes_through`, each with the
        mode before it. The same for a re-apply, as `modes_through` is the stored one."""
        if self.modes_through is None:
            return ()
        modes = self.project.modes
        start = self.project.session.modes_logged
        return tuple((entry.since.astimezone(timezone.utc).date(),
                      mode_line(entry, modes[i - 1].mode if i > 0 else None))
                     for i, entry in enumerate(modes[:self.modes_through]) if i >= start)

    @property
    def structure_events(self) -> List[StructureEvent]:
        """The structure events this fold applies and logs: from the record's watermark up to `structure_through`. The
        same for a re-apply, as `structure_through` is the stored one."""
        if self.structure_through is None:
            return []
        return list(self.project.structure[self.project.session.structure_logged:self.structure_through])

    def structured(self, texts: Mapping[str, str]) -> Tuple[Dict[str, str], FamilyStructure]:
        """The input texts by workspace path after this fold's structure events (module docstring, "The fold applies
        the structure"), and what the events came to. Without children and events, the texts as given."""
        events = self.structure_events
        if not self.children and not events:
            return dict(texts), FamilyStructure(texts={})
        contours = {"": texts.get(self.path(STATE_FILE), "")}
        templates = {"": self.template}
        for child in self.children:
            contours[child.subproject.id] = texts.get(self.child_path(child.subproject.id), "")
            templates[child.subproject.id] = child.template
        applied = apply_structure(contours, templates, events, log_text=texts.get(self.path(LOG_FILE), ""),
                                  starts=self.child_starts, closing={c.id for c in self.closing_children()})
        result = dict(texts)
        result[self.path(STATE_FILE)] = applied.texts[""]
        for child in self.children:
            result[self.child_path(child.subproject.id)] = applied.texts[child.subproject.id]
        return result, applied

    def structure_lines(self, applied: FamilyStructure) -> Tuple[Tuple[date, str], ...]:
        """The `[subproject]` lines of the applied events, each dated by its event's instant; a move by the fold's
        day, as the fold is what moved the item (or kept it)."""
        return tuple((self.fold_date if event.kind is StructureEventKind.MOVED else _utc_day(event.at), line)
                     for event, line in zip(self.structure_events, applied.lines))

    @property
    def slug(self) -> str:
        return self.project.slug

    def child_path(self, sid: str) -> str:
        return subproject_state_path(self.slug, sid)

    def closing_children(self) -> List[Subproject]:
        """The children this fold folds as closing, in id order."""
        return [c.subproject for c in self.children if c.closing is not None]

    def path(self, relative: str) -> str:
        return project_file_path(self.slug, relative)

    def relative(self, path: str) -> str:
        return path[len(project_file_path(self.slug, "")):]

    def compute(self, fold: FoldOutput, texts: Mapping[str, str]) -> FoldApplication:
        """`apply_fold` over input texts by workspace path (absent: empty), after the structure events (`structured`)."""
        texts, applied = self.structured(texts)
        log = texts.get(self.path(LOG_FILE), "")
        registries = {ledger.path: RegistryInput(texts.get(self.path(ledger.path), ""),
                                                 self.baseline.texts.get(ledger.path))
                      for ledger in self.template.registries()}
        state = texts.get(self.path(STATE_FILE), "")
        common: Dict[str, Any] = dict(
            session_start=self.session_start,
            retired_ids=[*retired_ids_from_log(log, self.template), *applied.left],
            registries=registries, note_paths=self.note_paths, project_name=self.slug,
            dropped_headings=self.dropped, owner_turns=list(self.owner_turns.values()),
            owner_turns_by_seq=self.owner_turns, project_paths=self.project_paths, closing=self.closing,
            mode_lines=self.mode_lines)
        if not self.children and not applied.lines:
            return apply_fold(state, fold, self.template, self.seqs, self.fold_date, **common)
        child_texts = {c.subproject.id: texts.get(self.child_path(c.subproject.id), "") for c in self.children}
        return apply_family_fold(state, fold, self.template, self.children, child_texts, self.seqs, self.fold_date,
                                 structure_lines=self.structure_lines(applied), **common)


def _owner_turns_by_seq(turns: Sequence[ProjectTurn], seqs: Sequence[int]) -> Dict[int, str]:
    """The texts of the owner turns among the folded ones, by turn number (a decision's basis points at one)."""
    folded = set(seqs)
    return {t.seq: t.text for t in turns if t.kind is TurnKind.OWNER and t.seq in folded}


def _codes(violations: Sequence[FoldViolation]) -> str:
    """The checks that failed, as `code×count`, sorted: a log line names the checks, never their text
    (a violation's detail quotes the answer and the files)."""
    return violation_codes(violations)


def _one_line(violations: Sequence[FoldViolation]) -> str:
    return "; ".join(f"{v.check.value}: {v.detail}" for v in violations).replace("\n", " ")


def _skip_warning(message: UIMessage, **fields: str) -> str:
    """The stored warning of a skipped path: the UI string and its fields, rendered in the owner's language when the
    notice is composed (the record outlives the delivery that wrote it)."""
    return json.dumps({"message": message.value, "fields": fields}, ensure_ascii=False)


def _read_skip_warning(stored: str) -> Tuple[Optional[UIMessage], Dict[str, str]]:
    try:
        data = json.loads(stored)
        return UIMessage(data["message"]), {str(k): str(v) for k, v in data["fields"].items()}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None, {}


def _skip_log(stored: str) -> str:
    message, fields = _read_skip_warning(stored)
    return stored if message is None else f"{message.value} {fields}"


def _note_text(lines: Sequence[str], current: str) -> str:
    """Lines appended to a note, after a line break when the note's text does not end with one."""
    prefix = "\n" if current and not current.endswith("\n") else ""
    return prefix + "".join(f"{line}\n" for line in lines)


def _handoff_as_stored(fold: FoldOutput, output: Mapping[str, Any], records: FoldRecords,
                       former: str) -> Tuple[FoldOutput, Dict[str, Any]]:
    """The fold and its output with the Handoff section as the type stores it (`FoldRecords.handoff`); as they are for a
    type that says nothing of it, or an answer without the section, which the checks refuse."""
    written = fold.sections.get(HANDOFF_HEADING)
    if records.handoff is None or written is None:
        return fold, dict(output)
    return with_section(fold, output, HANDOFF_HEADING, records.handoff(former, written))


class ProjectFoldTask:
    """Runs one delivery of `project_fold`; a `WorkerTask`. See the module docstring.

    `run_fold` makes the fold call (composition builds the agent per call; `FoldAgentUnavailable` when it cannot);
    `agent_budget_s` is one fold call's own time budget (the agent's timeout): a call is made only while that much is
    left before the dispatch deadline. `alert_sink` (optional) gets one ops alert for a fold whose answer could not be
    applied."""

    def __init__(self, *, store: ProjectStorePort, files: "ProjectFoldFiles", packages: ProjectPackages,
                 run_fold: RunFold, user_repo: UserRepository, notifications: "UserNotificationService",
                 agent_budget_s: float, side: FoldSideServices = FoldSideServices(),
                 clock: Callable[[], datetime] = _utcnow,
                 monotonic: Callable[[], float] = time.monotonic, nonce: Callable[[], str] = _nonce,
                 alert_sink: Optional[AlertSinkPort] = None) -> None:
        self._store = store
        self._files = files
        self._packages = packages
        self._run_fold = run_fold
        self._users = user_repo
        self._notifications = notifications
        self._texts = side.texts
        self._awaiting_answers = side.awaiting_answers
        self._records = side.records
        self._handoff_anew = side.handoff_anew
        self._hints_stay = side.hints_stay
        self._writes = side.writes
        self._passes, self._after_cut = side.passes, side.after_cut
        self._writes_at_fold, self._writes_on = side.writes_at_fold, side.writes_on
        self._agent_budget_s = agent_budget_s
        self._clock = clock
        self._monotonic = monotonic
        self._nonce = nonce
        self._alert_sink = alert_sink

    async def __call__(self, payload: Dict[str, Any], headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        """400 for a malformed payload; 503 (`retry`) when another delivery may succeed; else 200 with the status."""
        run = self._parse(payload, headers)
        if run is None:
            return {"error": "malformed project_fold payload"}, 400
        with start_span("project_fold.delivery", {"project.slug": run.slug, "fold.trigger": run.trigger.value,
                                                  "fold.generation": run.generation,
                                                  "fold.retry_count": run.retry_count}) as span:
            try:
                status, code = await self._fold(run), 200
            except _Answer as answer:
                status, code = answer.status, answer.code
            if run.trigger is FoldTrigger.NEW and code < 500:
                await self._settle_switch(run, status)
            span.set_attribute("fold.status", status)
            span.set_attribute("fold.calls", run.calls)
            if status == FAILED:
                mark_span_error(span, f"project fold {status}")
        line = (f"[ProjectFold] user={run.user_id[:8]} slug={run.slug} trigger={run.trigger.value} "
                f"gen={run.generation} status={status} calls={run.calls} "
                f"skipped={run.skipped_paths} ms={int((self._monotonic() - run.started) * 1000)}")
        (logger.error if status == FAILED else logger.info)(line)
        return {"status": status}, (503 if code >= 500 else code)

    def _parse(self, payload: Mapping[str, Any], headers: Mapping[str, Any]) -> Optional[_Run]:
        user_id, slug = payload.get("user_id"), payload.get("slug")
        generation, seq = payload.get("generation"), payload.get("seq")
        try:
            trigger = FoldTrigger(payload.get("trigger"))
        except ValueError:
            return None
        if not (isinstance(user_id, str) and user_id and isinstance(slug, str) and slug):
            return None
        if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in (generation, seq)):
            return None
        delivery = CloudTaskDelivery.from_headers({str(k): str(v) for k, v in headers.items()})
        retries = delivery.retry_count if delivery is not None and delivery.retry_count is not None else 0
        return _Run(user_id=user_id, slug=slug, generation=int(generation), trigger=trigger,  # type: ignore[arg-type]
                    seq=int(seq), retry_count=retries, started=self._monotonic())  # type: ignore[arg-type]

    # -- steps 2-11 ---------------------------------------------------------------------------------------------------

    async def _fold(self, run: _Run) -> str:
        profile = await self._users.get_user(run.user_id)
        if profile is None or not profile.is_active or not profile.account_id:
            return SKIPPED
        run.account_id, run.zone = profile.account_id, profile.config.timezone
        project = await self._store.get_project(run.user_id, run.slug)
        if project is None:
            return NO_PROJECT
        run.channel = project.bound_channel
        state = project.session
        if state.generation != run.generation:
            return STALE
        if project.archived is not None and run.trigger is not FoldTrigger.CLOSE:
            return ARCHIVED
        if run.trigger is FoldTrigger.IDLE and (
                state.last_owner_seq != run.seq or state.owner_turn_in_progress(self._clock(), OWNER_TURN_STALE)):
            return SUPERSEDED
        template = self._template(project)
        pending = await self._store.get_pending_fold(run.user_id, run.slug)
        if pending is not None and pending.generation == state.generation:
            return await self._apply(run, project, self._template(project, pending.subprojects_folded), pending)
        try:
            session = await self._store.load_session(run.user_id, run.slug)
        except ProjectSessionOvertaken:
            raise _Answer(RETRY, 503)
        if session is None:
            return NO_PROJECT
        project, state = session.project, session.project.session
        if state.generation != run.generation:
            return STALE
        seqs = state.current_seqs()
        if not any(seq >= state.active_from_seq for seq in seqs):
            return EMPTY
        baseline = await self._baseline(run)
        ask_entries = await self._open_asks(run)
        folded = self._folded_set(project)
        template = self._template(project, folded)
        children = self._children(project, folded)
        now = self._clock()
        fold_ctx = _Fold(project=project, template=template, baseline=baseline, seqs=seqs, fold_date=_utc_day(now),
                         session_start=_utc_day(session.turns[0].created_at), note_paths=[],
                         dropped=self._packages.module_headings(), owner_turns=_owner_turns_by_seq(session.turns, seqs),
                         closing=project.archived is not None, modes_through=len(project.modes),
                         children=children, structure_through=len(project.structure),
                         child_starts=self._child_starts(project, children))
        live = await self._read_inputs(run, fold_ctx)
        rules = await self._files.live(run.user_id, project_rules_path(run.slug))   # read only: the fold never writes it
        shown, _ = fold_ctx.structured(live.texts)       # the model reads the files after the structure events
        before = [live.texts.get(fold_ctx.path(STATE_FILE), "")] + [
            live.texts.get(fold_ctx.child_path(c.subproject.id), "") for c in children]
        blocks = self._blocks(fold_ctx, shown, session.turns, rules[0] if rules is not None else "", ask_entries,
                              before=before)
        live_state = shown[fold_ctx.path(STATE_FILE)]
        closing = project.archived.outcome if project.archived is not None else None
        writing = project.template in self._writes_at_fold
        records = await self._type_records(run, project, FoldMoment(
            now, state.folded_at, run.zone, fold_turns(session.turns) if writing else (),
            quiet=writing and run.trigger is FoldTrigger.IDLE and self._writes_on()))
        if records.text.strip():
            blocks["type_records"] = records.text
        former = section_body(live_state, template, HANDOFF_HEADING) or ""

        def check(fold: FoldOutput) -> Sequence[FoldViolation]:
            """The checks below, run by the agent on every answer: the same inputs, Handoff as it is stored, the closing
            outcome applied."""
            fold = _handoff_as_stored(fold, {}, records, former)[0]
            if closing is not None:
                fold = as_closing(fold, {}, closing)[0]
            return fold_ctx.compute(fold, live.texts).violations

        result = await self._call(run, seqs, blocks, live_state, check)
        fold, output = _handoff_as_stored(result.fold, result.output, records, former)
        if not writing:
            fold, output = without_type_writes(fold, output)
        result = self._closing(run, replace(result, fold=fold, output=output), closing)
        application = fold_ctx.compute(result.fold, live.texts)
        if not application.ok:
            logger.error("[ProjectFold] %s: the answer failed %d checks (%s); nothing written", run.slug,
                         len(application.violations), _codes(application.violations))
            await self._alert(run, f"the answer failed the checks after the call: {_codes(application.violations)}")
            raise _Answer(FAILED)
        await self._size_check(run, fold_ctx, application, live.texts)
        for relative in application.appends:            # the notes the output appends to, as they are now
            path = fold_ctx.path(relative)
            if path not in live.generations:
                found = await self._files.live(run.user_id, path)
                live.texts[path], live.generations[path] = found if found is not None else ("", 0)
        pending = PendingFold(
            fold_id=uuid.uuid4().hex, generation=state.generation, active_from_seq=max(seqs) + 1,
            kept_seqs=sorted(set(result.fold.keep)), output=result.output, stored_at=now,
            run_inputs=dict(live.generations), note_paths=list(fold_ctx.note_paths),
            log_lines=list(application.log_lines), closing=closing is not None,
            awaiting_answers_shown=[e.entry_id for e in ask_entries], modes_through=fold_ctx.modes_through,
            structure_through=fold_ctx.structure_through, subprojects_folded=dict(folded))
        try:
            stored = await self._store.save_pending_fold(run.user_id, run.slug, pending)
        except (ValueError, ProjectContentTooLarge) as e:
            logger.error("[ProjectFold] %s: the fold output was refused by the store: %s", run.slug, e)
            return FAILED
        if stored is None:
            return STALE
        return await self._apply(run, project, template, stored)

    @staticmethod
    def _closing(run: _Run, result: FoldCallResult, outcome: Optional[str]) -> FoldCallResult:
        """The last fold of a closed project: the outcome is its status, and it proposes no owner text."""
        if outcome is None:
            return result
        if result.fold.status != outcome:
            logger.info("[ProjectFold] %s: closing fold proposed status %s; %s is written", run.slug,
                        result.fold.status, outcome)
        fold, output = as_closing(result.fold, result.output, outcome)
        return replace(result, fold=fold, output=output)

    @staticmethod
    def _folded_set(project: Project) -> Dict[str, bool]:
        """The subprojects a new fold folds: every open child (False) and every closed child no fold has applied the
        close of yet (True: folded as closing)."""
        return {c.id: c.closed is not None for c in project.subprojects
                if c.closed is None or not c.closed.folded}

    def _children(self, project: Project, folded: Mapping[str, bool]) -> Tuple[FoldChild, ...]:
        """The folded set as `FoldChild`ren, in id order: each with its composed template, and the outcome of its close
        when it is folded as closing. `folded` is the set of a new fold or the stored one of a re-apply, never a fresh
        read of the record's set."""
        children: List[FoldChild] = []
        for sid in sorted(folded, key=lambda n: int(n[1:])):
            child = project.subproject(sid)
            if child is None:
                raise _FoldStateError(f"the fold names subproject {sid}, which the record does not hold")
            try:
                template = self._packages.compose_child(project.slug, child.template)
            except TemplateError as e:
                logger.error("[ProjectFold] %s: the template of %s does not compose: %s", project.slug, sid, e)
                raise _Answer(FAILED)
            closing = child.closed.outcome if folded[sid] and child.closed is not None else None
            children.append(FoldChild(subproject=child, template=template, closing=closing))
        return tuple(children)

    def _child_starts(self, project: Project, children: Sequence[FoldChild]) -> Dict[str, str]:
        """The text each folded child starts from when its file holds nothing yet: its type's skeleton cut to the child
        template, with the Brief its OPENED event carries (the press writes no file; this fold writes the first)."""
        briefs = {event.subproject: event.brief for event in project.structure
                  if event.kind is StructureEventKind.OPENED}
        starts: Dict[str, str] = {}
        for child in children:
            sid = child.subproject.id
            try:
                skeleton = self._packages.type_package(child.subproject.template).skeleton.get(STATE_FILE, "")
                starts[sid] = child_skeleton(skeleton, child.template, briefs.get(sid))
            except TemplateError as e:
                logger.error("[ProjectFold] %s: the skeleton of %s does not compose: %s", project.slug, sid, e)
                raise _Answer(FAILED)
        return starts

    def _template(self, project: Project, folded: Mapping[str, bool] = {}) -> ProjectTemplate:
        """The project's template; with a family, its log accepts the tags of the folded children's types."""
        try:
            tags: List[str] = []
            for sid in folded:
                child = project.subproject(sid)
                if child is not None:
                    tags += self._packages.type_package(child.template).pack.log_tags
            return self._packages.compose(project.slug, project.template,
                                          [(m.name, m.composition_params()) for m in project.modules],
                                          extra_log_tags=tags)
        except TemplateError as e:
            logger.error("[ProjectFold] %s: the template does not compose: %s", project.slug, e)
            raise _Answer(FAILED)

    async def _baseline(self, run: _Run) -> FoldBaseline:
        """The registry baseline (`seen`); a later generation without one never folds (fail closed)."""
        baseline = await self._store.get_fold_baseline(run.user_id, run.slug)
        if baseline is None:
            await self._blocked(run, "baseline")
            raise _Answer(FAILED)
        return baseline

    async def _read_inputs(self, run: _Run, fold: _Fold) -> "LiveFiles":
        notes: List[str] = []
        folders = sorted({t.notes_folder for t in (fold.template, *(c.template for c in fold.children))
                          if t.notes_folder is not None})        # the family's notes folders
        for folder in folders:
            notes += await self._files.note_paths(run.user_id, fold.path(f"{folder}/"))
        fold.note_paths = [fold.relative(p) for p in notes]
        fold.project_paths = await self._project_paths(run, fold)
        paths = [fold.path(STATE_FILE), fold.path(LOG_FILE)] + [fold.path(r.path) for r in fold.template.registries()]
        paths += [fold.child_path(c.subproject.id) for c in fold.children]
        if fold.closing_children():
            paths.append(fold.path(CLOSED_SUBPROJECTS_FILE))
        return await self._files.read_live(run.user_id, paths)

    async def _project_paths(self, run: _Run, fold: _Fold) -> Optional[List[str]]:
        """The live files of the project's folder when a catalogue of the template refers to files (`ref`); else
        None."""
        catalogues = fold.template.ledgers_with_role(RegistryRole.CATALOGUE)
        if not any(ledger.field(REF_FIELD) is not None for ledger in catalogues):
            return None
        return await self._files.live_paths(run.user_id, fold.path(""))

    async def _open_asks(self, run: _Run) -> List[AskEntry]:
        """The open entries of the awaiting-answers list, [] without the service or when the read fails (WARNING: a fold never fails
        over the log)."""
        if self._awaiting_answers is None:
            return []
        try:
            return list(await self._awaiting_answers.list_open(run.user_id, run.slug))
        except Exception as e:
            logger.warning("[ProjectFold] %s: awaiting-answers list not read, folding without it: %s: %s", run.slug,
                           type(e).__name__, e)
            return []

    async def _type_records(self, run: _Run, project: Project, moment: FoldMoment) -> FoldRecords:
        """What the records of the project's type hold (module docstring); nothing when the hook raises: a fold never fails
        over it."""
        try:
            return await self._records(run.user_id, project, moment)
        except Exception as e:
            logger.error("[ProjectFold] %s: the type's records not read, folding without them: %s: %s", run.slug,
                         type(e).__name__, e, exc_info=True)
            return FoldRecords()

    async def _still_quiet(self, run: _Run) -> bool:
        """Whether the silence that raised this fold still lasts: the owner has written nothing since, read anew, for the
        model took minutes."""
        if run.trigger is not FoldTrigger.IDLE:
            return False
        project = await self._store.get_project(run.user_id, run.slug)
        return (project is not None and project.session.last_owner_seq == run.seq
                and not project.session.owner_turn_in_progress(self._clock(), OWNER_TURN_STALE))

    def _blocks(self, fold: _Fold, texts: Mapping[str, str], turns: Sequence[ProjectTurn],
                rules_text: str, ask_entries: Sequence[AskEntry] = (), *, before: Sequence[str] = ()) -> Dict[str, str]:
        """The blocks the task renders (`project_fold_inputs`) from `texts`, the inputs after the structure events;
        `rules_text` is the live `rules.md` ("" when absent); `before` the state texts as read, before the moves, whose
        ids count for the free ids too (an id a moved item left is never handed out again)."""
        template, nonce = fold.template, self._nonce()
        state_text, log_text = texts[fold.path(STATE_FILE)], texts[fold.path(LOG_FILE)]
        registry_texts = {r.path: texts[fold.path(r.path)] for r in template.registries()}
        child_texts = {c.subproject.id: texts.get(fold.child_path(c.subproject.id), "") for c in fold.children}
        defects: List[FoldViolation] = list(check_state(state_text, template))
        registry_defects: List[FoldViolation] = []
        records: Dict[str, Tuple[Any, ...]] = {}
        for ledger in template.registries():
            text = registry_texts[ledger.path]
            registry_defects += check_registry(text, ledger, seen=fold.baseline.texts.get(ledger.path),
                                               today=fold.fold_date, live_paths=fold.project_paths)
            records[ledger.path] = tuple((r.record_id, r.fields) for r in read_registry(text, ledger)
                                         if r.fields is not None)
        views = code_views(state_text, template, None, fold.fold_date, records, fold.slug)
        type_package = self._packages.type_package(fold.project.template)
        module_texts = [(m.name, self._packages.module_package(m.name).fold_text) for m in fold.project.modules]
        child_type_texts = [(c.subproject.template, self._packages.type_package(c.subproject.template).fold_text)
                            for c in fold.children if c.subproject.template != fold.project.template]
        others = [*child_texts.values(), *before]
        free_ids = self._family_free_ids(fold, state_text, log_text, registry_texts, others)
        subprojects = render_subprojects_block(
            fold.children, child_texts, free_ids, fold.slug, nonce, self._child_views(fold, child_texts)
        ) if fold.children else ""
        session_text = "\n".join(f"{t.text}\n{t.tool_activity}\n{t.answer}" for t in turns)
        rules = render_rules_block(rules_text, fold.slug, nonce)
        awaiting_answers = render_awaiting_answers_block(ask_entries, fold.slug, nonce)
        return {
            "fold_rules": render_fold_rules(type_package.fold_text, module_texts, child_type_texts),
            "template": render_template_block(
                template, next_free_ids(template, state_text, log_text, registry_texts, other_states=others)),
            "session": render_session_block(fold.slug, fold.project.template, fold.project.session.generation,
                                            fold.fold_date, fold.session_start, fold.seqs,
                                            closing=(fold.project.archived.outcome
                                                     if fold.project.archived is not None else None)),
            "registry_lines": render_registry_lines(template, fold.slug, registry_texts, session_text,
                                                    registry_defects, nonce),
            "views": render_pre_fold_views(views, defects + registry_defects, fold.slug, nonce,
                                           passport=passport_heading(template)),
            **({"subprojects": subprojects} if subprojects else {}),   # left out without a folded child
            **({"rules": rules} if rules else {}),     # left out with no rules.md
            **({"awaiting_answers": awaiting_answers} if awaiting_answers else {}),   # left out when no entry is open
        }

    @staticmethod
    def _family_free_ids(fold: _Fold, state_text: str, log_text: str, registry_texts: Mapping[str, str],
                         others: Sequence[str]) -> Dict[str, str]:
        """The next free id of every prefix of the family's templates: one id space, so every contour's lines count
        (`others`: the children's texts and the texts before the moves)."""
        free: Dict[str, str] = {}
        for template in (fold.template, *(c.template for c in fold.children)):
            for prefix, next_id in next_free_ids(template, state_text, log_text, registry_texts,
                                                 other_states=others).items():
                free.setdefault(prefix, next_id)
        return free

    @staticmethod
    def _child_views(fold: _Fold, child_texts: Mapping[str, str]
                     ) -> Dict[str, Tuple[Mapping[str, str], Sequence[FoldViolation]]]:
        """Each child's code views and the defects of its state as it is now (a child with no text yet has neither)."""
        views: Dict[str, Tuple[Mapping[str, str], Sequence[FoldViolation]]] = {}
        for child in fold.children:
            text = child_texts.get(child.subproject.id, "")
            if text.strip():
                views[child.subproject.id] = (
                    code_views(text, child.template, None, fold.fold_date, {}, fold.slug),
                    list(check_state(text, child.template)))
        return views

    def _left(self, run: _Run) -> float:
        """The seconds the model still has in this delivery."""
        return FOLD_DEADLINE_S - (self._monotonic() - run.started) - DEADLINE_RESERVE_S

    async def _call(self, run: _Run, seqs: Sequence[int], blocks: Mapping[str, str],
                    live_state: str, check: Optional[FoldAnswerCheck] = None) -> FoldCallResult:
        """The fold call within the dispatch deadline; any failure ends the delivery (`_Answer`): 503 under the
        delivery cap only for a provider error, a timeout or a missing budget before the call; no answer that could be
        applied `failed`, with an ops alert."""
        left = self._left(run)
        if left < self._agent_budget_s:
            self._log_by_cap(run, "[ProjectFold] %s: %ds left, under one call's budget; no call", run.slug, int(left))
            raise self._by_cap(run)
        run.calls += 1
        try:
            response = await asyncio.wait_for(
                self._run_fold(run.user_id, run.account_id, run.slug, list(seqs), dict(blocks), live_state, check),
                timeout=left)
        except FoldAgentUnavailable as e:
            logger.warning("[ProjectFold] %s: no fold agent: %s", run.slug, e)
            raise _Answer(SKIPPED)
        except Exception as e:      # a timeout, a provider error past the agent's own retries
            self._log_by_cap(run, "[ProjectFold] %s: the call raised %s: %s", run.slug, type(e).__name__, e)
            raise self._by_cap(run)
        if response.status is AgentStatus.SUCCESS and isinstance(response.result, FoldCallResult):
            return response.result
        error = (response.error or "")
        if error.startswith(_AGENT_FAILED_PREFIX):
            error = error[len(_AGENT_FAILED_PREFIX):]
        code = error.split(":", 1)[0].strip()
        self._log_by_cap(run, "[ProjectFold] %s: the call failed (%s)", run.slug, code or response.status.value)
        if code in (FOLD_STALE_FRAME, FOLD_NO_FRAME):
            raise _Answer(STALE_FRAME)
        if code == FOLD_NO_PROJECT:
            raise _Answer(NO_PROJECT)
        if code == FOLD_TURNS_MISSING:
            raise _Answer(STALE)
        if code == FOLD_INVALID_OUTPUT:
            # No answer could be applied and the agent asked no further one: a redelivery would pay the whole session
            # again, blind to what was wrong.
            await self._alert(run, error)
            raise _Answer(FAILED)
        if code == FOLD_BAD_INPUT:
            raise _Answer(FAILED)
        raise self._by_cap(run)     # the prompt, a transient error, a timeout, the breaker

    async def _alert(self, run: _Run, detail: str) -> None:
        """One ops alert for a fold whose answer could not be applied: the user (first 8 characters), the slug and the
        detail (reasons and check codes, never the answer's text). Best effort: a failed post is logged."""
        if self._alert_sink is None:
            return
        try:
            await self._alert_sink.post(
                f"🚨 Project fold failed: user={run.user_id[:8]} slug={run.slug} trigger={run.trigger.value} {detail}")
        except Exception as e:
            logger.warning("[ProjectFold] %s: the fold alert was not delivered: %s: %s", run.slug,
                           type(e).__name__, e)

    @staticmethod
    def _log_by_cap(run: _Run, message: str, *args: Any) -> None:
        """A failure that `_by_cap` answers: WARNING while another delivery will try again (not an alert), ERROR on
        the final one, which ends `failed` and is the one ops alerting picks up."""
        (logger.warning if run.retry_count + 1 < MAX_FOLD_DELIVERIES else logger.error)(message, *args)

    @staticmethod
    def _by_cap(run: _Run) -> _Answer:
        """Another delivery while the paid deliveries are under the cap, else `failed`."""
        if run.retry_count + 1 < MAX_FOLD_DELIVERIES:
            return _Answer(RETRY, 503)
        return _Answer(FAILED)

    async def _size_check(self, run: _Run, fold: _Fold, application: FoldApplication,
                          texts: Mapping[str, str]) -> None:
        """The cut stores `state.md`, every registry and the snapshot of each child that stays open in one commit: a
        fold past it could never cut."""
        size = len(application.state_text.encode("utf-8"))
        for ledger in fold.template.registries():
            final = application.registry_texts.get(ledger.path, texts.get(fold.path(ledger.path), ""))
            size += len(final.encode("utf-8"))
        closing = {c.id for c in fold.closing_children()}
        size += sum(len(text.encode("utf-8")) for sid, text in application.child_states.items() if sid not in closing)
        if size > MAX_CUT_BYTES:
            logger.error("[ProjectFold] %s: state and registries are %d bytes, over the cut's %d", fold.slug, size,
                         MAX_CUT_BYTES)
            await self._blocked(run, "size")
            raise _Answer(FAILED)

    # -- steps 12-15 --------------------------------------------------------------------------------------------------

    async def _apply(self, run: _Run, project: Project, template: ProjectTemplate, pending: PendingFold) -> str:
        return await _Applier(self, run, project, template, pending).run()

    async def _blocked(self, run: _Run, reason: str) -> None:
        """The owner learns that this project cannot fold and why: once per generation and reason (the store's claim),
        not on every trigger that meets the same block. A failed claim sends nothing (logged)."""
        try:
            first = await self._store.claim_blocked_notice(run.user_id, run.slug, run.generation, reason)
        except Exception as e:
            logger.error("[ProjectFold] %s: notice claim failed: %s: %s", run.slug, type(e).__name__, e)
            return
        if first:
            await self._notice(run, _BLOCKED[reason], slug=run.slug)

    async def _send_drafts(self, run: _Run, proposals: Sequence[OwnerTextProposal], heading: str,
                           fold_id: str) -> List[str]:
        """After the cut: each owner text the fold proposed (`owner_drafts`) is drafted and posted to the owner with its
        Save button, in the project's channel (decision `project_owner_texts_by_draft.md`). At most once: a delivery
        after the cut answers `stale` and posts nothing; a crash between the cut and here loses the proposal (logged by
        its absence of a `drafted` line). A draft refused by its checks becomes a warning line in the owner's language;
        nothing here fails the folded fold."""
        if not proposals:
            return []
        if self._texts is None:
            logger.warning("[ProjectFold] %s: %d owner draft(s) dropped: no project text service", run.slug,
                           len(proposals))
            return []
        notifications, lines = self._notifications, []
        for proposal in proposals:
            try:
                # A child's Brief is drafted by naming the child; a project's own text carries no such argument.
                named = {"subproject": proposal.subproject} if proposal.subproject is not None else {}
                result = await self._texts.draft(run.user_id, run.slug, proposal.target, proposal.text,
                                                 proposal.reason, origin=DraftOrigin.FOLD, fold_id=fold_id, **named)
            except ProjectDraftRejected as e:
                logger.warning("[ProjectFold] %s: owner draft of %s refused: %s", run.slug, proposal.target.value, e)
                part = (await notifications.ui_text(run.user_id, UIMessage.PROJECT_TEXT_PART_RULES)
                        if proposal.target is OwnerTextTarget.RULES
                        else await notifications.ui_text(run.user_id, UIMessage.PROJECT_TEXT_PART_BRIEF,
                                                         heading=heading))
                line = await notifications.ui_text(run.user_id, UIMessage.PROJECT_FOLD_WARN_DRAFT_DROPPED,
                                                   part=part or proposal.target.value, reason=str(e))
                if line:
                    lines.append(line)
                continue
            except Exception as e:
                logger.error("[ProjectFold] %s: owner draft of %s not stored: %s: %s", run.slug,
                             proposal.target.value, type(e).__name__, e)
                continue
            posted = await notifications.post_project_draft(
                run.user_id, draft_data(result.draft, result.code), channel_id=run.channel)
            if not posted:
                logger.error("[ProjectFold] %s: owner draft of %s not posted", run.slug, proposal.target.value)
        return lines

    async def _settle_switch(self, run: _Run, status: str) -> None:
        """A fresh model switch waits for a `new` fold (`Project.pending_execution`) and the cut applies it. A session
        with nothing to fold applies it now; a fold that ends without a cut and with no delivery to come (`failed`,
        `stale_frame`) drops it and tells the owner the model did not switch. Every other outcome leaves it: a cut
        already applied it, or a later cut will. A store error is logged; the delivery's answer stands."""
        try:
            if status == EMPTY:
                applied = await self._store.apply_pending_execution(run.user_id, run.slug)
                if applied is not None:
                    logger.info("[ProjectFold] %s: nothing to fold; switched to %s", run.slug, render_model(applied))
                return
            if status not in (FAILED, STALE_FRAME):
                return
            dropped = await self._store.drop_pending_execution(run.user_id, run.slug)
        except Exception as e:
            logger.error("[ProjectFold] %s: the pending model switch was not settled: %s: %s", run.slug,
                         type(e).__name__, e)
            return
        if dropped is not None:
            logger.warning("[ProjectFold] %s: fold %s; the switch to %s is dropped", run.slug, status,
                           render_model(dropped))
            await self._notice(run, UIMessage.PROJECT_MODEL_NOT_SWITCHED, slug=run.slug, model=render_model(dropped))

    async def _notice(self, run: _Run, message: UIMessage, **fields: str) -> None:
        if not run.account_id:
            return
        try:
            where = {"channel_id_override": run.channel, "platform_override": _SLACK} if run.channel else {}
            sent = await self._notifications.notify_ui_notice(run.user_id, run.account_id, message, **where, **fields)
            if not sent:
                logger.warning("[ProjectFold] %s: notice %s was not delivered", run.slug, message.value)
        except Exception as e:
            logger.warning("[ProjectFold] %s: notice %s failed: %s: %s", run.slug, message.value, type(e).__name__, e)


class _FoldStateError(RuntimeError):
    """A step of `_Applier` read state an earlier step had to build: a defect of this module, never an outcome."""


@dataclass
class _Applied:
    """What the writes of a pending fold came to so far, seeded from its stored path records."""
    landed: Dict[str, int] = field(default_factory=dict)
    skipped: Set[str] = field(default_factory=set)
    extras: Dict[str, List[str]] = field(default_factory=dict)
    warnings: Dict[str, str] = field(default_factory=dict)


class _Applier:
    """Steps 12-15 for one stored pending fold (module docstring, "The writes")."""

    def __init__(self, task: ProjectFoldTask, run: _Run, project: Project, template: ProjectTemplate,
                 pending: PendingFold) -> None:
        self.t = task
        self.run_ = run
        self.project = project
        self.template = template
        self.pending = pending
        self.applied = _Applied()
        for path, record in pending.paths.items():
            if record.landed_generation is not None:
                self.applied.landed[path] = record.landed_generation
            if record.skipped:
                self.applied.skipped.add(path)
            if record.extra_log_lines:
                self.applied.extras[path] = list(record.extra_log_lines)
            if record.warning:
                self.applied.warnings[path] = record.warning
        self.texts: Dict[str, str] = {}
        self.missing: Set[str] = set()
        self._ctx: Optional[_Fold] = None
        self._fold: Optional[FoldOutput] = None
        self._base: Optional[FoldApplication] = None
        self.turns: List[ProjectTurn] = []

    # The three are built by `_prepare` before any other step reads them; a read before that is a defect of this
    # module, raised (the delivery fails and Cloud Tasks retries it), never a silent None.
    @property
    def ctx(self) -> "_Fold":
        if self._ctx is None:
            raise _FoldStateError("the fold context was read before _prepare built it")
        return self._ctx

    @ctx.setter
    def ctx(self, value: "_Fold") -> None:
        self._ctx = value

    @property
    def fold(self) -> FoldOutput:
        if self._fold is None:
            raise _FoldStateError("the stored fold output was read before _prepare parsed it")
        return self._fold

    @fold.setter
    def fold(self, value: FoldOutput) -> None:
        self._fold = value

    @property
    def base(self) -> FoldApplication:
        if self._base is None:
            raise _FoldStateError("the base computation was read before _prepare made it")
        return self._base

    @base.setter
    def base(self, value: FoldApplication) -> None:
        self._base = value

    @property
    def user_id(self) -> str:
        return self.run_.user_id

    async def run(self) -> str:
        await self._prepare()
        ctx = self.ctx
        order = self._order()
        for path in order:
            await self._path(path)
        await self._log(order)
        await self._settle_asks()
        await self._write_records()
        await self._run_passes()
        archived = await self._archive()
        await self._cut()
        await self._tell_cut()
        try:
            await self.t._store.delete_turns(self.user_id, ctx.slug, archived,
                                             hints=ctx.project.template in self.t._hints_stay)
        except Exception as e:
            logger.error("[ProjectFold] %s: folded turns not deleted: %s: %s", ctx.slug, type(e).__name__, e)
        await self._warn(await self._send_drafts())
        return FOLDED

    async def _settle_asks(self) -> None:
        """The awaiting-answers list's sweep, once the files landed and before the cut: the fold's outcomes (only those
        naming an entry the fold was shown) and, on a close fold, every entry left open. Best effort: the list is not a
        project record, so a settle that raises is a WARNING and never holds the cut back; the next fold sees the
        entries still open and sweeps them."""
        t, fold, pending = self.t, self.fold, self.pending
        if t._awaiting_answers is None:
            return
        shown = set(pending.awaiting_answers_shown)
        verdicts = [v for v in fold.awaiting_answers_outcomes if v.entry_id in shown]
        if len(verdicts) != len(fold.awaiting_answers_outcomes):
            logger.info("[ProjectFold] %s: %d awaiting-answers outcome(s) named an entry the fold was not shown; dropped",
                        self.project.slug, len(fold.awaiting_answers_outcomes) - len(verdicts))
        if not (verdicts or pending.closing):
            return
        try:
            await t._awaiting_answers.settle(self.user_id, self.project.slug, verdicts,
                                             fold_id=pending.fold_id, close_rest=pending.closing)
        except Exception as e:
            logger.warning("[ProjectFold] %s: awaiting-answers list not settled; the next fold sweeps it: %s: %s",
                           self.project.slug, type(e).__name__, e)

    async def _write_records(self) -> None:
        """The items of the stored answer handed to the type's half (module docstring, "What the fold writes to the type's
        records"); whatever comes of it, the fold goes on."""
        t, fold, slug, pending = self.t, self.fold, self.project.slug, self.pending
        if self.project.template not in t._writes_at_fold or not (fold.type_writes or fold.type_writes_dropped):
            return
        if fold.type_writes_dropped:
            logger.warning("[ProjectFold] %s: %d item(s) for the type's records have no shape of one; dropped", slug,
                           fold.type_writes_dropped)
        if not t._writes_on():
            logger.info("[ProjectFold] %s: %d item(s) for the type's records not written: PROJECT_FOLD_TYPE_WRITES is off",
                        slug, len(fold.type_writes))
            return
        if not fold.type_writes:
            return
        try:
            moment = FoldMoment(pending.stored_at, self.project.session.folded_at, self.run_.zone, fold_turns(self.turns),
                                quiet=await t._still_quiet(self.run_))
            done = await asyncio.wait_for(t._writes(self.user_id, self.project, moment, fold.type_writes),
                                          TYPE_WRITES_TIMEOUT_S)
        except Exception as e:
            logger.error("[ProjectFold] %s: the type's records not written, or not all: %s: %s", slug, type(e).__name__,
                         e, exc_info=True)
            return
        logger.info("[ProjectFold] %s: type records asked=%d written=%d already=%d refused=%d", slug,
                    len(fold.type_writes), done.written, done.already, done.refused)

    def _moment(self) -> FoldMoment:
        return FoldMoment(self.pending.stored_at, self.project.session.folded_at, self.run_.zone, fold_turns(self.turns))

    async def _run_passes(self) -> None:
        """What else the session is read for (module docstring); `done` when another delivery has cut it meanwhile."""
        t, run = self.t, self.run_
        if t._passes is None:
            return
        try:
            await t._passes.run(PassedFold(
                user_id=self.user_id, account_id=run.account_id, project=self.project, fold_id=self.pending.fold_id,
                seqs=tuple(turn.seq for turn in self.turns), moment=self._moment(), left=lambda: t._left(run)))
        except FoldOvertaken:
            raise _Answer(DONE)

    async def _tell_cut(self) -> None:
        try:
            await asyncio.wait_for(self.t._after_cut(self.user_id, self.project, self._moment()), AFTER_CUT_TIMEOUT_S)
        except Exception as e:
            logger.error("[ProjectFold] %s: whoever waited for the cut is not told: %s: %s", self.project.slug, type(e).__name__, e,
                         exc_info=True)

    async def _prepare(self) -> None:
        t, pending = self.t, self.pending
        try:
            self.fold = parse_fold_output(json.dumps(pending.output, ensure_ascii=False))
        except ValueError as e:
            logger.error("[ProjectFold] %s: the stored fold output does not parse: %s", self.project.slug, e)
            raise _Answer(FAILED)
        baseline = await t._baseline(self.run_)
        seqs = session_seqs_for(self.project.session, pending.active_from_seq)
        turns = await t._store.load_turns(self.user_id, self.project.slug, seqs)
        if [turn.seq for turn in turns] != seqs:
            # AG: never archive a partial list and then cut. Past the delivery cap a retry will not bring them back.
            logger.error("[ProjectFold] %s: %d of %d folded turns found", self.project.slug, len(turns), len(seqs))
            if self.run_.retry_count + 1 < MAX_FOLD_DELIVERIES:
                raise _Answer(RETRY, 503)
            await self._stuck("turns_missing")
            raise _Answer(FAILED)
        self.turns = turns
        children = t._children(self.project, pending.subprojects_folded)
        self.ctx = _Fold(project=self.project, template=self.template, baseline=baseline, seqs=seqs,
                         fold_date=_utc_day(pending.stored_at), session_start=_utc_day(turns[0].created_at),
                         note_paths=list(pending.note_paths), dropped=t._packages.module_headings(),
                         owner_turns=_owner_turns_by_seq(turns, seqs), closing=pending.closing,
                         modes_through=pending.modes_through, children=children,
                         structure_through=pending.structure_through,
                         child_starts=t._child_starts(self.project, children))
        self.ctx.project_paths = await t._project_paths(self.run_, self.ctx)
        for path, generation in pending.run_inputs.items():
            text = await t._files.read_at(self.user_id, path, generation)
            if text is None:        # U5: the version the fold read is gone; the path is a conflict
                self.missing.add(path)
                live = await t._files.live(self.user_id, path)
                text = live[0] if live is not None else ""
            self.texts[path] = text
        self.base = self.ctx.compute(self.fold, self.texts)
        if not self.base.ok:
            await self._base_failed()

    async def _base_failed(self) -> None:
        """The stored output fails its checks on the inputs found now (an input version gone, a template changed).
        Nothing landed: abandoned, the next trigger calls afresh. Something landed and every violation is about a
        file whose input is gone: those files are skipped with a warning and the rest is written. Otherwise `failed`,
        and the owner is told once per stored output."""
        ctx, violations = self.ctx, self.base.violations
        logger.error("[ProjectFold] %s: the stored output fails its checks on the inputs found now: %s",
                     self.project.slug, _one_line(violations))
        if await self._nothing_landed():
            if await self.t._store.abandon_pending_fold(self.user_id, self.project.slug, self.pending.fold_id):
                raise _Answer(ABANDONED)
            raise _Answer(FAILED)
        missing = {ctx.relative(path) for path in self.missing}
        about = {self._violation_file(v) for v in violations}
        if missing and about <= missing:
            for path in sorted(self.missing):
                if path not in self.applied.landed and path not in self.applied.skipped:
                    await self._skip(path, _skip_warning(UIMessage.PROJECT_FOLD_WARN_SKIP_INPUT_GONE,
                                                         file=ctx.relative(path)))
            return
        await self._stuck("base_failed")
        raise _Answer(FAILED)

    def _violation_file(self, violation: FoldViolation) -> str:
        """The project file a violation is about; a child's carries `subproject <id>: ` before its detail."""
        for child in self.ctx.children:
            if violation.detail.startswith(f"subproject {child.subproject.id}: "):
                return f"{SUBPROJECTS_FOLDER}/{subproject_file_name(child.subproject.id)}"
        return violation_file(violation, self.template)

    async def _stuck(self, kind: str) -> None:
        """One owner notice per stored output and kind: this fold cannot finish by retrying."""
        try:
            first = await self.t._store.claim_fold_notice(self.user_id, self.project.slug, self.pending.fold_id, kind)
        except Exception as e:
            logger.error("[ProjectFold] %s: notice claim failed: %s: %s", self.project.slug, type(e).__name__, e)
            return
        if first:
            await self.t._notice(self.run_, UIMessage.PROJECT_FOLD_STUCK, slug=self.project.slug)

    def _order(self) -> List[str]:
        """The paths the fold writes before `log.md`, the same on every delivery of one stored output: `state.md`, each
        registry the output edits, changes (a repair) or an earlier delivery recorded, in template order, then each
        note the output appends to."""
        ctx, base, fold = self.ctx, self.base, self.fold
        edited = {found.group(1) for edit in fold.records
                  if (found := _EDIT_PREFIX.match(edit.record_id)) is not None}
        recorded = set(self.applied.landed) | self.applied.skipped | set(self.applied.extras)
        order: List[str] = [ctx.path(STATE_FILE)]
        order += [ctx.child_path(c.subproject.id) for c in ctx.children]
        if ctx.closing_children():
            order.append(ctx.path(CLOSED_SUBPROJECTS_FILE))
        order += [ctx.path(r.path) for r in self.template.registries()
                  if r.id_prefix in edited or r.path in base.registry_texts or ctx.path(r.path) in recorded]
        order += [ctx.path(rel) for rel in sorted(fold.appends)]
        return order

    def _text(self, application: FoldApplication, path: str, current: str) -> Optional[str]:
        relative = self.ctx.relative(path)
        if relative == STATE_FILE:
            return application.state_text
        if relative in application.appends:
            return _note_text(application.appends[relative], current)
        if relative == CLOSED_SUBPROJECTS_FILE:
            return self._closed_list()
        for child in self.ctx.children:
            if relative == f"{SUBPROJECTS_FOLDER}/{subproject_file_name(child.subproject.id)}":
                return application.child_states.get(child.subproject.id)
        return application.registry_texts.get(relative)

    def _closed_list(self) -> str:
        """`subprojects/closed.md`: the closed children whose close an earlier fold applied and those this fold folds
        as closing. Both are fixed until the cut, so a re-apply writes the same text."""
        closing = {c.id for c in self.ctx.closing_children()}
        closed = [c for c in self.project.subprojects
                  if c.closed is not None and (c.closed.folded or c.id in closing)]
        return render_closed_subprojects(closed, self.ctx.slug)

    def _is_append(self, path: str) -> bool:
        return self.ctx.relative(path) in self.base.appends

    async def _path(self, path: str) -> None:
        if path in self.applied.landed or path in self.applied.skipped:
            return
        expected = self.pending.run_inputs.get(path, 0)
        if path not in self.missing:
            text = self._text(self.base, path, self.texts.get(path, ""))
            if text is None:        # the output leaves this file as it was read: nothing to write
                return
            try:
                entry = await self.t._files.write(self.user_id, path, text or "", fold_id=self.pending.fold_id,
                                                  expected=expected, append=self._is_append(path))
            except WorkspaceConflict:
                # Safe to go on: the path moved past the version the fold read. `_conflict` below finds the fold's own
                # earlier write (a redelivery) or re-applies the stored output by id onto the outside version.
                logger.info("[ProjectFold] %s: %s changed since the fold read it; resolved as a conflict",
                            self.project.slug, path)
            except WorkspaceRefused as e:
                await self._refused(path, e)
            else:
                await self._landed(path, entry.generation)
                return
        await self._conflict(path, expected)

    async def _conflict(self, path: str, expected: int) -> None:
        """The path changed since the fold read it (or its input version is gone): see the module docstring."""
        t, append = self.t, self._is_append(path)
        relative = self.ctx.relative(path)
        for _ in range(2):
            own = await t._files.own_version(self.user_id, path, self.pending.fold_id, expected)
            if own is not None:
                await self._landed(path, own)
                return
            live = await t._files.live(self.user_id, path)
            if live is None and self.pending.run_inputs.get(path, 0) > 0:
                await self._skip(path, _skip_warning(UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED, file=relative))
                return
            current, generation = live if live is not None else ("", 0)
            if append:      # appends commute: the same lines go onto the live version
                text = self._text(self.base, path, current)
            elif path in self.missing:      # U5: no input to re-apply over; never re-applied blind
                await self._recheck_failed(path, _skip_warning(UIMessage.PROJECT_FOLD_WARN_SKIP_GONE_CHANGED,
                                                               file=relative))
                return
            else:
                recomputed = self._recompute(path, current)
                text = self._text(recomputed, path, current)
                extras = extra_log_lines(self.pending.log_lines, recomputed.log_lines)
                too_long = len("\n".join(extras).encode("utf-8")) > MAX_PATH_EXTRA_LOG_BYTES
                if not recomputed.ok or too_long:
                    if too_long:
                        warning = _skip_warning(UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_LOGS, file=relative)
                    else:
                        checks = ", ".join(sorted({v.check.value for v in recomputed.violations}))
                        warning = _skip_warning(UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS, file=relative,
                                                checks=checks)
                    await self._recheck_failed(path, warning)
                    return
                if text is None:        # the outside edit already holds what the fold would write
                    await self._landed(path, generation)
                    return
                if extras != self.applied.extras.get(path, []):
                    await self._record(path, extra_log_lines=extras)
                    self.applied.extras[path] = extras
            try:
                entry = await t._files.write(self.user_id, path, text or "", fold_id=self.pending.fold_id,
                                             expected=generation, append=append)
            except WorkspaceConflict:
                expected = generation
                continue
            except WorkspaceRefused as e:
                await self._refused(path, e)
            await self._landed(path, entry.generation)
            return
        logger.warning("[ProjectFold] %s: %s kept changing under the fold", self.project.slug, relative)
        raise _Answer(RETRY, 503)

    async def _recheck_failed(self, path: str, warning: str) -> None:
        """U3/U5: while nothing of the fold landed, the fold is abandoned (the next trigger calls afresh); after that
        the outside edit wins: the path is skipped with the warning."""
        if await self._nothing_landed() and await self.t._store.abandon_pending_fold(
                self.user_id, self.project.slug, self.pending.fold_id):
            logger.warning("[ProjectFold] %s: %s; abandoned", self.project.slug, _skip_log(warning))
            raise _Answer(ABANDONED)
        await self._skip(path, warning)

    def _recompute(self, path: str, live_text: str) -> FoldApplication:
        return self.ctx.compute(self.fold, {**self.texts, path: live_text})

    async def _nothing_landed(self) -> bool:
        """True when no path of the fold holds a write of it: no applied record and no version stamped with its id."""
        if self.applied.landed or self.applied.skipped:
            return False
        paths = set(self.pending.run_inputs) | {self.ctx.path(STATE_FILE), self.ctx.path(LOG_FILE)}
        for path in sorted(paths):
            if await self.t._files.own_version(self.user_id, path, self.pending.fold_id, 0) is not None:
                return False
        return True

    async def _record(self, path: str, **fields: Any) -> None:
        if not await self.t._store.record_fold_path(self.user_id, self.project.slug, self.pending.fold_id, path,
                                                    **fields):
            raise _Answer(DONE)       # the fold is no longer pending: another delivery committed it

    async def _landed(self, path: str, generation: int) -> None:
        await self._record(path, landed_generation=generation)
        self.applied.landed[path] = generation

    async def _skip(self, path: str, warning: str) -> None:
        await self._record(path, skipped=True, warning=warning)
        self.applied.skipped.add(path)
        self.applied.warnings[path] = warning
        self.run_.skipped_paths += 1

    async def _refused(self, path: str, error: WorkspaceRefused) -> NoReturn:
        logger.error("[ProjectFold] %s: workspace refused %s (%s)", self.project.slug, path, error.reason)
        await self.t._blocked(self.run_, "workspace")
        raise _Answer(FAILED)

    async def _log(self, order: Sequence[str]) -> None:
        """`log.md` last: the base lines, then every path's extra lines in write order, under the session heading."""
        path = self.ctx.path(LOG_FILE)
        await self._refresh_records()       # a concurrent delivery may have recorded extras or skips meanwhile
        if path in self.applied.landed or path in self.applied.skipped:
            return
        skipped = self.applied.skipped
        sequence = list(order) + sorted(p for p in self.applied.extras if p not in order)
        lines = list(self.pending.log_lines) + [line for p in sequence if p not in skipped
                                                for line in self.applied.extras.get(p, [])]
        lines = lines_not_naming(lines, {self.ctx.relative(p) for p in skipped})
        text = render_log_append(session_heading(self.ctx.session_start, self.ctx.fold_date, self.ctx.seqs), lines)
        expected = self.pending.run_inputs.get(path, 0)
        for _ in range(3):
            try:
                entry = await self.t._files.write(self.user_id, path, text, fold_id=self.pending.fold_id,
                                                  expected=expected, append=True)
            except WorkspaceConflict:
                own = await self.t._files.own_version(self.user_id, path, self.pending.fold_id,
                                                      self.pending.run_inputs.get(path, 0))
                if own is not None:
                    await self._landed(path, own)
                    return
                live = await self.t._files.live(self.user_id, path)
                if live is None and self.pending.run_inputs.get(path, 0) > 0:
                    await self._skip(path, f"{LOG_FILE} was deleted during the fold; not recreated")
                    return
                expected = live[1] if live is not None else 0   # appends commute: append onto the live version
                continue
            except WorkspaceRefused as e:
                await self._refused(path, e)
            await self._landed(path, entry.generation)
            return
        raise _Answer(RETRY, 503)

    async def _refresh_records(self) -> None:
        """The pending fold's path records as stored now; `done` when it is no longer pending (another delivery
        committed it)."""
        fresh = await self.t._store.get_pending_fold(self.user_id, self.project.slug)
        if fresh is None or fresh.fold_id != self.pending.fold_id:
            raise _Answer(DONE)
        for path, record in fresh.paths.items():
            if record.landed_generation is not None:
                self.applied.landed[path] = record.landed_generation
            if record.skipped:
                self.applied.skipped.add(path)
            if record.extra_log_lines:
                self.applied.extras[path] = list(record.extra_log_lines)
            if record.warning:
                self.applied.warnings[path] = record.warning

    async def _archive(self) -> List[int]:
        """The folded turns that leave the session, in the archive; their seqs. TAKEN fails the fold, no cut."""
        kept = set(self.pending.kept_seqs)
        leaving = [turn for turn in self.turns if turn.seq not in kept]
        if not leaving:
            return []
        month = self.pending.stored_at.astimezone(timezone.utc).strftime("%Y-%m") \
            if self.pending.stored_at.tzinfo else self.pending.stored_at.strftime("%Y-%m")
        base = archive_base(self.ctx.slug, month)
        for name, text in render_archive(archive_turns(leaving), self.pending.generation):
            try:
                outcome = await self.t._files.write_archive(self.user_id, base + name, text)
            except WorkspaceRefused as e:
                await self._refused(base + name, e)
            if outcome is BackgroundWrite.TAKEN:
                logger.error("[ProjectFold] %s: archive path %s%s is taken by another writer", self.ctx.slug, base,
                             name)
                raise _Answer(FAILED)
        return [turn.seq for turn in leaving]

    async def _baseline_texts(self) -> Dict[str, str]:
        """Each live registry as the next fold must compare it (module docstring). Written: the version the fold wrote.
        Skipped: the previous baseline, so the next fold still sees this session's changes and applies them once.
        Untouched: the version the fold read. A version that is gone falls back to the previous baseline, then to the
        live text: a live registry is never left out (no baseline resets every record as new). A registry with no live
        file is left out: the next fold treats a recreated one as new."""
        texts: Dict[str, str] = {}
        files = self.t._files
        for ledger in self.template.registries():
            path = self.ctx.path(ledger.path)
            live = await files.live(self.user_id, path)
            if live is None:
                continue
            previous = self.ctx.baseline.texts.get(ledger.path)
            text: Optional[str]
            if path in self.applied.skipped:
                text = previous
            elif path in self.applied.landed:
                text = await files.read_at(self.user_id, path, self.applied.landed[path])
            else:
                text = await files.read_at(self.user_id, path, self.pending.run_inputs.get(path, 0))
                if text is None:
                    text = previous
            texts[ledger.path] = text if text is not None else live[0]
        return texts

    async def _cut(self) -> None:
        state = await self.t._files.live(self.user_id, self.ctx.path(STATE_FILE))
        extra: Dict[str, Any] = {}
        if self.ctx.children or self.pending.structure_through is not None:
            extra = dict(subproject_snapshots=await self._child_snapshots(),
                         closed_folded=[c.id for c in self.ctx.closing_children()],
                         structure_logged=self.pending.structure_through)
        cut = SessionCut(fold_id=self.pending.fold_id, expected_generation=self.pending.generation,
                         active_from_seq=self.pending.active_from_seq, kept_seqs=list(self.pending.kept_seqs),
                         state_snapshot=state[0] if state is not None else "",
                         registry_baseline=await self._baseline_texts(), thread=self._thread(),
                         folded_at=self.pending.stored_at, modes_logged=self.pending.modes_through,
                         cut_by=self.run_.trigger, **extra)
        try:
            committed = await self.t._store.commit_cut(self.user_id, self.ctx.slug, cut)
        except ProjectContentTooLarge:
            logger.error("[ProjectFold] %s: the cut is over the size the store takes", self.ctx.slug)
            await self.t._blocked(self.run_, "size")      # the pending fold stays; it re-applies once it fits
            raise _Answer(FAILED)
        except Exception as e:
            logger.error("[ProjectFold] %s: the cut failed: %s: %s", self.ctx.slug, type(e).__name__, e)
            raise _Answer(RETRY, 503)
        if not committed:
            raise _Answer(DONE)

    async def _child_snapshots(self) -> Dict[str, str]:
        """The live text of every folded child that is open after this fold; a closing child leaves the block, and a
        child whose file is gone has no snapshot."""
        snapshots: Dict[str, str] = {}
        for child in self.ctx.children:
            if child.closing is not None:
                continue
            live = await self.t._files.live(self.user_id, self.ctx.child_path(child.subproject.id))
            if live is not None:
                snapshots[child.subproject.id] = live[0]
        return snapshots

    def _thread(self) -> str:
        """The next generation's note on where the conversation stopped: the stored output's `thread` (checked when it
        was stored), none after a closing fold (a reopened project starts long after it), none when the cut is a
        `$new` fold's (the owner asked for a fresh start: decided by the trigger that cuts, whoever's output it
        applies), none when it wrote none."""
        if self.pending.closing or self.run_.trigger is FoldTrigger.NEW:
            return ""
        return parse_thread(self.pending.output.get("thread")) or ""

    async def _warning_lines(self) -> List[str]:
        """The warning lines in the owner's language: a line whose text is not rendered (no localization) is left out
        and logged, never sent in English."""
        notifications, user_id = self.t._notifications, self.user_id
        out: List[Optional[str]] = []
        for w in self.base.warnings:
            if (self.project.template in self.t._handoff_anew and w.check is FoldCheck.REGENERATED_SECTION_SHRANK
                    and ("heading", HANDOFF_HEADING) in w.notice_fields):
                continue        # that type's Handoff is written anew by design (module docstring)
            if w.notice is None:
                logger.error("[ProjectFold] %s: warning %s carries no owner notice", self.project.slug, w.check.value)
                continue
            out.append(await notifications.ui_text(user_id, w.notice, **dict(w.notice_fields)))
        for _path, stored in sorted(self.applied.warnings.items()):
            message, fields = _read_skip_warning(stored)
            out.append(await notifications.ui_text(user_id, message, **fields) if message is not None else stored)
        return [line for line in out if line]

    async def _send_drafts(self) -> List[str]:
        """After the cut: the owner texts the fold proposed (`owner_drafts`), drafted and posted by the task."""
        heading = next((s.heading for s in self.template.sections if s.section_class is SectionClass.OWNER_ONLY), "")
        return await self.t._send_drafts(self.run_, self.fold.owner_drafts, heading, self.pending.fold_id)

    async def _warn(self, extra: Sequence[str] = ()) -> None:
        """One notice after the cut when the fold repaired a defect, left a path as it was, or had a proposed owner
        text refused (`extra`, already in the owner's language)."""
        lines = [f"- {line}" for line in [*await self._warning_lines(), *extra]]
        if not lines:
            return
        shown = lines[:_MAX_NOTICE_LINES]
        if len(lines) > _MAX_NOTICE_LINES:
            shown.append(f"… +{len(lines) - _MAX_NOTICE_LINES}")
        await self.t._notice(self.run_, UIMessage.PROJECT_FOLD_WARNINGS, slug=self.ctx.slug, count=str(len(lines)),
                             lines="\n".join(shown))
