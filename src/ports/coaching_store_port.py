"""The coaching kernel's store (COACHING_PLATFORM_RFC §5.2): one port for one boundary, speaking domain records only.

Everything of one programme lives under its project record; every method takes the project's `(user_id, slug)`,
except the client-day count, which takes the user. The shapes are `src/domain/coaching/store_calls.py`'s.

What the store promises, whatever the backend (the store kit, `tests/unit/adapters/test_coaching_store_kit.py`, holds
the Firestore adapter to it on the fake and on the test database):
- **Never erased (I3, §5.2.7).** No method updates or deletes a log record: values, evidence, notes, plans and the
  code kinds are create-only, a change is a new record that `supersedes` the old one. A sitting changes only by code
  transitions (`open` → `closed`) and added amendments; the day claim only by its forward-only states. There is no
  delete at all.
- **The projection is the fold of the log (§5.2.6, §5.2.8).** `commit` folds every value it appends into the
  attribute's document (or the key's, for `keyed: open`) in the same transaction, with its anchors; a superseded
  record is never an anchor and same-day order is `at`. A read of what this version cannot show (an unknown
  attribute, kind or field kind) is skipped and counted, and a projection document's unknown content is kept on every
  rewrite.
- **Bounded reads (§5.2.5).** No run re-reads the growing log: the projection documents, the small documents and the
  look-back reads (`sittings_since`, `records_on`) are what a run reads; `history`, `plan_versions` and
  `programme_records` are for pages, a coach write that names a saved plan, the rebuild and the data export;
  `values_by_key` is for a page that shows a `keyed: open` attribute whole, and takes a limit;
  `values_due` gives the earliest due of its values, to a limit, and is a chat's.
- **Typed fields stay typed.** A field declared `date` comes back a `date`, `time` a `time`, `integer` an `int`.

Errors: a failed read or write propagates; a refusal is an answer (None, False, or `apply`'s own), never an exception,
except a programming error (an unnamed document or counter, a kind the method does not take, a sitting change the
rules forbid), which raises ValueError.
"""
from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import AsyncIterator, Callable, Mapping, Optional, Tuple

from ..domain.coaching.names import ClaimState, PlanKind, RecordKind, SittingStatus
from ..domain.coaching.plan_run import PlanRunMark
from ..domain.coaching.records import (DayClaim, EvidenceRecord, NoteRecord, PackPart, PlanRecord, ProgrammeRoot,
                                       SittingRecord, ValueRecord)
from ..domain.coaching.talk_read import TalkReadMark
from ..domain.coaching.store_calls import (Appended, CoachingRecord, CommitNames, CommitReads, CommitWrites,
                                           Committed, Page, PointerMark, ProjectionRead, SittingChange)

Apply = Callable[[CommitReads], CommitWrites]
Change = Callable[[Optional[SittingRecord], Optional[PointerMark]], Optional[SittingChange]]
MoveRun = Callable[[Optional[PlanRunMark]], Optional[PlanRunMark]]
MoveTalk = Callable[[Optional[TalkReadMark]], Optional[TalkReadMark]]


