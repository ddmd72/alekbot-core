"""The shapes the coaching store's port speaks (COACHING_PLATFORM_RFC §5.2.4): what a commit reads and writes, what a
projection read answers, and the answers of the code kinds' writes. Pure: stdlib and domain.

The port (`src/ports/coaching_store_port.py`) speaks domain records only; these are its call shapes, kept in the
domain as every shared data model is (`src/ports/CLAUDE.md`).

**A commit** (`CoachingStorePort.commit`) is one transaction, the only write path of the five ops: the store reads the
documents `CommitNames` names, hands them to `apply` as `CommitReads`, and writes what `apply` returns
(`CommitWrites`). `apply` is pure apart from its reads and may run more than once (a contended transaction re-runs
it on fresh reads), so it allocates its ids through `reads.allocate`, a counter the store read in the same
transaction. The store folds every value record into its projection document (`projection.fold_value`), the newest
evidence into `_latest_evidence` and a plan record into its exit anchor, reading any of those it was not asked for
before it writes, so the projection always equals the fold of the log. A record id that already exists aborts the
commit (the log is create-only, I3).

This module holds the call shapes of one concept, the store's port, waiving the one-public-class rule (RFC §4.1).

Public interface:
    CoachingRecord                                    every record kind the store keeps (a Union)
    MirrorMark(mode, generation, day)                 `_mirror`: the stage mirror's last write
    PointerMark(line, plan, version, attempt)         `_pointer`: the next line (None: none is left) and its plan
    CommitNames(docs, counters, open_sittings, pointer, mirror, sittings_on, evidence_on)
    CommitReads(docs, counters, open_sittings, pointer, mirror, day_sittings, day_evidence, day_replaced) with .doc(name) and .allocate(counter)
    CommitWrites(records, sittings, pointer, mirror, answer, pack_parts)
    Committed(written, answer)
    ProjectionRead(docs, exits, latest_evidence, pointer, mirror, skipped)
    Page(records, skipped)                            a page read: what this version can show, and the rest counted
    Appended(record, created)                         a code record appended (create-only by key: the stored one)
    SittingChange(record, pointer)                    a sitting transition, and the pointer it moves
    allowed_claim_move(expected, state) -> bool       the day claim's forward-only transitions (§5.4.1)
    sitting_change_problem(old, new) -> Optional[str]  a sitting changes only by code transitions and additions
    new_sitting_problem(new) -> Optional[str]         a commit's new sitting: open, or a late report closed whole
    stored_data(record) -> dict                       a record as stored names, for the data export
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import date
from enum import Enum
from typing import Any, Dict, Generic, Mapping, Optional, Tuple, TypeVar, Union

from .anchors import Anchors
from .kept_text import kept_problem
from .names import ClaimState, SittingStatus
from .projection import DocName, ProjectionDoc
from .records import (ContactIn, DayClaim, EpochRecord, EvidenceRecord, NoteRecord, PackCopy, PackPart, PlanFinding, PlanRecord,
                      ProgrammeRoot, ReturnMark, SittingRecord, ValueRecord)
from .sitting_plan import plan_problem
from .sitting_state import state_problem

CoachingRecord = Union[ValueRecord, EvidenceRecord, NoteRecord, PlanRecord, SittingRecord, PlanFinding, PackCopy,
                       EpochRecord, DayClaim, ReturnMark, ContactIn]
# The kinds a commit appends: the coach's (through the five ops) and the code kinds written beside them (an epoch an
# intake opens, a pack copy at a copy point, the checker's findings). Sittings change through `CommitWrites.sittings`
# or `sitting_conditional`; the keyed code kinds through `append_code_record`, the day claim through `claim_day`.
COMMIT_KINDS = (ValueRecord, EvidenceRecord, NoteRecord, PlanRecord, PlanFinding, PackCopy, EpochRecord)
T = TypeVar("T")


@dataclass(frozen=True)
class MirrorMark:
    """`coaching_current/_mirror`: the mode the stage mirror last wrote, with the generation and day (ruling 22)."""

    mode: str
    generation: int
    day: date


@dataclass(frozen=True)
class PointerMark:
    """`coaching_current/_pointer`: the next line of the unit plan in force, stamped with the plan, its version and
    the unit's attempt (a bare line id repeats across versions), or None when no line is left. The stamp stays when
    the line is cleared, so a later sitting of the same plan can still name a line to take."""

    line: Optional[str]
    plan: str = ""
    version: int = 0
    attempt: int = 0


@dataclass(frozen=True)
class CommitNames:
    """What a commit reads before `apply`: projection documents, id counters (a record kind's value, or a list
    attribute's key for its entry ids), and optionally the open sittings (a pause span closes them in its own
    transaction, §5.3.2), the pointer, the mirror, every sitting performed on one client day (`sittings_on`: a
    commit that writes a new sitting of that day takes its sequence number from them) and the evidence of one client day
    (`evidence_on`: a commit for an earlier message writes nothing that stands there already, and one that corrects a
    piece of evidence reads whether it is in force)."""

    docs: Tuple[DocName, ...] = ()
    counters: Tuple[str, ...] = ()
    open_sittings: bool = False
    pointer: bool = False
    mirror: bool = False
    sittings_on: Optional[date] = None
    evidence_on: Optional[date] = None


class CommitReads:
    """What `apply` sees: the named documents (an absent one is empty), the open sittings, the pointer, the mirror,
    the day's sittings and the day's evidence when named (`day_evidence` in force, `day_replaced` the rest of that day's
    log: superseded or withdrawn), and the named counters, through `allocate`, which hands out the next number of a
    counter in this attempt (counted from 1)."""

    def __init__(self, docs: Mapping[DocName, ProjectionDoc], counters: Mapping[str, int],
                 open_sittings: Tuple[SittingRecord, ...] = (), pointer: Optional[PointerMark] = None,
                 mirror: Optional[MirrorMark] = None, day_sittings: Tuple[SittingRecord, ...] = (),
                 day_evidence: Tuple[EvidenceRecord, ...] = (),
                 day_replaced: Tuple[EvidenceRecord, ...] = ()) -> None:
        self._docs = dict(docs)
        self._next = dict(counters)
        self.open_sittings = open_sittings
        self.pointer = pointer
        self.mirror = mirror
        self.day_sittings = day_sittings
        self.day_evidence = day_evidence
        self.day_replaced = day_replaced

    def doc(self, name: DocName) -> ProjectionDoc:
        """The named document as read; ValueError for a document the commit did not name."""
        if name not in self._docs:
            raise ValueError(f"the commit did not name {name.path!r}")
        return self._docs[name]

    def allocate(self, counter: str) -> int:
        """The next number of `counter`; ValueError for a counter the commit did not name."""
        if counter not in self._next:
            raise ValueError(f"the commit did not name the counter {counter!r}")
        number = self._next[counter]
        self._next[counter] = number + 1
        return number

    @property
    def counters(self) -> Mapping[str, int]:
        """Each named counter's next number after this attempt's allocations (what the store writes back)."""
        return dict(self._next)


@dataclass(frozen=True)
class CommitWrites:
    """What `apply` writes: log records (`COMMIT_KINDS`), sittings (one it closes among the open ones it read, or a new
    one of the day it named), the pointer, the mirror, and its own answer, handed back by the commit unchanged (a refusal writes
    nothing and says why)."""

    records: Tuple[CoachingRecord, ...] = ()
    sittings: Tuple[SittingRecord, ...] = ()
    pointer: Optional[PointerMark] = None
    mirror: Optional[MirrorMark] = None
    answer: Any = None
    pack_parts: Tuple[PackPart, ...] = ()       # of the one pack copy among `records`, exactly the parts it names


@dataclass(frozen=True)
class Committed:
    written: Tuple[CoachingRecord, ...]
    answer: Any = None


@dataclass(frozen=True)
class ProjectionRead:
    """One read of the projection (§5.2.5): the documents asked for (keyed by `DocName`; an absent one is empty), the
    record-kind exits' anchors (`plan`, `sitting`), the newest evidence per kind, the pointer's line, the mirror, and how
    many stored values this version cannot show (skipped, §5.2.8: "n records this version cannot show")."""

    docs: Mapping[DocName, ProjectionDoc]
    exits: Mapping[str, Anchors] = field(default_factory=dict)
    latest_evidence: Mapping[str, EvidenceRecord] = field(default_factory=dict)
    pointer: Optional[str] = None
    mirror: Optional[MirrorMark] = None
    skipped: int = 0

    def anchors(self) -> Dict[str, Anchors]:
        """Every document's anchors by its path, and the exits' by record kind: the `Facts.anchors` mapping."""
        return {**{name.path: doc.anchors for name, doc in self.docs.items()}, **self.exits}


@dataclass(frozen=True)
class Page(Generic[T]):
    """A page read: the records this version can show, in the read's order, and how many it skipped (§5.2.8)."""

    records: Tuple[T, ...]
    skipped: int = 0


