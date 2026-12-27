"""Where a programme stands: the longer read behind a chat's strands (`strands.py`; COACHING_PLATFORM_RFC §5.3.4). Pure.
Two shapes of one read, waiving the one-public-class rule (RFC §4.1).

The facts hold two weeks of sittings. A unit runs longer, and its plan may be revised on the way, so what was done of it
is read further back and by words: a line's id belongs to one version of the plan, its `what` goes on into the next.

| Field | What it holds |
|---|---|
| `sittings` | the sittings from `since` to today, the open ones too, oldest first |
| `since` | the first day read: that of the unit's first plan, at most the facts' look-back and at least `RECENT_DAYS` back |
| `missed` | the agreed days of the last `RECENT_DAYS` on which the message offered the sitting and none was held (`sitting_day.py`) |
| `unit`, `attempt` | the unit in progress and its attempt; "" and 0 when none is |
| `plan`, `versions` | its plan in force, and every version of it, oldest first; with no unit in progress, those of the unit concluded last |
| `line` | the line at hand: the open sitting's, else the next one; None when none is left |
| `begun` | the sittings that count toward `line` and did not finish it (`sittings.counted`), oldest first |
| `line_only_below` | the days between two sittings from which on the earlier ones no longer count toward a line (the type's switch) |
| `points` | what the open points rest on beside the rest (`PointsRead`, `open_points.py`); None: the type declares none |
| `extra` | what `strands.state_reads` gave; None when nothing was read |

**One line over the versions** is `line_versions.py`'s to tell: by its id within a version, by its words across them.

**Done** is what a sitting of this attempt closed `done`, in any version. **Passed over** is a line of the plan in force
that stands before the next one and is not done: the course went on without it, or a new version words it otherwise. In
a unit longer than the look-back (not `whole`) what was done before `since` was not read, so no line is called passed
over.

Public interface:
    PointsRead(since, plans, units, sittings, checks, programmes, programme)
    Standing(...)
        .open_sitting, .held, .whole, .done, .passed_over, .after
        .done_lines -> each line of `done` as the sitting that finished it ran it, with its words
        .touched -> the ids the open sitting's plan works on; None: none is open, or it has no plan
        .ahead -> the lines in force from the one at hand on, each (id, fields); none with no line at hand
        .fields_read(line) -> the same, of any plan read, an earlier unit's too
        .fields_of(line) -> its fields, None: not found         .id_now(line) -> its id in the plan in force, or None
        .held_now(line) -> whether its words stand in the plan in force
        .begun_in(box, day, line_only_below) -> the sittings that began the line at hand (`begun`)
        .toward(line, box, day) -> SittingView, what counts toward the line at hand (`sittings.toward`)
        .ended(record, box, closer, evidence) -> (SittingRecord, SittingView), a sitting as it stands once over
                                  (`sittings.as_ended`)
        .loose(box, day) -> the day's evidence no sitting holds yet, while none is open (`sittings.loose`)
        .left_behind(box, day) -> that of earlier days, which a report would still bring to the line at hand
                                  (`sittings.left_behind`)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional, Tuple, Union

from . import line_versions
from .extension.boxes import Box, SittingEvidence, SittingView
from .extension.views import PageExtra
from .line_versions import Fields
from .names import Outcome, SittingStatus
from .records import EvidenceRecord, PlanRecord, SittingLine, SittingRecord, ValueRecord
from .sittings import LATEST, SittingRead, as_ended, counted, left_behind, loose, toward
from .switches import Switches


@dataclass(frozen=True)
class PointsRead:
    """Read for the open points of a programme: every saved version of its unit plans, by unit and version; the log of
    `unit`, oldest first, which names every version that came into force with the unit's attempt; the sittings
    from `since` to today, oldest first; and the values that hold the day a thing is checked on (`OpenPoints.checks`), None when they could not be read;
    every version of the programme plans, and `programme`, the one the units stand in."""

    since: date
    plans: Tuple[PlanRecord, ...] = ()
    units: Tuple[ValueRecord, ...] = ()
    sittings: Tuple[SittingRecord, ...] = ()
    checks: Optional[Tuple[ValueRecord, ...]] = ()
    programmes: Tuple[PlanRecord, ...] = ()
    programme: Optional[PlanRecord] = None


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
    points: Optional[PointsRead] = None
    line_only_below: int = Switches.return_line_only_below

    @property
    def open_sitting(self) -> Optional[SittingRecord]:
        return next((s for s in reversed(self.sittings) if s.status is SittingStatus.OPEN), None)

    @property
    def touched(self) -> Optional[Tuple[str, ...]]:
        """What the open sitting's plan touches (`SittingPlan.touches`), for a type's section to show only that."""
        held = self.open_sitting
        return held.plan.touches if held is not None and held.plan is not None else None

    @property
    def held(self) -> Tuple[SittingRecord, ...]:
        """The closed sittings of the unit's running attempt."""
        return tuple(s for s in self.sittings if s.status is SittingStatus.CLOSED and isinstance(s.line, SittingLine)
                     and (s.line.unit, s.line.attempt) == (self.unit, self.attempt))

    def fields_of(self, line: SittingLine) -> Optional[Fields]:
        """The fields of `line` in its own version of the plan."""
        return line_versions.fields_of(line, self.versions)

    def fields_read(self, line: SittingLine) -> Optional[Fields]:
        """The same for a line of any unit whose plans were read for the open points."""
        return line_versions.fields_of(line, (*self.versions, *(self.points.plans if self.points is not None else ())))

    def id_now(self, line: SittingLine) -> Optional[str]:
        """The id `line` has in the plan in force; None when that plan holds it no longer, or its version was not read."""
        return line_versions.id_in(line, self.plan, self.versions)

    def held_now(self, line: SittingLine) -> bool:
        """Whether a line with the words of `line` stands in the plan in force, though which one may be unsaid."""
        return bool((self.fields_of(line) or {}).get("what")) and bool(self._like(line))

    def _words(self, line: SittingLine) -> str:
        return line_versions.words_of(line, self.versions)

    def _like(self, line: SittingLine) -> Tuple[str, ...]:
        """The lines in force with the words of `line`."""
        return line_versions.like(line, self.plan, self.versions)

    def begun_in(self, box: str, day: date, line_only_below: int) -> Tuple[SittingRecord, ...]:
        """The sittings of `box` that count toward `line` on `day` and did not finish it, those of the line in an older
        version of the plan too: what the closing rule counts (`sittings.counted`)."""
        if self.line is None:
            return ()
        return counted(self.sittings, box, self.line, day, line_only_below, self.versions)

    def toward(self, line: Union[SittingLine, str], box: Box, day: date) -> SittingView:
        """What counts toward `line`, the one at hand (the trial of an open sitting: what was given in it), on `day`,
        over the evidence `extra` holds."""
        return toward(line, box, day, self.begun, self._read())

    def ended(self, record: SittingRecord, box: Box, closer: str,
              evidence: Tuple[EvidenceRecord, ...]) -> Tuple[SittingRecord, SittingView]:
        """`evidence`: all in force, as the caller holds it."""
        return as_ended(record, box, closer, LATEST,
                        SittingRead(evidence, None, self.sittings, self.line_only_below, self.versions))

    def loose(self, box: Box, day: date) -> Tuple[SittingEvidence, ...]:
        return loose(box, day, self._read())

    def left_behind(self, box: Box, day: date) -> Tuple[Tuple[date, SittingEvidence], ...]:
        return left_behind(self.line, box, day, self._read()) if self.line is not None else ()

    def _read(self) -> SittingRead:
        evidence = tuple(e for found in self.extra.evidence.values() for e in found) if self.extra is not None else ()
        return SittingRead(evidence, None, self.sittings, self.line_only_below, self.versions)

    @property
    def whole(self) -> bool:
        """Whether the unit was read from its first plan on."""
        return not self.versions or self.since <= min(p.envelope.on for p in self.versions)

    @property
    def done(self) -> Tuple[str, ...]:
        """What was done of the unit, each line's words once, in the order done; a line whose version was not found
        goes by its id."""
        return tuple(words for _, words in self.done_lines)

    @property
    def done_lines(self) -> Tuple[Tuple[SittingLine, str], ...]:
        found: Dict[Tuple[str, str], Tuple[SittingLine, str]] = {}
        for line in self._done_lines():
            found.setdefault((self.id_now(line) or "", line_versions.same_words(self._words(line))), (line, self._words(line)))
        return tuple(found.values())

    def _done_lines(self) -> Tuple[SittingLine, ...]:
        return tuple(s.line for s in self.held if s.outcome is Outcome.DONE and isinstance(s.line, SittingLine))

    def _in_force(self) -> Tuple[Tuple[str, Fields], ...]:
        return line_versions.lines_of(self.plan)

    def _at(self) -> int:
        """The place of `line` among the lines in force; past the last when it is none of them."""
        ids = [line_id for line_id, _ in self._in_force()]
        at = self.id_now(self.line) if self.line is not None else None
        return ids.index(at) if at in ids else len(ids)

    @property
    def passed_over(self) -> Tuple[Tuple[str, Fields], ...]:
        if not self.whole:
            return ()
        done: set[Optional[str]] = set()
        for line in self._done_lines():
            now = self.id_now(line)
            done.update((now,) if now is not None else self._like(line))    # which of them is unsaid: none is accused
        return tuple((line_id, fields) for line_id, fields in self._in_force()[:self._at()] if line_id not in done)

    @property
    def ahead(self) -> Tuple[Tuple[str, Fields], ...]:
        """The line at hand and those after it."""
        return self._in_force()[self._at():]

    @property
    def after(self) -> Optional[Tuple[str, Fields]]:
        """The line after the one at hand."""
        return next(iter(self._in_force()[self._at() + 1:]), None)
