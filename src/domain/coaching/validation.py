"""Startup validation of a type descriptor (COACHING_PLATFORM_RFC §5.5.10, §5.3.7, §7.5). Pure.

`descriptor_problems` returns every problem it finds, each a line naming the piece; composition refuses to start on
any (the pattern of `load_project_packages`). The checks, in the RFC's order:
- every attribute's page exists (a kernel page or one of the type's views), and the date its values fall due on is a
  date of it;
- every `ends_with` names a known attribute or kind;
- every step's and box's text exists, and every step's skill is in the catalog for the type (or `common`);
- every checklist item names a declared attribute (and a key it has), evidence kind (and, where the kind has the
  field pages are split by, a value of it as its key) or type fact;
- every evidence kind's sources and modalities are registered, and its `sources_by` names one of its enumerated
  fields, values of that field, and for each value one or more of the kind's own sources;
- every set a field draws its values from (`values_from`) is the kernel's or one the type hands in, which takes no name
  of the kernel's;
- every stored kind carries the package id (attributes, evidence kinds, steps, due kinds, cards, milestones, boxes,
  origins, sources, break kinds);
- every card names its file, the runs it is counted in and a sentence of one line;
- every client wait and milestone names known steps, kinds and attributes, and every kernel milestone a type turns off
  or gives a checker input to is one the kernel has;
- the intake-complete fact is a declared type fact;
- every page's extra read is of something declared: an attribute of open keys, an evidence kind with a window of 1 to
  the facts' look-back in days, a part of the pack or one that fits its shape, a ledger; none is read twice;
- every named predicate has a function;
- every box origin (and every opener's) is registered; no box closer is one of the kernel's or named twice;
- a box's named things are declared (fields of a plan line and of the evidence that answers, answers the box takes, pages
  of the type), and what it declares of the kernel's rule of a line (`line_rule.py`) names closers of the box, fields its
  lines name things in, with a thing in each, what a sitting owes by a value of its record that code writes, and no record
  field the rule brings itself; no record field stands twice, and one declared as written by code is a field of it;
- the attributes a rule of values is asked of, and those it reads, are declared and keep one document each;
- open points are declared on a box that makes sittings, whose lines name things and whose answers are declared; the days
  they are checked on stand in an attribute of open keys with a day its values fall due on;
- a box whose sittings open with a plan makes sittings, gives its word for one on one line, and names as opened by code
  origins of its own;
- a pack that is copied names the parts of a copy, each once and with no `/` (a part is a document id); its copy points
  are the kernel's two, and it is chosen by attributes that keep one document each;
- no type name collides with a kernel name in its namespace, so the kernel's two break kinds are never re-declared.
An unknown policy override fails when the registry resolves the switches (`registry.py`).

`services_problems` is the same for the type's I/O half, once composition has built it (§5.5.10: "every type fact the
provider may return is declared"): a fact name the vocabulary does not declare, and a subscribed `after_write` kind
that is no attribute, and a ledger a page reads that the services do not name. The runtime half, a returned name not declared, is `facts.type_facts_problems`.

What a type's assets hold comes in as `TypeAssets`: the names of the system skills the catalog scopes to the type, and
the names of its texts (its resources and box skills).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import FrozenSet, Iterable, List, Optional, Set, Tuple

from .descriptor import TypeDescriptor
from .extension.boxes import Box, listed
from .extension.dues import CardKind
from .extension.services import TypeServices
from .extension.steps import ChecklistItem, ChecklistKind, Held
from .extension.views import OF_NEXT_LINE, PageRead, PageSource
from .extension.vocabulary import VALUE_FIELD, Attribute, EvidenceKind, FieldKind, KeyKind, MergeRule, Vocabulary
from .facts import LOOKBACK_DAYS
from .kernel_vocabulary import KERNEL_PAGES, KERNEL_VOCABULARY
from .line_rule import RECORD_FIELDS
from .names import (COMMON_TEXT, COMPUTED_NAMES, INTAKE, KERNEL_ATTRIBUTES, KERNEL_BREAK_KINDS, KERNEL_DUE_KINDS,
                    KERNEL_MILESTONES, KERNEL_ORIGINS, KERNEL_STEPS, PACK_COPY_AT_FRAME, PACK_COPY_AT_START,
                    PACKAGE_SEPARATOR, PROGRAMME_PLAN, RESERVED_STEPS, SOURCE_KINDS, UNIT_PLAN_ATTR, KernelCloser,
                    Modality, RecordKind)
from .strands import state_reads
from .write_rules import placed_beliefs, registered_sets

_RECORD_KINDS = frozenset(k.value for k in RecordKind)
_MODALITIES = frozenset(m.value for m in Modality)
_KERNEL_CLOSERS = frozenset(c.value for c in KernelCloser)


@dataclass(frozen=True)
class TypeAssets:
    skills: FrozenSet[str] = frozenset()
    texts: FrozenSet[str] = frozenset()


def _attributes(vocabulary: Vocabulary) -> Tuple[Attribute, ...]:
    return KERNEL_VOCABULARY.attributes + vocabulary.attributes


def _key_problem(attribute: Attribute, key: Optional[str]) -> Optional[str]:
    if key is None or attribute.key_kind in (KeyKind.KEYED_OPEN, KeyKind.LIST):
        return None
    if attribute.key_kind is KeyKind.PARTS:
        return None if key in attribute.parts else f"{attribute.key} has no part {key!r}"
    return f"{attribute.key} takes no key ({key!r})"


def _due_problems(a: Attribute) -> List[str]:
    """What an attribute's falling due (`Attribute.due_field`, `due_unless`) names that it cannot be read by."""
    kinds = {f.name: f.kind for f in a.fields}
    asked = [(a.due_field, FieldKind.DATE), (a.due_unless, FieldKind.FLAG)]
    problems = [f"attribute {a.key}: due: {name!r} is no {kind.value} of it" for name, kind in asked
                if name and kinds.get(name) is not kind]
    if (a.due_field and a.key_kind is not KeyKind.KEYED_OPEN) or (a.due_unless and not a.due_field):
        problems.append(f"attribute {a.key}: due: only a value of an open key falls due, on a date of it")
    return problems


