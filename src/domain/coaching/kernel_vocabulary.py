"""The kernel's own vocabulary (COACHING_PLATFORM_RFC §5.2.9, §5.4.5; kernel concept §4.1, §4.6): the kernel declares
its attributes, origins, sources and break kinds with the shapes a type uses (`extension/vocabulary.py`). Pure.

Layers are the concept's four (§4.1); a list attribute is one with an entry id prefix (§5.2.3), merged M2; the
other attributes are merged M1 except `patterns`, a belief merged M3 (provisional · confirmed). `finding` is keyed by
the finding it answers (`keyed: open`, one document per finding), and `plan_check` anchors its latest `pending`
record, the start of a check's cycle (P14). A stored field has the
type the code reading it needs, since no code reads `text` (§5.2.1): the RFC's readers type `bound_for` and `phase`
(a step), `frame` and `setting` (the vocabulary's values), the plan in force (id and version, §5.3.6), the plan
check (its version and failures, X11), availability's parts (weekdays, the day run's start, the daily message, the
limit, §5.4.1, §5.4.6), the agreed one-off moves, events and situations (a date and an outcome, `date_passed`) and the
unit result's code-stamped unit and attempt; where the RFC is silent the concept's step contracts (§3) name the
fields (goals, the unit, check progress, the last re-plan, the last return). Every other attribute is a text
attribute with one field `text` (§5.2.3); a one-value attribute's field is `value` (the tool's `set … value`). A reason
is never a field: every coach write carries `why` in its envelope (I10).

`let_go` holds the open points the coach let go, one entry each with the thing's id (`open_points.py`). It is of the types
that declare open points alone: `TypeDescriptor.attributes` leaves it out for every other.

The two kernel break kinds carry d9's values (concept §4.6): `ordinary` keeps a little practice (none when the client
says so) and PP-9's note; `illness_or_loss` keeps no practice and no note. Their reply text ids land with the texts
(P17).

Public interface:
    KERNEL_PAGES, OPEN_POINTS_PAGE, THING_FIELD, KERNEL_VOCABULARY, KERNEL_BREAK_KIND_SPECS
"""
from __future__ import annotations

from typing import Tuple

from .extension.vocabulary import (Attribute, BreakKind, FieldKind, FieldSpec, KeyKind, Layer, MergeRule,
                                   FROM_BREAK_KINDS, FROM_FRAMES, FROM_SETTINGS, FROM_STEPS, FROM_UNIT_KINDS, Origin,
                                   StandingScheme, TEXT_FIELD, VALUE_FIELD, Vocabulary)
from .names import (AGREED_DATES, AVAILABILITY, AVAILABILITY_PARTS, BELIEF_ATTRIBUTES, BOUND_FOR, CHECK_PROGRESS,
                    CONFIRMED, CheckProgress, Contact, DailyMessage, EVENTS, FINDING, FRAME, FindingAnswer,
                    GIVEN_ATTRIBUTES, GOALS_ATTR, GoalOutcome, ILLNESS_OR_LOSS, KERNEL_ORIGINS, LAST_REPLAN,
                    LAST_RETURN, LET_GO, LIST_PREFIXES, ORDINARY, PATTERNS, PAUSES, PHASE, PLAN_CHECK_ATTR, PROCESS_ATTRIBUTES,
                    PROGRAMME_PLAN, PROJECT_CLOSED, PlanCheckStatus, Practice, ReplanMode, SETTING, SITUATIONS, SOURCE_KINDS,
                    SpanKind, UNCHECKED, UNDER_CHECK, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, UnitResult, WEEKDAYS)

OPEN_POINTS_PAGE = "open-points.md"
# The kernel's pages under `client/` (§5.3.3); a folder ends with `/`.
KERNEL_PAGES: Tuple[str, ...] = ("index.md", "now.md", "for-client.md", "about.md", "programme.md", "sittings/",
                                 "plans/", "evidence/", "notes.md", OPEN_POINTS_PAGE)
THING_FIELD = "thing"           # of `let_go`: the id of the thing


