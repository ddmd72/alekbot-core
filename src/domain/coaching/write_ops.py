"""The five ops of the `coaching` tool, each one item in one transaction (COACHING_PLATFORM_RFC §5.3.1, §5.3.2,
§5.3.6, §5.3.7). Pure: stdlib and domain. The write service runs what `prepare` returns through the store's commit.

`prepare(item, ctx)` checks what needs no read (the op's arguments, the attribute or kind, the typed fields, the
reason) and answers either the refusal or a `Prepared`: the documents and counters the commit reads, the `apply` it
runs on them (pure, so a contended transaction may run it again), and the item's re-run keys. `apply` checks what
needs the reads (a list entry that exists, I2 against the value in force, intake's exit row, a span against the
others), then allocates the ids and builds the records, so a refused item uses up no id (the store writes back
every counter `apply` moved); its answer, an `Applied`, rides `CommitWrites.answer`.

- **set** merges the given fields onto the value in force (a null clears one), keeps a non-concluder's standing
  provisional and a weaker standing of the same epoch unapplied (M3), stamps an M3 value with the current epoch, and
  supersedes the same-day value it corrects (I2). `bound_for` changed to a step that opens an epoch
  (`write_rules.epoch_steps`) opens a new one (`EpochRecord`, `opened_by` that step, written by the binding step);
  writing the binding in force again (intake's interim "stay in intake") opens none. A
  `unit_result` is stamped with the unit in force and its attempt. A span (`pauses`) is parsed with the type's break
  kinds, refused when it overlaps another, and closes the day's open sittings `partial` when it starts today, in the
  same transaction.
- **add** writes a new entry of a list attribute under the next entry id of that attribute (`<prefix>-<n>`).
- **observe** writes evidence of a registered kind from the client's words of this turn: the whole turn, or the span a
  `quote` matches (`quote.py`); its source and modality are the run's, checked against the kind's.
- **note** writes a free note on a one-word topic; code reads no note.
- **plan** writes a plan version, counted per plan kind and `for`; `in_force` brings it into force (`programme_plan`
  or `unit_plan` set to it, a code-read value held to I2 like any `set`: a second one by the same step on the same
  client day is refused, plan and all, unless its reason is a correction, which supersedes the first), and a unit plan in force opens its unit (written by `unit_plan`, attempt counted by
  `write_rules.unit_attempt`) and points the pointer at its first line.

A reference (`key`, `cites`, `about`, `derived_from`) that starts with `$` names an earlier item of the call by its
label; any other is kept as written (the other reference forms resolve in P12 and P14). An outline line's declared
fields that do not parse are left out, never refused (§5.3.1: an outline that does not parse is answered as done).

This module holds one concept's shapes and builders, the ops, waiving the one-public-class rule (RFC §4.1).

Public interface:
    Label(record, entry), WriteContext(...), Applied(text, written, refused, label), Prepared(names, apply, exact, loose)
    prepare(item, ctx) -> Prepared | str
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple, Union

from . import coaching_tool_texts as texts
from .breaks import PauseSpan, overlap, parse_span, registered_break_kinds
from .descriptor import TypeDescriptor
from .envelope import FORM_VERSION, Envelope
from .extension.vocabulary import Attribute, FieldSpec, KeyKind, MergeRule
from .ids import entry_id, record_id
from .kernel_vocabulary import KERNEL_VOCABULARY
from .merge import Standing, effective_standing, m3_replaces, merge_fields
from .names import (BOUND_FOR, INTAKE, MAX_EVIDENCE_NOTE, MAX_NOTE_TEXT, MAX_QUOTED_TEXT, NOT_SHOWN, PAUSES,
                    PROVISIONAL, UNIT, UNIT_PLAN, UNIT_RESULT, Actor, EntryStatus, PlanKind, RecordKind)
from .projection import DocName, ProjectionDoc
from .quote import find_quote
from .records import EpochRecord, EvidenceRecord, EvidenceSource, NoteRecord, PlanRecord, ValueRecord
from .run import CoachingRun
from .sittings import close_for_pause
from .store_calls import CommitNames, CommitReads, CommitWrites, PointerMark
from .write_call import LABEL_PREFIX, Op, WriteItem
from .write_rules import (CODE_FIELDS, CODE_WRITTEN, IN_FORCE_BY_PLAN, coerce_fields, cut, epoch_steps, is_code_read,
                          is_correction, line_ids, normalised, placed_beliefs, registered_sets, same_day_record,
                          topic_slug, unit_attempt, unplaced)

_VALUE, _EVIDENCE, _NOTE, _PLAN, _EPOCH = (k.value for k in (RecordKind.VALUE, RecordKind.EVIDENCE, RecordKind.NOTE,
                                                            RecordKind.PLAN, RecordKind.EPOCH))
_TURN, _TURN_QUOTE = "turn", "turn_quote"
UNIT_OPENED_WHY = "the unit plan came into force"
EPOCH_OPENED_WHY = "the programme was bound for {step}, a step that opens an epoch"


@dataclass(frozen=True)
class Label:
    """What an item's `as` label names: its record, and for an `add` the entry it opened."""

    record: str
    entry: str = ""