def _held_problem(item: ChecklistItem, held: Held, d: TypeDescriptor) -> Optional[str]:
    """A held item is said in words, and what stands in for it is a belief the intake places itself: only that can be
    `not_shown`, and only its own beliefs start anew with it."""
    belief = next((a for a in _attributes(d.vocabulary) if a.key == held.attribute), None)
    placed = belief is not None and belief.merge is MergeRule.STANDING and any(
        (i.name, i.key) == (held.attribute, held.key) for i in placed_beliefs(d))
    if not placed:
        return f"{item.name} is held by {held.attribute!r}, no belief the intake places"
    return None if item.words else f"{item.name} is held and has no words for what it is"


def _checklist_problem(item: ChecklistItem, d: TypeDescriptor) -> Optional[str]:
    v = d.vocabulary
    if item.kind is ChecklistKind.ATTRIBUTE:
        attribute = next((a for a in _attributes(v) if a.key == item.name), None)
        return f"undeclared attribute {item.name!r}" if attribute is None else _key_problem(attribute, item.key)
    if item.kind is ChecklistKind.ENTRIES:
        open_keys = {a.key for a in _attributes(v) if a.key_kind is KeyKind.KEYED_OPEN}
        return None if item.name in open_keys and item.key is None else f"{item.name!r} is no attribute of open keys"
    if item.kind is ChecklistKind.TOLD:
        tellable = {a.key for a in _attributes(v) if a.key_kind in (KeyKind.LIST, KeyKind.SINGLE)}
        if item.name not in tellable or item.key is not None:
            return f"{item.name!r} is no list or single value the client could tell"
        return None if item.words else f"{item.name!r} is to be told and has no words for what it is"
    if item.kind is ChecklistKind.EVIDENCE:
        kind = v.evidence_kind(item.name)
        if kind is None:
            return f"undeclared evidence kind {item.name!r}"
        split = next((f for f in kind.fields if f.name == d.views.page_by), None)
        if item.key is not None and split is not None and split.values and item.key not in split.values:
            return f"{item.name} has no {split.name} {item.key!r}"
        return _held_problem(item, item.held, d) if item.held is not None else None
    return None if any(f.name == item.name for f in v.type_facts) else f"undeclared type fact {item.name!r}"


