"""The rules a coach write is held to (COACHING_PLATFORM_RFC §5.2.1, §5.2.3, §5.3.1, §5.3.6, §5.3.7). Pure: stdlib and
domain. The write service (`src/services/coaching/write_service.py`) applies them inside each item's transaction.

- **The steps a programme runs** are the kernel's (`KERNEL_STEPS`, never the reserved `restriction`) and the type's
  own; a call names one of them (§5.3.7 item 1). A typed field whose values come from a registered set (`values_from`)
  takes only that set's values: a step id (`bound_for`, `phase`, `last_return.exit`), a frame or setting value, a unit
  kind, a registered break kind, or an id of a set the type hands in (`TypeDescriptor.value_sets`).
- **Typed fields from a tool call.** A model sends JSON, so a date arrives as `yyyy-mm-dd`, a time as `hh:mm[:ss]`, a
  whole number possibly as `2.0`, ids as a list; and any non-text field may arrive as a string (the declaration types a
  field as a string when its owners' kinds disagree, and `value` is always one). `coerce_fields` turns each into its
  declared kind before `field_problems` checks it: a string as a number (`2`, `2.5`; finite only), a whole number
  (`2`, `2.0`), a flag (`true` or `false`, any case), a list of ids (a JSON array, or ids separated by commas), a date,
  a time. A value that does not parse is refused with its field's kind (§5.3.1: an unparsable typed field).
- **Epochs** (§5.2.3, M3): `bound_for` changed to a step of `epoch_steps` (`intake` always, and every step a standing
  scheme names as opening an epoch) opens a new epoch, opened by that step; the same binding written again opens none.
- **What the coach never writes** (§5.3.1): the unit a unit plan opens is code's, and so is the plan check
  (`plan_check`: code writes it pending at a milestone and the checker's task its result, and I7 reads it,
  so a coach write could open or close a check; one form is the coach's, the re-queue after a failure,
  `status=retry`, X11: `check_run.retry_target`); a programme plan comes into force by
  `set programme_plan` naming a saved version or by `plan … in_force`, a unit plan only by the latter (§5.3.6 item 4);
  a span's end day, a unit result's stamped unit and attempt and the version of a plan in force are code's fields.
- **I2.** A second value of a code-read attribute (one with a typed field other than text: code reads no text,
  §5.2.1) by the same step on the same client day is refused, unless it corrects the first: its `why` then starts
  with the word `correction` and it supersedes the first. A `plan` brought into force is not held to it: its version says what
  it replaces (`write_ops`). A list entry is keyed by its entry id. The first `outcome`
  of an entry is no second value of what was noted but the next thing known of it (an event noted in the morning, over in
  the evening), so it needs no such reason and supersedes nothing, as on any later day; an outcome that is there already,
  or another field changed with it, is held to I2. The same of a pause whose client answers in the evening what the entry
  left open: fields it held nothing in, or a contact `unsaid`, are said, and nothing it held is changed. The same of where
  the course stands (`phase`, `bound_for`) once a check's findings were answered (`after_check`): the step that made the
  checked plan mends it, on the same day as a rule, and says anew where the course stands. One such value for each answer:
  the step's next one is held to I2 again.
- **The end of the acquaintance** (§5.3.7 item 6): a plan rests on what `start` and `intake` gathered, and once a step is
  over nothing shows what it left out, so the write that leaves either (`bound_for` to another step) is refused while
  its checklist lacks what `held_at_end` names. An attribute item needs a value: in `start` any in force; in `intake`, whose attribute items are the beliefs it places, one or `not_shown` of this intake (a belief merged by standing counts
  in the current epoch, any other after intake's last exit write). A held
  item of evidence needs its count, or what stands in for it (`held_evidence.py`). An item of `told` needs a value or an entry that
  stands, whenever it was written, so a second intake is held to its own beliefs alone. **Who leaves a step**
  (`ending_steps`): the intake, whichever step moves a course that stands in it; both, `start` where it goes past an
  intake never held; and the start too, an intake that binds a course bound for nothing yet. That the client would rather
  not say is an answer, written there as they gave it, so nobody is held for ever.
- **The re-run keys** (§5.3.1): `normalised` is the value an `add` or a `note` is keyed on across a turn's attempts
  (case and runs of spaces folded).
- **A unit plan in force opens its unit** (§5.3.6 item 6): the plan's `for` is the unit's id, its lineage and attempt are
  `unit_end.py`'s; the outline's lines are numbered `<unit>:l<n>` and the pointer starts on the first.

Public interface:
    CODE_WRITTEN, IN_FORCE_BY_PLAN, CODE_FIELDS
    steps_run(descriptor), epoch_steps(descriptor), registered_sets(descriptor)
    coerce_fields(specs, raw, registered) -> (values, problems)
    kept_fields(specs, raw, registered) -> (values, what was left out)
    within_limits(specs, raw) -> (raw with no text over its field's length, the texts cut: (field, kept, sent))
    is_code_read(attribute), is_correction(why), same_day_record(doc, key, step, day)
    first_outcome(attribute, held, given), completes_pause(attribute, held, given), after_check(attribute, doc, step)
    placed_beliefs(descriptor), is_told(values), ending_steps(step, to, held, ended), held_at_end(descriptor, step)
    unplaced(items, doc_of, attribute_of, epoch, since, held)
    normalised(value), topic_slug(topic), cut(text, limit), line_ids(for_, outline)
"""
from __future__ import annotations

