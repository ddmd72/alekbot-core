"""The five ops of the `coaching` tool, and the fold's own (`amend`), each one item in one transaction (COACHING_PLATFORM_RFC §5.3.1, §5.3.2,
§5.3.6, §5.3.7). Pure: stdlib and domain. The write service runs what `prepare` returns through the store's commit.

`prepare(item, ctx)` checks what needs no read (the op's arguments, the attribute or kind, the typed fields, the
reason) and answers either the refusal, with every reason found and the words or fields that are taken, or a `Prepared`: the documents and counters the commit reads, the `apply` it
runs on them (pure, so a contended transaction may run it again), and the item's re-run keys. `apply` checks what
needs the reads (a list entry that exists, I2 against the value in force, intake's exit row, a span against the
others), then allocates the ids and builds the records, so a refused item uses up no id (the store writes back
every counter `apply` moved); its answer, an `Applied`, rides `CommitWrites.answer`.

- **set** merges the given fields onto the value in force (a null clears one; the day a value was due on, once it has
  come, is settled by a value that calls the thing known, `merge.day_answered`; the answer says so, or that it stays due),
  keeps a non-concluder's standing provisional (but for `not_shown` from a step that opens the epoch, which may come with no field) and a weaker
  standing of the same epoch unapplied (M3), stamps an M3 value with the current epoch, and
  supersedes the same-day value it corrects (I2; the first `outcome` of a list entry corrects nothing,
  `write_rules.first_outcome`). `bound_for` changed to a step that opens an epoch
  (`write_rules.epoch_steps`) opens a new one (`EpochRecord`, `opened_by` that step, written by the binding step);
  writing the binding in force again (intake's interim "stay in intake") opens none. A
  `unit_result` is stamped with the unit in force and its attempt, names the failing or unscored part, and its answer
  states what the lineage rule sends the unit to (`unit_end.py`). A span (`pauses`) is parsed with the type's break
  kinds, refused when it overlaps another, and closes the day's open sittings when it starts today, in the same
  transaction: each judged by its box's rule over what it holds, so nothing recorded is lost, its outcome `partial`
  and the pointer where it stood (`sittings.close_for_pause`, over the reads of `PreRead.sittings`).
- **A value only the type can judge** (`TypeDescriptor.value_rule`): refused with the type's reason, over the fields as they
  would be stored and what the rule reads in the same transaction. The level a programme plan is `for` is judged as `frame`.
- **An entry's end:** `set` on a list entry with the field `status` `ended` closes it (an agreed move or an event is
  cancelled the same way); an entry already closed, a pause (it ends by its first active day) and any other status are
  refused. A `last_replan` marks the open re-plan triggers its field `triggers` names `taken`, in the same
  transaction (code's records, by the engine); a trigger there is no entry of refuses the write.
- **add** writes a new entry of a list attribute under the next entry id of that attribute (`<prefix>-<n>`).
- **observe** writes evidence of a registered kind from the client's own words, which the run holds and the coach only
  points at. Where they are taken from, checked against what the kind takes (`evidence_sources.py`):

  | The run has | `quote` | Source, and what is stored |
  |---|---|---|
  | a file (`file_text`) | given | `file_quote`: the span it matches in the file (`quote.py`), the file's id |
  | a file | code's own write names the place (`span`) | `file_quote`: that span, also where its words stand twice |
  | a file | left out | refused: the file is not the client's turn, and never stored whole |
  | no file, the turn's words | given | `turn_quote`: the span it matches in the turn, the turn, its modality |
  | no file, the turn's words | left out | `turn`: the turn's words whole, the turn, its modality |
  | neither | | refused |

  A `file_quote` already in the record with the same file, kind, fields and words is not written again, whatever turn
  or run reads the file now (`PreRead.filed`; `Prepared.already`). So it is with an observation of the run's own turn when
  the run speaks for an earlier message (`CoachingRun.as_of`), looked for once more in the commit itself, since two
  processes may apply one stored fold at the same time. A kind with a
  `pack_version` gets it from the pack copy in force (`pack_copies.py`); the coach's own is refused.
- **amend** corrects a piece of evidence and is a role agent's alone (the fold's, §5.7): refused from the coach, whose tool
  does not offer it. `into` gives the records that take its place, each the fields that change over the old ones (a null
  clears one) and maybe a note; several split one record. `withdraw` writes one that says it does not count. All of them
  are written in one commit, `supersedes` the old one, and keep its day, instant, step, turn, words and source, so the
  record stays where it was in its sitting; the actor and the reason are the correction's. What the first record of a chain
  named is kept (`EvidenceRecord.named_at_first`): a plan line is counted by that. Only a record nothing supersedes is
  corrected: the same correction again is already on record, and another one is refused with what stands instead, so of
  two at the same time the first one stands. To undo a correction is to correct what it wrote.
- **note** writes a free note on a one-word topic; code reads no note.
- **plan** writes a plan version, counted per plan kind and `for`, whole: an entry of its outline that points at a line of the
  version in `derived_from` is that line, with what is changed of it (`outline.py`), and with such entries the base's prose and
  cites are taken over. Such a write has a re-run key of its own, with its base, since a later attempt may change a line of the
  plan an earlier one wrote; with no base named only the identical write is a repeat. At the milestones that hold
  (`plan_check.milestones_at_save`) it writes `plan_check` pending for that version in the same transaction (code's
  record, by the call's step, naming the first milestone and the others that held). `in_force` brings it into
  force (`programme_plan` or `unit_plan` set to it; I2 does not hold it: a second one by the same step on the same client
  day supersedes the first when both are for the same `for`, and no word is asked for it); a unit plan in force opens its unit (written by `unit_plan`, attempt counted by `unit_end.opened_attempt`)
  and points the pointer at its first line.
- **Coming into force** (`set programme_plan` naming a saved version, or `plan … in_force`) is held to I7 by the check
  that gates the version (`plan_check.gate_of`, `in_force_problem`): a held version is kept, not in force, and the
  answer says why (a plan saved, a `set` answered as kept, not applied). While the frame in force has no programme
  plan of its own in force (`CheckLog.frame_check`), a unit plan outside any check comes into force marked
  `under_check` (no second unit until the check binds); a programme plan of that frame coming into force writes the
  unit plan in force again without the mark, and a `replan_trigger` too when it is neither the checked version nor
  derived from it (§5.3.6 item 5; code's records, by the engine, so they are no value of the call's step).
  A unit plan whose check failed comes into force marked `unchecked` (`plan_check.failed_gate`).
  In the plan run (`CoachingRun.planning`, §5.4.8) a unit plan sent with `in_force` is refused whole while the client has
  a sitting open, read in the same transaction: its lines are the ones the sitting runs on.
- **set bound_for** in the plan run is refused when another turn wrote it after the run started: what the client's talk
  settled meanwhile stands, and a review it asked for is made by the next try. By the step `unit_plan` it is refused
  there while the client has a sitting open, as the plan it belongs to is: moved on alone, the plan would be due no more.
- **set finding** answers one finding of an open plan check, keyed by its id; a key that names none is refused. The
  last answer, with none accepted, ends the `unchecked` mark of the unit plan in force past that check.
- **set plan_check** has one form, `status=retry` (X11): it writes `retry` for the check `check_run.retry_target`
  names, a failed one or one whose run was lost, and the write service queues it again.
- **add let_go** (or a `set` of one's thing), of a type that declares open points: refused for a thing no unit plan names,
  and for one a line ahead works on or needs (`open_points.letting_go_problem`, over `PreRead.letting`).
- **set unit_result** that cites none of a gate window's evidence is kept and flagged `uncited_conclusion` (§5.3.1,
  §5.3.3), the windows read by the write service (`PreRead.windows`).

What a commit cannot read (a query, a plan record, the histories of `plan_check` and of the values in force, the
findings, the type milestones' predicates over the projection) the write service reads before it and hands in as
`PreRead`; when the plan check in force, or a plan in force, is no longer what that read saw, a plan or a `set
programme_plan` answers `stale` and the service reads and commits it again (`CHECK_CHANGED` once its bound is spent). A reference (`key`, `cites`, `about`, `derived_from`) that
starts with `$` names an earlier item of the call by its label; a name the service resolved (`references.py`:
`attribute:key`, `sitting:today`, the plan lines `u2`, `u2:l3`) is stored as the name and its record; any other is
kept as written. What of an outline does not hold (a line that is no object, a declared field of the wrong kind, an entry
of a list of ids that is no id) is left out, and a text over its length is cut, never refused (§5.3.1: an outline that does
not parse is answered as done), and the answer names each line, field and reason (`outline.read_outline`); so does it name a `derived_from`
whose label no item has or whose id no saved plan has (kept as written), and an `in_force` that is no flag. A note, a
remark on evidence and the client's words are kept to their maximum, and the answer says how much of how much.

This module holds one concept's shapes and builders, the ops, waiving the one-public-class rule (RFC §4.1).

Public interface:
    Label(record, entry, attribute), PreRead(...), WriteContext(...), Applied(text, written, refused, label, stale)
    Prepared(names, apply, exact, loose)
    prepare(item, ctx) -> Prepared | str
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import AbstractSet, Any, Callable, Dict, Final, Iterable, List, Mapping, Optional, Tuple, Union

from . import coaching_tool_texts as texts
from . import check_run, known_marks, unit_end
from ..code_signal import signal_value
from .breaks import SPAN_FORM, SPAN_NEEDS, PauseSpan, overlap, parse_span, registered_break_kinds
from .evidence_sources import modality_taken, source_taken, sources_for
from .extension.boxes import Box
from .extension.pack import PackRecords
from .extension.steps import ChecklistKind
from .held_evidence import HeldRead, held_stands
from .descriptor import TypeDescriptor
from .envelope import FORM_VERSION, ROLE_AGENT_PREFIX, Envelope
from .extension.vocabulary import VALUE_FIELD, Attribute, EvidenceKind, FieldSpec, KeyKind, MergeRule
from .id_list import closest
from .facts import Facts
from .ids import entry_id, record_id
from .kernel_vocabulary import KERNEL_VOCABULARY, THING_FIELD
from .merge import Standing, day_answered, effective_standing, m3_replaces, merge_fields
from .names import (BOUND_FOR, ENGINE, FILE_QUOTE, FINDING, FRAME, INTAKE, LAST_REPLAN, LIST_PREFIXES,
                    LET_GO, MAX_EVIDENCE_NOTE, MAX_NOTE_TEXT, MAX_QUOTED_TEXT, NOT_SHOWN, PACK_VERSION, PAUSES, PLAN_CHECK_ATTR,
                    PROGRAMME_PLAN, PROVISIONAL, REPLAN_TRIGGER, TURN, TURN_QUOTE, UNCHECKED, UNDER_CHECK, UNIT,
                    UNIT_PLAN, UNIT_PLAN_ATTR, UNIT_RESULT, Actor, EntryStatus, Flag, KernelCloser, PlanCheckStatus,
                    PlanKind, RecordKind)
from .open_points import LetGoRead, letting_go_problem
from .outline import base_problem, first_plan, newer_version, points, read_outline, unknown_lines
from .pack_copies import copy_point, names_version, version_in_force, with_copy
from .plan_run_texts import PLAN_SITTING_OPEN
from .plan_check import (CheckLog, Triggers, failed_gate, frame_in_force, gate_of, in_force_problem, mark_end,
                         milestones_at_save, programme_of, second_unit_problem)
from .projection import DocName, ProjectionDoc
from .quote import find_quote, quote_at
from .records import (EpochRecord, EvidenceRecord, EvidenceSource, NoteRecord, PackCopy, PlanFinding, PlanRecord,
                      SittingRecord, ValueRecord)
from .references import RESOLVED, cited_ids, resolved
from .run import CoachingRun
from .sittings import Act, SittingRead, close_for_pause
from .store_calls import CommitNames, CommitReads, CommitWrites, PointerMark
from .write_call import LABEL_PREFIX, Op, WriteItem
from .write_rules import (CODE_FIELDS, CODE_WRITTEN, IN_FORCE_BY_PLAN, after_check, coerce_fields, completes_pause, cut,
                          ending_steps, epoch_steps, first_outcome, held_at_end, is_code_read, is_correction,
                          line_ids, normalised, registered_sets, same_day_record, topic_slug, unplaced)

_VALUE, _EVIDENCE, _NOTE, _PLAN, _EPOCH = (k.value for k in (RecordKind.VALUE, RecordKind.EVIDENCE, RecordKind.NOTE,
                                                            RecordKind.PLAN, RecordKind.EPOCH))
_TRIGGER_PREFIX = LIST_PREFIXES[REPLAN_TRIGGER]
UNIT_OPENED_WHY = "the unit plan came into force"
CHECK_PENDING_WHY = "the plan was saved at the milestone {milestone}, so its plan check is pending"
MARK_ENDED_WHY = "the programme plan came into force, so the unit plan in force no longer runs under its check"
REPLAN_WHY = "the programme plan that came into force is not the version the unit was planned under"
UNCHECKED_ENDED_WHY = "every finding of the unit plan's check is answered and none was accepted"
TAKEN_WHY = "the re-plan took this trigger up"
_NAMES_NEAR: Final[int] = 5       # of the attributes declared, those a refusal of an unknown one names
PLACE: Final[str] = "span"         # the argument by which code's own write of a file's words names their place
EPOCH_OPENED_WHY = "the programme was bound for {step}, a step that opens an epoch"


@dataclass(frozen=True)
class Label:
    """What an item's `as` label names: its record, for an `add` the entry it opened, and the attribute of a value."""

    record: str
    entry: str = ""
    attribute: str = ""


