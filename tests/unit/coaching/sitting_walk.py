"""A walk over the sitting rule (`src/domain/coaching/sittings.py`), used by `test_coaching_sitting_sequences.py`: a
small programme held in memory, driven by the steps of the module's table through the pure functions, with its own
books beside them. The books say what each sitting was told and shown and which lines were gone through, by the RFC's
words (§5.3.2) and not by calling the rules, and every step is checked against them (`Broken` names what does not
hold). One check (`_ends`) stands apart from the rule's own bounds: it knows only what each evening held and when it
was. The type is the toy with `COVER_RULE`: a line needs both sides, over one sitting or several."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from src.domain.coaching.breaks import PauseSpan
from src.domain.coaching.envelope import FORM_VERSION, Envelope, TurnRef
from src.domain.coaching.names import Actor, Contact, Outcome, Practice, SittingStatus
from src.domain.coaching.records import (Amendment, EvidenceRecord, EvidenceSource, PlanRecord, SittingLine,
                                         SittingRecord)
from src.domain.coaching.sittings import (Act, Amend, Feed, Judged, NewSitting, SittingRead, advance, amended, closed,
                                          close_for_pause, late_report, open_decision, settle)
from src.domain.coaching.status import ProgrammeStatus, programme_status
from src.domain.coaching.store_calls import PointerMark
from tests.fixtures.coaching_types import toy

from .kit import DAY

BOX, SESSION = toy.COVER_BOX, toy.SESSION
BOXES = {SESSION: BOX}
LONG = 29           # PP-2: a gap of this many days between two sittings, and those before it no longer count
Step = Tuple[Any, ...]


class Broken(AssertionError):
    """An invariant that does not hold after a step."""


@dataclass
class _Book:
    """What the walk itself knows of one sitting: the sides shown in it, the client's yes, the reported fields."""

    line: SittingLine
    day: int
    sides: Set[str] = field(default_factory=set)
    held: Set[str] = field(default_factory=set)     # the sides when the sitting was last judged
    yes: bool = False
    told: Dict[str, Any] = field(default_factory=dict)
    order: int = 0          # its opening's place among the instants