import math
import re
from datetime import date, time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from . import coaching_tool_texts as texts
from ..code_signal import signal_value
from .anchors import Anchor
from .breaks import registered_break_kinds
from .descriptor import TypeDescriptor
from .extension.steps import ChecklistItem, ChecklistKind
from .extension.vocabulary import (FROM_BREAK_KINDS, FROM_FRAMES, FROM_SETTINGS, FROM_STEPS, FROM_UNIT_KINDS,
                                   Attribute, FieldKind, FieldSpec, KeyKind, MergeRule, field_problems)
from .held_evidence import HeldStand
from .id_list import IDS_NAMED, closest, id_list
from .kernel_vocabulary import KERNEL_VOCABULARY
from .names import (BOUND_FOR, INTAKE, KERNEL_STEPS, PAUSES, PHASE, PLAN_CHECK, PLAN_CHECK_ATTR, PROGRAMME_PLAN,
                    PROJECT_CLOSED, START, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, Contact, EntryStatus, GoalOutcome)
from .projection import ProjectionDoc
from .records import ValueRecord

CODE_WRITTEN: Tuple[str, ...] = (UNIT, PLAN_CHECK_ATTR, PROJECT_CLOSED)
IN_FORCE_BY_PLAN: Tuple[str, ...] = (UNIT_PLAN_ATTR,)
CODE_FIELDS: Mapping[str, Tuple[str, ...]] = {PAUSES: ("ended_on",), UNIT_RESULT: ("unit", "attempt"),
                                              PROGRAMME_PLAN: ("version",)}
CORRECTION = "correction"
OUTCOME_FIELD = "outcome"       # of a goal, a situation, an event: how it went
_SPACES = re.compile(r"\s+")
_TOPIC = re.compile(r"[^a-z0-9_-]+")
_FLAGS = {"true": True, "false": False}


def steps_run(descriptor: TypeDescriptor) -> Tuple[str, ...]:
    """Every step a programme of this type may name: the kernel's, then the type's own."""
    return KERNEL_STEPS + tuple(step.id for step in descriptor.steps.type_steps)


def epoch_steps(descriptor: TypeDescriptor) -> Tuple[str, ...]:
    """The steps whose binding opens an epoch: the kernel's `intake` always (an intake opens one), then every other step
    a standing scheme names in `epoch_steps`, the kernel's and the type's, in declaration order. A type's list adds to
    intake, never replaces it."""
    steps: List[str] = [INTAKE]
    for attribute in KERNEL_VOCABULARY.attributes + descriptor.vocabulary.attributes:
        for step in attribute.standing.epoch_steps if attribute.standing is not None else ():
            if step not in steps:
                steps.append(step)
    return tuple(steps)


def registered_sets(descriptor: TypeDescriptor) -> Mapping[str, Tuple[str, ...]]:
    """The value sets a `values_from` field draws from, for this type."""
    vocabulary = descriptor.vocabulary
    return {FROM_STEPS: steps_run(descriptor), FROM_FRAMES: vocabulary.frame_values,
            FROM_SETTINGS: vocabulary.setting_values, FROM_UNIT_KINDS: vocabulary.plan_fields.unit_kinds,
            FROM_BREAK_KINDS: tuple(registered_break_kinds(vocabulary)), **descriptor.value_sets}