def _values(enum: type) -> Tuple[str, ...]:
    return tuple(member.value for member in enum)   # type: ignore[attr-defined]


_SPAN_FIELDS: Tuple[FieldSpec, ...] = (
    FieldSpec("start", FieldKind.DATE),
    FieldSpec("resumes_on", FieldKind.DATE),
    FieldSpec("ended_on", FieldKind.DATE),
    FieldSpec("break_kind", FieldKind.ENUM, values_from=FROM_BREAK_KINDS),
    FieldSpec("practice", FieldKind.ENUM, _values(Practice)),
    FieldSpec("contact", FieldKind.ENUM, _values(Contact)),
    FieldSpec("span_kind", FieldKind.ENUM, _values(SpanKind)),
)
_DATED_OUTCOME: Tuple[FieldSpec, ...] = (TEXT_FIELD, FieldSpec("date", FieldKind.DATE),
                                         FieldSpec("outcome", FieldKind.TEXT))


def _one(kind: FieldKind, values: Tuple[str, ...] = (), values_from: str = "") -> Tuple[FieldSpec, ...]:
    """A one-value attribute's one field, `value`."""
    return (FieldSpec(VALUE_FIELD, kind, values, values_from),)


_PLAN_IN_FORCE: Tuple[FieldSpec, ...] = (FieldSpec("plan"), FieldSpec("version", FieldKind.INTEGER))   # §5.3.6 item 4
_KNOWN_FIELDS = {
    GOALS_ATTR: (FieldSpec("what"), FieldSpec("priority"), FieldSpec("success"), FieldSpec("date", FieldKind.DATE),
                 FieldSpec("outcome", FieldKind.ENUM, _values(GoalOutcome))),
    SITUATIONS: _DATED_OUTCOME,
    EVENTS: _DATED_OUTCOME,
    AGREED_DATES: (FieldSpec("moved_from", FieldKind.DATE), FieldSpec("moved_to", FieldKind.DATE)),   # a one-off move
    PHASE: _one(FieldKind.ENUM, values_from=FROM_STEPS),         # the step at its exit (concept §1, §3)
    BOUND_FOR: _one(FieldKind.ENUM, values_from=FROM_STEPS),     # the next step (§5.3.7 item 3, §5.4.3)
    FRAME: _one(FieldKind.ENUM, values_from=FROM_FRAMES),
    SETTING: _one(FieldKind.ENUM, values_from=FROM_SETTINGS),
    PROGRAMME_PLAN: _PLAN_IN_FORCE,
    # under_check: the programme plan's version; unchecked: the unit plan's own check failed (§5.3.6 item 5).
    UNIT_PLAN_ATTR: _PLAN_IN_FORCE + (FieldSpec(UNDER_CHECK, FieldKind.INTEGER), FieldSpec(UNCHECKED, FieldKind.FLAG)),
    UNIT: (FieldSpec("id"), FieldSpec("lineage"), FieldSpec("attempt", FieldKind.INTEGER),
           FieldSpec("kind", FieldKind.ENUM, values_from=FROM_UNIT_KINDS)),
    # `unit` and `attempt` are stamped by code: the lineage's failure count reads them (§5.4.3, concept §3.8).
    UNIT_RESULT: (FieldSpec("result", FieldKind.ENUM, _values(UnitResult)), FieldSpec("part"), FieldSpec("unit"),
                  FieldSpec("attempt", FieldKind.INTEGER)),
    CHECK_PROGRESS: _one(FieldKind.ENUM, _values(CheckProgress)),
    LAST_REPLAN: (FieldSpec("mode", FieldKind.ENUM, _values(ReplanMode)), FieldSpec("triggers", FieldKind.IDS),
                  FieldSpec("changed"), FieldSpec("option")),     # `option`: the plateau's write
    LAST_RETURN: (FieldSpec("entry"), FieldSpec("conclusion"),
                  FieldSpec("exit", FieldKind.ENUM, values_from=FROM_STEPS)),   # P11 checks the exit is a step
    PAUSES: _SPAN_FIELDS,
    # the plan and version under check (versions count per plan), the milestone it is checked at (the plan kind it
    # gates follows from it, §5.3.6; P14), the other milestones that held at the save, when any (a type's milestone
    # fires once it begins to hold; the checker reads every one's inputs) and the checker's failures in a row (X11)
    PLAN_CHECK_ATTR: (FieldSpec("status", FieldKind.ENUM, _values(PlanCheckStatus)), FieldSpec("plan"),
                      FieldSpec("version", FieldKind.INTEGER), FieldSpec("milestone"), FieldSpec("held", FieldKind.IDS),
                      FieldSpec("failures", FieldKind.INTEGER)),
    FINDING: (FieldSpec("status", FieldKind.ENUM, _values(FindingAnswer)),),
    LET_GO: (FieldSpec(THING_FIELD),),
    # the close of the host's project and its opening again, written at the opening (`project_closing.py`)
    PROJECT_CLOSED: (FieldSpec("closed_on", FieldKind.DATE), FieldSpec("outcome"), FieldSpec("opened_on", FieldKind.DATE)),
}
# The latest pending check is the start of a check's cycle (`plan_check.py`): a later status write keeps it findable.
_ANCHOR_VALUES = {PLAN_CHECK_ATTR: (("status", PlanCheckStatus.PENDING.value),)}
_PART_FIELDS = {
    AVAILABILITY: (
        ("sittings", (FieldSpec(VALUE_FIELD, FieldKind.IDS, WEEKDAYS),)),    # the agreed weekdays (§5.4.6)
        ("window", _one(FieldKind.TIME)),                                    # the day run's start (§5.4.1)
        ("daily_message", _one(FieldKind.ENUM, _values(DailyMessage))),
        ("limit", _one(FieldKind.INTEGER)),                                  # unprompted messages a day (§5.4.1 step 4)
    ),
}


