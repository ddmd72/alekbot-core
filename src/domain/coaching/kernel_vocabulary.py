"""The kernel's own vocabulary (COACHING_PLATFORM_RFC §5.2.9, §5.4.5; kernel concept §4.1, §4.6): the kernel declares
its attributes, origins, sources and break kinds with the shapes a type uses (`extension/vocabulary.py`). Pure.

Layers are the concept's four (§4.1); a list attribute is one with an entry id prefix (§5.2.3), merged M2; the
other attributes are merged M1 except `patterns`, a belief merged M3 (provisional · confirmed). The typed fields come
from the RFC and, where it is silent, from the concept's step contracts (§3): goals (§3.3), the unit and its result
(§3.7, §3.8), check progress (§3.9), the last re-plan (§3.10, §3.11), the last return (§3.14, §3.15), a pause span
(§5.2.3), the plan check and its findings (§3.5), availability's daily-message part (§4.1), situations and events
with a date and an outcome (§5.4.3's `date_passed`). Every other attribute is a text attribute with one field `text`
(§5.2.3); a one-enumeration attribute's field is `value` (the tool's `set … value`). A reason is never a field: every
coach write carries `why` in its envelope (I10).

The two kernel break kinds carry d9's values (concept §4.6): `ordinary` keeps a little practice (none when the client
says so) and PP-9's note; `illness_or_loss` keeps no practice and no note. Their reply text ids land with the texts
(P17).

Public interface:
    KERNEL_PAGES, KERNEL_VOCABULARY, KERNEL_BREAK_KIND_SPECS
"""
from __future__ import annotations

from typing import Tuple

from .extension.vocabulary import (Attribute, BreakKind, FieldKind, FieldSpec, KeyKind, Layer, MergeRule,
                                   Origin, StandingScheme, TEXT_FIELD, VALUE_FIELD, Vocabulary)
from .names import (AVAILABILITY, AVAILABILITY_PARTS, BELIEF_ATTRIBUTES, CHECK_PROGRESS, CONFIRMED, CheckProgress,
                    Contact, DailyMessage, EVENTS, FINDING, FindingAnswer, GIVEN_ATTRIBUTES, GOALS_ATTR, GoalOutcome,
                    ILLNESS_OR_LOSS, KERNEL_ORIGINS, LAST_REPLAN, LAST_RETURN, LIST_PREFIXES, ORDINARY, PATTERNS,
                    PAUSES, PLAN_CHECK_ATTR, PROCESS_ATTRIBUTES, PlanCheckStatus, Practice, ReplanMode, SITUATIONS,
                    SOURCE_KINDS, SpanKind, UNDER_CHECK, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, UnitResult)

# The kernel's pages under `client/` (§5.3.3); a folder ends with `/`.
KERNEL_PAGES: Tuple[str, ...] = ("index.md", "now.md", "for-client.md", "about.md", "programme.md", "sittings/",
                                 "plans/", "evidence/", "notes.md")


def _values(enum: type) -> Tuple[str, ...]:
    return tuple(member.value for member in enum)   # type: ignore[attr-defined]


_SPAN_FIELDS: Tuple[FieldSpec, ...] = (
    FieldSpec("start", FieldKind.DATE),
    FieldSpec("resumes_on", FieldKind.DATE),
    FieldSpec("ended_on", FieldKind.DATE),
    FieldSpec("break_kind", FieldKind.ENUM),            # a registered kind: the registry's, not a fixed list
    FieldSpec("practice", FieldKind.ENUM, _values(Practice)),
    FieldSpec("contact", FieldKind.ENUM, _values(Contact)),
    FieldSpec("span_kind", FieldKind.ENUM, _values(SpanKind)),
)
_DATED_OUTCOME: Tuple[FieldSpec, ...] = (TEXT_FIELD, FieldSpec("date", FieldKind.DATE),
                                         FieldSpec("outcome", FieldKind.TEXT))
_KNOWN_FIELDS = {
    GOALS_ATTR: (FieldSpec("what"), FieldSpec("priority"), FieldSpec("success"), FieldSpec("date", FieldKind.DATE),
                 FieldSpec("outcome", FieldKind.ENUM, _values(GoalOutcome))),
    SITUATIONS: _DATED_OUTCOME,
    EVENTS: _DATED_OUTCOME,
    UNIT: (FieldSpec("id"), FieldSpec("lineage"), FieldSpec("attempt", FieldKind.NUMBER),
           FieldSpec("kind", FieldKind.ENUM)),          # a unit kind the type's plan fields declare
    UNIT_RESULT: (FieldSpec("result", FieldKind.ENUM, _values(UnitResult)), FieldSpec("part")),
    CHECK_PROGRESS: (FieldSpec(VALUE_FIELD, FieldKind.ENUM, _values(CheckProgress)),),
    LAST_REPLAN: (FieldSpec("mode", FieldKind.ENUM, _values(ReplanMode)), FieldSpec("triggers", FieldKind.IDS),
                  FieldSpec("changed"), FieldSpec("option")),     # `option`: the plateau's write
    LAST_RETURN: (FieldSpec("entry"), FieldSpec("conclusion"), FieldSpec("exit", FieldKind.ENUM)),   # exit: a step
    PAUSES: _SPAN_FIELDS,
    PLAN_CHECK_ATTR: (FieldSpec("status", FieldKind.ENUM, _values(PlanCheckStatus)),),
    FINDING: (FieldSpec("status", FieldKind.ENUM, _values(FindingAnswer)),),
    UNIT_PLAN_ATTR: (TEXT_FIELD, FieldSpec(UNDER_CHECK, FieldKind.NUMBER)),   # under_check: the plan version
}
_PART_FIELDS = {
    AVAILABILITY: (("daily_message", (FieldSpec(VALUE_FIELD, FieldKind.ENUM, _values(DailyMessage)),)),),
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
    return Attribute(key=key, layer=layer, key_kind=kind, merge=merge, id_prefix=prefix, page=page,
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
                + tuple(_attribute(k, Layer.PROCESS, "programme.md") for k in PROCESS_ATTRIBUTES)),
    sources=SOURCE_KINDS,
    origins=tuple(Origin(o) for o in KERNEL_ORIGINS),
    break_kinds=KERNEL_BREAK_KIND_SPECS,
)