def _number(text: str) -> Union[int, float]:
    """A finite number written as text: an int when it is written as one; ValueError otherwise."""
    try:
        return int(text)
    except ValueError:
        number = float(text)
    if not math.isfinite(number):
        raise ValueError(f"not a finite number: {text!r}")
    return number


def _whole(number: Union[int, float]) -> int:
    if isinstance(number, float):
        if not number.is_integer():
            raise ValueError(f"not a whole number: {number!r}")
        return int(number)
    return number


def _parsed(text: str, kind: FieldKind) -> Any:
    """A string sent for a non-text field, as its kind (the declaration types such a field as a string when its owners'
    kinds disagree, and `value` is always one); ValueError for one that does not parse."""
    text = text.strip()
    if kind is FieldKind.DATE:
        return date.fromisoformat(text)
    if kind is FieldKind.TIME:
        return time.fromisoformat(text)
    if kind is FieldKind.NUMBER:
        return _number(text)
    if kind is FieldKind.INTEGER:
        return _whole(_number(text))
    if kind is FieldKind.FLAG:
        if text.casefold() not in _FLAGS:
            raise ValueError(f"not a flag: {text!r}")
        return _FLAGS[text.casefold()]
    if kind is FieldKind.IDS:
        return id_list(text)
    return text


def _coerced(value: Any, spec: FieldSpec) -> Any:
    """`value` as its field's kind; ValueError for one that does not parse as it."""
    if value is None:
        return None
    if isinstance(value, str) and spec.kind not in (FieldKind.TEXT, FieldKind.ENUM):
        return _parsed(value, spec.kind)
    if spec.kind is FieldKind.INTEGER and isinstance(value, float) and value.is_integer():
        return int(value)
    if spec.kind is FieldKind.IDS and isinstance(value, list):
        return tuple(value)
    return value


def coerce_fields(specs: Tuple[FieldSpec, ...], raw: Mapping[str, Any],
                  registered: Mapping[str, Tuple[str, ...]]) -> Tuple[Dict[str, Any], Tuple[str, ...]]:
    """The typed values of `raw`, and every problem: an undeclared field, a value that does not parse as its kind or
    is not of it, a value outside its registered set."""
    by_name = {spec.name: spec for spec in specs}
    values: Dict[str, Any] = {}
    problems: List[str] = []
    for name, value in raw.items():
        spec = by_name.get(name)
        if spec is None:
            values[name] = value          # field_problems names it
            continue
        try:
            values[name] = _coerced(value, spec)
        except ValueError:
            problems.append(f"field '{name}' takes {spec.kind.value}, got {value!r}")
    problems.extend(field_problems(specs, values))      # a value that did not parse is reported once, above
    for name, value in values.items():
        spec = by_name.get(name)
        if spec is None or not spec.values_from or value is None:
            continue
        allowed = registered.get(spec.values_from, ())
        given = value if isinstance(value, tuple) else (value,)
        outside = [v for v in given if v not in allowed]
        if outside:
            some = (f"{', '.join(closest(map(str, outside), allowed))} or another of the {len(allowed)}"
                    if len(allowed) > IDS_NAMED else ", ".join(allowed))
            problems.append(f"field '{name}' takes one of {some or 'nothing yet'}, got "
                            f"{', '.join(map(str, outside))}")
    return values, tuple(problems)


def _is_id(entry: Any) -> bool:
    return isinstance(entry, str) and len(entry.split()) == 1


def kept_fields(specs: Tuple[FieldSpec, ...], raw: Mapping[str, Any],
                registered: Mapping[str, Tuple[str, ...]]) -> Tuple[Dict[str, Any], Tuple[str, ...]]:
    """`coerce_fields` for a write that is never refused for a field (a plan's outline): the fields that hold, and why
    each other one was left out. A list of ids keeps its entries that are ids and names the others, an object or words
    beside an id among them; a refused value is named by its length or its opening, never whole."""
    by_name = {spec.name: spec for spec in specs}
    kept: Dict[str, Any] = {}
    dropped: List[str] = []
    for spec in (by_name[name] for name in raw if name in by_name):
        values, problems = coerce_fields((spec,), {spec.name: raw[spec.name]}, registered)
        entries = values.get(spec.name)
        if spec.kind is FieldKind.IDS and isinstance(entries, tuple) and not all(map(_is_id, entries)):
            dropped.append(texts.ids_dropped(spec.name, [signal_value(str(e)) for e in entries if not _is_id(e)]))
            entries = tuple(filter(_is_id, entries))
            values, problems = coerce_fields((spec,), {spec.name: entries} if entries else {}, registered)
        if problems:
            given = raw[spec.name]
            got = f"{len(given)} characters" if spec.kind is FieldKind.TEXT and isinstance(given, str) \
                else signal_value(str(given))
            dropped.append(f"{problems[0].partition(', got ')[0]}, got {got}")
        else:
            kept.update(values)
    return kept, tuple(dropped)


