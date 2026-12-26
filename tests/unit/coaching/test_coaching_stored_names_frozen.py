"""Stored names and fields frozen (COACHING_PLATFORM_RFC §5.2.9, §7.6): every stored name the kernel and the shipped
vocabularies declare, keyed by namespace, is a line of `stored_names.golden`, and every line of the file is still a
stored name. A removed or changed name fails; a new name fails until its line is added (adding is the only edit the
file takes from P18, the switch; before it a change is a design correction, AR F31). The lines are the kernel's
and those of every type the repository ships (`tests/support/shipped_coaching_types.py` finds them; no type is named
here). The toy type is not shipped and never appears.

`UPDATE_PINS=1 pytest tests/unit/coaching/test_coaching_stored_names_frozen.py` adds the missing lines (it never
removes one) and keeps the file's notes.
"""
import os
from dataclasses import fields as dc_fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable, List, Set, Tuple, get_args, get_type_hints

from src.domain.coaching import names as n
from src.domain.coaching.envelope import ENVELOPE_FIELDS, TURN_FIELDS, Envelope, TurnRef
from src.domain.coaching.extension.vocabulary import FieldKind, Vocabulary
from src.domain.coaching.ids import RECORD_PREFIXES
from src.domain.coaching.kept_text import KeptState, KeptText
from src.domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
from src.domain.coaching.records import (Amendment, ContactIn, DayClaim, EpochRecord, EvidenceRecord, EvidenceSource,
                                         NoteRecord, PackCopy, PackPart, PlanFinding, PlanRecord, ProgrammeRoot,
                                         ReturnMark, SittingLine, SittingRecord, ValueRecord, stored_fields)
from src.domain.coaching.sitting_plan import PlanChange, PlanPart, SittingPlan
from src.domain.coaching.sitting_state import PartState, SittingState
from tests.support.shipped_coaching_types import shipped_descriptors, stored_name_lines

GOLDEN = Path(__file__).with_name("stored_names.golden")
FROZEN = GOLDEN.with_suffix(".frozen")      # the names as they stood at the switch; never edited
SHIPPED_VOCABULARIES: Tuple[Vocabulary, ...] = (KERNEL_VOCABULARY,) + tuple(
    d.vocabulary for d in shipped_descriptors())
NAMESPACE_ORDER = ("collection", "document", "step", "attribute", "attribute_part", "record_kind", "span_kind",
                   "evidence_kind", "source", "origin", "break_kind", "due_kind", "card", "milestone", "box", "closer",
                   "type_fact", "pack_part", "reserved", "id_prefix", "key_shape", "value", "field")
RECORDS = {
    n.RecordKind.VALUE: ValueRecord, n.RecordKind.EVIDENCE: EvidenceRecord, n.RecordKind.NOTE: NoteRecord,
    n.RecordKind.PLAN: PlanRecord, n.RecordKind.SITTING: SittingRecord, n.RecordKind.PLAN_FINDING: PlanFinding,
    n.RecordKind.PACK_COPY: PackCopy, n.RecordKind.EPOCH: EpochRecord, n.RecordKind.DAY_CLAIM: DayClaim,
    n.RecordKind.RETURN_MARK: ReturnMark, n.RecordKind.CONTACT_IN: ContactIn,
}
# What a record holds nested, by where its fields stand; the envelope and its turn are walked by their own lists.
NESTED = {"evidence.source": EvidenceSource, "sitting.line": SittingLine, "sitting.amendment": Amendment,
          "sitting.plan": SittingPlan, "sitting.plan.part": PlanPart, "sitting.plan.change": PlanChange,
          "sitting.state": SittingState, "sitting.state.part": PartState, "sitting.kept_text": KeptText}


def _values(enum: type) -> List[str]:
    assert issubclass(enum, Enum)
    return [m.value for m in enum]