def _fits(part: str, shapes: Tuple[str, ...]) -> bool:
    """Whether `part` is one the pack declares, or fits a declared shape (`list-<level>`)."""
    patterns = ("[^/<>]+".join(re.escape(piece) for piece in re.split(r"<[^<>]*>", shape)) for shape in shapes)
    return any(re.fullmatch(pattern, part) for pattern in patterns)


def _reads(d: TypeDescriptor) -> Tuple[Tuple[str, Tuple[PageRead, ...]], ...]:
    """What the type's views read beside the facts, by who asks: each page, and the chat's strands."""
    return *((f"page {p.name}", p.reads) for p in d.views.pages), ("state", (
        *state_reads(d), *(r for r in d.views.state.reads if r.source in OF_NEXT_LINE)))


def _named_problems(d: TypeDescriptor) -> List[str]:
    """What a box's named things (`boxes.NamedThings`) and its ending field name that the type does not declare; the
    evidence kinds that answer one are checked with the reads."""
    v, problems = d.vocabulary, []
    for box in d.boxes:
        if box.ending_field and box.ending_field not in {f.name for f in box.record_fields}:
            problems.append(f"box {box.id}: ending field {box.ending_field!r} is no field of its record")
        strange = [name for name in box.named.line_fields if name not in {f.name for f in v.plan_fields.line_fields}]
        problems += [f"box {box.id}: named: {name!r} is no field of a plan line" for name in strange]
        kinds = [v.evidence_kind(a.kind) for a in box.named.answers]
        shown = {f.name for kind in kinds if kind is not None for f in kind.fields}
        problems += [f"box {box.id}: named: {name!r} is no field of an evidence kind that answers"
                     for name in (*box.named.evidence_fields, *box.named.other_names) if name not in shown and None not in kinds]
        for answer in box.named.answers:
            found = v.evidence_kind(answer.kind)
            spec = next((f for f in found.fields if f.name == answer.field), None) if found is not None else None
            if found is not None and answer.kind not in box.evidence_kinds:
                problems.append(f"box {box.id}: named: {answer.kind!r} answers and the box takes no such evidence")
            if found is not None and answer.right and (spec is None or set(answer.right) - set(spec.values)):
                problems.append(f"box {box.id}: named: {answer.field!r} of {answer.kind!r} does not take "
                                f"{', '.join(answer.right)}")
        problems += [f"box {box.id}: named: no page {name!r}" for name in box.named.pages
                     if not any(p.name == name or (name.endswith("/") and p.name.startswith(name)) for p in d.views.pages)]
        problems += _line_rule_problems(box, not strange)
        problems += [f"box {box.id}: by code: {name!r} is no field of its record"
                     for name in box.by_code if name not in {f.name for f in box.record_fields}]
        problems += _open_points_problems(box, v)
        problems += _known_problems(box, v)
        brought = ({*box.named.line_fields, *(f.name for f in RECORD_FIELDS)}
                   if box.rule is not None and box.rule.by_line is not None else set())
        problems += [f"box {box.id}: record field {name!r} is " + ("the line rule's own" if name in brought else
                     "declared twice") for name in _repeated(tuple(f.name for f in box.record_fields))]
    return problems


def _open_points_problems(box: Box, v: Vocabulary) -> Iterable[str]:
    """What a box declares of its open points that the kernel could not count them by."""
    declared = box.named.open_points
    if declared is None:
        return
    if not box.makes_sittings or not box.named.line_fields or not box.named.answers:
        yield (f"box {box.id}: open points: they are of a box that makes sittings, whose lines name things that evidence "
               "answers")
    if declared.checks and not any(a.key == declared.checks and a.key_kind is KeyKind.KEYED_OPEN and a.due_field
                                   for a in v.attributes):
        yield f"box {box.id}: open points: {declared.checks!r} is no attribute of open keys with a day its values fall due on"


def _known_problems(box: Box, v: Vocabulary) -> Iterable[str]:
    """What a box declares of its known things that no write or no evidence could meet."""
    mark = box.named.known
    if mark is None:
        return
    if not box.makes_sittings or not any(a.right is not None for a in box.named.answers):
        yield f"box {box.id}: known: it is of a box that makes sittings, with evidence that has a rule of success"
    if not mark.values or not any(a.key == mark.attribute and a.key_kind is KeyKind.KEYED_OPEN and any(
            f.name == VALUE_FIELD and set(mark.values) <= set(f.values) for f in a.fields) for a in v.attributes):
        yield (f"box {box.id}: known: {mark.attribute!r} is no attribute of open keys whose value takes "
               f"{', '.join(mark.values) or 'nothing'}")
    single = {a.key for a in v.attributes if a.key_kind is KeyKind.SINGLE}
    unread = [name for name in mark.reads if name not in single]
    if unread:
        yield f"box {box.id}: known: it reads {', '.join(unread)}, no attribute with one value"