class Walk:
    def __init__(self) -> None:
        self.day, self.minute, self.turn = 0, 0, 0
        self.sittings: Dict[str, SittingRecord] = {}
        self.books: Dict[str, _Book] = {}
        self.evidence: List[EvidenceRecord] = []
        self.plans: List[PlanRecord] = []
        self.spans: List[PauseSpan] = []
        self.unclaimed: Dict[int, Set[str]] = {}        # by day: the sides shown while no sitting of the day was open
        self.unit, self.attempt = 0, 0
        self.pointer: Optional[PointerMark] = None
        self.plan("unit", 3)

    # ------------------------------------------------------------------------- the steps

    def take(self, step: Step) -> None:
        """One step of the table, checked against the books."""
        self.turn += 1
        before = self.pointer
        getattr(self, step[0])(*step[1:])
        self._need(sum(1 for s in self.sittings.values() if s.status is SittingStatus.OPEN) <= 1,
                   "at most one sitting is open")
        if step[0] in ("record", "resume", "pause", "next_day"):
            self._need(self.pointer == before, f"{step[0]} moves no pointer")

    def open(self, line: int = -1, first: str = "") -> None:
        """An opener of today, of the pointer's line (`line` < 0) or another, `first` shown earlier in its turn."""
        self._end_days()
        if first:
            self._show(first)
        active = programme_status(self.spans, self._date()) is ProgrammeStatus.ACTIVE
        got = open_decision(tuple(self.sittings.values()), SESSION, self._date(), active)
        if not active:
            self._need(isinstance(got, str), "a pause opens nothing")
            return
        open_now = [k for k, s in self.sittings.items() if s.status is SittingStatus.OPEN]
        if open_now:
            self._need(got == Feed(open_now[0]), "a second opener feeds the open sitting")
            return
        assert isinstance(got, NewSitting)
        self._need(got.key not in self.sittings, "a new sitting takes a free key")
        self._new(got, self._line(line), self.day)
        self.books[got.key].sides |= {first} if first else set()

    def record(self, side: str) -> None:
        self._show(side)

    def close(self, sides: Tuple[str, ...] = (), yes: bool = False, name: int = -1) -> None:
        """The type's closer, the turn also recording `sides` (before the close and after it, by turns)."""
        self._end_days()
        stored = next((s for s in self.sittings.values() if s.status is SittingStatus.OPEN), None)
        for side in sides[:1]:
            self._show(side)
        if stored is None:
            return
        report = self._report(yes, name)
        self._tell(stored.envelope.id, report, set(sides[:1]))
        self._write(stored, self._act("toy:close", report))
        for side in sides[1:]:              # written after the close, in its turn: a later amendment counts it
            self._show(side)
            self.books[stored.envelope.id].sides.add(side)

    def next_day(self, days: int = 1) -> None:
        self.day += days

    def settle(self) -> None:
        self._end_days()

    def pause(self) -> None:
        if programme_status(self.spans, self._date()) is not ProgrammeStatus.ACTIVE:
            return
        self.spans.append(PauseSpan(f"brk-{len(self.spans) + 1}", self._date(), "ordinary", Practice.NONE,
                                    Contact.MAY_WRITE))
        for record in close_for_pause(tuple(self.sittings.values()), self._date(), BOXES, self._act("pause", {}),
                                      {k: self._read(s) for k, s in self.sittings.items()}):
            self.sittings[record.envelope.id] = record
            self.books[record.envelope.id].held = set(self.books[record.envelope.id].sides)
            self._need(record.outcome is Outcome.PARTIAL, "a pause closes partial")
            self._need(self.books[record.envelope.id].sides <= set(record.record["sides"]), "a pause keeps the record")

    def resume(self) -> None:
        if self.spans and self.spans[-1].is_open and self.spans[-1].start < self._date():
            self.spans[-1] = replace(self.spans[-1], resumes_on=self._date())

    def report(self, back: int = 0, sides: Tuple[str, ...] = (), yes: bool = False, name: int = -1,
               code: bool = False) -> None:
        """A report of `back` days ago: an amendment, a close, or a day's first record written closed."""
        on = self.day - back
        if on < 0:
            return
        for side in sides:
            self._show(side)
        landing = late_report(tuple(self.sittings.values()), SESSION, self._date(on))
        report = self._report(yes, name)
        if isinstance(landing, NewSitting):
            self._need(landing.key not in self.sittings, "a late record takes a free key")
            draft = self._new(landing, self._line(-1), on, stored=False)
            self._tell(landing.key, report, set(sides))
            self._write(draft, self._act("toy:close", report))
            return
        assert isinstance(landing, Amend)
        stored = self.sittings[landing.key]
        if stored.status is SittingStatus.OPEN:
            self._tell(landing.key, report, set(sides))
            self._write(stored, self._act("toy:close", report))
            return
        amendment = Amendment(self._date(), self._at(), Actor.CODE if code else Actor.COACH_TURN,
                              report or {"felt": "steady"}, "toy reason", f"t{self.turn}")
        self._tell(landing.key, dict(amendment.record), set(sides))
        judged = amended(stored, BOX, amendment, self._act(None, dict(amendment.record)), self._read(stored))
        assert isinstance(judged, Judged)
        self._need(set(stored.record) <= set(judged.record.record), "an amendment keeps what the record held")
        if code:
            self._need(judged.record.outcome is stored.outcome, "code's amendment keeps the outcome")
        self._store(judged, stored.outcome)

    def plan(self, kind: str, lines: int) -> None:
        """A plan in force: a new `unit`, a new `attempt` of it, or a `revision` of the one running."""
        if kind == "unit":
            self.unit, self.attempt = self.unit + 1, 1
        elif kind == "attempt":
            self.attempt += 1
        unit = f"u{self.unit}"
        version = 1 + sum(1 for p in self.plans if p.for_ == unit)
        pid = f"plan-{len(self.plans) + 1}"
        self.plans.append(PlanRecord(self._env(pid, "plan"), "unit_plan", unit, version, outline=({},) * lines))
        self.pointer = PointerMark(f"{unit}:l1", pid, version, self.attempt)

    # ------------------------------------------------------------------------- the programme's parts

    def _date(self, day: Optional[int] = None):
        return DAY + timedelta(days=self.day if day is None else day)

    def _at(self) -> datetime:
        self.minute += 1
        return datetime.combine(self._date(), datetime.min.time(), timezone.utc) + timedelta(minutes=self.minute)

    def _env(self, id: str, kind: str, on: Optional[int] = None) -> Envelope:
        return Envelope(id, kind, FORM_VERSION, self._date(on), self._at(), "sitting", "code",
                        turn=TurnRef(f"t{self.turn}", 1, 0, 1))

    def _line(self, n: int) -> SittingLine:
        plan = self.plans[-1]
        current = self.pointer.line if self.pointer is not None else None
        named = f"{plan.for_}:l{n % len(plan.outline) + 1}"
        return SittingLine(plan.envelope.id, plan.version, plan.for_, self.attempt,
                           current if n < 0 and current else named)

    def _new(self, at: NewSitting, line: SittingLine, on: int, stored: bool = True) -> SittingRecord:
        env = self._env(at.key, "sitting", on)
        record = SittingRecord(env, SESSION, at.seq, line, "chat", self._date(on), self._date(), env.at)
        # The day's evidence nobody had yet is its own (§5.3.2): the coach may have written it before opening.
        self.books[at.key] = _Book(line, on, sides=self.unclaimed.pop(on, set()), order=self.minute)
        if stored:
            self.sittings[at.key] = record
        return record

    def _show(self, side: str) -> None:
        """Evidence of `side`, and in the books of the sitting open now, or kept for the day's next one."""
        env = self._env(f"ev-{len(self.evidence) + 1}", "evidence")
        self.evidence.append(EvidenceRecord(env, "toy:drill", {"side": side}, EvidenceSource("turn")))
        open_today = [k for k, s in self.sittings.items()
                      if s.status is SittingStatus.OPEN and s.performed_on == self._date()]
        for sides in [self.books[k].sides for k in open_today] or [self.unclaimed.setdefault(self.day, set())]:
            sides.add(side)

    def _report(self, yes: bool, name: int) -> Dict[str, Any]:
        """What the coach reports: the client's yes, the line to take next."""
        fields: Dict[str, Any] = {"ran": "yes"} if yes else {}
        if name >= 0:
            fields["next_line"] = self._line(name).line
        return fields

    def _tell(self, key: str, report: Mapping[str, Any], sides: Set[str]) -> None:
        book = self.books[key]
        book.told.update(report)
        book.yes = book.yes or report.get("ran") == "yes"
        book.sides |= sides

    def _act(self, closer: Optional[str], report: Mapping[str, Any]) -> Act:
        return Act(closer, self._at(), f"t{self.turn}", report)

    def _read(self, record: SittingRecord) -> SittingRead:
        assert isinstance(record.line, SittingLine)
        plan = next(p for p in self.plans if p.envelope.id == record.line.plan)
        return SittingRead(tuple(self.evidence), plan, tuple(self.sittings.values()), LONG)

    def _write(self, record: SittingRecord, act: Act) -> None:
        self._store(closed(record, BOX, act, self._read(record)), None)

    def _store(self, judged: Judged, was: Optional[Outcome]) -> None:
        assert BOX.rule is not None
        before = self.pointer
        self.pointer = advance(BOX.rule, before, judged, was, tuple(self.sittings.values())) or before
        self.sittings[judged.record.envelope.id] = judged.record
        self._judged(judged)
        self._moves(before, judged.record, was, judged.view.report.get("next_line"))

    def _end_days(self) -> None:
        reads = {k: self._read(s) for k, s in self.sittings.items()}
        for judged in settle(tuple(self.sittings.values()), self._date(), BOXES, self._at(), reads):
            self._store(judged, None)
        self._need(not any(s.status is SittingStatus.OPEN and s.performed_on < self._date()
                           for s in self.sittings.values()), "an ended day leaves nothing open")

    # ------------------------------------------------------------------------- the checks, from the books alone

    @staticmethod
    def _need(holds: bool, what: str) -> None:
        if not holds:
            raise Broken(what)

    def _judged(self, judged: Judged) -> None:
        """The outcome and the record against the books: done exactly on a yes, a side shown in this sitting, and both
        sides over it and the sittings of its line before it, back to the line's last `done` or a gap of `LONG` days."""
        key, record = judged.record.envelope.id, judged.record
        book = self.books[key]
        if record.amendments and record.amendments[-1].actor is Actor.CODE:
            return
        covered = set(book.sides)
        for k in reversed(self._chain(key)[:-1]):
            if self.books[k].line == book.line:
                if self.sittings[k].outcome is Outcome.DONE:
                    break
                if self.sittings[k].outcome is Outcome.PARTIAL:
                    covered |= self.books[k].sides      # what its closing turn wrote after the close is its own too
        done = book.yes and bool(book.sides) and covered == set(toy.SIDES)
        self._need((record.outcome is Outcome.DONE) == done, f"{key} is done exactly on what its line's sittings hold")
        self._need(book.sides <= set(record.record.get("sides", ())), f"{key} keeps every side shown")
        self._need(all(record.record.get(f) == v for f, v in book.told.items()), f"{key} keeps what was reported")
        book.held = set(book.sides)
        self._ends(key)

    def _chain(self, key: str) -> List[str]:
        """The closed sittings up to `key`, oldest first, with no gap of `LONG` days between any two neighbours."""
        last = self.books[key]
        chain = [key]
        for day, _, k in sorted(((b.day, b.order, k) for k, b in self.books.items() if k != key and k in self.sittings
                                 and self.sittings[k].status is SittingStatus.CLOSED
                                 and (b.day, b.order) < (last.day, last.order)), reverse=True):
            if self.books[chain[0]].day - day >= LONG:
                break
            chain.insert(0, k)
        return chain

    def _ends(self, key: str) -> None:
        """From what each evening held alone, when `key` was judged on the client's yes: a line whose sides were all
        covered by evenings with no gap of `LONG` days between them has ended as done, and a line done twice was
        covered twice."""
        book = self.books[key]
        ran = [k for k in self._chain(key) if self.books[k].line == book.line]
        dones = [k for k in ran if self.sittings[k].outcome is Outcome.DONE]
        if book.yes and book.held and set().union(*(self.books[k].held for k in ran)) == set(toy.SIDES):
            self._need(bool(dones), f"{key}: a line its evenings covered ends as done")
        if key in dones:
            fresh = ran[ran.index(dones[-2]) + 1:] if len(dones) > 1 else ran
            self._need(set().union(*(self.books[k].sides for k in fresh)) == set(toy.SIDES),
                       f"{key}: a line done was covered since it was last done")

    def _moves(self, before: Optional[PointerMark], record: SittingRecord, was: Optional[Outcome],
               named: Optional[str]) -> None:
        """Where the pointer may be after `record` was closed (`was` None) or amended, with the line `named` to take
        next, from the books alone."""
        after, line = self.pointer, record.line
        assert before is not None and after is not None and isinstance(line, SittingLine)
        self._need((after.plan, after.version, after.attempt) == (before.plan, before.version, before.attempt),
                   "a sitting changes no stamp")
        here = (line.plan, line.version, line.attempt) == (before.plan, before.version, before.attempt)
        later = any(s.performed_on > record.performed_on for s in self.sittings.values())
        turned = record.outcome is Outcome.DONE and was is not Outcome.DONE and before.line == line.line
        if not here:
            self._need(after == before, "a sitting of another plan, version or attempt moves nothing")
        elif named and was is None and not later:
            self._need(after.line == named, "the pointer goes to the line the coach names")
        elif not turned:
            self._need(after == before, "the pointer leaves only a line just gone through")
        else:
            lines = [f"{line.unit}:l{n + 1}" for n in range(self._size(line.plan))] + [None]
            done = {s.line.line for s in self.sittings.values() if s.envelope.id != record.envelope.id
                    and s.outcome is Outcome.DONE and isinstance(s.line, SittingLine) and s.line.plan == line.plan}
            passed = done if line.line not in done else set()       # one gone back to is followed by the next as it was
            following = [i for i in lines[lines.index(line.line) + 1:] if i not in passed]
            self._need(after.line == (named or following[0]),
                       "the pointer goes to the next line not done yet, or is empty after the last")

    def _size(self, plan: str) -> int:
        return next(len(p.outline) for p in self.plans if p.envelope.id == plan)