def _attribute(key: str, layer: Layer, page: str) -> Attribute:
    prefix = LIST_PREFIXES.get(key, "")
    if prefix:
        kind, merge = KeyKind.LIST, MergeRule.ACCUMULATE
    elif key == AVAILABILITY:
        kind, merge = KeyKind.PARTS, MergeRule.REPLACE
    else:
        kind, merge = KeyKind.SINGLE, MergeRule.REPLACE
    standing = None
    if key == PATTERNS:
        merge, standing = MergeRule.STANDING, StandingScheme(levels=(CONFIRMED,))
    if key == FINDING:              # one answer per finding, keyed by its id (`set attribute=finding key=find-2`, §5.3.6)
        kind = KeyKind.KEYED_OPEN
    return Attribute(key=key, layer=layer, key_kind=kind, merge=merge, id_prefix=prefix, page=page,
                     anchor_values=_ANCHOR_VALUES.get(key, ()),
                     parts=AVAILABILITY_PARTS if key == AVAILABILITY else (),
                     fields=_KNOWN_FIELDS.get(key, (TEXT_FIELD,)), part_fields=_PART_FIELDS.get(key, ()),
                     standing=standing)


KERNEL_BREAK_KIND_SPECS: Tuple[BreakKind, ...] = (
    BreakKind(ORDINARY, practice=Practice.A_LITTLE, practice_may_change=True, open_note=True),
    BreakKind(ILLNESS_OR_LOSS, practice=Practice.NONE, practice_may_change=False, open_note=False),
)

KERNEL_VOCABULARY = Vocabulary(
    attributes=(tuple(_attribute(k, Layer.BELIEF, "now.md") for k in BELIEF_ATTRIBUTES)
                + tuple(_attribute(k, Layer.GIVEN, "about.md") for k in GIVEN_ATTRIBUTES)
                + tuple(_attribute(k, Layer.PROCESS, OPEN_POINTS_PAGE if k == LET_GO else "programme.md")
                        for k in PROCESS_ATTRIBUTES)),
    sources=SOURCE_KINDS,
    origins=tuple(Origin(o) for o in KERNEL_ORIGINS),
    break_kinds=KERNEL_BREAK_KIND_SPECS,
)