@dataclass(frozen=True)
class PreRead:
    """What the write service read for one item before its commit (module docstring): the history of `plan_check`
    (`checks`; `check_id` is the projection's value it was read with, which the commit compares again) and the
    findings of the checks the item may meet; the type milestones whose `when` held on the projection and the kernel
    milestones' triggers; the saved plan a `set programme_plan` names; each reference name resolved to its stored
    form; the gate windows of the unit attempt in force, each a path and the ids it shows; the log of `unit_result`,
    oldest first (`results`), with the unit attempts of the lineage in force (`attempts`); the log of `unit`, oldest
    first, for a unit plan to bring into force (`units`); the pack copies, oldest first, for an evidence kind that names
    a pack version (`copies`); the run's day's evidence of the kind a file's quote, or an earlier message's, is written as, corrected since or not (`filed`); the record a correction is of (`amended`); and what the day's open sittings are judged over, by key, for a pause that starts today
    (`sittings`); what letting a point go is judged by (`letting`); what the type counts a programme plan over, None when
    it was not read (`counted`); what a thing called known is held against, None when it was not read (`against`); and the
    list entries, `<attribute>:<key>`, that a saved version of the plan being written cites and that are ended (`ended`);
    and what the evidence the intake is held by is counted over (`held`)."""

    findings: Tuple[PlanFinding, ...] = ()
    check_id: Optional[str] = None
    checks: Optional[CheckLog] = None
    holding: Tuple[str, ...] = ()
    triggers: Triggers = Triggers()
    plan: Optional[PlanRecord] = None
    refs: Mapping[str, str] = field(default_factory=dict)
    windows: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()
    results: Tuple[ValueRecord, ...] = ()
    attempts: Tuple[unit_end.UnitAttemptId, ...] = ()
    units: Tuple[ValueRecord, ...] = ()
    copies: Tuple[PackCopy, ...] = ()
    filed: Tuple[EvidenceRecord, ...] = ()
    amended: Optional[EvidenceRecord] = None
    sittings: Mapping[str, SittingRead] = field(default_factory=dict)
    letting: LetGoRead = LetGoRead()
    counted: Optional[Tuple[Facts, PackRecords]] = None
    against: Optional[known_marks.Against] = None
    ended: AbstractSet[str] = frozenset()
    held: HeldRead = HeldRead()


@dataclass(frozen=True)
class WriteContext:
    """One item's context: the type, the run, the call's step, the client day, the item's instant, the call's labels
    so far, those of its items that were refused, and what the service read before the commit."""

    descriptor: TypeDescriptor
    run: CoachingRun
    step: str
    day: date
    at: datetime
    labels: Mapping[str, Label] = field(default_factory=dict)
    refused: AbstractSet[str] = frozenset()
    pre: PreRead = PreRead()


@dataclass(frozen=True)
class Applied:
    """An item's answer: `stale` when the plan check changed between the pre-read and the commit (the service reads
    and commits again, §9)."""

    text: str
    written: Tuple[str, ...] = ()
    refused: bool = False
    label: Optional[Label] = None
    stale: bool = False


@dataclass(frozen=True)
class Prepared:
    """What the commit runs for one item, and its re-run keys: `exact` (an identical item of the same step, any
    attempt; `prepare` puts the call's step first, since I2 and §5.3.7 tell two steps' calls apart) and `loose`
    (in a later attempt: the same plan or the same observation whatever its wording, the same entry value of an `add`
    whatever its cites, standing and reason; None for `set` and `note`, whose exact key already holds only what the
    RFC keys them on). `already` is the id of the stored record that is this item (a file's quote): nothing is
    written."""

    names: CommitNames
    apply: Callable[[CommitReads], CommitWrites]
    exact: Tuple[Any, ...]
    loose: Optional[Tuple[Any, ...]] = None
    already: Optional[str] = None


def _refused(reason: str) -> CommitWrites:
    return CommitWrites(answer=Applied(texts.item_refused(reason), refused=True))


def attribute_of(descriptor: TypeDescriptor, name: str) -> Optional[Attribute]:
    return next((a for a in descriptor.attributes if a.key == name), None)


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
    """References as stored (`cites`, `about`): a label resolved to its id, a name the service resolved as the name
    and its record; a label no item has, and a name that resolved to nothing, kept as written (an unresolved
    secondary reference is answered as done, §5.3.1)."""
    items = raw if isinstance(raw, list) else ([raw] if raw else [])
    texts_ = [str(r).strip() for r in items if str(r or "").strip()]
    return tuple(ctx.pre.refs.get(t) or _ref(ctx, t) or t for t in texts_)