@dataclass(frozen=True)
class WriteContext:
    """One item's context: the type, the run, the call's step, the client day and the item's instant."""

    descriptor: TypeDescriptor
    run: CoachingRun
    step: str
    day: date
    at: datetime
    labels: Mapping[str, Label] = field(default_factory=dict)


@dataclass(frozen=True)
class Applied:
    text: str
    written: Tuple[str, ...] = ()
    refused: bool = False
    label: Optional[Label] = None


@dataclass(frozen=True)
class Prepared:
    """What the commit runs for one item, and its re-run keys: `exact` (an identical item of the same step, any
    attempt; `prepare` puts the call's step first, since I2 and §5.3.7 tell two steps' calls apart) and `loose`
    (in a later attempt: the same plan or the same observation whatever its wording, the same entry value of an `add`
    whatever its cites, standing and reason; None for `set` and `note`, whose exact key already holds only what the
    RFC keys them on)."""

    names: CommitNames
    apply: Callable[[CommitReads], CommitWrites]
    exact: Tuple[Any, ...]
    loose: Optional[Tuple[Any, ...]] = None


def _refused(reason: str) -> CommitWrites:
    return CommitWrites(answer=Applied(texts.item_refused(reason), refused=True))


def attribute_of(descriptor: TypeDescriptor, name: str) -> Optional[Attribute]:
    return KERNEL_VOCABULARY.attribute(name) or descriptor.vocabulary.attribute(name)


def _env(ctx: WriteContext, id: str, kind: str, why: str, by: str = "", actor: str = "") -> Envelope:
    return Envelope(id=id, kind=kind, form_version=FORM_VERSION, on=ctx.day, at=ctx.at, by=by or ctx.step,
                    actor=actor or ctx.run.actor, why=why, turn=ctx.run.turn)


def _code_env(ctx: WriteContext, id: str, kind: str, by: str, why: str) -> Envelope:
    return _env(ctx, id, kind, why, by=by, actor=Actor.CODE.value)


def _ref(ctx: WriteContext, raw: Any, entry: bool = False) -> Optional[str]:
    """A reference as stored: an earlier item's id by its `$label` (None when no item has that label), or the text."""
    text = str(raw or "").strip()
    if not text.startswith(LABEL_PREFIX):
        return text or None
    label = ctx.labels.get(text[len(LABEL_PREFIX):])
    if label is None:
        return None
    return label.entry if entry and label.entry else label.record


def _refs(ctx: WriteContext, raw: Any) -> Tuple[str, ...]:
    """References as stored: a label resolved to its id; a label no item has is kept as written (an unresolved
    secondary reference is answered as done, §5.3.1)."""
    items = raw if isinstance(raw, list) else ([raw] if raw else [])
    return tuple(_ref(ctx, r) or str(r).strip() for r in items if str(r or "").strip())


def _given(args: Mapping[str, Any], specs: Tuple[FieldSpec, ...]) -> Optional[Dict[str, Any]]:
    fields = args.get("fields")
    if isinstance(fields, dict):
        return dict(fields)
    if "value" in args and len(specs) == 1:
        return {specs[0].name: args["value"]}
    return None