def generated() -> Set[str]:
    lines: Set[str] = set()

    def add(namespace: str, tokens: Iterable[str]) -> None:
        lines.update(f"{namespace} {t}" for t in tokens)

    add("collection", n.COLLECTIONS)
    add("document", (n.ROOT_DOCUMENT, n.ID_COUNTERS) + n.SMALL_DOCUMENTS)
    add("step", n.KERNEL_STEPS + n.RESERVED_STEPS)
    add("record_kind", _values(n.RecordKind))
    add("span_kind", _values(n.SpanKind))
    add("source", n.SOURCE_KINDS)
    add("origin", n.KERNEL_ORIGINS)
    add("break_kind", n.KERNEL_BREAK_KINDS)
    add("due_kind", n.KERNEL_DUE_KINDS)
    add("milestone", n.KERNEL_MILESTONES)
    add("reserved:break_kind_field", n.RESERVED_BREAK_KIND_FIELDS)
    for kind, prefix in RECORD_PREFIXES.items():
        add(f"id_prefix:{kind.value}", [prefix])
    for attribute, prefix in n.LIST_PREFIXES.items():
        add(f"id_prefix:{attribute}", [prefix])
    for name, shape in n.KEY_SHAPES.items():
        add(f"key_shape:{name}", [s.strip() for s in shape.split("|")])
    for enum, owner in ((n.Actor, "envelope.actor"), (n.Flag, "envelope.flags"), (n.EntryStatus, "value.status"),
                        (n.Modality, "source.modality"), (n.PlanKind, "plan.plan_kind"),
                        (n.SittingStatus, "sitting.status"), (n.Outcome, "sitting.outcome"),
                        (n.KernelCloser, "sitting.closed_by"), (n.PartStands, "sitting.state.part.stands"),
                        (n.PartMark, "sitting.state.part.mark"), (KeptState, "sitting.kept_text.state"),
                        (n.ClaimState, "day_claim.state")):
        add(f"value:{owner}", _values(enum))
    add("value:envelope.by", [n.ENGINE])     # `by` is a step (namespace `step`) or `engine` (§5.2.3)
    add("value:value.standing", (n.PROVISIONAL, n.NOT_SHOWN))
    add("value:sitting.line", [n.TRIAL_LINE])
    add("value:pack_copy.serves", [n.PACK_COPY_AT_START])
    add("field:envelope", ENVELOPE_FIELDS)
    add("field:envelope.turn", TURN_FIELDS)
    for kind, cls in RECORDS.items():
        add(f"field:{kind.value}", stored_fields(cls))
    for owner, nested in NESTED.items():
        add(f"field:{owner}", [f.name for f in dc_fields(nested)])
    add("field:root", stored_fields(ProgrammeRoot))
    add("field:client_day", n.CLIENT_DAY_FIELDS)
    add("field:_claims", n.CLAIMS_FIELDS)
    add("field:_mirror", n.MIRROR_FIELDS)
    # The store's own documents (P10): the collections under a document, the record-kind exits' documents, a
    # projection document and its anchors, and the small documents' fields.
    add("collection", (n.KEYS_COLLECTION, n.COUNTERS_COLLECTION, n.PARTS_COLLECTION))
    add("field:pack_part", stored_fields(PackPart))
    add("document", n.EXIT_DOCUMENTS.values())
    add("field:projection", n.PROJECTION_FIELDS)
    add("field:projection.anchors", n.ANCHORS_FIELDS)
    add("field:anchor", n.ANCHOR_FIELDS)
    add("field:anchor.by_value", n.ANCHOR_VALUE_FIELDS)
    for exit_document in n.EXIT_DOCUMENTS.values():
        add(f"field:{exit_document}", n.EXIT_FIELDS)
    add("field:_latest_evidence", n.LATEST_EVIDENCE_FIELDS)
    add("field:_pointer", n.POINTER_FIELDS)
    add("field:counter", n.COUNTER_FIELDS)
    for vocabulary in SHIPPED_VOCABULARIES:
        for a in vocabulary.attributes:
            lines.add(f"attribute {a.key}")
            add("attribute_part", (f"{a.key}.{p}" for p in a.parts))
            owners = [(a.key, a.fields)] if not a.parts else [(f"{a.key}.{p}", a.fields_for(p)) for p in a.parts]
            for owner, specs in owners:
                add(f"field:{owner}", (f.name for f in specs))
                for f in specs:
                    if f.kind in (FieldKind.ENUM, FieldKind.IDS):
                        add(f"value:{owner}.{f.name}", f.values)
            if a.standing is not None:
                add(f"value:{a.key}.standing", (n.PROVISIONAL,) + a.standing.levels)
        for e in vocabulary.evidence_kinds:
            lines.add(f"evidence_kind {e.id}")
            add(f"field:{e.id}", (f.name for f in e.fields))
        add("field:line", (f.name for f in vocabulary.plan_fields.line_fields))
    for descriptor in shipped_descriptors():
        lines |= stored_name_lines(descriptor)
    return lines


