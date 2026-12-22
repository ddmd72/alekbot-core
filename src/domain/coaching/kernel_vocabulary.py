"""The kernel's own vocabulary (COACHING_PLATFORM_RFC §5.2.9, §5.4.5; kernel concept §4.1, §4.6): the kernel declares
its attributes, origins, sources and break kinds with the shapes a type uses (`extension/vocabulary.py`). Pure.

Layers are the concept's four (§4.1); a list attribute is one with an entry id prefix (§5.2.3), merged M2; the
other attributes are merged M1 except `patterns`, a belief merged M3. Typed fields are declared only where the RFC
names them (a pause span, `plan_check` and `finding`'s `status`, a unit plan's `under_check`, and `engagement`, a
dated one-line judgement, as text). The other attributes' fields and `patterns`' standing levels are not named by the
RFC and wait for the owner's word, so they are declared with no fields here ("Held" in the coaching ENGINEERING.md).

The two kernel break kinds carry d9's values (concept §4.6): `ordinary` keeps a little practice (none when the client
says so) and PP-9's note; `illness_or_loss` keeps no practice and no note. Their reply text ids land with the texts
(P17).

Public interface:
    KERNEL_PAGES, KERNEL_VOCABULARY, KERNEL_BREAK_KIND_SPECS
"""
from __future__ import annotations

from typing import Tuple

from .extension.vocabulary import (Attribute, BreakKind, FieldKind, FieldSpec, KeyKind, Layer, MergeRule,
                                   Origin, StandingScheme, TEXT_FIELD, Vocabulary)
from .names import (AVAILABILITY, AVAILABILITY_PARTS, BELIEF_ATTRIBUTES, Contact, ENGAGEMENT, FINDING,
                    FindingAnswer, GIVEN_ATTRIBUTES, ILLNESS_OR_LOSS, KERNEL_ORIGINS, LIST_PREFIXES, ORDINARY, PATTERNS,
                    PAUSES, PLAN_CHECK_ATTR, PROCESS_ATTRIBUTES, PlanCheckStatus, Practice, SOURCE_KINDS, SpanKind,
                    UNDER_CHECK, UNIT_PLAN_ATTR)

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
_KNOWN_FIELDS = {
    PAUSES: _SPAN_FIELDS,
    PLAN_CHECK_ATTR: (FieldSpec("status", FieldKind.ENUM, _values(PlanCheckStatus)),),
    FINDING: (FieldSpec("status", FieldKind.ENUM, _values(FindingAnswer)),),
    UNIT_PLAN_ATTR: (FieldSpec(UNDER_CHECK, FieldKind.TEXT),),
    ENGAGEMENT: (TEXT_FIELD,),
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
        merge, standing = MergeRule.STANDING, StandingScheme(levels=())
    return Attribute(key=key, layer=layer, key_kind=kind, merge=merge, id_prefix=prefix, page=page,
                     parts=AVAILABILITY_PARTS if key == AVAILABILITY else (), fields=_KNOWN_FIELDS.get(key, ()),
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