def _typed(ctx: WriteContext, name: str, specs: Tuple[FieldSpec, ...],
           raw: Mapping[str, Any]) -> Union[Dict[str, Any], str]:
    coded = [f for f in raw if f in CODE_FIELDS.get(name, ())]
    if coded:
        return texts.field_by_code(coded[0])
    values, problems = coerce_fields(specs, raw, registered_sets(ctx.descriptor))
    return texts.fields_refused(problems) if problems else values


def _doc_of(attribute: Attribute, key: Optional[str]) -> DocName:
    return DocName(attribute.key, key) if attribute.key_kind is KeyKind.KEYED_OPEN else DocName(attribute.key)


def _key(ctx: WriteContext, attribute: Attribute, raw: Any) -> Tuple[Optional[str], str]:
    """The key a `set` writes, or why it is refused."""
    given = str(raw or "").strip()
    kind = attribute.key_kind
    if kind is KeyKind.SINGLE:
        return (None, "") if not given else (None, texts.takes_no_key(attribute.key))
    if not given:
        return None, texts.key_needed(attribute.key)
    if kind is KeyKind.PARTS:
        return (given, "") if given in attribute.parts else (None, texts.part_unknown(attribute.key, attribute.parts))
    key = _ref(ctx, given, entry=True) if given.startswith(LABEL_PREFIX) else given
    if not key:
        return None, texts.entry_unknown(attribute.key, given)
    if "/" in key:
        return None, texts.key_invalid(key)
    return key, ""


def _spans(ctx: WriteContext, doc: ProjectionDoc, entry: str,
           fields: Mapping[str, Any]) -> Union[PauseSpan, str]:
    """The span `entry` will hold, checked against the type's break kinds and the other spans of `pauses`."""
    kinds = registered_break_kinds(ctx.descriptor.vocabulary)
    span = parse_span(entry, fields, kinds)
    if isinstance(span, str):
        return span
    others = [s for s in (parse_span(v.key or "", v.fields, kinds) for v in doc.values if v.key != entry)
              if isinstance(s, PauseSpan)]
    clash = overlap(span, others)
    return texts.span_overlaps(clash) if clash else span


def _current_epoch(reads: CommitReads) -> Optional[str]:
    opened = reads.counters.get(_EPOCH, 1) - 1
    return record_id(RecordKind.EPOCH, opened) if opened >= 1 else None


# ----------------------------------------------------------------------------- set and add