def _cut_whole(text: str, limit: int, parted: str) -> str:
    """The start of `text` within `limit` characters that breaks nothing: up to its last whole part for one whose parts
    `parted` divides, else, or when the first part alone is longer, up to its last whole word. Only a word longer than
    the limit is cut inside."""
    room = text[:limit + 1]
    parts = room.rpartition(parted)[0].rstrip() if parted else ""
    if parts:
        return parts
    words = room if room[-1].isspace() else re.sub(r"\S+$", "", room)
    return words.rstrip() or text[:limit]


def within_limits(specs: Tuple[FieldSpec, ...],
                  raw: Mapping[str, Any]) -> Tuple[Dict[str, Any], Tuple[Tuple[str, int, int], ...]]:
    """`raw` with each declared text over its field's length cut to it (`_cut_whole`), and which were: the field, the
    characters kept and the characters sent. A plan's text is never lost for being long (§5.3.1)."""
    out, cuts = dict(raw), []
    for spec in specs:
        sent = raw.get(spec.name)
        if spec.kind is FieldKind.TEXT and spec.maximum is not None and isinstance(sent, str) and len(sent) > spec.maximum:
            sent = sent.strip()
            out[spec.name] = kept = sent if len(sent) <= spec.maximum else _cut_whole(sent, int(spec.maximum), spec.parted)
            cuts += [(spec.name, len(kept), len(sent))] if len(kept) < len(sent) else []
    return out, tuple(cuts)


def is_code_read(attribute: Attribute) -> bool:
    """Whether code reads the attribute's values: it declares a typed field other than text (I2)."""
    specs = list(attribute.fields) + [s for _, part in attribute.part_fields for s in part]
    return any(spec.kind is not FieldKind.TEXT for spec in specs)


def is_correction(why: str) -> bool:
    """A same-day correction (I2): its reason starts with the word `correction`."""
    words = re.findall(r"[a-z]+", why.casefold())
    return bool(words) and words[0] == CORRECTION


def same_day_record(doc: ProjectionDoc, key: Optional[str], step: str, day: date) -> Optional[str]:
    """The id of the value `step` already wrote on `day` for `key` of this document (the value in force, or the
    step's anchor on a document of one key), or None."""
    current = doc.value(key)
    if current is not None and current.envelope.by == step and current.envelope.on == day:
        return current.envelope.id
    anchor = doc.anchors.by_step.get(step)
    keys = {v.key for v in doc.values}
    if anchor is not None and anchor.on == day and keys <= {key}:
        return anchor.id
    return None


def first_outcome(attribute: Attribute, held: Mapping[str, Any], given: Mapping[str, Any]) -> bool:
    """Whether `given` brings the first outcome of the list entry that holds `held`, and changes nothing else of it (I2;
    a goal's `open` is no outcome yet)."""
    def said(fields: Mapping[str, Any]) -> bool:
        return fields.get(OUTCOME_FIELD) not in (None, "", GoalOutcome.OPEN.value)

    return (attribute.key_kind is KeyKind.LIST and said(given) and not said(held)
            and all(held.get(name) == value for name, value in given.items() if name != OUTCOME_FIELD))


def completes_pause(attribute: Attribute, held: Mapping[str, Any], given: Mapping[str, Any]) -> bool:
    """Whether `given` only says of the pause that holds `held` what it left open (I2)."""
    changed = [name for name, value in given.items() if held.get(name) != value]
    return (attribute.key == PAUSES and bool(changed)
            and all(held.get(name) in (None, "", Contact.UNSAID.value) and given[name] is not None for name in changed))


