"""The rule by which a sitting may end as done, one for every coaching type (COACHING_PLATFORM_RFC §5.3.2, §5.5.5).
Pure.

A line of a unit plan names what a sitting works on: exercises, items of a list. The rule asks two things of the line
before it is done: the coach's own word that it was run to its end, and an answer to everything it names. `done` says
that the line was gone through, never that the client has learnt it: "not done" is an answer, so failing never holds a
line back, and a weak thing comes back by its own check.

A type only declares (`boxes.NamedThings`, `boxes.LineRule`), and `with_line_rule` builds the box's `SittingRule` and
the record fields it needs. A sitting may always be closed: what is missing decides the outcome, never whether the close
is taken.

**What a close decides.** A thing is answered when evidence of a kind that answers names it, given in this sitting or in
an earlier one that counts toward the same line (`NamedThings.toward`, the one reckoning, which the chat's summary shows
too; `sittings.py`, "Which earlier sittings count"). An answer given in another line's sitting, or in none, is not of
them. The line is covered when every thing it names is answered, at least one of them in this sitting.

| Who closes, and what was said | Outcome |
|---|---|
| the coach, `ran: yes`, or a closer that itself says so (`LineRule.run_by`, kept as `ran: yes`); the line covered | `done` |
| the same, the line covered, and the sitting still owes what the type declares (`LineRule.owes`) | `partial`, not flagged: what is missing is no answer (`owes`); an amendment that brings it is judged again |
| the same, the line not covered | `partial`, flagged `yes_kept_partial`; `missing_things` names what has no answer |
| a closer that says nothing of the line (`LineRule.unsaid_by`), a line of a plan, covered | as on the coach's yes, and kept as `ran: yes`: nothing of the line was left |
| the same, the line not covered | `partial`; an amendment that brings the answers is judged by this row and the one above, until the coach says how the line ran |
| the coach, `ran: cut_short`, or not saying, with something recorded or reported | `partial` |
| a pause | `partial` (the kernel's) |
| the day's end, something recorded or fed, where the type does not name it among `unsaid_by` | `partial` |
| nothing recorded and nothing reported | `unknown`: whether there was a sitting is asked, never guessed |
| an amendment | judged as the coach's close, with everything the sitting holds now |

A field the box declares as `by_code` is nothing recorded: it says nothing of the client.

**A line that names nothing**, the trial included, works on what the type says every such line works on
(`NamelessLine.things`), and is then judged as if it named that; with nothing said, it is covered by work on it in this
sitting (`NamelessLine.worked`). One answer tells nothing of how much of such a line was run, so somebody has to say it: after a closer that
says nothing of the line it is covered only once what the sitting owed is in, which is the word of whoever brought that.

**What the record keeps**, beside the type's own fields: the things of the line answered in this sitting, in the
fields a line names them in; `ran`, the coach's word; and why a sitting that ended short stopped, when the coach says it:
`stopped` (too much for once, stuck on something, something from outside) and `stopped_words`. Nobody is there to say it
when the day's end or a pause closes a sitting, so those give no reason. A closer that says nothing of the line may give one all the
same, of why the talk stopped: it stands, `ran: cut_short` beside it holds nothing back, and only the coach's own word does. A line that is done, or lacks only
what its sitting owes, did not end short: a reason given with it is not kept. What a call says in a field of things, the closing one or one that fed the open
sitting, is not taken: an answer is evidence, and a second list of answered things beside it would drift from it.

**What a line takes** of the day's evidence (`SittingRule.takes`): what names no thing, and what names things of the
line alone. An answer to another line's thing stays free for the line that names it, whichever sitting was open then.

**The line after** is the one the coach names in this call (`next_line`), else the next of the plan; none after the last.
A line named by an earlier call was taken then: an addition that turns the line done goes on from it, never back to it.
When the pointer moves at all is `sittings.py`'s.

Public interface:
    with_line_rule(box, declared) -> the box with the rule, its record fields and its ending field
    missing_things(box, view) -> the things of the view's line with no answer in this sitting or an earlier one that counts
    works_on(box, line_fields) -> the things a line works on
    owed_at_first(box, line) -> what a new sitting of `line` holds from its first write
    owes(box, record) -> whether a sitting's record still holds what keeps it from being done though all is answered
    owes_alone(box, sitting) -> whether nothing but that keeps a closed sitting from being done
    settled(box, record) -> whether it had such a part to come, and that is in
    RECORD_FIELDS: the kernel's own fields of such a box's record
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Collection, Dict, Final, Mapping, Optional, Tuple, Union

from .extension.boxes import (NEXT_LINE_FIELD, Box, LineRule, NamedThings, SittingEvidence, SittingRule, SittingView, Verdict,
                              listed)
from .extension.vocabulary import FieldKind, FieldSpec
from .names import RAN, RAN_FIELD, RAN_YES, STOPPED, STOPPED_FIELD, STOPPED_WORDS_FIELD, Flag, Outcome, SittingStatus
from .records import SittingLine, SittingRecord

RECORD_FIELDS: Final[Tuple[FieldSpec, ...]] = (
    FieldSpec(RAN_FIELD, FieldKind.ENUM, RAN), FieldSpec(STOPPED_FIELD, FieldKind.ENUM, STOPPED),
    FieldSpec(STOPPED_WORDS_FIELD), FieldSpec(NEXT_LINE_FIELD))

Things = Dict[str, Tuple[str, ...]]             # by the field of a line that names them


def _things(named: NamedThings, declared: LineRule, line_fields: Mapping[str, Any]) -> Things:
    """What a line works on: what it names, else what every line that names nothing does."""
    found = {name: listed(line_fields.get(name)) for name in named.line_fields if line_fields.get(name)}
    return found or {name: listed(ids) for name, ids in declared.nameless.things.items()}


def works_on(box: Box, line_fields: Mapping[str, Any]) -> Tuple[str, ...]:
    """The things a line of the box works on, each once: what the rule asks of it, or what it names under a rule of the
    type's own."""
    declared = box.rule.by_line if box.rule is not None else None
    return box.named.ids(line_fields) if declared is None else _ids(_things(box.named, declared, line_fields))