def _line_rule_problems(box: Box, fields_known: bool) -> Iterable[str]:
    """What a box under the kernel's rule of a line declares that the rule cannot go by; when the fields its lines name
    things in are themselves wrong (not `fields_known`), that is said already, and nothing is held against them."""
    declared = box.rule.by_line if box.rule is not None else None
    if declared is None:
        return
    for closer in declared.run_by:
        if closer not in box.closers:
            yield f"box {box.id}: line rule: {closer!r} is no closer of the box"
    for closer in declared.unsaid_by:
        if closer not in (*box.closers, *_KERNEL_CLOSERS):
            yield f"box {box.id}: line rule: {closer!r} closes no sitting of the box"
    if declared.owes is not None:
        name, value = declared.owes
        if not any(f.name == name and f.kind is FieldKind.ENUM and value in f.values for f in box.record_fields):
            yield f"box {box.id}: line rule: {name!r} is no field of its record that takes {value!r}"
        if name not in box.by_code:
            yield f"box {box.id}: line rule: {name!r}, which it owes, is not declared as written by code"
    for name, ids in declared.nameless.things.items():
        if fields_known and name not in box.named.line_fields:
            yield f"box {box.id}: line rule: {name!r} is no field a line names things in"
        elif not listed(ids):
            yield f"box {box.id}: line rule: a line that names nothing is given no {name!r} to work on"


def _plan_problems(box: Box) -> Iterable[str]:
    """What a box declares of its sittings' plans that no opening could go by."""
    if box.plan is None:
        return
    if not box.makes_sittings or box.rule is None:
        yield f"box {box.id}: plan: a box that makes no sittings plans none"
    if not box.plan.word.strip() or len(box.plan.word.splitlines()) != 1:
        yield f"box {box.id}: plan: the type's word for a sitting is a word or two on one line"
    for origin in box.plan.unplanned:
        if origin not in box.origins:
            yield f"box {box.id}: plan: {origin!r} is no origin of the box"


def _page_read_problem(read: PageRead, d: TypeDescriptor) -> Optional[str]:
    v = d.vocabulary
    asked = read.line_keys is not None or read.plan_keys is not None
    if read.source is PageSource.LINE_VALUES:
        if read.keys is not None or read.line_keys is None or read.plan_keys is not None:
            return f"{read.name!r}: a read of the next line's values says which keys the line makes, and nothing else of keys"
    elif read.keys is not None or (asked and read.source is not PageSource.DUE_VALUES):
        return f"{read.name!r}: the keys of a {'line' if read.plan_keys is None else 'plan'} are for a read of what falls due, and made by the kernel"
    if read.source in (PageSource.EVIDENCE, PageSource.LINE_EVIDENCE):
        if v.evidence_kind(read.name) is None:
            return f"undeclared evidence kind {read.name!r}"
        return None if 0 < read.days <= LOOKBACK_DAYS else f"{read.name!r}: a window of 1 to {LOOKBACK_DAYS} days"
    if read.days:
        return f"{read.name!r}: a window of days is for evidence alone"
    if read.source is PageSource.DUE_VALUES:
        due = any(a.key == read.name and a.due_field for a in _attributes(v))
        return None if due else f"{read.name!r} declares no date its values fall due on"
    if read.source in (PageSource.ATTRIBUTE, PageSource.LINE_VALUES):
        keyed = any(a.key == read.name and a.key_kind is KeyKind.KEYED_OPEN for a in _attributes(v))
        return None if keyed else f"{read.name!r} is no attribute of open keys (the facts hold every other)"
    if read.source is PageSource.PACK_PART:
        return None if _fits(read.name, d.pack.parts) else f"the pack has no part {read.name!r}"
    return None                         # a ledger is the services' (`services_problems`)