@dataclass(frozen=True)
class Appended:
    """A code record appended: the record as stored, and whether this call created it (a create-only key that was
    already there answers the stored record, `created` False)."""

    record: CoachingRecord
    created: bool


@dataclass(frozen=True)
class SittingChange:
    """A sitting written by `sitting_conditional`: the record (new, or the stored one transitioned), and the pointer
    it moves (None: the pointer is left as it is)."""

    record: SittingRecord
    pointer: Optional[PointerMark] = None


_CLAIM_MOVES = {
    ClaimState.CLAIMED: frozenset({ClaimState.STARTED, ClaimState.RELEASED}),
    # A failed fact read moves a started claim back to claimed, so the queue's retry runs it (HR M8).
    # One that found the client in the talk leaves the day to a later tick (`day_hold.py`).
    ClaimState.STARTED: frozenset({ClaimState.SENT, ClaimState.CLAIMED, ClaimState.RELEASED}),
}


def allowed_claim_move(expected: ClaimState, state: ClaimState) -> bool:
    """Whether `mark_day` may move a claim from `expected` to `state`. A released claim is taken again only by
    `claim_day` (attempt + 1); a sent claim is final."""
    return state in _CLAIM_MOVES.get(expected, frozenset())


_FIXED_AT_OPEN = ("envelope", "box", "seq", "line", "origin", "performed_on", "recorded_on", "opened_at")
_SET_AT_CLOSE = ("closed_at", "closed_by", "outcome")
_KEPT_AFTER_CLOSE = ("closed_at", "closed_by", "closed_turn", "messages", "last_message")