def _ids(things: Things) -> Tuple[str, ...]:
    return tuple(dict.fromkeys(i for ids in things.values() for i in ids))


def _unanswered(named: NamedThings, view: SittingView, things: Things) -> Tuple[str, ...]:
    known = named.toward(view)
    return tuple(i for i in _ids(things) if i not in known)


def _held(view: SittingView, by_code: Collection[str]) -> bool:
    """Whether anything is known of the sitting: evidence, or a field with something in it that is not code's own."""
    return bool(view.evidence) or any(value not in (None, "", (), []) for name, value in view.record.items()
                                      if name not in by_code)


def _owes(declared: Optional[LineRule], record: Mapping[str, Any]) -> bool:
    return declared is not None and declared.owes is not None and record.get(declared.owes[0]) == declared.owes[1]


def _settled(declared: Optional[LineRule], record: Mapping[str, Any]) -> bool:
    return declared is not None and declared.owes is not None and bool(record.get(declared.owes[0])) and not _owes(declared, record)


def owes(box: Box, record: Mapping[str, Any]) -> bool:
    return _owes(box.rule.by_line if box.rule is not None else None, record)


def owes_alone(box: Box, sitting: SittingRecord) -> bool:
    return (sitting.status is SittingStatus.CLOSED and owes(box, sitting.record) and sitting.record.get(RAN_FIELD) == RAN_YES
            and Flag.YES_KEPT_PARTIAL.value not in sitting.envelope.flags)


def settled(box: Box, record: Mapping[str, Any]) -> bool:
    return _settled(box.rule.by_line if box.rule is not None else None, record)


def owed_at_first(box: Box, line: Union[SittingLine, str]) -> Mapping[str, Any]:
    declared = box.rule.by_line if box.rule is not None else None
    return dict([declared.owes]) if declared is not None and declared.owes and isinstance(line, SittingLine) else {}


def missing_things(box: Box, view: SittingView) -> Tuple[str, ...]:
    declared = box.rule.by_line if box.rule is not None else None
    return () if declared is None else _unanswered(box.named, view, _things(box.named, declared, view.line_fields))


@dataclass(frozen=True)
class _Line:
    """The rule over one type's declarations."""

    named: NamedThings
    declared: LineRule
    by_code: Tuple[str, ...] = ()

    def takes(self, line_fields: Mapping[str, Any], evidence: SittingEvidence) -> bool:
        return set(self.named.told(evidence.fields)) <= set(_ids(_things(self.named, self.declared, line_fields)))

    def _unsaid(self, view: SittingView) -> bool:
        """Whether nobody has said how the line ran: its closer says nothing of it, and nothing since has."""
        return (view.closer or view.closed_by) in self.declared.unsaid_by and isinstance(view.line, SittingLine) and not any(
            fields.get(RAN_FIELD) for fields in view.added)

    def judge(self, view: SittingView) -> Verdict:
        things, here = _things(self.named, self.declared, view.line_fields), self.named.here(view)
        answered = {name: [i for i in ids if i in here] for name, ids in things.items()}
        record: Dict[str, Any] = {**{name: None for name in self.named.line_fields if name in view.record}, **answered}
        said, unsaid = view.closer in self.declared.run_by, self._unsaid(view)
        if said:
            record[RAN_FIELD] = RAN_YES
        if said or unsaid or view.record.get(RAN_FIELD) == RAN_YES:
            covered = (any(answered.values()) and not _unanswered(self.named, view, things) if things
                       else self.declared.nameless.worked(view) and (not unsaid or _settled(self.declared, view.record)))
            if covered:
                outcome = Outcome.PARTIAL if _owes(self.declared, view.record) else Outcome.DONE
                if unsaid:
                    return Verdict(outcome, {**record, RAN_FIELD: RAN_YES})     # why the talk stopped stays true
                return Verdict(outcome, {**record, STOPPED_FIELD: None, STOPPED_WORDS_FIELD: None})        # None: cleared
            if not unsaid:
                return Verdict(Outcome.PARTIAL, record, (Flag.YES_KEPT_PARTIAL,))
            if view.record.get(RAN_FIELD) == RAN_YES:           # an answer was taken back since
                record[RAN_FIELD] = None
        return Verdict(Outcome.PARTIAL if _held(view, self.by_code) else Outcome.UNKNOWN, record)

    def advance(self, view: SittingView, verdict: Verdict) -> Optional[str]:
        named = view.report.get(NEXT_LINE_FIELD)
        if named:
            return str(named)                           # one that is no line of the plan moves nothing (`sittings.advance`)
        if not isinstance(view.line, SittingLine) or view.line.line not in view.lines:
            return None
        return next(iter(view.lines[view.lines.index(view.line.line) + 1:]), None)


def with_line_rule(box: Box, declared: LineRule) -> Box:
    """`box` closed by the kernel's rule over its own named things. The record gets the fields its lines name things in
    and the kernel's (`RECORD_FIELDS`), so the type declares neither."""
    rule = _Line(box.named, declared, box.by_code)
    return replace(
        box, ending_field=RAN_FIELD,
        rule=SittingRule(declared.opens_on, judge=rule.judge, advance=rule.advance, takes=rule.takes, by_line=declared),
        record_fields=(*box.record_fields, *(FieldSpec(name, FieldKind.IDS) for name in box.named.line_fields),
                       *RECORD_FIELDS))