def _sources_by_problems(kind: EvidenceKind) -> Iterable[str]:
    by = kind.sources_by
    if by is None:
        return
    values = next((f.values for f in kind.fields if f.name == by.field and f.kind is FieldKind.ENUM), ())
    if not values:
        yield f"sources_by: {by.field!r} is no enumerated field of the kind"
        return
    for value, sources in by.sources:
        if value not in values:
            yield f"sources_by: {by.field} has no value {value!r}"
        if not sources or set(sources) - set(kind.sources):
            yield f"sources_by: {value!r} takes one or more of the kind's sources"


def _kept_line_problems(d: TypeDescriptor) -> Iterable[str]:
    """Of the fields only old lines hold (`PlanFields.kept`): only declared line fields are kept typed."""
    plan = d.vocabulary.plan_fields
    declared = {spec.name for spec in plan.line_fields}
    for strange in sorted(set(plan.kept) - declared):
        yield f"the plan's lines: kept: {strange!r} is no declared line field"


def _value_set_problems(d: TypeDescriptor) -> Iterable[str]:
    """Of the sets fields draw their values from (`FieldSpec.values_from`)."""
    kernel = registered_sets(replace(d, value_sets={}))
    for name in d.value_sets:
        if name in kernel:
            yield f"the set of values {name!r} has the name of a set of the kernel's"
    owners = [*((f"attribute {a.key}", a.fields) for a in d.vocabulary.attributes),
              *((f"attribute {a.key}.{part}", specs) for a in d.vocabulary.attributes for part, specs in a.part_fields),
              *((f"evidence kind {e.id}", e.fields) for e in d.vocabulary.evidence_kinds),
              ("the plan's lines", d.vocabulary.plan_fields.line_fields)]
    for owner, specs in owners:
        for spec in specs:
            if spec.values_from and spec.values_from not in kernel and spec.values_from not in d.value_sets:
                yield f"{owner}: field {spec.name!r} takes its values from {spec.values_from!r}, which is no set handed in"


def _card_problems(card: CardKind) -> Iterable[str]:
    """What the kernel could not tell of a card at a run's start: with no run it is counted in none."""
    if not card.card_file:
        yield "names no card file"
    if not card.runs:
        yield "names no run"
    if not card.fact.strip() or "\n" in card.fact:
        yield "its fact is one line, and not empty"


def _stored_type_names(d: TypeDescriptor) -> Iterable[Tuple[str, str]]:
    v, s = d.vocabulary, d.steps
    yield from (("attribute", a.key) for a in v.attributes)
    yield from (("evidence kind", e.id) for e in v.evidence_kinds)
    yield from (("step", t.id) for t in s.type_steps)
    yield from (("milestone", m.id) for m in s.milestones)
    yield from (("due kind", k.id) for k in d.dues.due_kinds)
    yield from (("card", c.id) for c in d.dues.cards)
    yield from (("box", b.id) for b in d.boxes)
    yield from (("origin", o.id) for o in v.origins)
    yield from (("source", src) for src in v.sources)
    yield from (("break kind", k.id) for k in v.break_kinds)


def _repeated(names: Tuple[str, ...]) -> Tuple[str, ...]:
    return tuple(sorted({name for name in names if names.count(name) > 1}))


_KERNEL_NAMES = {
    "attribute": frozenset(KERNEL_ATTRIBUTES + COMPUTED_NAMES),
    "evidence kind": _RECORD_KINDS,
    "step": frozenset(KERNEL_STEPS + RESERVED_STEPS),
    "due kind": frozenset(KERNEL_DUE_KINDS),
    "origin": frozenset(KERNEL_ORIGINS),
    "source": frozenset(SOURCE_KINDS),
    "break kind": frozenset(KERNEL_BREAK_KINDS),
}