def _unlinked(ctx: WriteContext, raw: Any, again: bool = False) -> str:
    """What the answer says of the references of `raw` whose label no written item of the call has."""
    named = [str(r).strip() for r in (raw if isinstance(raw, list) else [raw]) if r]
    lost = tuple(dict.fromkeys(n for n in named if n.startswith(LABEL_PREFIX) and _ref(ctx, n) is None))
    refused = tuple(n for n in lost if n[len(LABEL_PREFIX):] in ctx.refused)
    return texts.unlinked_tail(refused, tuple(n for n in lost if n not in refused), again)


def _given(args: Mapping[str, Any], specs: Tuple[FieldSpec, ...]) -> Optional[Dict[str, Any]]:
    """The fields sent. `value` is the only field of an attribute with one, and the field of that name of one with
    several, whose others may stand beside it in `fields`."""
    fields = args.get("fields")
    named = ({VALUE_FIELD: args["value"]} if len(specs) > 1 and args.get("value") is not None
             and any(s.name == VALUE_FIELD for s in specs) else {})
    if isinstance(fields, dict):
        return {**named, **fields}
    if "value" in args and len(specs) == 1:
        return {specs[0].name: args["value"]}
    return named or None


def _status_given(attribute: Attribute, raw: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[str], str]:
    """A list entry's `status` taken out of the fields given: the fields left, the status, and why it is refused."""
    if attribute.key_kind is not KeyKind.LIST or "status" not in raw or any(
            s.name == "status" for s in attribute.fields):
        return raw, None, ""
    status = raw["status"]
    if attribute.key == PAUSES:
        return raw, None, texts.PAUSE_ENDS_BY_DAY
    if status != EntryStatus.ENDED.value:
        return raw, None, texts.entry_status(attribute.key)
    return {k: v for k, v in raw.items() if k != "status"}, str(status), ""


def _standing_given(attribute: Attribute, args: Mapping[str, Any]) -> Tuple[Optional[str], str]:
    """The standing a write carries (None for an attribute without one), and why it is refused."""
    if attribute.merge is MergeRule.STANDING and attribute.standing is not None:
        allowed = attribute.standing.levels + (PROVISIONAL, NOT_SHOWN)
        standing = str(args.get("standing") or PROVISIONAL)
        return standing, "" if standing in allowed else texts.standing_unknown(attribute.key, allowed)
    return None, texts.standing_unknown(attribute.key, ()) if args.get("standing") else ""


def _boxes(ctx: WriteContext) -> Dict[str, Box]:
    return {b.id: b for b in ctx.descriptor.boxes}


def _typed(ctx: WriteContext, name: str, specs: Tuple[FieldSpec, ...],
           raw: Mapping[str, Any]) -> Union[Dict[str, Any], str]:
    coded = tuple(f for f in raw if f in CODE_FIELDS.get(name, ()) or (f == PACK_VERSION and any(
        s.name == f for s in specs)))
    values, found = coerce_fields(specs, {k: v for k, v in raw.items() if k not in coded},
                                  registered_sets(ctx.descriptor))
    problems = tuple(texts.field_by_code(f) for f in coded) + found
    wrong = [s for s in specs if any(p.startswith(f"field '{s.name}' ") for p in found)]
    strange = bool({*raw} - {s.name for s in specs} - {*coded})
    if strange:
        sendable = _sendable(name, specs)
        problems += (texts.fields_taken(name, sendable),)
        wrong = [s for s in specs if s.name in sendable]
    problems += texts.field_forms(wrong, not strange) if problems else ()
    return texts.fields_refused(problems) if problems else values


def _span_lacks(ctx: WriteContext, raw: Mapping[str, Any]) -> Tuple[str, ...]:
    """What a new pause was not given of the fields a span cannot do without."""
    missing = tuple(f for f in SPAN_NEEDS if raw.get(f) in (None, ""))
    kinds = tuple(registered_break_kinds(ctx.descriptor.vocabulary))
    return (texts.span_lacks(SPAN_FORM, kinds, missing),) if missing else ()


def _sendable(name: str, specs: Tuple[FieldSpec, ...]) -> Tuple[str, ...]:
    """The fields a write of `name` may give: those declared, less code's own."""
    return tuple(s.name for s in specs if s.name not in (*CODE_FIELDS.get(name, ()), PACK_VERSION))


def _no_attribute(d: TypeDescriptor, name: str) -> str:
    """The refusal of a name no attribute has, with the ones that may be meant."""
    declared = tuple(a.key for a in d.attributes if a.key not in (*CODE_WRITTEN, *IN_FORCE_BY_PLAN))
    bare = name.rpartition(":")[2].casefold()
    meant = tuple(key for key in declared if key.rpartition(":")[2] == bare)
    return texts.attribute_unknown(name, meant, closest((name,), declared)[:_NAMES_NEAR])


def _doc_of(attribute: Attribute, key: Optional[str]) -> DocName:
    return DocName(attribute.key, key) if attribute.key_kind is KeyKind.KEYED_OPEN else DocName(attribute.key)


def _key(ctx: WriteContext, attribute: Attribute, raw: Any) -> Tuple[Optional[str], str]:
    """The key a `set` writes, or why it is refused."""
    given = str(raw or "").strip()
    kind = attribute.key_kind
    if kind is KeyKind.SINGLE:
        return (None, "") if not given else (None, texts.takes_no_key(attribute.key))
    if not given:
        return None, (texts.entry_needed if kind is KeyKind.LIST else texts.key_needed)(attribute.key)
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


def _bound_meanwhile(ctx: WriteContext, current: ValueRecord) -> bool:
    """Whether another turn bound the programme after this plan run started (§5.4.8): the client's talk is the newer word."""
    own = ctx.run.turn.id if ctx.run.turn is not None else ""
    turn = current.envelope.turn
    return ctx.run.planning and turn is not None and turn.id != own and current.envelope.at > ctx.run.now


def _ruled_by(ctx: WriteContext, name: str) -> Tuple[DocName, ...]:
    """What the type's rule reads beside a value of `name`."""
    rule = ctx.descriptor.value_rule
    return tuple(map(DocName, rule.reads.get(name, ()))) if rule is not None else ()


def _rule_problem(ctx: WriteContext, reads: CommitReads, name: str, fields: Mapping[str, Any]) -> str:
    """Why the type refuses `fields` as a value of `name` (`ValueRule`), "" when it does not or is not asked."""
    rule = ctx.descriptor.value_rule
    if rule is None or name not in rule.reads:
        return ""
    return rule.problem(name, fields, Facts(ctx.day, {d.attribute: reads.doc(d).values for d in _ruled_by(ctx, name)}))