def _prepare_value(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    args = item.args
    name = str(args.get("attribute") or "").strip()
    attribute = attribute_of(ctx.descriptor, name)
    if attribute is None:
        return texts.attribute_unknown(name)
    adding = item.op is Op.ADD
    if name in CODE_WRITTEN:
        return texts.attribute_by_code(name)
    if name in IN_FORCE_BY_PLAN:
        return texts.attribute_by_plan(name)
    if adding and attribute.key_kind is not KeyKind.LIST:
        return texts.not_a_list(name)
    key: Optional[str] = None
    if not adding:
        key, problem = _key(ctx, attribute, args.get("key"))
        if problem:
            return problem
    specs = attribute.fields_for(key if attribute.key_kind is KeyKind.PARTS else None)
    raw = _given(args, specs)
    if raw is None:
        return texts.FIELDS_MISSING
    values = _typed(ctx, name, specs, raw)
    if isinstance(values, str):
        return values
    standing: Optional[str] = None
    if attribute.merge is MergeRule.STANDING and attribute.standing is not None:
        allowed = attribute.standing.levels + (PROVISIONAL, NOT_SHOWN)
        standing = str(args.get("standing") or PROVISIONAL)
        if standing not in allowed:
            return texts.standing_unknown(name, allowed)
    elif args.get("standing"):
        return texts.standing_unknown(name, ())
    cites = _refs(ctx, args.get("cites"))
    doc_name = _doc_of(attribute, key)
    placed = (placed_beliefs(ctx.descriptor)
              if name == BOUND_FOR and ctx.step == INTAKE and values.get("value") != INTAKE else ())
    belief_docs = {item_: _doc_of(a, item_.key) for item_ in placed
                   if (a := attribute_of(ctx.descriptor, item_.name)) is not None}
    docs = (doc_name,) + tuple(d for d in belief_docs.values() if d != doc_name)
    if name == UNIT_RESULT:
        docs += (DocName(UNIT),)
    counters = (_VALUE, _EPOCH) + ((name,) if adding else ())
    opens_epoch = epoch_steps(ctx.descriptor) if name == BOUND_FOR else ()
    names = CommitNames(docs=docs, counters=counters, open_sittings=name == PAUSES)
    exact = (item.op.value if item.op else "", name, key, normalised(values), standing, cites)
    loose = (Op.ADD.value, name, normalised(values)) if adding else None     # §5.3.1: turn, attribute, value

    def apply(reads: CommitReads) -> CommitWrites:
        doc = reads.doc(doc_name)
        current = None if adding else doc.value(key)
        if attribute.key_kind is KeyKind.LIST and not adding and current is None:
            return _refused(texts.entry_unknown(name, key or ""))
        supersedes: Optional[str] = None
        if not adding and is_code_read(attribute):
            same = same_day_record(doc, key, ctx.step, ctx.day)
            if same is not None:
                if not is_correction(why):
                    return _refused(texts.same_day(ctx.step, name, same))
                supersedes = same
        fields = merge_fields(current.fields if current is not None else {}, values)
        if name == UNIT_RESULT:
            unit = reads.doc(DocName(UNIT)).value()
            if unit is not None:
                fields = {**fields, "unit": unit.fields.get("id"), "attempt": unit.fields.get("attempt")}
        if placed:
            missing = unplaced(placed, lambda it: reads.doc(belief_docs[it]) if it in belief_docs else None,
                               lambda n: attribute_of(ctx.descriptor, n), _current_epoch(reads),
                               doc.anchors.by_step.get(INTAKE))
            if missing:
                return _refused(texts.intake_open(missing))
        # Every refusal comes before the first allocation: a refused item uses up no id (the store writes back the
        # counters `apply` moved, whatever it answers). The new entry's id is read, then taken once the span holds.
        entry = entry_id(attribute.id_prefix, reads.counters[name]) if adding else key
        span: Optional[PauseSpan] = None
        if name == PAUSES:
            checked = _spans(ctx, doc, entry or "", fields)
            if isinstance(checked, str):
                return _refused(checked)
            span = checked
        if adding:
            reads.allocate(name)
        epoch = _current_epoch(reads) if attribute.merge is MergeRule.STANDING else None
        kept = effective_standing(attribute, ctx.step, standing)
        rid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
        status = EntryStatus.OPEN.value if adding else (current.status if current is not None else None)
        record = ValueRecord(envelope=_env(ctx, rid, _VALUE, why), attribute=name, fields=fields, key=entry,
                             standing=kept, status=status, epoch=epoch, supersedes=supersedes, cites=cites)
        records: List[Any] = [record]
        bound = fields.get("value") if name == BOUND_FOR else None
        was = current.fields.get("value") if current is not None else None
        if isinstance(bound, str) and bound in opens_epoch and bound != was:     # one epoch per binding, not per write
            eid = record_id(RecordKind.EPOCH, reads.allocate(_EPOCH))
            records.append(EpochRecord(envelope=_code_env(ctx, eid, _EPOCH, ctx.step,
                                                          EPOCH_OPENED_WHY.format(step=bound)), opened_by=bound))
        closed = close_for_pause(reads.open_sittings, ctx.day, ctx.at) if span and span.start == ctx.day else ()
        what = texts.entry_what(name, entry or "") if adding else texts.set_what(name, key or "")
        text = texts.written_as(what, rid)
        if attribute.merge is MergeRule.STANDING and current is not None and supersedes is None and not m3_replaces(
                attribute, Standing(current.standing, current.epoch, current.envelope.by),
                Standing(kept, epoch, ctx.step)):
            text = texts.not_applied(what, rid, texts.STANDING_WEAKER)
        elif kept != standing:
            text = texts.not_applied(what, rid, texts.STANDING_NOT_PROVISIONAL)
        text += texts.sittings_closed(tuple(s.envelope.id for s in closed))
        return CommitWrites(records=tuple(records), sittings=closed,
                            answer=Applied(text, (rid,), label=Label(rid, (entry or "") if adding else "")))

    return Prepared(names, apply, exact, loose)


# ----------------------------------------------------------------------------- observe and note


def _prepare_observe(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    args = item.args
    kind_id = str(args.get("kind") or "").strip()
    kind = ctx.descriptor.vocabulary.evidence_kind(kind_id) or KERNEL_VOCABULARY.evidence_kind(kind_id)
    if kind is None:
        registered = tuple(e.id for e in ctx.descriptor.vocabulary.evidence_kinds)
        return texts.evidence_kind_unknown(kind_id, registered)
    run = ctx.run
    if not run.turn_text.strip():
        return texts.TURN_TEXT_MISSING
    quote = str(args.get("quote") or "").strip()
    source = _TURN_QUOTE if quote else _TURN
    if source not in kind.sources:
        return texts.source_refused(kind_id, source, kind.sources)
    modality = run.modality.value
    if kind.modalities and modality not in kind.modalities:
        return texts.modality_refused(kind_id, modality, kind.modalities)
    raw = args.get("fields")
    values = _typed(ctx, kind_id, kind.fields, dict(raw) if isinstance(raw, dict) else {})
    if isinstance(values, str):
        return values
    span: Optional[Tuple[int, int]] = None
    words = run.turn_text
    if quote:
        found = find_quote(run.turn_text, quote)
        if isinstance(found, str):
            return found
        span, words = (found.start, found.end), found.text
    about = _refs(ctx, args.get("about"))
    note = cut(str(args.get("note") or "").strip(), MAX_EVIDENCE_NOTE)
    turn_ids = (run.turn.id,) if run.turn is not None else ()
    source_record = EvidenceSource(kind=source, modality=modality, turn_ids=turn_ids, span=span)

    def apply(reads: CommitReads) -> CommitWrites:
        rid = record_id(RecordKind.EVIDENCE, reads.allocate(_EVIDENCE))
        record = EvidenceRecord(envelope=_env(ctx, rid, _EVIDENCE, why), evidence_kind=kind_id, fields=values,
                                source=source_record, asked_text=cut(run.asked_text, MAX_QUOTED_TEXT),
                                answer_text=cut(words, MAX_QUOTED_TEXT), about=about, note=note)
        return CommitWrites(records=(record,), answer=Applied(texts.written_as(kind_id, rid), (rid,),
                                                              label=Label(rid)))

    exact = (Op.OBSERVE.value, kind_id, normalised(values), about, normalised(quote), normalised(note))
    return Prepared(CommitNames(counters=(_EVIDENCE,)), apply, exact, loose=(Op.OBSERVE.value, kind_id, about))


def _prepare_note(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    topic = topic_slug(str(item.args.get("topic") or ""))
    if not topic:
        return texts.TOPIC_MISSING
    text = cut(str(item.args.get("text") or "").strip(), MAX_NOTE_TEXT)
    if not text:
        return texts.TEXT_MISSING
    about = _refs(ctx, item.args.get("about"))

    def apply(reads: CommitReads) -> CommitWrites:
        rid = record_id(RecordKind.NOTE, reads.allocate(_NOTE))
        record = NoteRecord(envelope=_env(ctx, rid, _NOTE, why), topic=topic, text=text, about=about)
        return CommitWrites(records=(record,), answer=Applied(texts.written_as(f"note on {topic}", rid), (rid,),
                                                              label=Label(rid)))

    return Prepared(CommitNames(counters=(_NOTE,)), apply, (Op.NOTE.value, topic, normalised(text)))


# ----------------------------------------------------------------------------- plan


def _outline(ctx: WriteContext, raw: Any) -> Tuple[Dict[str, Any], ...]:
    """The outline's lines, each an object: its declared line fields that parse, and its other fields as given."""
    specs = ctx.descriptor.vocabulary.plan_fields.line_fields
    declared = {s.name for s in specs}
    lines = []
    for line in raw if isinstance(raw, list) else ():
        if not isinstance(line, dict):
            continue
        values, problems = coerce_fields(specs, {k: v for k, v in line.items() if k in declared},
                                         registered_sets(ctx.descriptor))
        if problems:
            values = {k: v for k, v in values.items() if not any(f"'{k}'" in p for p in problems)}
        lines.append({**{k: v for k, v in line.items() if k not in declared}, **values})
    return tuple(lines)


def _prepare_plan(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    args = item.args
    kinds = tuple(k.value for k in PlanKind)
    kind = str(args.get("kind") or "").strip()
    if kind not in kinds:
        return texts.plan_kind_unknown(kinds)
    for_ = str(args.get("for") or "").strip()
    if not for_:
        return texts.FOR_MISSING
    if "/" in for_:
        return texts.key_invalid(for_)
    frames = ctx.descriptor.vocabulary.frame_values
    if kind == PlanKind.PROGRAMME_PLAN.value and frames and for_ not in frames:
        return texts.frame_unknown(frames)
    outline = _outline(ctx, args.get("outline"))
    text = str(args.get("text") or "").strip()
    derived_from = _ref(ctx, args.get("derived_from"))
    cites = _refs(ctx, args.get("cites"))
    in_force = args.get("in_force") is True
    version_counter = f"{kind}:{for_}"
    unit_plan = kind == PlanKind.UNIT_PLAN.value
    docs: Tuple[DocName, ...] = ()
    if in_force:
        docs = (DocName(kind),) + ((DocName(UNIT), DocName(UNIT_RESULT)) if unit_plan else ())
    counters = (_PLAN, version_counter) + ((_VALUE,) if in_force else ())

    def apply(reads: CommitReads) -> CommitWrites:
        supersedes: Optional[str] = None
        if in_force:            # the in-force value is a code-read `set` of the plan's kind: I2 holds for it
            same = same_day_record(reads.doc(DocName(kind)), None, ctx.step, ctx.day)
            if same is not None:
                if not is_correction(why):
                    return _refused(texts.same_day(ctx.step, kind, same))
                supersedes = same
        version = reads.allocate(version_counter)
        pid = record_id(RecordKind.PLAN, reads.allocate(_PLAN))
        records: List[Any] = [PlanRecord(envelope=_env(ctx, pid, _PLAN, why), plan_kind=kind, for_=for_,
                                         version=version, outline=outline, text=text, derived_from=derived_from,
                                         cites=cites)]
        written = [pid]
        pointer: Optional[PointerMark] = None
        tail = ""
        if in_force:
            vid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
            records.append(ValueRecord(envelope=_env(ctx, vid, _VALUE, why), attribute=kind,
                                       fields={"plan": pid, "version": version}, cites=(pid,),
                                       supersedes=supersedes))
            written.append(vid)
            tail = texts.in_force_tail()
            if unit_plan:
                attempt = unit_attempt(reads.doc(DocName(UNIT)).value(), reads.doc(DocName(UNIT_RESULT)).value(),
                                       for_)
                uid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
                records.append(ValueRecord(envelope=_code_env(ctx, uid, _VALUE, UNIT_PLAN, UNIT_OPENED_WHY),
                                           attribute=UNIT, fields={"id": for_, "lineage": for_, "attempt": attempt},
                                           cites=(pid,)))
                written.append(uid)
                lines = line_ids(for_, outline)
                pointer = PointerMark(lines[0] if lines else None)
                tail = texts.in_force_tail(for_, attempt, lines[0] if lines else "")
        answer = Applied(texts.written_as(texts.plan_what(kind, for_, version), pid) + tail, tuple(written),
                         label=Label(pid))
        return CommitWrites(records=tuple(records), pointer=pointer, answer=answer)

    exact = (Op.PLAN.value, kind, for_, normalised(list(outline)), normalised(text), derived_from, in_force)
    return Prepared(CommitNames(docs=docs, counters=counters), apply, exact, loose=(Op.PLAN.value, kind, for_))


_PREPARE = {Op.SET: _prepare_value, Op.ADD: _prepare_value, Op.OBSERVE: _prepare_observe, Op.NOTE: _prepare_note,
            Op.PLAN: _prepare_plan}


def prepare(item: WriteItem, ctx: WriteContext) -> Union[Prepared, str]:
    """The item's commit (module docstring), or why it is refused before any read."""
    if item.problem or item.op is None:
        return item.problem or texts.OP_UNKNOWN
    why = str(item.args.get("why") or "").strip()
    if not why:
        return texts.WHY_MISSING
    prepared = _PREPARE[item.op](item, ctx, why)
    if isinstance(prepared, str):
        return prepared
    return replace(prepared, exact=(ctx.step,) + prepared.exact)     # two steps' identical items are two writes