class CoachingStorePort(ABC):

    @abstractmethod
    async def read_root(self, user_id: str, slug: str) -> Optional[ProgrammeRoot]:
        """The programme root, or None: a project with no root is no coaching programme."""

    @abstractmethod
    async def create_root(self, user_id: str, slug: str, root: ProgrammeRoot) -> ProgrammeRoot:
        """Create-only: the stored root (a second create answers the first one unchanged)."""

    @abstractmethod
    async def commit(self, user_id: str, slug: str, names: CommitNames, apply: Apply) -> Committed:
        """One transaction (store_calls' module docstring): read what `names` names, run `apply`, write its records,
        projection, anchors, sittings, pointer and mirror, and a pack copy's parts with the copy (ValueError for parts
        that are not exactly the ones the commit's one copy names). A new sitting's key is held by the transaction, so
        a commit that another opener overtakes runs again over the day as it is then. `apply` may run more than once."""

    @abstractmethod
    async def read_pack_part(self, user_id: str, slug: str, copy_id: str, part: str) -> Optional[PackPart]:
        """One part of the pack copy `copy_id`, or None for a part it does not have. For what resolves a pack id
        (references, pages); no run reads a part to build its facts."""

    @abstractmethod
    async def read_projection(self, user_id: str, slug: str, attributes: Tuple[str, ...],
                              keys: Optional[Mapping[str, Optional[Tuple[str, ...]]]] = None) -> ProjectionRead:
        """The documents of `attributes` (a `keyed: open` attribute's key documents only when `keys` names it: the
        keys given, or every key for None), the record-kind exits' anchors, the newest evidence per kind, the pointer
        and the mirror."""

    @abstractmethod
    async def values_by_key(self, user_id: str, slug: str, attribute: str, limit: int) -> Page[ValueRecord]:
        """The values in force of the `keyed: open` attribute, by key, of at most `limit` keys, for a page that shows
        them (§5.3.3): no run reads them to build its facts. ValueError for any other attribute."""

    @abstractmethod
    async def values_of(self, user_id: str, slug: str, attribute: str, keys: Tuple[str, ...]) -> Page[ValueRecord]:
        """The values in force of these keys of the `keyed: open` attribute, in the order given, in one round; a key with
        none is left out. ValueError for any other attribute."""

    @abstractmethod
    async def values_due(self, user_id: str, slug: str, attribute: str, limit: int) -> Page[ValueRecord]:
        """The values in force of the `keyed: open` attribute that fall due (`Attribute.due_field`), the earliest first,
        of at most `limit` keys: what is overdue however long ago it was set, then what comes. ValueError for an
        attribute that declares no such date."""

    @abstractmethod
    async def history(self, user_id: str, slug: str, attribute: str, key: Optional[str] = None,
                      since: Optional[date] = None) -> Page[ValueRecord]:
        """The log of one attribute (of one key), newest first: by `on`, then `at`."""

    @abstractmethod
    async def evidence_since(self, user_id: str, slug: str, day: date, kinds: Optional[Tuple[str, ...]] = None,
                             page_by: Optional[str] = None, every: bool = False) -> Page[EvidenceRecord]:
        """Evidence in force of client days from `day` on (`projection.in_force`: the one place a superseded or withdrawn
        record is left out for every reader; the data export keeps them all, and `every` gives them to the write that asks
        whether a thing was ever written), oldest first; only `kinds` when given; grouped by the typed field
        `page_by` (its value's text, a missing value first) when given, a gate page's split (§5.3.3)."""

    @abstractmethod
    async def evidence_record(self, user_id: str, slug: str, record_id: str) -> Optional[EvidenceRecord]:
        """One piece of evidence by its id, in force or not, or None: what a correction starts from."""

    @abstractmethod
    async def notes_since(self, user_id: str, slug: str, day: date) -> Page[NoteRecord]:
        """Notes of client days from `day` on, oldest first."""

    @abstractmethod
    async def plans(self, user_id: str, slug: str, kind: PlanKind, for_: str) -> Page[PlanRecord]:
        """Every version of one plan (`plan_kind` and `for`), oldest version first."""

    @abstractmethod
    async def plan_versions(self, user_id: str, slug: str, kind: Optional[PlanKind] = None) -> Page[PlanRecord]:
        """Every saved plan version of the programme (of one kind when `kind` is given), by kind, then `for`, then
        version: the plans pages' listing (§5.3.6) and the version a `set programme_plan` names."""

    @abstractmethod
    async def open_sittings(self, user_id: str, slug: str) -> Page[SittingRecord]:
        """The sittings whose status is `open`."""

    @abstractmethod
    async def sittings_since(self, user_id: str, slug: str, day: date) -> Page[SittingRecord]:
        """The sittings performed on `day` or later (the look-back), oldest first."""

    @abstractmethod
    async def sitting_conditional(self, user_id: str, slug: str, key: str, expected: Optional[SittingStatus],
                                  change: Change) -> Optional[SittingRecord]:
        """One transaction on the sitting `key`: when its stored status is `expected` (None: no such sitting yet, a
        create), `change(stored, pointer)` gives the record to write and the pointer it moves; the written record, or
        None when the stored state differs or `change` answers None. ValueError for a change the sitting's rules
        forbid (`store_calls.sitting_change_problem`)."""

    @abstractmethod
    async def append_code_record(self, user_id: str, slug: str, record: CoachingRecord,
                                 key: Optional[str] = None) -> Appended:
        """A code kind (`plan_finding`, `pack_copy`, `epoch`, `return_mark`, `contact_in`): with `key`, create-only by
        that key (the record's id); without, under the next id of its kind."""

    @abstractmethod
    async def records_on(self, user_id: str, slug: str, kind: RecordKind, since: date) -> Page[CoachingRecord]:
        """A code kind's records of client days from `since` on, oldest first."""

    @abstractmethod
    async def claim_day(self, user_id: str, slug: str, day: date, now: datetime, task: str = "") -> Optional[DayClaim]:
        """The forward-only day claim (§5.4.1), in one transaction: refused (None) for a day before the last claimed
        one, or a claim of `day` that is not `released`; a released claim is taken again (`attempt` + 1); otherwise
        created `claimed`, attempt 1. Sets `last_claimed_on`."""

    @abstractmethod
    async def mark_day(self, user_id: str, slug: str, day: date, expected: ClaimState, state: ClaimState,
                       invited: bool = False) -> bool:
        """Moves the day's claim from `expected` to `state`; False when its stored state is not `expected`. `invited`: the
        day's message reached the client and offered the sitting, kept on the claim.
        ValueError for a move the claim's states do not allow (`store_calls.allowed_claim_move`)."""

    @abstractmethod
    async def count_client_day(self, user_id: str, day: date, slug: str, limit: int) -> bool:
        """In one transaction, adds `slug` to the client day's `sent` when fewer than `limit` are there (ruling 14);
        whether `slug` is counted for the day (already counted: True, nothing added)."""

    @abstractmethod
    async def plan_run(self, user_id: str, slug: str) -> Optional[PlanRunMark]:
        """The mark of the plan run (`plan_run.py`), or None: none was ever queued."""

    @abstractmethod
    async def move_plan_run(self, user_id: str, slug: str, move: MoveRun) -> Optional[PlanRunMark]:
        """In one transaction, `move` over the stored mark: what it answers is stored and answered; None leaves the mark as it
        is. `move` may run more than once."""

    @abstractmethod
    async def talk_read(self, user_id: str, slug: str) -> Optional[TalkReadMark]:
        """The mark of the talk to be read (`talk_read.py`), or None: no talk was ever taken."""

    @abstractmethod
    async def move_talk_read(self, user_id: str, slug: str, move: MoveTalk) -> Optional[TalkReadMark]:
        """`move_plan_run`'s promise, over that mark."""

    @abstractmethod
    def programme_records(self, user_id: str, slug: str) -> AsyncIterator[CoachingRecord]:
        """Every record of the programme this version can read, one collection after another, lazily (the data
        export: memory stays bounded by one record)."""