def _missing_at_close(record: SittingRecord) -> Optional[str]:
    missing = [name for name in _SET_AT_CLOSE if getattr(record, name) is None]
    return f"a close sets {', '.join(missing)}" if missing else None


def _opened_as(record: SittingRecord) -> Tuple[Any, ...]:
    """What a sitting keeps from its opening. Its envelope's flags are apart: a close and an amendment judge it, and a
    verdict may flag it."""
    return (replace(record.envelope, flags=()),) + tuple(getattr(record, name) for name in _FIXED_AT_OPEN[1:])


def sitting_change_problem(old: Optional[SittingRecord], new: SittingRecord) -> Optional[str]:
    """Why `new` may not replace `old`, or None (§5.2.7): a new sitting is open with nothing closed; a stored one keeps
    what it was opened with, closes once (`open` → `closed`, with its close fields), never reopens, and afterwards
    only gains amendments (each earlier one kept as it was) and the record fields they bring. Its plan stays as first
    written and gains changes only while the sitting is open (`sitting_plan.plan_problem`). How the plan's parts stand
    may be said after the close too, and then nothing else changes (`sitting_state.state_problem`); so may a text it
    keeps to be given, or how that stands (`kept_text.kept_problem`)."""
    keeps = kept_problem(old.kept_text if old is not None else None, new.kept_text,
                         new.status is SittingStatus.CLOSED, new.record)
    if keeps:
        return keeps
    if old is None:
        if new.status is not SittingStatus.OPEN or new.closed_at or new.closed_by or new.outcome or new.amendments:
            return "a sitting is opened open, with nothing closed or amended"
        return None
    if new.envelope.id != old.envelope.id:
        return "a sitting keeps its key"
    changed = [name for name, a, b in zip(_FIXED_AT_OPEN, _opened_as(new), _opened_as(old)) if a != b]
    if changed:
        return f"a sitting keeps what it was opened with: {', '.join(changed)} changed"
    planned = plan_problem(old.plan, new.plan, new.status is SittingStatus.OPEN)
    if planned:
        return planned
    stated = state_problem(old.state, new.state)
    if stated:
        return stated
    if old.status is SittingStatus.CLOSED:
        if new.status is not SittingStatus.CLOSED:
            return "a closed sitting never reopens"
        if any(getattr(new, name) != getattr(old, name) for name in _KEPT_AFTER_CLOSE):
            return "a closed sitting keeps its close"
        if new.state != old.state and replace(new, state=old.state) == old:
            return None
        if new.kept_text != old.kept_text and replace(new, kept_text=old.kept_text) == old:
            return None
        if new.amendments[:len(old.amendments)] != old.amendments or len(new.amendments) <= len(old.amendments):
            return "a closed sitting changes only by an added amendment"
        return None
    if new.status is SittingStatus.CLOSED:
        return _missing_at_close(new)
    if new.amendments:
        return "an open sitting is fed, not amended"
    return None


def new_sitting_problem(new: SittingRecord) -> Optional[str]:
    """Why a commit may not write `new` as a sitting of its day, or None: it is opened open, or it is a late report of
    a day that had none, opened and closed in one write, so nothing ever sees it open."""
    if new.status is SittingStatus.CLOSED and not new.amendments:
        return _missing_at_close(new)
    return sitting_change_problem(None, new)


def _plain(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {f.metadata.get("stored_name", f.name): _plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    return value


def stored_data(record: Union[CoachingRecord, ProgrammeRoot]) -> Dict[str, Any]:
    """`record` as a map under its stored names (`for`, not `for_`), the envelope nested under `envelope`; dates,
    times and instants are left as they are for the caller's own encoding (the export's `to_jsonable`)."""
    data: Dict[str, Any] = _plain(record)
    return data