def descriptor_problems(d: TypeDescriptor, assets: TypeAssets) -> Tuple[str, ...]:
    v, s = d.vocabulary, d.steps
    prefix = f"{d.package}{PACKAGE_SEPARATOR}"
    found: List[str] = []
    say = found.append
    attributes = {a.key for a in _attributes(v)}
    evidence = {e.id for e in v.evidence_kinds}
    type_steps = {t.id for t in s.type_steps}
    steps = set(KERNEL_STEPS) | type_steps
    pages = set(KERNEL_PAGES) | {p.name for p in d.views.pages}
    origins = set(KERNEL_ORIGINS) | {o.id for o in v.origins}
    sources = set(SOURCE_KINDS) | set(v.sources)

    for a in v.attributes:
        if a.page not in pages:
            say(f"attribute {a.key}: page {a.page!r} does not exist")
        found.extend(_due_problems(a))
    for kind in d.dues.due_kinds:
        if kind.ends_with not in attributes | evidence | _RECORD_KINDS:
            say(f"due kind {kind.id}: ends_with {kind.ends_with!r} is no known attribute or kind")
    for t in s.type_steps:
        if t.text not in assets.texts:
            say(f"step {t.id}: text {t.text!r} does not exist")
        if t.within is not None and t.within not in KERNEL_STEPS:
            say(f"step {t.id}: within {t.within!r} is no kernel step")
        for attribute in t.concludes:
            if attribute not in attributes:
                say(f"step {t.id}: concludes undeclared attribute {attribute!r}")
    for b in d.boxes:
        for text in b.texts:
            if text not in assets.texts:
                say(f"box {b.id}: text {text!r} does not exist")
        if b.held and not b.texts:
            say(f"box {b.id}: a held box names its text")
        for origin in b.origins + tuple(o.origin for o in (b.rule.opens_on if b.rule else ())):
            if origin not in origins:
                say(f"box {b.id}: origin {origin!r} is not registered")
        for kind_id in b.evidence_kinds:
            if kind_id not in evidence:
                say(f"box {b.id}: undeclared evidence kind {kind_id!r}")
        for closer in sorted(set(b.closers) & _KERNEL_CLOSERS):
            say(f"box {b.id}: closer {closer!r} is the kernel's")
        for closer in _repeated(b.closers):
            say(f"box {b.id}: closer {closer!r} is named twice")
    if d.pack.copy_points and not d.pack.parts:
        say("pack: a pack that is copied names the parts of a copy")
    for point in sorted(set(d.pack.copy_points) - {PACK_COPY_AT_START, PACK_COPY_AT_FRAME}):
        say(f"pack: {point!r} is no copy point")
    for name in d.pack.select_by:       # the commit reads each attribute's one document
        if not any(a.key == name and a.key_kind is not KeyKind.KEYED_OPEN for a in _attributes(v)):
            say(f"pack: select_by {name!r} is no attribute with one document")
    for name in d.fold_sets:
        if not any(a.key == name for a in _attributes(v)):
            say(f"fold_sets: undeclared attribute {name!r}")
    for name in sorted({n for asked, read in d.value_rule.reads.items() for n in (asked, *read)} if d.value_rule else ()):
        if not any(a.key == name and a.key_kind is not KeyKind.KEYED_OPEN for a in _attributes(v)):
            say(f"value_rule: {name!r} is no attribute with one document")
    for part in sorted({p for p in d.pack.parts if "/" in p or not p}):
        say(f"pack: part {part!r} is no document id")
    for name in d.pack.plan_count.values if d.pack.plan_count is not None else ():      # each is read whole, key by key
        if not any(a.key == name and a.key_kind is KeyKind.KEYED_OPEN for a in _attributes(v)):
            say(f"pack: plan_count reads {name!r}, no attribute with a key for each entry")
    for part in _repeated(d.pack.parts):
        say(f"pack: part {part!r} is named twice")
    for use in s.uses:
        if use.step not in steps:
            say(f"step use {use.step!r}: the type runs no such step")
        if use.skill != COMMON_TEXT and use.skill not in assets.skills:
            say(f"step {use.step}: skill {use.skill!r} is not in the catalog for {d.package}")
        if use.exit_write is not None:
            if use.step not in type_steps:
                say(f"step {use.step}: a kernel step's exit write is the kernel's")
            elif use.exit_write.attribute not in attributes:
                say(f"step {use.step}: exit write names undeclared attribute {use.exit_write.attribute!r}")
        for resting in use.rests.sections:
            if resting not in {s.id for s in d.views.sections}:
                say(f"step {use.step}: undeclared section {resting!r} rests")
        for item in use.checklist:
            problem = _checklist_problem(item, d) or (
                f"{item.name} is held, and only the intake holds evidence" if item.held and use.step != INTAKE else None)
            if problem:
                say(f"step {use.step}: checklist: {problem}")
    for card in d.dues.cards:
        for problem in _card_problems(card):
            say(f"card {card.id}: {problem}")
    for name, value in _stored_type_names(d):
        if not value.startswith(prefix):
            say(f"{name} {value!r} does not carry the package id {prefix!r}")
        if value in _KERNEL_NAMES.get(name, frozenset()):
            say(f"{name} {value!r} collides with the kernel's")
    found.extend(_kept_line_problems(d))
    found.extend(_value_set_problems(d))
    for e in v.evidence_kinds:
        for src in e.sources:
            if src not in sources:
                say(f"evidence kind {e.id}: source {src!r} is not registered")
        for modality in e.modalities:
            if modality not in _MODALITIES:
                say(f"evidence kind {e.id}: unknown modality {modality!r}")
        for problem in _sources_by_problems(e):
            say(f"evidence kind {e.id}: {problem}")
    for where, reads in _reads(d):
        for read in reads:
            problem = _page_read_problem(read, d)
            if problem:
                say(f"{where}: reads: {problem}")
            elif read.source in OF_NEXT_LINE and where != "state":
                say(f"{where}: reads: {read.name!r}: what is read of the next line is for a chat's sections alone")
        for name in _repeated(tuple(f"{r.source.value} {r.name}" for r in reads)):
            say(f"{where}: reads: {name!r} is read twice")
    for problem in _named_problems(d):
        say(problem)
    for problem in (p for b in d.boxes for p in _plan_problems(b)):
        say(problem)
    for wait in s.client_waits:
        if wait.step not in steps:
            say(f"client wait: unknown step {wait.step!r}")
        if wait.evidence_kind not in evidence:
            say(f"client wait {wait.step}: unknown evidence kind {wait.evidence_kind!r}")
    for m in s.milestones:
        if m.when not in d.predicates:
            say(f"milestone {m.id}: predicate {m.when!r} has no function")
        if m.checks not in (PROGRAMME_PLAN, UNIT_PLAN_ATTR):
            say(f"milestone {m.id}: checks {m.checks!r}, neither the programme plan nor a unit plan")
        for attribute in m.checker_input:
            if attribute not in attributes:
                say(f"milestone {m.id}: checker input names undeclared attribute {attribute!r}")
    for kernel_milestone in tuple(s.milestones_off) + tuple(s.checker_inputs):
        if kernel_milestone not in KERNEL_MILESTONES:
            say(f"unknown kernel milestone {kernel_milestone!r}")
    for kernel_milestone, inputs in s.checker_inputs.items():
        if kernel_milestone in s.milestones_off:   # a checker input is "for each kernel milestone it keeps" (§5.5.3)
            say(f"milestone {kernel_milestone}: a checker input for a kernel milestone the type turned off")
        for attribute in inputs:
            if attribute not in attributes:
                say(f"milestone {kernel_milestone}: checker input names undeclared attribute {attribute!r}")
    if s.intake_complete is not None and not any(f.name == s.intake_complete for f in v.type_facts):
        say(f"intake-complete fact {s.intake_complete!r} is not a declared type fact")
    duplicated: Set[Tuple[str, str]] = set()
    seen: Set[Tuple[str, str]] = set()
    for pair in _stored_type_names(d):
        (duplicated if pair in seen else seen).add(pair)
    for name, value in sorted(duplicated):
        say(f"{name} {value!r} is declared twice")
    return tuple(found)


def page_ledgers(d: TypeDescriptor) -> Tuple[str, ...]:
    """The type's own ledgers its pages and its chat's strands read, which its services must name."""
    return tuple(sorted({r.name for _, reads in _reads(d) for r in reads if r.source is PageSource.LEDGER}))


def services_problems(d: TypeDescriptor, services: TypeServices) -> Tuple[str, ...]:
    """Why a type's I/O half does not fit its descriptor (module docstring)."""
    facts = {fact.name for fact in d.vocabulary.type_facts}
    attributes = {a.key for a in _attributes(d.vocabulary)}
    return (tuple(f"type fact {name!r} is not declared in the vocabulary" for name in services.fact_names
                  if name not in facts)
            + tuple(f"after_write: {kind!r} is no declared attribute" for kind in services.after_write_kinds
                    if kind not in attributes)
            + tuple(f"a page reads the ledger {name!r}, which the services do not name" for name in page_ledgers(d)
                    if name not in services.ledger_names))