def _prepare_value(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    args = item.args
    name = str(args.get("attribute") or "").strip()
    attribute = attribute_of(ctx.descriptor, name)
    if attribute is None:
        return _no_attribute(ctx.descriptor, name)
    adding = item.op is Op.ADD
    if name == PROGRAMME_PLAN and not adding:
        return _prepare_set_plan(item, ctx, why)
    if name == PLAN_CHECK_ATTR and not adding:
        return _prepare_retry(item, ctx, why)
    if name in CODE_WRITTEN:
        return texts.attribute_by_code(name)
    if name in IN_FORCE_BY_PLAN:
        return texts.attribute_by_plan(name)
    if adding and attribute.key_kind is not KeyKind.LIST:
        return texts.not_a_list(name)
    key: Optional[str] = None
    problems: List[str] = []                    # every one a read is not needed for, told together
    answered: Optional[PlanFinding] = None      # the finding a `set finding` answers
    if not adding:
        key, problem = _key(ctx, attribute, args.get("key"))
        if problem and attribute.key_kind is KeyKind.PARTS:         # the fields hang on the part
            return problem
        problems += [problem] if problem else []
        log = _log(ctx)                 # the findings of every open check are answered (§5.3.6 item 4)
        open_ = {(r.fields.get("plan"), r.fields.get("version")) for r in log.open_checks()}
        findings = tuple(f.envelope.id for f in ctx.pre.findings if (f.plan, f.version) in open_)
        if name == FINDING and not problems and key not in findings:
            return texts.finding_unknown(key or "", findings)
        answered = next((f for f in ctx.pre.findings if name == FINDING and f.envelope.id == key), None)
    specs = attribute.fields_for(key if attribute.key_kind is KeyKind.PARTS else None)
    raw = _given(args, specs)
    if raw is None and args.get("standing") == NOT_SHOWN and attribute.merge is MergeRule.STANDING \
            and effective_standing(attribute, ctx.step, NOT_SHOWN) == NOT_SHOWN:
        raw = {}                        # a belief not shown has no value to give; kept provisional it would need one
    ends: Optional[str] = None
    if raw is None:
        problems += [texts.FIELDS_MISSING, texts.fields_taken(name, _sendable(name, specs))]
    elif not adding:
        raw, ends, problem = _status_given(attribute, raw)
        if problem:
            problems.append(problem)
            raw = {k: v for k, v in raw.items() if k != "status"}
    typed = _typed(ctx, name, specs, raw or {})
    values = typed if isinstance(typed, dict) else {}
    problems += [typed] if isinstance(typed, str) else []
    problems += _span_lacks(ctx, raw or {}) if adding and name == PAUSES else ()
    standing, problem = _standing_given(attribute, args)
    problems += [problem] if problem else []
    if problems:
        return texts.fields_refused(problems)
    letting = name == LET_GO and (adding or THING_FIELD in values)
    if letting:
        values[THING_FIELD] = str(values.get(THING_FIELD) or "").strip()
        if not values[THING_FIELD]:
            return texts.FIELDS_MISSING
        problem = letting_go_problem(ctx.pre.letting, values[THING_FIELD])
        if problem:
            return problem
    taken: Tuple[str, ...] = ()
    if name == LAST_REPLAN and values.get("triggers"):
        taken = tuple(dict.fromkeys(_ref(ctx, t, entry=True) or str(t) for t in values["triggers"]))
        values["triggers"] = list(taken)
    cites = _refs(ctx, args.get("cites"))
    uncited: Tuple[str, ...] = ()
    if name == UNIT_RESULT:          # a gate's conclusion cites one of each window's ids (§5.3.3)
        cited = set(cited_ids(cites))
        uncited = tuple(f"evidence/{path}" for path, ids in ctx.pre.windows if not cited & set(ids))
    doc_name = _doc_of(attribute, key)
    to = values.get("value")
    ends_with = {s: held_at_end(ctx.descriptor, s) for held in (None, INTAKE)      # what holds is known once it is read
                 for s in ending_steps(ctx.step, to, held, False)} if name == BOUND_FOR else {}
    placed = tuple(it for items in ends_with.values() for it in items)
    belief_docs = {item_: _doc_of(a, item_.key) for item_ in placed        # none for evidence, whose belief is placed too
                   if (a := attribute_of(ctx.descriptor, item_.name)) is not None}
    docs = (doc_name,) + tuple(d for d in belief_docs.values() if d != doc_name)
    if name == UNIT_RESULT:
        docs += (DocName(UNIT),)
    if taken:
        docs += (DocName(REPLAN_TRIGGER),)
    if letting:
        docs += (DocName(UNIT_PLAN_ATTR),)
    if answered is not None:
        docs += (DocName(UNIT_PLAN_ATTR),) + tuple(d for d in _check_docs(ctx)[1:] if d != doc_name)
    docs += tuple(d for d in _ruled_by(ctx, name) if d not in docs)
    counters = (_VALUE, _EPOCH) + ((name,) if adding else ())
    opens_epoch = epoch_steps(ctx.descriptor) if name == BOUND_FOR else ()
    aside = ctx.run.planning and name == BOUND_FOR and ctx.step == UNIT_PLAN      # goes with the plan `_prepare_plan` refuses
    names = CommitNames(docs=docs, counters=counters, open_sittings=name == PAUSES or aside, pointer=letting)
    exact = (item.op.value if item.op else "", name, key, normalised(values), standing, cites, ends)
    loose = (Op.ADD.value, name, normalised(values)) if adding else None     # §5.3.1: turn, attribute, value

    def apply(reads: CommitReads) -> CommitWrites:
        doc = reads.doc(doc_name)
        current = None if adding else doc.value(key)
        if attribute.key_kind is KeyKind.LIST and not adding and current is None:
            return _refused(texts.entry_unknown(name, key or ""))
        if ends and current is not None and current.status != EntryStatus.OPEN.value:
            return _refused(texts.entry_closed(name, key or "", current.status or ""))
        if name == BOUND_FOR and current is not None and _bound_meanwhile(ctx, current):
            return _refused(texts.BOUND_MEANWHILE)
        if aside and any(not s.by_code_alone for s in reads.open_sittings):
            return _refused(PLAN_SITTING_OPEN)
        triggers = {t: reads.doc(DocName(REPLAN_TRIGGER)).value(t) for t in taken}
        for trigger, held in triggers.items():
            if held is None:
                return _refused(texts.entry_unknown(REPLAN_TRIGGER, trigger))
        supersedes: Optional[str] = None
        before = current.fields if current is not None else {}
        if not adding and is_code_read(attribute):
            same = same_day_record(doc, key, ctx.step, ctx.day)
            if same is not None:
                if is_correction(why):
                    supersedes = same
                elif ends or not (first_outcome(attribute, before, values)
                                  or completes_pause(attribute, before, values)
                                  or after_check(attribute, doc, ctx.step)):
                    return _refused(texts.same_day(ctx.step, name, same))
        due = day_answered(attribute, before, values, ctx.day)
        settled = due is not None and known_marks.known_mark(ctx.descriptor, name, values) is not None
        fields = merge_fields(before, {**values, attribute.due_field: None} if settled else values)
        if name == UNIT_RESULT:
            fields = unit_end.result_fields(current, reads.doc(DocName(UNIT)).value(), values)
            problem_ = unit_end.part_problem(fields)
            if problem_:
                return _refused(problem_)
        problem_ = _rule_problem(ctx, reads, name, fields)
        if problem_:
            return _refused(problem_)
        still_open = []
        for ending in ending_steps(ctx.step, to, before.get("value"), INTAKE in doc.anchors.by_step) if ends_with else ():
            items = ends_with[ending]
            stands = held_stands(items, ctx.descriptor, ctx.pre.held)
            missing = unplaced(items, lambda it: reads.doc(belief_docs[it]) if it in belief_docs else None,
                               lambda n: attribute_of(ctx.descriptor, n), _current_epoch(reads),
                               doc.anchors.by_step.get(INTAKE) if ending == INTAKE else None, stands)
            if missing:
                words = {it.name: it.words for it in items if it.kind is ChecklistKind.TOLD}
                tasks = {s.words: s.item.held.attribute for s in stands if not s.met and s.item.held is not None}
                still_open.append(texts.step_open(ending, [m for m in missing if m not in words and m not in tasks],
                                                  [(m, words[m]) for m in missing if m in words], ctx.step, tasks,
                                                  bound=before.get("value") == ending))
        if still_open:
            return _refused(". ".join(still_open))
        # Every refusal comes before the first allocation: a refused item uses up no id (the store writes back the
        # counters `apply` moved, whatever it answers). The new entry's id is read, then taken once the span holds.
        entry = entry_id(attribute.id_prefix, reads.counters[name]) if adding else key
        span: Optional[PauseSpan] = None
        if name == PAUSES:
            checked = _spans(ctx, doc, entry or "", fields)
            if isinstance(checked, str):
                return _refused(checked)
            span = checked
        pausing = reads.open_sittings if span and span.start == ctx.day else ()
        if _unread(ctx, pausing):
            return CommitWrites(answer=Applied(texts.item_refused(texts.SITTING_CHANGED), refused=True, stale=True))
        if letting and _plan_moved(ctx.pre.letting, reads):
            return CommitWrites(answer=Applied(texts.item_refused(texts.PLAN_CHANGED), refused=True, stale=True))
        if adding:
            reads.allocate(name)
        epoch = _current_epoch(reads) if attribute.merge is MergeRule.STANDING else None
        kept = effective_standing(attribute, ctx.step, standing)
        rid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
        status = EntryStatus.OPEN.value if adding else ends or (current.status if current is not None else None)
        env = _env(ctx, rid, _VALUE, why)
        if uncited:
            env = replace(env, flags=(Flag.UNCITED_CONCLUSION.value,))
        record = ValueRecord(envelope=env, attribute=name, fields=fields, key=entry,
                             standing=kept, status=status, epoch=epoch, supersedes=supersedes, cites=cites)
        records: List[Any] = [record]
        bound = fields.get("value") if name == BOUND_FOR else None
        was = current.fields.get("value") if current is not None else None
        if isinstance(bound, str) and bound in opens_epoch and bound != was:     # one epoch per binding, not per write
            eid = record_id(RecordKind.EPOCH, reads.allocate(_EPOCH))
            records.append(EpochRecord(envelope=_code_env(ctx, eid, _EPOCH, ctx.step,
                                                          EPOCH_OPENED_WHY.format(step=bound)), opened_by=bound))
        took = _taken(ctx, reads, tuple(v for v in triggers.values() if v is not None), rid)
        records.extend(took)
        act = Act(KernelCloser.PAUSE.value, ctx.at, ctx.run.turn.id if ctx.run.turn is not None else "")
        closed = close_for_pause(pausing, ctx.day, _boxes(ctx), act, ctx.pre.sittings)
        what = texts.entry_what(name, entry or "") if adding else texts.set_what(name, key or "")
        text = texts.written_as(what, rid) + (texts.ENTRY_ENDED if ends else "")
        text += texts.triggers_taken(tuple(t.key or "" for t in took))
        if attribute.merge is MergeRule.STANDING and current is not None and supersedes is None and not m3_replaces(
                attribute, Standing(current.standing, current.epoch, current.envelope.by),
                Standing(kept, epoch, ctx.step)):
            text = texts.not_applied(what, rid, texts.STANDING_WEAKER)
        else:
            if kept != standing:
                text = texts.not_applied(what, rid, texts.STANDING_NOT_PROVISIONAL)
            text += texts.day_come(attribute.due_field, due.isoformat(), settled) if due is not None else ""
            text += _against(ctx, name, key, values, supersedes)
        text += texts.sittings_closed(tuple(s.envelope.id for s in closed))
        text += texts.uncited_tail(uncited) if uncited else ""
        text += _unlinked(ctx, args.get("cites"), again=not adding)
        if name == UNIT_RESULT and fields.get("unit"):
            text += texts.unit_end_tail(str(fields.get("result") or ""), str(fields.get("part") or ""),
                                        str(fields.get("unit") or ""),
                                        unit_end.misses(ctx.pre.results, fields, ctx.pre.attempts),
                                        unit_end.unscored(ctx.pre.results, fields, ctx.pre.attempts))
        if answered is not None:
            ended = _unchecked_ended(ctx, reads, answered, record)
            records.extend(ended)
            text += texts.UNCHECKED_ENDED if ended else ""
        return CommitWrites(records=tuple(records), sittings=closed,
                            answer=Applied(text, (rid,), label=Label(rid, (entry or "") if adding else "", name)))

    return Prepared(names, apply, exact, loose)


def _against(ctx: WriteContext, name: str, key: Optional[str], values: Mapping[str, Any],
             supersedes: Optional[str]) -> str:
    """What the record holds against the thing this write calls known (`known_marks.py`); `supersedes`: the record of the
    day that it corrects."""
    mark = known_marks.known_mark(ctx.descriptor, name, values)
    if mark is None:
        return ""
    if ctx.pre.against is None:
        return texts.WRONG_NOT_READ
    judged = known_marks.last_judged(ctx.pre.against.history, supersedes)
    found = known_marks.went_wrong(ctx.descriptor, mark, key or "", ctx.pre.against, judged)
    return texts.went_wrong([(e.envelope.id, e.envelope.on.isoformat(), e.answer_text) for e in found], judged is None)


def _plan_moved(read: LetGoRead, reads: CommitReads) -> bool:
    """Whether the unit plan in force, or the next line of it, is another one than `read` was made with."""
    plan = reads.doc(DocName(UNIT_PLAN_ATTR)).value()
    return ((str(plan.fields.get("plan") or "") if plan is not None else "") != read.plan
            or (reads.pointer.line if reads.pointer is not None else None) != read.pointer)


def _unread(ctx: WriteContext, sittings: Tuple[SittingRecord, ...]) -> bool:
    """Whether a sitting a pause closes was opened after the pre-read, so what it is judged over was not read."""
    ruled = {b.id for b in ctx.descriptor.boxes if b.rule is not None}
    return any(s.performed_on == ctx.day and s.box in ruled and s.envelope.id not in ctx.pre.sittings
               for s in sittings)


def _taken(ctx: WriteContext, reads: CommitReads, triggers: Tuple[ValueRecord, ...],
           replan: str) -> Tuple[ValueRecord, ...]:
    """The open re-plan triggers a `last_replan` took up, closed `taken` (code's records, by the engine)."""
    return tuple(ValueRecord(
        envelope=_code_env(ctx, record_id(RecordKind.VALUE, reads.allocate(_VALUE)), _VALUE, ENGINE, TAKEN_WHY),
        attribute=REPLAN_TRIGGER, fields=dict(t.fields), key=t.key, status=EntryStatus.TAKEN.value, cites=(replan,))
        for t in triggers if t.status == EntryStatus.OPEN.value)


def _unchecked_ended(ctx: WriteContext, reads: CommitReads, answered: PlanFinding,
                     answer: ValueRecord) -> Tuple[ValueRecord, ...]:
    """The unit plan in force again without its `unchecked` mark, once `answer` leaves its check every finding answered
    and none accepted (code's record, by the engine); else nothing."""
    marked = reads.doc(DocName(UNIT_PLAN_ATTR)).value()
    log = _log(ctx)
    ended = check_run.unchecked_end(marked, log.by_check, answered.plan)
    state = log.state(answered.plan, ctx.pre.findings, {**_answers(ctx, reads), answered.envelope.id: answer})
    if ended is None or not state.every_answered or state.accepted():
        return ()
    rid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
    on, at = check_run.Stamps(ctx.day, ctx.at, (marked, answer)).next()
    env = replace(_code_env(ctx, rid, _VALUE, ENGINE, UNCHECKED_ENDED_WHY), on=on, at=at)
    return (ValueRecord(envelope=env, attribute=UNIT_PLAN_ATTR, fields=ended, cites=(str(ended.get("plan")),)),)


def _prepare_retry(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    """`set plan_check status=retry` (module docstring): the coach's one write of `plan_check`."""
    raw = item.args.get("fields")
    if raw != {"status": PlanCheckStatus.RETRY.value} or item.args.get("key"):
        return texts.CHECK_RETRY_ONLY

    def apply(reads: CommitReads) -> CommitWrites:
        if _stale(ctx, reads):
            return _stale_answer()
        log = _log(ctx)
        status = check_run.retry_target(log, ctx.day)
        if status is None:
            return _refused(texts.CHECK_NOT_FAILED)
        rid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
        on, at = check_run.Stamps(ctx.day, ctx.at, log.records).next()
        fields = check_run.status_fields(PlanCheckStatus.RETRY, status, check_run.failures_of(status))
        plan = str(status.fields.get("plan"))
        record = ValueRecord(envelope=replace(_env(ctx, rid, _VALUE, why), on=on, at=at), attribute=PLAN_CHECK_ATTR,
                             fields=fields, cites=(plan,))
        return CommitWrites(records=(record,), answer=Applied(
            texts.check_retry(plan, status.fields.get("version"), rid), (rid,), label=Label(rid)))

    docs = (DocName(PLAN_CHECK_ATTR), DocName(PROGRAMME_PLAN), DocName(UNIT_PLAN_ATTR))
    return Prepared(CommitNames(docs=docs, counters=(_VALUE,)), apply, (Op.SET.value, PLAN_CHECK_ATTR, why))


# ----------------------------------------------------------------------------- observe and note


def _filed(record: EvidenceRecord, file: str) -> Optional[Tuple[Any, ...]]:
    """What a stored quote of `file` is known by when the file is read again: its kind, its fields but the pack version
    code gave it, and its words; None for any other evidence."""
    if record.source.kind != FILE_QUOTE or record.source.file != file:
        return None
    fields = {k: v for k, v in record.fields.items() if k != PACK_VERSION}
    return record.evidence_kind, normalised(fields), record.answer_text


def _told(record: EvidenceRecord, turn: str) -> Optional[Tuple[Any, ...]]:
    """What a stored observation of `turn` is known by when a later run speaks for that message again: as `_filed`."""
    if record.envelope.turn is None or record.envelope.turn.id != turn:
        return None
    fields = {k: v for k, v in record.fields.items() if k != PACK_VERSION}
    return record.evidence_kind, normalised(fields), record.answer_text


def _standing(held: Iterable[EvidenceRecord], turn: str, same: Tuple[Any, ...]) -> Optional[str]:
    """The id of the observation of `turn` among `held` that says `same`."""
    return next((e.envelope.id for e in held if _told(e, turn) == same), None)


def _place(args: Mapping[str, Any], run: CoachingRun) -> Optional[Tuple[int, int]]:
    """Where in the run's file code says the quote stands (`span`: start and end), for code's own writes alone; of anyone else
    the argument is not looked at, so their quote is still found by its words, once."""
    span = args.get(PLACE)
    if run.actor != Actor.CODE.value or not run.file_text or not isinstance(span, (list, tuple)):
        return None
    return (span[0], span[1]) if len(span) == 2 and all(type(n) is int for n in span) else None


def _prepare_observe(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    args = item.args
    kind_id = str(args.get("kind") or "").strip()
    kind = ctx.descriptor.vocabulary.evidence_kind(kind_id) or KERNEL_VOCABULARY.evidence_kind(kind_id)
    if kind is None:
        registered = tuple(e.id for e in ctx.descriptor.vocabulary.evidence_kinds if not e.by_code)
        return texts.evidence_kind_unknown(kind_id, registered)
    run = ctx.run
    if kind.by_code and run.actor != Actor.CODE.value:
        return texts.attribute_by_code(kind_id)
    quote, place = str(args.get("quote") or "").strip(), _place(args, run)
    if run.file_text and not quote and place is None:
        return texts.FILE_NEEDS_QUOTE
    if not run.file_text and not run.turn_text.strip():
        return texts.TURN_TEXT_MISSING
    unquoted = ""
    if quote and not run.file_text and TURN in kind.sources and TURN_QUOTE not in kind.sources:
        quote, unquoted = "", texts.quote_left_out(kind_id)     # kept with the turn whole, so nothing is lost with it
    source = FILE_QUOTE if run.file_text else TURN_QUOTE if quote else TURN
    fits, modality = source_taken(kind, source), run.modality.value
    if fits and not modality_taken(kind, source, modality):     # sending it again changes nothing: told alone
        return texts.modality_refused(kind_id, modality, kind.modalities)
    raw = args.get("fields")
    raw = dict(raw) if isinstance(raw, dict) else {}
    versioned = names_version(kind)
    typed = _typed(ctx, kind_id, kind.fields, raw)
    values = typed if isinstance(typed, dict) else {}
    rows = kind.sources_by
    by = rows.field if rows is not None else ""
    named = (values if isinstance(typed, dict) else raw).get(by) if by else None
    taken = sources_for(kind, {by: named})
    narrowed = rows is not None and str(named) in dict(rows.sources)
    problems = [] if fits or narrowed else [texts.source_refused(kind_id, source, kind.sources)]
    problems += [typed] if isinstance(typed, str) else []
    if source not in taken and (narrowed or rows is not None and named is None):
        problems.append(texts.source_by_refused(kind_id, by, named, source, taken))     # the wider answer would mislead
    span: Optional[Tuple[int, int]] = None
    words = run.file_text or run.turn_text
    found = (quote_at(words, *place) if place is not None else
             find_quote(words, quote, in_file=bool(run.file_text)) if quote else None)
    problems += [found] if isinstance(found, str) else []
    if problems:
        return texts.fields_refused(problems)
    if found is not None and not isinstance(found, str):
        span, words = (found.start, found.end), found.text
    box = ctx.descriptor.sitting_box
    unnamed = texts.of_nothing(box.named.unnamed(kind, values) if box is not None else ())
    about = _refs(ctx, args.get("about"))
    remark = str(args.get("note") or "").strip()
    note = cut(remark, MAX_EVIDENCE_NOTE)
    turn_ids = (run.turn.id,) if run.turn is not None else ()
    source_record = (EvidenceSource(kind=source, file=run.file_id, span=span) if run.file_text
                     else EvidenceSource(kind=source, modality=modality, turn_ids=turn_ids, span=span))
    asked = "" if run.file_text else cut(run.asked_text, MAX_QUOTED_TEXT)
    same = (kind_id, normalised(values), cut(words, MAX_QUOTED_TEXT))
    earlier = run.turn.id if run.as_of is not None and run.turn is not None and not run.file_text else ""

    def apply(reads: CommitReads) -> CommitWrites:
        day = (*reads.day_evidence, *reads.day_replaced)       # one corrected or withdrawn since is not written again
        if earlier and (stands := _standing(day, earlier, same)) is not None:
            return CommitWrites(answer=Applied(texts.no_op(stands), label=Label(stands)))  # another process wrote it after the pre-read
        rid = record_id(RecordKind.EVIDENCE, reads.allocate(_EVIDENCE))
        frame = reads.doc(DocName(FRAME)).value() if versioned else None
        version = version_in_force(ctx.pre.copies, frame.fields.get("value") if frame is not None else None)
        fields = {**values, PACK_VERSION: version} if versioned and version is not None else values
        record = EvidenceRecord(envelope=_env(ctx, rid, _EVIDENCE, why), evidence_kind=kind_id, fields=fields,
                                source=source_record, asked_text=asked,
                                answer_text=cut(words, MAX_QUOTED_TEXT), about=about, note=note)
        said = (texts.written_as(kind_id, rid) + unnamed + unquoted + texts.client_words_cut(len(words), MAX_QUOTED_TEXT)
                + texts.evidence_note_cut(rid, len(remark), MAX_EVIDENCE_NOTE) + _unlinked(ctx, args.get("about")))
        return CommitWrites(records=(record,), answer=Applied(said, (rid,), label=Label(rid)))

    names = CommitNames(docs=(DocName(FRAME),) if versioned else (), counters=(_EVIDENCE,),
                        evidence_on=ctx.day if earlier else None)
    if run.file_text:
        return Prepared(names, apply, (Op.OBSERVE.value, run.file_id) + same,
                        already=next((e.envelope.id for e in ctx.pre.filed if _filed(e, run.file_id) == same), None))
    exact = (Op.OBSERVE.value, kind_id, normalised(values), about, normalised(quote), normalised(note))
    return Prepared(names, apply, exact, loose=(Op.OBSERVE.value, kind_id, about),
                    already=_standing(ctx.pre.filed, earlier, same) if earlier else None)


def _amend_given(args: Mapping[str, Any]) -> Optional[Tuple[Tuple[Dict[str, Any], Optional[str]], ...]]:
    """What a correction puts in the record's place, each a map of the fields that change and a note (None: as it was);
    empty for a withdrawal, None when it says neither or both."""
    into, withdraw = args.get("into"), args.get("withdraw") is True
    if withdraw or not isinstance(into, list) or not into:
        return () if withdraw and not into else None
    parts = []
    for part in into:
        fields = part.get("fields") if isinstance(part, dict) else None
        if not isinstance(fields, dict):
            return None
        note = part.get("note")
        parts.append((dict(fields), None if note is None else cut(str(note).strip(), MAX_EVIDENCE_NOTE)))
    return tuple(parts)


def _content(record: EvidenceRecord) -> Tuple[Any, ...]:
    """What a correction may change of a record, as it is compared."""
    return (record.withdrawn, normalised({k: v for k, v in record.fields.items() if k != PACK_VERSION}),
            normalised(record.note))


def _amended_fields(ctx: WriteContext, kind: EvidenceKind, old: EvidenceRecord,
                    given: Mapping[str, Any]) -> Union[Dict[str, Any], str]:
    """The old record's fields with the ones given over them (a null clears one), or why they are refused."""
    typed = _typed(ctx, kind.id, kind.fields, given)
    if isinstance(typed, str):
        return typed
    fields = {k: v for k, v in {**old.fields, **typed}.items() if v is not None}
    taken = sources_for(kind, fields)
    if kind.sources_by is not None and old.source.kind not in taken:
        by = kind.sources_by.field
        return texts.source_by_refused(kind.id, by, fields.get(by), old.source.kind, taken)
    return fields


def _prepare_amend(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    """A piece of evidence corrected by new records that supersede it (module docstring)."""
    if not ctx.run.actor.startswith(ROLE_AGENT_PREFIX):
        return texts.OP_UNKNOWN
    named, given = str(item.args.get("record") or "").strip(), _amend_given(item.args)
    old = ctx.pre.amended
    if given is None:
        return texts.AMEND_WHAT
    kind = None if old is None else (ctx.descriptor.vocabulary.evidence_kind(old.evidence_kind)
                                     or KERNEL_VOCABULARY.evidence_kind(old.evidence_kind))
    if old is None or kind is None:
        return texts.evidence_unknown(named)
    parts = [(_amended_fields(ctx, kind, old, fields), old.note if note is None else note) for fields, note in given]
    problems = tuple(dict.fromkeys(fields for fields, _ in parts if isinstance(fields, str)))
    if problems:
        return texts.fields_refused(problems)
    box = ctx.descriptor.sitting_box
    names = tuple(f.name for f in kind.fields if box is not None and f.name in box.named.evidence_fields)
    first = {n: old.named_at_first.get(n, old.fields.get(n)) for n in names}
    envelope = replace(old.envelope, actor=ctx.run.actor, why=why, flags=())

    def stands(fields: Mapping[str, Any], note: str, withdrawn: bool = False) -> EvidenceRecord:
        changed = any(fields.get(n) != first[n] for n in names)
        return replace(old, envelope=envelope, fields=dict(fields), note=note, supersedes=old.envelope.id,
                       withdrawn=withdrawn, named_at_first=first if changed else {},
                       corrected_at=ctx.run.now if dict(fields) != dict(old.fields) else old.corrected_at)

    wanted = (tuple(stands(fields, note) for fields, note in parts if not isinstance(fields, str))
              or (stands(old.fields, old.note, withdrawn=True),))
    asked = tuple(_content(r) for r in wanted)
    if len(set(asked)) < len(asked):
        return texts.AMEND_SAME

    def apply(reads: CommitReads) -> CommitWrites:
        after = tuple(e for e in (*reads.day_evidence, *reads.day_replaced) if e.supersedes == old.envelope.id)
        same = after if sorted(map(repr, map(_content, after))) == sorted(map(repr, asked)) else ()
        if not after and asked == (_content(old),):
            same = (old,)
        if same:
            return CommitWrites(answer=Applied(texts.no_op(same[0].envelope.id), label=Label(same[0].envelope.id)))
        if after:
            return _refused(texts.evidence_replaced(old.envelope.id, [e.envelope.id for e in after]))
        records = tuple(replace(r, envelope=replace(envelope, id=record_id(
            RecordKind.EVIDENCE, reads.allocate(_EVIDENCE)))) for r in wanted)
        ids = tuple(r.envelope.id for r in records)
        return CommitWrites(records=records, answer=Applied(
            texts.corrected_as(old.envelope.id, ids, records[0].withdrawn), ids, label=Label(ids[0])))

    return Prepared(CommitNames(counters=(_EVIDENCE,), evidence_on=old.envelope.on), apply,
                    (Op.AMEND.value, old.envelope.id, asked))


def _prepare_note(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    topic = topic_slug(str(item.args.get("topic") or ""))
    if not topic:
        return texts.TOPIC_MISSING
    sent = str(item.args.get("text") or "").strip()
    text = cut(sent, MAX_NOTE_TEXT)
    if not text:
        return texts.TEXT_MISSING
    about = _refs(ctx, item.args.get("about"))

    def apply(reads: CommitReads) -> CommitWrites:
        rid = record_id(RecordKind.NOTE, reads.allocate(_NOTE))
        record = NoteRecord(envelope=_env(ctx, rid, _NOTE, why), topic=topic, text=text, about=about)
        said = (texts.written_as(f"note on {topic}", rid) + texts.note_cut(len(sent), MAX_NOTE_TEXT)
                + _unlinked(ctx, item.args.get("about")))
        return CommitWrites(records=(record,), answer=Applied(said, (rid,), label=Label(rid)))

    return Prepared(CommitNames(counters=(_NOTE,)), apply, (Op.NOTE.value, topic, normalised(text)))


# ----------------------------------------------------------------------------- plan


def _plan_cites(ctx: WriteContext, raw: Any) -> Tuple[str, ...]:
    """What a plan cites, as stored: `_refs`, and an entry this very call opened by its name too, since a later version takes
    these cites over."""
    def one(text: str) -> str:
        label = ctx.labels.get(text[len(LABEL_PREFIX):]) if text.startswith(LABEL_PREFIX) else None
        return resolved(f"{label.attribute}:{label.entry}", label.record) if label is not None and label.entry else _refs(ctx, text)[0]

    return tuple(one(t) for t in (str(r).strip() for r in (raw if isinstance(raw, list) else [raw]) if r) if t)


def _cites_kept(ctx: WriteContext, base: PlanRecord) -> Tuple[str, ...]:
    """The cites of `base` a version made from it takes over: not that of an entry ended since. A wish the client took back
    would go on lifting what it lifted."""
    return tuple(ref for ref in base.cites if ref.partition(RESOLVED)[0] not in ctx.pre.ended)


def _check_docs(ctx: WriteContext) -> Tuple[DocName, ...]:
    """The plan check's document and the answer documents of the findings read before the commit."""
    return (DocName(PLAN_CHECK_ATTR),) + tuple(DocName(FINDING, f.envelope.id) for f in ctx.pre.findings)


def _log(ctx: WriteContext) -> CheckLog:
    return ctx.pre.checks if ctx.pre.checks is not None else CheckLog(ctx.descriptor)


def _id(value: Optional[ValueRecord]) -> Optional[str]:
    return value.envelope.id if value is not None else None


def _stale(ctx: WriteContext, reads: CommitReads) -> bool:
    """Whether the plan check or a plan in force is no longer what the pre-read saw (another write landed in
    between): the cycle's rules ran over that read."""
    log = _log(ctx)
    if _id(reads.doc(DocName(PLAN_CHECK_ATTR)).value()) != ctx.pre.check_id:
        return True
    return any(_id(reads.doc(DocName(k)).value()) != _id(log.in_force(k)) for k in (PROGRAMME_PLAN, UNIT_PLAN_ATTR))


def _frame(reads: CommitReads, log: CheckLog) -> Optional[str]:
    value = reads.doc(DocName(FRAME)).value()
    named = str(value.fields.get("value") or "") if value is not None else ""
    return frame_in_force(named, reads.doc(DocName(PROGRAMME_PLAN)).value(), log.plans)


def _stale_answer() -> CommitWrites:
    return CommitWrites(answer=Applied(texts.item_refused(texts.CHECK_CHANGED), refused=True, stale=True))


@dataclass(frozen=True)
class _InForce:
    """A version brought into force: its records, the pointer it moves and its answer's tail."""

    records: Tuple[ValueRecord, ...]
    pointer: Optional[PointerMark]
    tail: str


def _answers(ctx: WriteContext, reads: CommitReads) -> Dict[str, ValueRecord]:
    found = {}
    for f in ctx.pre.findings:
        value = reads.doc(DocName(FINDING, f.envelope.id)).value(f.envelope.id)
        if value is not None:
            found[f.envelope.id] = value
    return found


def _into_force(ctx: WriteContext, reads: CommitReads, plan: PlanRecord, why: str, log: CheckLog,
                supersedes: Optional[str]) -> Union[_InForce, str]:
    """`plan` brought into force (§5.3.6 items 4 to 6), or why it stays out of force (I7, no second unit)."""
    kind, pid = plan.plan_kind, plan.envelope.id

    def in_force_of(name: str) -> Optional[ValueRecord]:
        return reads.doc(DocName(name)).value()

    gate = gate_of(log, plan)
    under, checked = 0, ""
    unchecked = False
    if gate is not None:
        check = log.state(gate, ctx.pre.findings, _answers(ctx, reads))
        judged = log.by_check.get(pid, plan)            # its source is the checked version it descends from
        unchecked = failed_gate(judged, check)
        problem = None if unchecked else in_force_problem(pid, judged.derived_from, plan.cites, check)
        if problem:
            return problem
    elif kind == PlanKind.UNIT_PLAN.value:
        first = log.frame_check(_frame(reads, log), (plan.envelope.on, plan.envelope.at))
        if first is not None:
            problem = second_unit_problem(in_force_of(UNIT_PLAN_ATTR), in_force_of(UNIT), plan.for_)
            if problem:
                return problem
            under, checked = int(first.fields.get("version") or 0), str(first.fields.get("plan") or "")
    fields: Dict[str, Any] = {"plan": pid, "version": plan.version}
    if under:
        fields[UNDER_CHECK] = under
    if unchecked:
        fields[UNCHECKED] = True
    vid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
    records = [ValueRecord(envelope=_env(ctx, vid, _VALUE, why), attribute=kind, fields=fields,
                           cites=(pid, checked) if checked else (pid,), supersedes=supersedes)]
    pointer: Optional[PointerMark] = None
    tail = texts.in_force_tail(under_check=under)
    if kind == PlanKind.UNIT_PLAN.value:
        programme = programme_of(_frame(reads, log), in_force_of(PROGRAMME_PLAN), log.plans)
        lineage = unit_end.lineage_of(programme, plan.for_)
        attempt = unit_end.opened_attempt(ctx.pre.units, in_force_of(UNIT_RESULT), plan.for_,
                                          (programme.for_ if programme is not None else None, lineage), log.plans)
        uid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
        records.append(ValueRecord(envelope=_code_env(ctx, uid, _VALUE, UNIT_PLAN, UNIT_OPENED_WHY),
                                   attribute=UNIT, fields={"id": plan.for_, "lineage": lineage, "attempt": attempt},
                                   cites=(pid, programme.envelope.id) if programme is not None else (pid,)))
        lines = line_ids(plan.for_, plan.outline)
        pointer = PointerMark(lines[0] if lines else None, pid, plan.version, attempt)
        running = in_force_of(UNIT)
        goes_on = running is not None and (running.fields.get("id"), running.fields.get("attempt")) == (
            plan.for_, attempt)
        tail = texts.in_force_tail(plan.for_, attempt, lines[0] if lines else "", under_check=under,
                                   unchecked=unchecked, goes_on=goes_on)
    else:
        marked = in_force_of(UNIT_PLAN_ATTR)
        end = mark_end(log, marked, plan)
        if end.ends and marked is not None:     # the mark ends (§5.3.6 item 5): code's records, by the engine
            mid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
            records.append(ValueRecord(
                envelope=_code_env(ctx, mid, _VALUE, ENGINE, MARK_ENDED_WHY), attribute=UNIT_PLAN_ATTR,
                fields={k: v for k, v in marked.fields.items() if k != UNDER_CHECK}, cites=(pid,)))
            tail += texts.mark_ended_tail(str(marked.fields.get("plan")))
            if end.replan:
                rid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
                entry = entry_id(_TRIGGER_PREFIX, reads.allocate(REPLAN_TRIGGER))
                records.append(ValueRecord(
                    envelope=_code_env(ctx, rid, _VALUE, ENGINE, REPLAN_WHY), attribute=REPLAN_TRIGGER,
                    fields={"text": texts.replan_trigger_text(pid, end.checked)}, key=entry,
                    status=EntryStatus.OPEN.value, cites=(pid, end.checked)))
                tail += texts.replan_tail(entry)
    return _InForce(tuple(records), pointer, tail)


def _in_force_docs(kind: str) -> Tuple[DocName, ...]:
    """What a version of `kind` coming into force reads: its kind's value, the programme plan and the unit plan in
    force (the check's cycle, the mark), a unit plan's unit and unit result, and a programme plan's re-plan
    triggers (the mark's end may add one)."""
    docs = (DocName(PROGRAMME_PLAN), DocName(UNIT_PLAN_ATTR), DocName(FRAME))
    if kind == PlanKind.UNIT_PLAN.value:
        return docs + (DocName(UNIT), DocName(UNIT_RESULT))
    return docs + (DocName(REPLAN_TRIGGER),)


def _in_force_counters(kind: str) -> Tuple[str, ...]:
    return (_VALUE,) if kind == PlanKind.UNIT_PLAN.value else (_VALUE, REPLAN_TRIGGER)


def _same_day(ctx: WriteContext, reads: CommitReads, kind: str, why: str) -> Union[Optional[str], CommitWrites]:
    """I2 for a saved version set in force: the value it supersedes as a correction, or the refusal of a second one."""
    same = same_day_record(reads.doc(DocName(kind)), None, ctx.step, ctx.day)
    if same is not None and not is_correction(why):
        return _refused(texts.same_day(ctx.step, kind, same))
    return same


def _replaced_today(ctx: WriteContext, reads: CommitReads, log: CheckLog, kind: str, for_: str) -> Optional[str]:
    """The value a plan coming into force supersedes: the one the step wrote that client day for a version of the same plan.
    A plan is never refused for it (I2 holds every other value): its version says already that it replaces the one before."""
    same = same_day_record(reads.doc(DocName(kind)), None, ctx.step, ctx.day)
    value = next((v for v in log.forced.get(kind, ()) if v.envelope.id == same), None)
    plan = log.plans.get(str(value.fields.get("plan") or "")) if value is not None else None
    return same if plan is not None and plan.for_ == for_ else None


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
    derived_from = _ref(ctx, args.get("derived_from"))
    saved = _log(ctx).plans
    named = str(args.get("derived_from") or "").strip()
    base = saved.get(derived_from or "")
    pointing = points(args.get("outline")) and not first_plan(saved, named, kind, for_)
    # `unfit`, every refusal that rests on what is saved, is told in `apply` alone, past the re-run keys: a turn run again sends
    # the same plan over what its first attempt saved, and is answered with that attempt's plan.
    unfit = ""
    if pointing:
        unfit = base_problem(saved, base, named, kind, for_) or (unknown_lines(args["outline"], base) if base is not None else "")
    if base is not None and (base.plan_kind, base.for_) != (kind, for_):
        base = None                     # another plan's version: a source, and nothing of it is taken over
    newer = newer_version(saved, base) if base is not None and pointing else None
    outgrown = texts.outline_base_older(base.envelope.id, newer.envelope.id) if base is not None and newer is not None else ""
    read = read_outline(ctx.descriptor, args.get("outline"), base)
    outline = read.lines
    cites = _plan_cites(ctx, args.get("cites"))
    text = str(args.get("text") or "").strip()
    if base is not None:
        cites, text = tuple(dict.fromkeys((*_cites_kept(ctx, base), *cites))), text or base.text
    unfit = unfit or outgrown
    by_label = named.startswith(LABEL_PREFIX)
    in_force = args.get("in_force") is True
    # What was sent and not used is named in the answer, beside the outline's own parts.
    unused = texts.label_unknown_tail("derived_from", str(args["derived_from"])) if args.get(
        "derived_from") and derived_from is None else ""
    unused += _unlinked(ctx, args.get("cites"))
    unused += texts.IN_FORCE_NOT_FLAG if not isinstance(args.get("in_force") or False, bool) else ""
    version_counter = f"{kind}:{for_}"
    count = ctx.descriptor.pack.plan_count if kind == PROGRAMME_PLAN else None
    counted = "" if count is None else texts.PLAN_NOT_COUNTED if ctx.pre.counted is None else texts.plan_counted(
        count.say(for_, *ctx.pre.counted, outline))
    # What the milestones read (their triggers, §5.3.6 item 2), and what coming into force reads.
    docs = (DocName(kind), DocName(BOUND_FOR), DocName(LAST_REPLAN)) + _check_docs(ctx)
    docs += tuple(n for n in _in_force_docs(kind) if n not in docs)
    aim = FRAME if kind == PROGRAMME_PLAN else ""           # what the plan is `for`, judged as a value of the frame is
    docs += tuple(d for d in _ruled_by(ctx, aim) if d not in docs)
    counters = (_PLAN, version_counter) + _in_force_counters(kind)
    aside = ctx.run.planning and in_force and kind == PlanKind.UNIT_PLAN.value      # planned beside the client's talk

    def apply(reads: CommitReads) -> CommitWrites:
        if aside and any(not s.by_code_alone for s in reads.open_sittings):
            return _refused(PLAN_SITTING_OPEN)
        if _stale(ctx, reads):
            return _stale_answer()
        problem_ = _rule_problem(ctx, reads, aim, {"value": for_})
        if problem_:
            return _refused(problem_)
        if unfit:
            return _refused(unfit)
        log = _log(ctx)
        supersedes = _replaced_today(ctx, reads, log, kind, for_) if in_force else None
        source = signal_value(derived_from) if derived_from and not by_label and derived_from not in log.plans else ""
        version = reads.allocate(version_counter)
        pid = record_id(RecordKind.PLAN, reads.allocate(_PLAN))
        plan = PlanRecord(envelope=_env(ctx, pid, _PLAN, why), plan_kind=kind, for_=for_, version=version,
                          outline=outline, text=text, derived_from=derived_from, cites=cites)
        records: List[Any] = [plan]
        tail = ""
        held = milestones_at_save(log, plan, lambda a: reads.doc(DocName(a)), ctx.pre.holding,
                                  ctx.pre.triggers, _frame(reads, log))
        pending: Optional[ValueRecord] = None
        if held:                # code's record, written beside the plan by the call's step
            cid = record_id(RecordKind.VALUE, reads.allocate(_VALUE))
            pending = ValueRecord(
                envelope=_code_env(ctx, cid, _VALUE, ctx.step, CHECK_PENDING_WHY.format(milestone=held[0])),
                attribute=PLAN_CHECK_ATTR, fields={
                    "status": PlanCheckStatus.PENDING.value, "plan": pid, "version": version, "milestone": held[0],
                    **({"held": list(held[1:])} if held[1:] else {})})
            records.append(pending)
            tail = texts.check_pending_tail(held[0])
        log = log.with_pending(pending, plan)
        pointer: Optional[PointerMark] = None
        entered = False
        if in_force:
            done = _into_force(ctx, reads, plan, why, log, supersedes)
            if isinstance(done, str):
                tail += texts.not_in_force_tail(done)
            else:
                records.extend(done.records)
                pointer = done.pointer
                tail += done.tail
                entered = True
        tail += unused + (texts.source_unknown_tail(source) if source else "")
        tail += texts.outline_told(pid, read.dropped, read.cut, len(outline), entered)
        tail += texts.units_moved(pid, read.moved, entered) + counted
        written = tuple(r.envelope.id for r in records)
        answer = Applied(texts.written_as(texts.plan_what(kind, for_, version), pid) + tail, written,
                         label=Label(pid))
        return CommitWrites(records=tuple(records), pointer=pointer, answer=answer)

    exact = (Op.PLAN.value, kind, for_, normalised(list(outline)), normalised(text), derived_from, in_force, cites)
    return Prepared(CommitNames(docs=docs, counters=counters, open_sittings=aside), apply, exact,
                    loose=(Op.PLAN.value, kind, for_, *((derived_from,) if pointing else ())))


def _prepare_set_plan(item: WriteItem, ctx: WriteContext, why: str) -> Union[Prepared, str]:
    """`set programme_plan`: a saved programme plan version, named by its id, brought into force (§5.3.6 item 4); a
    version I7 holds is kept, not in force, and the answer says why (kept, not applied)."""
    args = item.args
    raw = args.get("fields")
    fields: Dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    if any(f in CODE_FIELDS.get(PROGRAMME_PLAN, ()) for f in fields):
        return texts.field_by_code("version")
    if args.get("key"):
        return texts.takes_no_key(PROGRAMME_PLAN)
    named = _ref(ctx, fields.get("plan") if fields else args.get("value"))
    if not named:
        return texts.PLAN_ID_MISSING
    plan = ctx.pre.plan             # read among the programme plans only (`write_reads`)
    if plan is None or plan.envelope.id != named:
        return texts.plan_unknown(named)
    kind = PROGRAMME_PLAN
    docs = (DocName(kind),) + _check_docs(ctx) + tuple(n for n in _in_force_docs(kind) if n != DocName(kind))

    def apply(reads: CommitReads) -> CommitWrites:
        same = _same_day(ctx, reads, kind, why)
        if isinstance(same, CommitWrites):
            return same
        if _stale(ctx, reads):
            return _stale_answer()
        done = _into_force(ctx, reads, plan, why, _log(ctx), same)
        if isinstance(done, str):
            return CommitWrites(answer=Applied(texts.set_kept(kind, named, done)))
        what = texts.set_what(kind)
        written = tuple(r.envelope.id for r in done.records)
        return CommitWrites(records=done.records, answer=Applied(
            texts.written_as(what, written[0]) + done.tail, written, label=Label(written[0])))

    exact = (Op.SET.value, kind, named)
    return Prepared(CommitNames(docs=docs, counters=_in_force_counters(kind)), apply, exact)


_PREPARE = {Op.SET: _prepare_value, Op.ADD: _prepare_value, Op.OBSERVE: _prepare_observe, Op.NOTE: _prepare_note,
            Op.PLAN: _prepare_plan, Op.AMEND: _prepare_amend}


def prepare(item: WriteItem, ctx: WriteContext) -> Union[Prepared, str]:
    """The item's commit (module docstring), or why it is refused before any read."""
    if item.problem or item.op is None:
        return item.problem or texts.OP_UNKNOWN
    why = str(item.args.get("why") or "").strip()
    prepared = _PREPARE[item.op](item, ctx, why)
    if isinstance(prepared, str) or not why:
        return texts.fields_refused([*([] if why else [texts.WHY_MISSING]), *([prepared] if isinstance(prepared, str) else [])])
    pack = ctx.descriptor.pack
    point = copy_point(pack, item.op, item.args)
    if point is not None:       # the write may call for a pack copy, made in its own commit
        names, apply = with_copy(pack, point, ctx.day, lambda id, why: _code_env(
            ctx, id, RecordKind.PACK_COPY.value, ENGINE, why), prepared.names, prepared.apply)
        prepared = replace(prepared, names=names, apply=apply)
    return replace(prepared, exact=(ctx.step,) + prepared.exact)     # two steps' identical items are two writes
