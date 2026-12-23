"""Where a programme stands: the longer read behind a chat's strands (`strands.py`; COACHING_PLATFORM_RFC §5.3.4). Pure.

The facts hold two weeks of sittings. A unit runs longer, and its plan may be revised on the way, so what was done of it
is read further back and by words: a line's id belongs to one version of the plan, its `what` goes on into the next.

| Field | What it holds |
|---|---|
| `sittings` | the sittings from `since` to today, the open ones too, oldest first |
| `since` | the first day read: that of the unit's first plan, at most the facts' look-back and at least `RECENT_DAYS` back |
| `missed` | the agreed days of the last `RECENT_DAYS` with no sitting |
| `unit`, `attempt` | the unit in progress and its attempt; "" and 0 when none is |
| `plan`, `versions` | its plan in force, and every version of it, oldest first; with no unit in progress, those of the unit concluded last |
| `line` | the line at hand: the open sitting's, else the next one; None when none is left |
| `begun` | the sittings that count toward `line` and did not finish it (`sittings.counted`), oldest first |
| `extra` | what `strands.state_reads` gave; None when nothing was read |

**One line over the versions.** Within a version a line is its id; across versions it is its words, since a line put in
before it moves every id after it.

**Done** is what a sitting of this attempt closed `done`, in any version. **Passed over** is a line of the plan in force
that stands before the next one and is not done: the course went on without it, or a new version words it otherwise. In
a unit longer than the look-back (not `whole`) what was done before `since` was not read, so no line is called passed
over.

Public interface:
    Standing(...)
        .open_sitting, .held, .whole, .done, .passed_over, .after
        .fields_of(line) -> its fields, None: not found         .id_now(line) -> its id in the plan in force, or None
        .begun_in(box, day, line_only_below) -> the sittings that began the line at hand (`begun`)
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Dict, Mapping, Optional, Tuple

from .extension.views import PageExtra
from .names import Outcome, SittingStatus
from .records import PlanRecord, SittingLine, SittingRecord
from .sittings import counted
from .write_rules import line_ids

Fields = Mapping[str, Any]


def _same(words: str) -> str:
    return " ".join(words.casefold().split())


@dataclass(frozen=True)
class Standing:
    """See the module docstring."""

    since: date
    sittings: Tuple[SittingRecord, ...] = ()
    missed: Tuple[date, ...] = ()
    unit: str = ""
    attempt: int = 0
    plan: Optional[PlanRecord] = None
    versions: Tuple[PlanRecord, ...] = ()
    line: Optional[SittingLine] = None
    begun: Tuple[SittingRecord, ...] = ()
    extra: Optional[PageExtra] = None

    @property
    def open_sitting(self) -> Optional[SittingRecord]:
        return next((s for s in reversed(self.sittings) if s.status is SittingStatus.OPEN), None)

    @property
    def held(self) -> Tuple[SittingRecord, ...]:
        """The closed sittings of the unit's running attempt."""
        return tuple(s for s in self.sittings if s.status is SittingStatus.CLOSED and isinstance(s.line, SittingLine)
                     and (s.line.unit, s.line.attempt) == (self.unit, self.attempt))

    def fields_of(self, line: SittingLine) -> Optional[Fields]:
        """The fields of `line` in its own version of the plan."""
        plan = next((p for p in self.versions if p.envelope.id == line.plan), None)
        return dict(zip(line_ids(plan.for_, plan.outline), plan.outline)).get(line.line) if plan is not None else None

    def id_now(self, line: SittingLine) -> Optional[str]:
        """The id `line` has in the plan in force; None when that plan holds it no longer, or its version was not read."""
        if self.plan is not None and line.plan == self.plan.envelope.id:
            return line.line
        words = _same(str((self.fields_of(line) or {}).get("what") or ""))
        return next((i for i, f in self._in_force() if words and _same(str(f.get("what") or "")) == words), None)

    def begun_in(self, box: str, day: date, line_only_below: int) -> Tuple[SittingRecord, ...]:
        """The sittings of `box` that count toward `line` on `day` and did not finish it, those of the line in an older
        version of the plan too."""
        line = self.line
        if line is None:
            return ()
        at = self.id_now(line)

        def same(s: SittingRecord) -> bool:
            return (isinstance(s.line, SittingLine) and (s.line.unit, s.line.attempt) == (line.unit, line.attempt)
                    and at is not None and self.id_now(s.line) == at)

        found = {s.envelope.id for s in counted((replace(s, line=line) if same(s) else s for s in self.sittings),
                                                box, line, day, line_only_below)}
        return tuple(s for s in self.sittings if s.envelope.id in found)

    @property
    def whole(self) -> bool:
        """Whether the unit was read from its first plan on."""
        return not self.versions or self.since <= min(p.envelope.on for p in self.versions)

    @property
    def done(self) -> Tuple[str, ...]:
        """What was done of the unit, each line's words once, in the order done; a line whose version was not found
        goes by its id."""
        found: Dict[str, str] = {}
        for s in self.held:
            if s.outcome is Outcome.DONE and isinstance(s.line, SittingLine):
                words = str((self.fields_of(s.line) or {}).get("what") or s.line.line)
                found.setdefault(_same(words), words)
        return tuple(found.values())

    def _in_force(self) -> Tuple[Tuple[str, Fields], ...]:
        return tuple(zip(line_ids(self.plan.for_, self.plan.outline), self.plan.outline)) if self.plan else ()

    def _at(self) -> int:
        """The place of `line` among the lines in force; past the last when it is none of them."""
        ids = [line_id for line_id, _ in self._in_force()]
        at = self.id_now(self.line) if self.line is not None else None
        return ids.index(at) if at in ids else len(ids)

    @property
    def passed_over(self) -> Tuple[Tuple[str, Fields], ...]:
        if not self.whole:
            return ()
        done = {_same(words) for words in self.done}
        return tuple((line_id, fields) for line_id, fields in self._in_force()[:self._at()]
                     if _same(str(fields.get("what") or line_id)) not in done)

    @property
    def after(self) -> Optional[Tuple[str, Fields]]:
        """The line after the one at hand."""
        return next(iter(self._in_force()[self._at() + 1:]), None)
