"""Extension point 4, `boxes` (COACHING_PLATFORM_RFC §5.5.5; kernel concept §8.4). Pure.

A box is a sitting kind or a contact kind a type declares behind its demands: its texts, whether an open sitting of
it is `held` (it then carries an anchor line naming its text, §5.3.7), its slice, the evidence kinds it may write,
whether it makes sitting records, its `activity` and `presence` flags (an origin it registers may override them),
its closers (what may close its sitting beside the kernel's `day_end` and `pause`, stored as `closed_by`), its record
fields (the "what was done" a close and an amendment write), and its sitting rule and day content:
- `opens_on`: the openers the type's services raise, each with its origin;
- `judge(view)` decides `done` · `partial` · `unknown`, writes "what was done" and may flag it (`Verdict`); it runs at
  every close (the type's closer, the day's end, a pause, whose outcome code keeps `partial`) and at a late report's
  amendment. `done` says that the line was gone through, never that the client has learnt it: what they can do is what
  the evidence and the type's own beliefs say;
- `takes(line_fields, evidence)`: whether a line keeps for itself what was written before its sitting closed; what it
  does not take stays free for a later sitting of the day (`sittings.py`, "Which evidence is a sitting's"). Everything,
  unless the type says otherwise;
- `advance(view, verdict)` names the line to take next: an id of `view.lines`, or None when none is left. When the
  pointer moves at all, and where it may move to, is `sittings.py`'s (its table);
- `compose(facts, plan) -> lines`: the content of the practice rows (the ladder's "smaller" and a span's practice).

**What a line works on** (`named`, of the box that makes sittings). A line may name things by id, as an exercise or an
item of a list; `NamedThings` says which fields hold them, what answers one and which page explains one. From this one
declaration the kernel says of a line what was answered and what still lacks an answer (`strands.py`), closes a sitting
of it (`line_rule.py`), and tells the coach under a message where an id is looked up (`pages`). An answer that names
nothing is kept and counts toward nothing, so the answer to its write says so (`unnamed`); code does not guess what it
was of. Nothing is asked of a type that declares none.

**What a type answers in a ledger of its own** (`NamedThings.own_ledger`): a part of a sitting's plan may name an id the
type vouched for (`sitting_interface.py`, `known`) whose answers are never evidence, since the type keeps them in its own
ledger. With `own_ledger` saying which ids those are, the kernel asks for no answer to them and says of none that it is
lacking; how they went is for the type's own section to say. None: every id is answered by evidence.

**What was planned and not reached** (`NamedThings.open_points`, declared by `OpenPoints`): the things its unit plans name
that no line still ahead takes up and no answer settled are its open points, which `open_points.py` counts and the coach is
shown. None: the kernel looks for none, and nothing is read, stored or shown for them. `rests_on` says, for a programme's
facts, which things a thing uses, every one of them: what a line ahead needs comes first and is not let go. Without it no
thing rests on another. `checks` names the attribute of open keys whose values carry the day a thing is checked on again
(its `due_field`), `check_keys` the keys a thing's own values have there; without it no day settles a point.

**What the record says against "known"** (`NamedThings.known`, declared by `KnownMark`): the values of an attribute of open
keys by which the coach calls a thing known. The answer to a write of one names what went wrong with the thing since it was
last judged (`known_marks.py`). None: nothing is read or said.

**The kernel's rule of a line** (`LineRule`, built into a box by `line_rule.with_line_rule`). When a sitting may end as
done is the same question for every type whose lines name things, so a type declares and the kernel decides: the
openers; the type's closers that themselves say that the line was run to its end; and what counts for a line that names
nothing (`NamelessLine`); and the closers that say nothing of the line at all (`unsaid_by`): the day's end, or a closer of the
type's that only saw the client fall silent. What one of these leaves is no judgement, so the answers alone decide; of a
line that names nothing no answers can tell, so there it waits for somebody's word (`line_rule.py`). A type
with a rule of its own gives `rule` whole instead, and its `by_line` is None.

**What else a line is to have before it is done** (`LineRule.owes`): a record field and the value of it that says it is
still owed, for a type whose sitting has a second part held elsewhere, later. The kernel writes that value on every new
sitting of a plan's line, whoever opens or reports it, and the type's own code writes another one once the part is in. A
text the sitting keeps to be given (`kept_text.py`) is dropped with it: it was to bring that part about. A record without
the field is of before there was one, and owes nothing. The trial owes nothing either.

**What a record keeps that says nothing of the client** (`by_code`): fields the type writes for its own use, `owes`' field
among them. They are no sign that a sitting was held, and the kernel's summary leaves them for the type to say; the pages of
the sittings show the one still owed, since the outcome rests on it, and none of the others.

**What the coach means to do** (`plan`, of the box that makes sittings): with `Planned` declared, an opening through the
box brings the sitting's plan and is refused without one (`sitting_plan.py`). None: no sitting of the box has a plan, and
nothing is asked or shown.

**How a sitting ended** is its outcome and its closer, the kernel's. A type whose record keeps what the closer said of
it names that field `ending_field`, so that a summary does not say one thing twice; the pages of the sittings show it.

**The view** (`SittingView`) is everything the rule sees, built by code, so a rule reads nothing itself: the box, the
origin and the client day; the line the sitting runs with its fields and the ids of its plan's lines, in order; the
evidence that belongs to the sitting; what the closing call reported and what the record holds so far, the report
included; the earlier sittings of the same line that count toward it, and the evidence given in them (`before`; a rule a
type wrote itself is not given it); and who closes it (None: an amendment).

**What is answered toward a line** is one reckoning, `NamedThings.toward`, over such a view: the evidence of the line's
own sittings, this one and the earlier ones that count, whichever version of the plan they ran. An answer given in
another line's sitting, or in none, is not of them. The closing rule and a chat's summary both ask it.
`NEXT_LINE_FIELD` is the one record field the kernel reads: the line the coach names to take next.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Final, FrozenSet, Mapping, Optional, Tuple, Union

from ..day_plan import DayPlan
from ..facts import Facts
from .vocabulary import EvidenceKind, FieldSpec
from ..names import Flag, Outcome
from ..records import SittingLine, SittingRecord
from ..sitting_plan import Planned

Line = Union[SittingLine, str]
NEXT_LINE_FIELD: Final[str] = "next_line"


@dataclass(frozen=True)
class Opener:
    id: str
    origin: str


@dataclass(frozen=True)
class SittingEvidence:
    """One piece of evidence that belongs to a sitting, as its rule sees it: `fields` name what the record named when it was
    written (`EvidenceRecord.line_fields`); `corrected`, when a correction names something else, the fields as they stand now."""

    id: str
    kind: str
    fields: Mapping[str, Any]
    about: Tuple[str, ...]
    at: datetime
    corrected: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class SittingView:
    """What a sitting rule judges (module docstring)."""

    box: str
    origin: str
    performed_on: date
    line: Line                                                  # a SittingLine, or TRIAL_LINE
    line_fields: Mapping[str, Any] = field(default_factory=dict)
    lines: Tuple[str, ...] = ()
    evidence: Tuple[SittingEvidence, ...] = ()
    report: Mapping[str, Any] = field(default_factory=dict)
    record: Mapping[str, Any] = field(default_factory=dict)
    earlier: Tuple[SittingRecord, ...] = ()
    before: Tuple[SittingEvidence, ...] = ()                    # the evidence of `earlier`
    closer: Optional[str] = None
    closed_by: Optional[str] = None                             # of a closed one judged again: who closed it
    added: Tuple[Mapping[str, Any], ...] = ()                   # and what was added to it since, this addition last


@dataclass(frozen=True)
class Verdict:
    """What a rule says of a view: the outcome, "what was done" (merged onto what the record holds) and its flags."""

    outcome: Outcome
    record: Mapping[str, Any] = field(default_factory=dict)
    flags: Tuple[Flag, ...] = ()


def _everything(line_fields: Mapping[str, Any], evidence: SittingEvidence) -> bool:
    return True


def _any_evidence(view: SittingView) -> bool:
    return bool(view.evidence)


@dataclass(frozen=True)
class NamelessLine:
    """What counts for a line that names nothing, the trial included. `things`: what every such line works on unless it
    names others, by the field a line would name them in. With none, `worked` says whether the sitting holds work on the
    line: any evidence of it, unless the type says otherwise."""

    things: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    worked: Callable[[SittingView], bool] = _any_evidence


@dataclass(frozen=True)
class LineRule:
    """What a type declares of the kernel's rule of a line (module docstring); `run_by`: those of the box's closers by
    which the coach says that the line was run, whatever else the closing call says; `unsaid_by`: those of the box's closers and of the kernel's that end a sitting with
    no word of its line; `owes`: the record field, and its value,
    by which a sitting of a line is not done yet though all of it is answered (module docstring)."""

    opens_on: Tuple[Opener, ...]
    run_by: Tuple[str, ...] = ()
    unsaid_by: Tuple[str, ...] = ()
    nameless: NamelessLine = NamelessLine()
    owes: Optional[Tuple[str, str]] = None


@dataclass(frozen=True)
class SittingRule:
    opens_on: Tuple[Opener, ...]
    judge: Callable[[SittingView], Verdict]
    advance: Callable[[SittingView, Verdict], Optional[str]]
    takes: Callable[[Mapping[str, Any], SittingEvidence], bool] = _everything
    by_line: Optional[LineRule] = None                          # what the kernel built it from; None: the type's own


@dataclass(frozen=True)
class Answer:
    """An evidence kind that answers a named thing; `right`: the values of `field` that are a success (empty: none is).
    None: the kind has no rule of success (a score alone, say), so a record shows that the thing was answered and never
    how well."""

    kind: str
    field: str = ""
    right: Optional[Tuple[str, ...]] = None

    def success(self, fields: Mapping[str, Any]) -> Optional[bool]:
        """Whether the record is a success; None when the kind has no rule."""
        return None if self.right is None else fields.get(self.field) in self.right


def listed(value: Any) -> Tuple[str, ...]:
    """The ids of a field, each once: of a list, or the one a text is."""
    return (value,) if isinstance(value, str) and value else tuple(dict.fromkeys(map(str, value or ())))


def _its_own(thing: str) -> Tuple[str, ...]:
    return (thing,)


@dataclass(frozen=True)
class OpenPoints:
    """What a type declares of what was planned and not reached (module docstring)."""

    rests_on: Optional[Callable[[Facts], Mapping[str, Tuple[str, ...]]]] = None
    checks: str = ""
    check_keys: Callable[[str], Tuple[str, ...]] = _its_own


@dataclass(frozen=True)
class KnownMark:
    """How a type's coach calls a thing known (module docstring): the attribute of open keys, those of its `value` that
    say so, and `of(key, fields, facts)`, whether evidence with these fields is of what the key names; `reads`: the
    attributes with one value whose values `facts` holds for it, and no others."""

    attribute: str
    values: Tuple[str, ...]
    of: Callable[[str, Mapping[str, Any], Facts], bool]
    reads: Tuple[str, ...] = ()


@dataclass(frozen=True)
class NamedThings:
    """The things a line names (module docstring): the fields of a plan line, and of a sitting's record, that hold their
    ids; the evidence fields that name one; the kinds that answer one; and the type's pages (or a folder of them) an id
    is looked up in. `open_points`: what was planned and not reached is kept in sight, as it declares. `own_ledger`:
    whether an id is answered in the type's own ledger, never by evidence. `other_names`: the fields of the evidence that
    name something followed by its own id though no line names it, so evidence that fills one of them does say what it is
    of. `known`: how the coach calls one known."""

    line_fields: Tuple[str, ...] = ()
    evidence_fields: Tuple[str, ...] = ()
    answers: Tuple[Answer, ...] = ()
    pages: Tuple[str, ...] = ()
    open_points: Optional[OpenPoints] = None
    own_ledger: Optional[Callable[[str], bool]] = None
    other_names: Tuple[str, ...] = ()
    known: Optional[KnownMark] = None

    def ids(self, fields: Mapping[str, Any]) -> Tuple[str, ...]:
        """The things a line, or a sitting's record, names, each once."""
        return tuple(dict.fromkeys(i for name in self.line_fields for i in listed(fields.get(name))))

    def told(self, evidence: Mapping[str, Any]) -> Tuple[str, ...]:
        """The things the fields of a piece of evidence name."""
        return tuple(str(evidence[name]) for name in self.evidence_fields if evidence.get(name))

    def answered(self, kind: str, evidence: Mapping[str, Any]) -> Tuple[str, ...]:
        """The things a piece of evidence of `kind` answers: those it names, when its kind is one that answers."""
        return self.told(evidence) if any(a.kind == kind for a in self.answers) else ()

    def unnamed(self, kind: EvidenceKind, evidence: Mapping[str, Any]) -> Tuple[str, ...]:
        """The fields in which a piece of evidence of `kind` could say what it is of, when it says so in none of them;
        nothing for one that does, and for a kind that answers nothing."""
        names = tuple(f.name for f in kind.fields if f.name in (*self.evidence_fields, *self.other_names))
        said = not any(a.kind == kind.id for a in self.answers) or any(evidence.get(name) for name in names)
        return () if said else names

    def here(self, view: SittingView) -> FrozenSet[str]:
        """The things answered in the view's own sitting."""
        return frozenset(i for e in view.evidence for i in self.answered(e.kind, e.fields))

    def toward(self, view: SittingView) -> FrozenSet[str]:
        """The things answered toward the view's line (module docstring): in its sitting, and in the earlier ones that
        count. The record of a closed sitting holds only what its evidence answered, so it stands for a piece of
        evidence that can no longer be read."""
        return self.here(view).union((i for e in view.before for i in self.answered(e.kind, e.fields)),
                                     (i for s in view.earlier for i in self.ids(s.record)))

    @property
    def look_up(self) -> str:
        """Where an id is looked up, in a few words: the pages. "" when there are none."""
        return ", ".join(f"client/{page}" for page in self.pages)


def _nothing(facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    return ()


@dataclass(frozen=True)
class Box:
    id: str
    texts: Tuple[str, ...]
    activity: bool
    presence: bool
    held: bool = False
    slice: Tuple[str, ...] = ()
    evidence_kinds: Tuple[str, ...] = ()
    makes_sittings: bool = False
    origins: Tuple[str, ...] = ()
    closers: Tuple[str, ...] = ()
    rule: Optional[SittingRule] = None
    record_fields: Tuple[FieldSpec, ...] = ()
    ending_field: str = ""                      # the record field that says how the sitting ended (module docstring)
    compose: Callable[[Facts, DayPlan], Tuple[str, ...]] = _nothing
    named: NamedThings = NamedThings()
    plan: Optional[Planned] = None
    by_code: Tuple[str, ...] = ()               # record fields that say nothing of the client (module docstring)
