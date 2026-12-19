"""Port: the projects of project channels and their sessions (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §4, §5.2, §5.5)."""
from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Callable, Dict, List, Optional, Sequence

from ..domain.project import (
    AttachedModule,
    FoldBaseline,
    ModeChange,
    ModuleAttach,
    ModuleDetach,
    NamesChange,
    PendingFold,
    Project,
    ProjectArchive,
    ProjectArchiving,
    ProjectExecutionSetting,
    ProjectSession,
    ProjectTurn,
    ProjectTurnDraft,
    RequestFrame,
    SessionCut,
    SnapshotReplace,
)
from ..domain.turn_note import ReplyNote
from ..domain.learning_session import LearningSession, LearningSessionChange
from ..domain.project_mode import ProjectModeEntry
from ..domain.project_spend import DaySpend
from ..domain.subproject import StructureChange, StructureOutcome


class ProjectStorePort(ABC):
    """One record per user and slug, the turns of its session, its state snapshot, a pending fold's output and the
    request frame of its last owner turn.

    Holds for every method:
    - Tenancy: every method is scoped to `(user_id, slug)`; one user's project is never read or changed through
      another's id.
    - Turns: a turn's seq is allocated by the store in the same atomic step that stores the turn, from the record's
      `next_seq`, so owner, member and background appends to one project never lose a turn, store one twice or give
      two turns one seq, whatever their interleaving (the chat adapter's per-channel lock does not order them). A
      retried append with the same caller turn id stores nothing and returns the turn stored the first time. The
      per-turn-id markers outlive their turns (a late retry must still find them): the future project and user data
      deletion path must delete them with the project.
    - Generations: the cut is compare-and-set on the record's `generation`, on the stored pending fold's id and on the
      range that fold stored; a turn that left the current generation never re-enters it, so a stale reader can only
      skip it.
    - Size: a turn, frame, fold output or snapshot is stored whole up to what one commit holds; past it the write is
      refused with `ProjectContentTooLarge` before anything is written. The record itself holds no large text.
    - Reads: a reader never mixes two versions of a chunked text; a text replaced or deleted while it was read is read
      again once, then skipped (turns) or read as absent.
    - Owner turns may overlap: the frame's `owner_seq` names the turn whose frame was stored last by seq, while
      `last_owner_seq` names the stored turn with the latest start mark; when two owner turns overlap and finish in the
      reverse order of their starts, the two can name different turns.
    - Errors: backend errors propagate (logged where the store decides something); a missing project is a return
      value (None / False), never an error.
    """

    @abstractmethod
    async def create_project(self, project: Project, state_snapshot: str = "") -> bool:
        """Store a new project record as given, with the first generation's state snapshot; False (nothing written)
        when the user already has a project with that slug."""

    @abstractmethod
    async def get_project(self, user_id: str, slug: str) -> Optional[Project]:
        """The project record, or None."""

    @abstractmethod
    async def list_projects(self, user_id: str) -> List[Project]:
        """Every project of the user, oldest `created_at` first (ties by slug)."""

    @abstractmethod
    async def set_bound_channel(self, user_id: str, slug: str, channel_id: Optional[str]) -> bool:
        """Set (or clear, with None) the bound channel; False when there is no such project."""

    @abstractmethod
    async def attach_module(self, user_id: str, slug: str, module: AttachedModule, *,
                            expected_count: int) -> ModuleAttach:
        """Append `module` to the record's `modules`, in one transaction with the record read: `NO_PROJECT` when there
        is no such project; `FOLD_PENDING` when a pending fold is stored (`pending_fold_id` set: the fold re-applies
        its stored output over the attach's `state.md`); `CHANGED` when the record holds a number of modules other
        than `expected_count` (another attach landed since the caller read it, so the composition it validated is
        stale); else `modules` becomes `modules + [module]` and `ATTACHED`. Nothing is written on any other outcome."""

    @abstractmethod
    async def detach_module(self, user_id: str, slug: str, module: AttachedModule, *,
                            expected: Sequence[AttachedModule]) -> ModuleDetach:
        """Remove `module` (its first equal entry) from the record's `modules`, in one transaction with the record
        read: `NO_PROJECT` when there is no such project; `FOLD_PENDING` when a pending fold is stored (it was computed
        with the module); `CHANGED` when the record's modules are not `expected` (the list the caller read and checked),
        or `module` is not among them; else `DETACHED`. Nothing is written on any other outcome."""

    @abstractmethod
    async def archive_project(self, user_id: str, slug: str, archive: ProjectArchive) -> ProjectArchiving:
        """Close the project (`Project.archived` = `archive`), in one transaction with the record read: `NO_PROJECT`
        when there is no such project; `FOLD_PENDING` when a pending fold is stored (computed without the close, it
        would take the generation from the close's own fold); `ALREADY_ARCHIVED` when it is closed already (the stored
        close stands, nothing is written); else `ARCHIVED`, and the generation's prefix frame (`claim_prefix_frame`) is
        deleted in the same transaction: no request reads it after the close. The owner turn's frame stays for the
        closing fold (`commit_cut` deletes it). The bound channel is not touched here."""

    @abstractmethod
    async def reopen_project(self, user_id: str, slug: str) -> Optional[ProjectArchive]:
        """Clear `Project.archived` in one transaction with its read and return the close it cleared; None (nothing
        written) when the project is not closed or there is no such project."""

    @abstractmethod
    async def set_names(self, user_id: str, slug: str, title: str, aliases: Sequence[str], *,
                        expected_title: Optional[str], expected_aliases: Sequence[str],
                        description: Optional[str] = None, expected_description: Optional[str] = None) -> NamesChange:
        """Set the project's `title`, `aliases` and `description`, in one transaction with the record read:
        `NO_PROJECT` when there is no such project; `ARCHIVED` when it is closed (its names are frozen with it);
        `CHANGED` when its stored title, aliases and description are not `expected_title`, `expected_aliases` and
        `expected_description` (another rename landed since the caller read them); else `SET`. The description is
        compared and written like the names, so a caller that leaves both description arguments out writes over a
        project with none only. Nothing is written on any other outcome; the slug, the files and the binding are never
        touched."""

    @abstractmethod
    async def append_mode(self, user_id: str, slug: str, entry: ProjectModeEntry, *,
                          expected_current: Optional[str]) -> ModeChange:
        """Append `entry` to the project's mode history, in one transaction with the record read: `NO_PROJECT` when
        there is no such project; `ARCHIVED` when it is closed (its history is frozen with it); `WRONG_TYPE` when
        `entry.mode` is not a mode of the record's type (`template`); `CHANGED` when the record's current mode is not
        `expected_current` (None: none yet; another change landed since the caller read it); else the entry is
        appended (the stored list plus one, nothing else of the record changes) and `SET`. Never rewrites or removes
        an entry; the generation is the caller's (`entry.generation`), the record's `session.generation` is not
        touched. Nothing is written on any other outcome."""

    @abstractmethod
    async def set_execution(self, user_id: str, slug: str, setting: ProjectExecutionSetting) -> bool:
        """Replace the execution setting and clear `pending_execution` (an immediate switch replaces a fresh one still
        waiting for its fold). False when there is no such project."""

    @abstractmethod
    async def set_pending_execution(self, user_id: str, slug: str, setting: ProjectExecutionSetting) -> bool:
        """Record `setting` as `pending_execution`, replacing any pending one: the next `commit_cut` makes it the
        execution. False when there is no such project."""

    @abstractmethod
    async def apply_pending_execution(self, user_id: str, slug: str) -> Optional[ProjectExecutionSetting]:
        """In one transaction: the pending execution, if any, becomes the execution, is cleared;
        returns it, or None when there was none (or no such project)."""

    @abstractmethod
    async def clear_turn_note(self, user_id: str, slug: str, cleared_at: datetime) -> bool:
        """The owner's `$new` command: in one transaction the project's turn note is removed and
        `session.note_cleared_at` is set to `cleared_at`, so a run that started before it writes no note after it. A
        fold, a model switch's included, never touches the note. False when there is no such project."""

    @abstractmethod
    async def drop_pending_execution(self, user_id: str, slug: str) -> Optional[ProjectExecutionSetting]:
        """In one transaction: clear the pending execution and return it; None when there was none."""

    @abstractmethod
    async def mark_owner_turn_started(self, user_id: str, slug: str, started_at: datetime) -> bool:
        """Record that an owner turn started at `started_at`: `last_owner_turn_started_at` becomes the later of the
        stored value and `started_at` (it never moves back). False when there is no such project."""

    @abstractmethod
    async def append_turn(self, user_id: str, slug: str, draft: ProjectTurnDraft,
                          turn_id: str, note: Optional[ReplyNote] = None,
                          run_started_at: Optional[datetime] = None) -> Optional[ProjectTurn]:
        """Store the turn under the next seq and return it with that seq; None (nothing written) when there is no
        such project. `turn_id` is the caller's id of the turn (the chat turn id, a background run's fire key; an empty
        id raises ValueError): when a
        turn with that id is already stored, nothing is written and the stored turn is returned (built from `draft`
        with the stored seq when a fold has deleted it since). An owner turn also moves
        `last_finished_owner_turn_started_at` forward to its `started_at` and, when it did, sets `last_owner_seq`.
        An owner turn's `history_mark` below the generation's `active_from_seq` (its request read the history of a
        generation a fold cut since) is stored as None, so the turn keeps its seq's place after the kept turns.
        Raises `ProjectContentTooLarge` for a turn one commit cannot hold.

        A run's reply in any project (`run_started_at` given: the start mark of the run that wrote the reply; `note`: the
        note its answer carried, None when it carried none) also updates the latest note in the same transaction, on
        the record it read (`turn_note.note_after_reply`): only when no run that started later has a reply stored (its
        note, or its miss); a note replaces the stored one, each part cut to `NOTE_PART_MAX_CHARS`, and a reply without
        one, or with one that does not validate (a blank part), sets the stored note's `missed_at`. An unanswered owner
        turn (`unanswered` set: no reply was stored) leaves the note as it is. An owner turn, answered or not, with a
        note or without one, also moves a Learning project's open session's `last_learner_turn_at` forward to
        `run_started_at` (`learning_session.session_after_learner_turn`). The note never fails the turn: with
        `run_started_at` None (a `note` given without it included) or on a member turn nothing of the note or the
        session is touched (logged), and a stored note or session that does not read is left as it is (logged). A
        retried append that finds its turn stored writes neither."""

    @abstractmethod
    async def load_turns(self, user_id: str, slug: str, seqs: Sequence[int]) -> List[ProjectTurn]:
        """The stored turns among `seqs`, in seq order; a seq with no stored turn (or one being deleted) is left out."""

    @abstractmethod
    async def load_session(self, user_id: str, slug: str) -> Optional[ProjectSession]:
        """The project with the turns of its current generation in order (the kept turns, then every turn from
        `active_from_seq`) and the generation's state snapshot; None when there is no such project. A read that a
        fold commit overtook (turns gone, snapshot of another generation) is made again once; when that read is
        overtaken too, `ProjectSessionOvertaken` is raised (never a partial session or an empty snapshot)."""

    @abstractmethod
    async def get_state_snapshot(self, user_id: str, slug: str) -> Optional[str]:
        """The current generation's state snapshot, or None when there is no such project."""

    @abstractmethod
    async def replace_state_snapshot(self, user_id: str, slug: str,
                                     edit: Callable[[str], Optional[str]]) -> SnapshotReplace:
        """Replace the current generation's state snapshot with `edit(snapshot)`, in one transaction with the record
        read: `NO_PROJECT` when there is no such project; `FOLD_PENDING` when a pending fold is stored (its cut writes
        the snapshot from the live `state.md`); `NOT_APPLIED` when no snapshot of the current generation is stored or
        `edit` returns None; else the new text is stored for the same generation, `session.snapshot_revision` is bumped
        and `REPLACED`. `edit` is pure: a retried transaction calls it again on the text it reads. Raises
        `ProjectContentTooLarge` for a text one commit cannot hold."""

    @abstractmethod
    async def delete_turns(self, user_id: str, slug: str, seqs: Sequence[int]) -> List[int]:
        """Delete the stored turns among `seqs` that have left the session — below the `next_seq` read and not in the
        current generation — and return the seqs deleted. Any other seq is refused (kept, logged): a turn of the
        current generation, or one appended after the read."""

    @abstractmethod
    async def save_pending_fold(self, user_id: str, slug: str, fold: PendingFold) -> Optional[PendingFold]:
        """Store the fold's output and its range for its generation unless one is stored already, and return the stored
        pending fold:
        `fold` itself when it was stored, the earlier fold of the same generation otherwise (the caller re-applies that
        one). None (nothing written) when the record's generation is not `fold.generation`, when the project is closed
        (`archived`) and `fold` is not its closing fold (`fold.closing`), or there is no such project.
        A fold whose range is impossible for the generation (the same check `commit_cut` makes) raises ValueError and
        stores nothing; a range valid when stored stays valid for its generation, since `next_seq` and the current
        turns only grow until the cut.
        Raises `ProjectContentTooLarge` for an output one commit cannot hold."""

    @abstractmethod
    async def get_pending_fold(self, user_id: str, slug: str) -> Optional[PendingFold]:
        """The pending fold of the current generation with its per-path records (`PendingFold.paths`), or None."""

    @abstractmethod
    async def record_fold_path(self, user_id: str, slug: str, fold_id: str, path: str, *,
                               landed_generation: Optional[int] = None, skipped: bool = False,
                               extra_log_lines: Optional[List[str]] = None,
                               warning: Optional[str] = None) -> bool:
        """Upsert the record of one workspace path on the pending fold `fold_id` (`FoldPathRecord`): every field given
        (not None; `skipped` when True) replaces the stored one, the others stay. `extra_log_lines` replaces the stored
        list, never extends it (a re-applied computation rewrites the same list). True when stored; False (nothing
        written) when `fold_id` is not the pending fold (another fold, none, a cut since) or there is no such project."""

    @abstractmethod
    async def claim_fold_notice(self, user_id: str, slug: str, fold_id: str, kind: str) -> bool:
        """True the first time `kind` is claimed for the pending fold `fold_id` (the owner is told once per stored
        output, not once per trigger); False when it was claimed before, `fold_id` is not the pending fold, or there is
        no such project. A new pending fold starts with no claims."""

    @abstractmethod
    async def claim_blocked_notice(self, user_id: str, slug: str, generation: int, kind: str) -> bool:
        """True the first time `kind` (why this project cannot fold) is claimed for `generation`, the project's current
        generation (the owner is told once per generation and reason, not once per trigger, whether or not a fold is
        pending); False when it was claimed before, `generation` is not the current one, or there is no such project.
        A later generation starts with no claims."""

    @abstractmethod
    async def abandon_pending_fold(self, user_id: str, slug: str, fold_id: str) -> bool:
        """Remove the pending fold `fold_id`, its output and its path records, when none of its paths is applied
        (landed or skipped): the next fold of the generation makes a fresh call. False (nothing written) when another
        or no fold is pending, a path is applied, or there is no such project."""

    @abstractmethod
    async def get_fold_baseline(self, user_id: str, slug: str) -> Optional[FoldBaseline]:
        """The registry baseline of the current generation (what the last cut stored): `FoldBaseline(0, {})` at
        generation 0 with none stored. None at a later generation with no complete baseline (none stored, a text of
        another generation, a text that kept vanishing while read) or when there is no such project: the caller never
        folds without one."""

    @abstractmethod
    async def commit_cut(self, user_id: str, slug: str, cut: SessionCut) -> bool:
        """When the record's generation is `cut.expected_generation`, the stored pending fold is `cut.fold_id` and the
        cut's `active_from_seq` and `kept_seqs` equal the range that fold stored:
        generation + 1, `active_from_seq`, `kept_seqs`, the note on where the conversation stopped
        (`ProjectSessionState.thread`, replaced by every cut, "" included) and the state snapshot from the cut, a freshly drawn
        provenance key for the new generation (`ProjectSessionState.generation_key`, same transaction), the cut's
        `registry_baseline` stored as the new generation's baseline (replacing the previous one whole, same
        transaction), and the pending fold with its path records removed; `cut.modes_logged`, when not None, as
        `session.modes_logged`, `cut.structure_logged` as `session.structure_logged`; `cut.subproject_snapshots`, when
        not None, written as the children's snapshots of the next generation (each under its id; a child's snapshot
        not in it is deleted), `closed.folded` set for each id of `cut.closed_folded`; a pending execution becomes the execution (a fresh model switch takes effect at the cut); a `closing` fold's cut also deletes both
        frames (the owner turn's and the prefix), which no request re-sends after the closed project's last fold;
        True. False (nothing written) on another generation, another or no pending fold, another range, or no
        such project.
        A cut whose start is outside `active_from_seq`..`next_seq`, or that keeps a turn outside the current generation
        or at or past its start, raises ValueError; a snapshot and baseline one commit cannot hold (`MAX_CUT_BYTES`
        together) raise `ProjectContentTooLarge` before anything is written."""

    @abstractmethod
    async def change_structure(self, user_id: str, slug: str, change: StructureChange) -> StructureOutcome:
        """One transaction with the record read: `NO_PROJECT`; `ARCHIVED`; `ALREADY` when `change.proposal` is set and a
        stored `structure` entry carries it (a repeated press, nothing written); `CHANGED` when `expected_digest` is
        given and differs from the digest of the stored children, or an `expected_modes[sid]` differs from that child's
        current mode (or the child is unknown). Otherwise the children list is built (opens appended, closes set,
        modes appended to the child's history, names set), the events appended, and the whole is validated by building
        `Project` from the result: a `ValueError` is `REFUSED` (nothing written); else written, `APPLIED`. Never
        removes a child or an event. A stored pending fold does not refuse it: that fold logs and applies the events up
        to its stored `structure_through`, and the next fold the rest."""

    @abstractmethod
    async def save_request_frame(self, user_id: str, slug: str, frame: RequestFrame) -> bool:
        """Store the frame of an owner turn, replacing the stored one only when that belongs to an earlier owner turn
        (a lower `owner_seq`); True when stored, False when kept or no such project. Raises `ProjectContentTooLarge`
        for a frame one commit cannot hold."""

    @abstractmethod
    async def get_request_frame(self, user_id: str, slug: str) -> Optional[RequestFrame]:
        """The stored frame, or None."""

    @abstractmethod
    async def claim_prefix_frame(self, user_id: str, slug: str, frame: RequestFrame) -> Optional[RequestFrame]:
        """Store `frame` as the project's prefix (decisions/project_prefix_frozen_per_generation.md) unless the stored
        prefix has the same key (`prefix_key`): first writer wins. Returns the prefix stored now (`frame`, or the
        earlier writer's frame with that key), None for no such project. Every check runs in one transaction on the
        prefix's own document. Raises `ProjectContentTooLarge` for a frame one commit cannot hold."""

    @abstractmethod
    async def get_prefix_frame(self, user_id: str, slug: str) -> Optional[RequestFrame]:
        """The stored prefix frame, or None."""

    @abstractmethod
    async def claim_clock_round(self, user_id: str, slug: str, day: date) -> bool:
        """In one transaction: the learning clock's `last_round_on` set to `day` when it holds another day or none
        (`domain.learning_clock_state`). False, nothing written, when the project is missing or closed, or today's
        round was already raised: the round's rhythm comes from this stored state, never from a task's name."""

    @abstractmethod
    async def record_call_day(self, user_id: str, slug: str, day: date) -> bool:
        """In one transaction: the learning clock's `last_call_on` set to `day` (the learner's day a call with the voice
        tutor bound to this project started) when it holds an earlier day or none, written as that one field so it never
        overwrites the round's claim (`domain.learning_clock_state`). False, nothing written, when the project is
        missing or closed, or it already holds `day` or a later one."""

    @abstractmethod
    async def record_clock_sent(self, user_id: str, slug: str, day: date) -> bool:
        """In one transaction: the learning clock's `last_sent_on` set to `day` (the learner's day a round or a lesson
        offer of the clock went out) when it holds an earlier day or none, written as that one field so it never
        overwrites the round's claim or the call day (`domain.learning_clock_state`). False, nothing written, when the
        project is missing or closed, or it already holds `day` or a later one."""

    @abstractmethod
    async def open_learning_session(self, user_id: str, slug: str, session: LearningSession) -> LearningSessionChange:
        """In one transaction with the record read: `session` becomes the open session when none is open (`APPLIED`).
        `NO_PROJECT` when there is no such project, `ARCHIVED` when it is closed, `CHANGED` when a session is open
        (whatever it is: the run decided on a record without one). Nothing is written on any other outcome."""

    @abstractmethod
    async def update_learning_session(self, user_id: str, slug: str, session: LearningSession, *,
                                      expected: LearningSession) -> LearningSessionChange:
        """In one transaction with the record read: the open session is replaced by `session` when it still equals
        `expected` (the session the run read, field by field; `APPLIED`). `NO_PROJECT`, `ARCHIVED`, or `CHANGED` when
        none is open or it differs from `expected` (another write, a learner turn's `last_learner_turn_at` included,
        landed since). Nothing is written on any other outcome."""

    @abstractmethod
    async def close_learning_session(self, user_id: str, slug: str, *,
                                     expected: LearningSession) -> LearningSessionChange:
        """In one transaction with the record read: the open session is cleared when it still equals `expected`
        (`APPLIED`); `NO_PROJECT`, `ARCHIVED`, or `CHANGED` when none is open or it differs from `expected` (so a
        code close judged on a `last_learner_turn_at` that a learner turn moved since writes nothing). Nothing is
        written on any other outcome; the journal row of a close is the caller's."""

    @abstractmethod
    async def get_spend(self, user_id: str, slug: str) -> Dict[date, DaySpend]:
        """The project's recorded spend, one bucket per UTC day a cost was recorded on (`ProjectSpendRecorder.record`
        writes it); empty when nothing was recorded or there is no such project. A kind the reader does not know counts
        in its day's total only; a key that is not a day is left out (logged)."""