def after_check(attribute: Attribute, doc: ProjectionDoc, step: str) -> bool:
    """Whether the step `plan_check` wrote where the course stands after `step` last did: a value of `step`'s is then the
    next thing said of it, no second one (I2)."""
    mine, answers = doc.anchors.by_step.get(step), doc.anchors.by_step.get(PLAN_CHECK)
    return (attribute.key in (PHASE, BOUND_FOR) and mine is not None and answers is not None
            and (answers.on, answers.at) > (mine.on, mine.at))


def placed_beliefs(descriptor: TypeDescriptor) -> Tuple[ChecklistItem, ...]:
    """The beliefs intake places: the attribute items of the type's intake checklist (a keyed attribute's with a
    key)."""
    use = descriptor.steps.use(INTAKE)
    return tuple(item for item in (use.checklist if use else ()) if item.kind is ChecklistKind.ATTRIBUTE)


def is_told(values: Iterable[ValueRecord]) -> bool:
    """Whether the record holds what a `told` item asks for: a value, or an entry that has not ended."""
    return any(v.status in (None, EntryStatus.OPEN.value) for v in values)


def ending_steps(step: str, to: Any, held: Any, ended: bool) -> Tuple[str, ...]:
    """Which steps of the acquaintance end when `step` binds the course for `to` over the value `held` (None: bound for
    nothing yet); `ended`: whether an intake has bound it before (module docstring)."""
    if to == START:
        return ()
    start = step == START or (step == INTAKE and held is None)
    intake = to != INTAKE and (INTAKE in (step, held) or (step == START and not ended))
    return ((START,) if start else ()) + ((INTAKE,) if intake else ())


def held_at_end(descriptor: TypeDescriptor, step: str) -> Tuple[ChecklistItem, ...]:
    """What `step` does not end without (module docstring); () for every step but the first two."""
    use = descriptor.steps.use(step) if step in (START, INTAKE) else None
    return tuple(item for item in (use.checklist if use else ())
                 if item.kind in (ChecklistKind.ATTRIBUTE, ChecklistKind.TOLD) or item.held is not None)


def unplaced(items: Sequence[ChecklistItem], doc_of: Callable[[ChecklistItem], Optional[ProjectionDoc]],
             attribute_of: Callable[[str], Optional[Attribute]], epoch: Optional[str],
             since: Optional[Anchor], held: Iterable[HeldStand] = ()) -> Tuple[str, ...]:
    """The items `held_at_end` names that the record does not hold yet (module docstring), by name, one of evidence by how it
    stands; `since`: the last end of an intake, None in a step whose values count whenever they were written; `held`: how
    the items of evidence stand."""
    missing = []
    stands = {stand.item: stand for stand in held}
    for item in items:
        if item.held is not None:
            missing.extend([] if stands[item].met else [stands[item].words])
            continue
        attribute = attribute_of(item.name)
        doc = doc_of(item)
        if attribute is None or doc is None:
            continue
        if item.kind is ChecklistKind.TOLD:
            missing.extend([] if is_told(doc.values) else [item.name])
            continue
        value = doc.value(item.key)
        name = f"{item.name}:{item.key}" if item.key else item.name
        if value is None:
            missing.append(name)
        elif attribute.merge is MergeRule.STANDING:
            if value.epoch != epoch:
                missing.append(name)
        elif since is not None and (value.envelope.on, value.envelope.at) <= (since.on, since.at):
            missing.append(name)
    return tuple(missing)


def normalised(value: Any) -> Any:
    """`value` folded for a re-run key: text casefolded with runs of spaces collapsed, containers element by element."""
    if isinstance(value, str):
        return _SPACES.sub(" ", value.casefold()).strip()
    if isinstance(value, Mapping):
        return tuple(sorted((str(k), normalised(v)) for k, v in value.items() if v is not None))
    if isinstance(value, (list, tuple)):
        return tuple(normalised(v) for v in value)
    return value


def topic_slug(topic: str) -> str:
    """A note's topic as stored: one word, small letters, digits, `_` and `-`."""
    words = _TOPIC.sub(" ", topic.casefold()).split()
    return words[0] if words else ""


def cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


def line_ids(for_: str, outline: Sequence[Mapping[str, Any]]) -> Tuple[str, ...]:
    """A unit plan's line ids, numbered in outline order: `<unit>:l1`, `<unit>:l2`, ..."""
    return tuple(f"{for_}:l{n}" for n in range(1, len(outline) + 1))


def line_unit(line: str) -> str:
    """The unit a line id of `line_ids` names."""
    return line.rpartition(":l")[0]