def _order(line: str) -> Tuple[int, str]:
    return NAMESPACE_ORDER.index(line.split(" ", 1)[0].split(":", 1)[0]), line


def _golden() -> Tuple[List[str], List[str]]:
    notes, names = [], []
    for line in GOLDEN.read_text().splitlines():
        (notes if line.startswith("#") or not line.strip() else names).append(line)
    return notes, names


def test_every_stored_name_has_its_line_and_every_line_is_still_stored():
    notes, names = _golden()
    made = generated()
    if os.environ.get("UPDATE_PINS") == "1":
        lines = sorted(set(names) | made, key=_order)
        GOLDEN.write_text("\n".join([note for note in notes if note.startswith("#")] + [""] + lines) + "\n")
        notes, names = _golden()
    gone = sorted(set(names) - made)
    missing = sorted(made - set(names), key=_order)
    assert not gone, "a stored name was changed or removed (a migration from P18, never an edit):\n" + "\n".join(gone)
    assert not missing, "stored names with no line in stored_names.golden; add them:\n" + "\n".join(missing)


def test_every_name_of_the_switch_is_still_stored():
    # The golden test compares the file with the code, so a rename that edits both passes it: the frozen list is what
    # the records on disk were written with.
    frozen = {line for line in FROZEN.read_text().splitlines() if line and not line.startswith("#")}
    assert len(frozen) > 600
    gone = sorted(frozen - generated())
    assert not gone, "names records are stored under (a rename is a migration, never an edit):\n" + "\n".join(gone)


def test_the_generator_reaches_every_record_kind_and_every_enumeration():
    # The golden test compares the file with `generated()`, so a stored name the generator never walks would pass
    # unpinned: every record kind needs its record class here, and every closed enumeration of `names.py` must reach
    # the file under some owner.
    assert set(RECORDS) == set(n.RecordKind)
    tokens = {line.split(" ", 1)[1] for line in generated()}
    enums = [v for v in vars(n).values()
             if isinstance(v, type) and issubclass(v, Enum) and v.__module__ == n.__name__]
    unreached = {e.__name__: sorted(set(_values(e)) - tokens) for e in enums if set(_values(e)) - tokens}
    assert enums and not unreached


def _held(hint: object) -> Set[type]:
    """The dataclasses a type hint names, however deep in it."""
    found = {hint} if isinstance(hint, type) and is_dataclass(hint) else set()
    return found.union(*(_held(a) for a in get_args(hint)))


def test_the_generator_reaches_every_shape_a_record_holds_nested():
    seen: Set[type] = set()
    ahead = {*RECORDS.values(), ProgrammeRoot, PackPart}
    records = set(ahead)
    while ahead:
        cls = ahead.pop()
        seen.add(cls)
        ahead |= set().union(*(_held(hint) for hint in get_type_hints(cls).values())) - seen
    assert seen - records == {*NESTED.values(), Envelope, TurnRef}


def test_the_file_is_sorted_by_namespace_with_no_repeats():
    _, names = _golden()
    assert names == sorted(set(names), key=_order)


# Each repeat is one meaning: a step and what it writes (`plan_check`, `goals`, `unit_plan`, the `plan` record, the
# `sitting` record), a step and the due kind that brings it (`return_entry`, `return_end`, `review`), the intake step
# and the origin of the sitting it opens. A new repeat is a review question, never a silent addition.
ONE_MEANING_REPEATS = {
    "goals": ["attribute", "step"], "intake": ["origin", "step"], "plan": ["record_kind", "step"],
    "plan_check": ["attribute", "step"], "return_end": ["due_kind", "step"], "return_entry": ["due_kind", "step"],
    "review": ["due_kind", "step"], "sitting": ["record_kind", "step"], "unit_plan": ["attribute", "step"],
}


def test_a_token_in_two_namespaces_has_one_meaning():
    _, names = _golden()
    by_token = {}
    for line in names:
        namespace, token = line.split(" ", 1)
        if namespace in ("step", "attribute", "record_kind", "evidence_kind", "origin", "source", "break_kind",
                         "due_kind", "milestone"):
            by_token.setdefault(token, set()).add(namespace)
    repeats = {t: sorted(ns) for t, ns in by_token.items() if len(ns) > 1}
    assert repeats == ONE_MEANING_REPEATS
