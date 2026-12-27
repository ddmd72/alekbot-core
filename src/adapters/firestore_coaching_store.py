"""Firestore `CoachingStorePort`: the coaching kernel's store (COACHING_PLATFORM_RFC §5.2; the shapes and the rules are
`src/domain/coaching/store_calls.py` and `projection.py`, the promises the port's docstring).

Layout (§5.2.2), under the project record `{prefix}projects/{user_id}:{slug}` (`project_record_id`), every name from
`src/domain/coaching/names.py` and pinned in `tests/unit/coaching/stored_names.golden`:

| Path under the project record | Holds |
|---|---|
| `coaching_programme/root` | the programme root, create-once |
| `coaching_values/{val-N}`, `coaching_evidence/{ev-N}`, `coaching_notes/{note-N}`, `coaching_plans/{plan-N}` | the log, create-only |
| `coaching_sittings/{yyyy-mm-dd}:{box}:{seq}` | sittings: open → closed, then only amendments added |
| `coaching_code_findings`, `…_pack_copies`, `…_epochs` (`{find-N}`, `{pc-N}`, `{epoch-N}`), `…_return_marks/{entry}`, `…_contacts_in/{day}:{origin}` | the code kinds, create-only |
| `coaching_code_pack_copies/{pc-N}/parts/{part}` | a copy's parts (`part`, `records`: maps as the type gave them), written with the copy, create-only |
| `coaching_code_day_claims/{yyyy-mm-dd}` | the day claim, its forward-only states |
| `coaching_current/{attribute}`, `coaching_current/{attribute}/keys/{key}` | the projection: the values in force, the anchors and `due`, the day a value falls due (one document per attribute, per key for `keyed: open`) |
| `coaching_current/_latest_evidence`, `_pointer`, `_claims`, `_mirror`, `_plan_run`, `_talk_read` | the small documents |
| `coaching_current/_exit_plan`, `_exit_sitting`, `_last_note` | the record kinds' anchors per step: the exits (the plan record, a sitting's close) and the newest note (a coaching call the step at work follows) |
| `coaching_current/_ids/counters/{counter}` | an id counter (`next`): a record kind's value, or a list attribute's key |

and, per client, `{prefix}coaching_client_days/{user_id}:{yyyy-mm-dd}` (`sent`: the slugs counted that day).

**Encodings.** A log document is the record's envelope and its fields at the top level, under their stored names. A
calendar day (`on`, `performed_on`, a `date` field) is its ISO string `yyyy-mm-dd`: ISO order is calendar order, so
the single-field ranges on `on` and `performed_on` and the composite on `on` are served on the string, it reads as
the day it is in the console, and a day never becomes an instant whose zone could shift it (the convention of
`firestore_project_awaiting_answers.py`). An instant (`at`, `opened_at`, `closed_at`, `created_at`) is a timestamp
(timezone-aware only; it reads back in UTC). A `time` field is its ISO string `hh:mm:ss[.ffffff]`, a wall time with
no zone (an aware time is refused). An `integer` is a 64-bit integer (out of range is refused) and comes back only as
an `int`; a `number` is an integer or a double. Every typed field is encoded and decoded by the kind its owner
declares (`StoreSchema`), so a `date` comes back a `date` whatever text a text field may hold; a field the schema
does not name is kept as stored.

**What this version cannot read** (§5.2.8): a log record of an unknown attribute, evidence kind or box, or with a
typed field that does not decode, is skipped and counted (`Page.skipped`); a projection document's unknown keys and
unreadable entries are kept and written back on every read-modify-write.

**Transactions.** `commit`, `sitting_conditional`, `append_code_record` (its counter or its key), `claim_day`,
`mark_day` and `count_client_day` are transactions; reads come before writes, and a contended one re-runs. The log is
written with `create`, so an existing id aborts the commit (I3); nothing here deletes.

**Reads, counted.** Every read reports the documents Firestore bills to the optional `meter` (a document get, one per
document of a query, one for a query that found none), so the store kit asserts read budgets (§5.2.5) and a run can
log what it read. Queries are single-field equalities or ranges inside one programme's subcollection, except
`history`'s, which the one composite `coaching_values` (`attribute`, `on` desc, `at` desc) serves; `key`, kinds and
`page_by` are filtered in code. No TTL and no `purge_after` on any coaching collection; the client handed in carries
`database=`.
"""
from __future__ import annotations

import collections.abc
from dataclasses import fields as dc_fields, is_dataclass, replace
from datetime import date, datetime, time, timezone
from enum import Enum
from typing import Any, AsyncIterator, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union
from typing import get_args, get_origin, get_type_hints

from google.api_core.exceptions import Aborted
from google.cloud import firestore
from google.cloud.firestore import FieldFilter

from ..domain.coaching.anchors import Anchor, Anchors
from ..domain.coaching.envelope import Envelope
from ..domain.coaching.extension.vocabulary import FieldKind, FieldSpec, KeyKind, field_problems
from ..domain.coaching.ids import day_key, record_id
from ..domain.coaching.names import (CODE_KINDS, COUNTERS_COLLECTION, CURRENT_COLLECTION,
                                     ENGINE, EXIT_DOCUMENTS, ID_COUNTERS, KEYS_COLLECTION, PROGRAMME_COLLECTION,
                                     PROJECTION_FIELDS,
                                     PARTS_COLLECTION, RECORD_COLLECTIONS, ROOT_DOCUMENT, Actor, ClaimState, PlanKind, RecordKind,
                                     SittingStatus)
from ..domain.coaching.plan_run import PlanRunMark
from ..domain.coaching.projection import (DocName, ProjectionDoc, doc_name, exit_of, fold_value, in_force, with_evidence,
                                          with_exit, written_order)
from ..domain.coaching.records import (ContactIn, DayClaim, EpochRecord, EvidenceRecord, NoteRecord,
                                       PackCopy, PackPart, PlanFinding, PlanRecord, ProgrammeRoot, ReturnMark, SittingRecord,
                                       ValueRecord)
from ..domain.coaching.store_calls import (COMMIT_KINDS, Appended, CoachingRecord, CommitNames, CommitReads,
                                           CommitWrites, Committed, MirrorMark, Page, PointerMark, ProjectionRead,
                                           allowed_claim_move, new_sitting_problem, sitting_change_problem)
from ..domain.coaching.store_schema import StoreSchema
from ..domain.coaching.talk_read import TalkReadMark
from ..domain.project import project_record_id
from ..ports.coaching_store_port import Apply, Change, CoachingStorePort, MoveRun, MoveTalk
from ..utils.logger import logger
from ..utils.firestore_transaction import run_transaction

VALUES_COLLECTION = RECORD_COLLECTIONS[RecordKind.VALUE]     # `history`'s collection: the one composite (§5.2.5)
LATEST_EVIDENCE, POINTER, CLAIMS, MIRROR, PLAN_RUN = "_latest_evidence", "_pointer", "_claims", "_mirror", "_plan_run"
TALK_READ = "_talk_read"
_INT64 = 2 ** 63
CLASSES: Mapping[RecordKind, type] = {
    RecordKind.VALUE: ValueRecord, RecordKind.EVIDENCE: EvidenceRecord, RecordKind.NOTE: NoteRecord,
    RecordKind.PLAN: PlanRecord, RecordKind.SITTING: SittingRecord, RecordKind.PLAN_FINDING: PlanFinding,
    RecordKind.PACK_COPY: PackCopy, RecordKind.EPOCH: EpochRecord, RecordKind.DAY_CLAIM: DayClaim,
    RecordKind.RETURN_MARK: ReturnMark, RecordKind.CONTACT_IN: ContactIn,
}
KIND_OF: Mapping[type, RecordKind] = {cls: kind for kind, cls in CLASSES.items()}
_KEYED_CODE_KINDS = (RecordKind.RETURN_MARK, RecordKind.CONTACT_IN)
_APPENDED_KINDS = (RecordKind.PLAN_FINDING, RecordKind.PACK_COPY, RecordKind.EPOCH) + _KEYED_CODE_KINDS


class Unreadable(Exception):
    """A stored value this version cannot read: the record is skipped and counted, never guessed."""


# ----------------------------------------------------------------------------- encoding


def _to_store(value: Any) -> Any:
    """A domain value as Firestore stores it (the module docstring's encodings); TypeError for one it cannot hold."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        if not -_INT64 <= value < _INT64:
            raise TypeError(f"an integer out of the 64-bit range: {value}")
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise TypeError("an instant without a zone is not stored")
        return value
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        if value.tzinfo is not None:
            raise TypeError("a time of day is a wall time, stored with no zone")
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {f.metadata.get("stored_name", f.name): _to_store(getattr(value, f.name)) for f in dc_fields(value)}
    if isinstance(value, Mapping):
        return {str(k): _to_store(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_store(v) for v in value]
    raise TypeError(f"not storable: {type(value).__name__}")


def _typed_to_store(specs: Optional[Tuple[FieldSpec, ...]], values: Mapping[str, Any], owner: str) -> Dict[str, Any]:
    """Typed fields, checked against their declared kinds first (a mistyped value is never stored as another)."""
    if specs is None:
        raise ValueError(f"{owner}: not in this version's schema")
    declared = {spec.name for spec in specs}
    problems = field_problems(specs, {k: v for k, v in values.items() if k in declared})
    if problems:
        raise ValueError(f"{owner}: {'; '.join(problems)}")
    return {name: _to_store(value) for name, value in values.items()}


def _record_doc(record: Any, schema: StoreSchema, package: str = "") -> Dict[str, Any]:
    """A log record's document: the envelope's fields and the record's at the top level."""
    doc: Dict[str, Any] = _to_store(record)
    envelope = doc.pop("envelope", None)
    if envelope is not None:
        doc = {**envelope, **doc}
    if isinstance(record, ValueRecord):
        doc["fields"] = _typed_to_store(schema.value_fields(record.attribute, record.key), record.fields,
                                        f"attribute {record.attribute!r}")
    elif isinstance(record, EvidenceRecord):
        doc["fields"] = _typed_to_store(schema.evidence_fields(record.evidence_kind), record.fields,
                                        f"evidence kind {record.evidence_kind!r}")
    elif isinstance(record, PlanRecord):
        lines = schema.line_fields(package)
        doc["outline"] = [_typed_to_store(lines, entry, "plan line") for entry in record.outline]
    elif isinstance(record, SittingRecord):
        specs = schema.record_fields(record.box)
        doc["record"] = _typed_to_store(specs, record.record, f"box {record.box!r}")
        doc["amendments"] = [{**_to_store(a), "record": _typed_to_store(specs, a.record, f"box {record.box!r}")}
                             for a in record.amendments]
    return doc


# ----------------------------------------------------------------------------- decoding

_HINTS: Dict[type, Dict[str, Any]] = {}


def _hints(cls: type) -> Dict[str, Any]:
    if cls not in _HINTS:
        _HINTS[cls] = get_type_hints(cls)
    return _HINTS[cls]


def _instant(raw: Any) -> datetime:
    if not isinstance(raw, datetime) or raw.tzinfo is None:
        raise Unreadable(f"not an instant: {raw!r}")
    utc = raw.astimezone(timezone.utc)
    return datetime(utc.year, utc.month, utc.day, utc.hour, utc.minute, utc.second, utc.microsecond,
                    tzinfo=timezone.utc)


def _day(raw: Any) -> date:
    if not isinstance(raw, str) or len(raw) != 10:
        raise Unreadable(f"not a calendar day: {raw!r}")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise Unreadable(f"not a calendar day: {raw!r}") from exc


def _from_store(raw: Any, hint: Any) -> Any:
    """`raw` decoded to the type `hint` names (a record class's annotations)."""
    if hint is Any:
        return raw
    origin = get_origin(hint)
    if origin is Union:
        options = [a for a in get_args(hint) if a is not type(None)]
        if raw is None and len(options) < len(get_args(hint)):
            return None
        for option in options:
            if (isinstance(raw, Mapping) and is_dataclass(option)) or (not isinstance(raw, Mapping)
                                                                       and not is_dataclass(option)):
                return _from_store(raw, option)
        raise Unreadable(f"{raw!r} is none of {hint}")
    if origin in (tuple, Tuple):
        args = get_args(hint)
        if not isinstance(raw, list):
            raise Unreadable(f"not a list: {raw!r}")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_from_store(v, args[0]) for v in raw)
        if len(args) != len(raw):
            raise Unreadable(f"not {len(args)} items: {raw!r}")
        return tuple(_from_store(v, a) for v, a in zip(raw, args))
    if origin in (dict, collections.abc.Mapping):
        if not isinstance(raw, Mapping):
            raise Unreadable(f"not a map: {raw!r}")
        return dict(raw)
    if isinstance(hint, type):
        if issubclass(hint, Enum):
            try:
                return hint(raw)
            except ValueError as exc:
                raise Unreadable(f"{raw!r} is no {hint.__name__}") from exc
        if hint is datetime:
            return _instant(raw)
        if hint is date:
            return _day(raw)
        if hint is bool:
            if not isinstance(raw, bool):
                raise Unreadable(f"not a flag: {raw!r}")
            return raw
        if hint is int:
            if not isinstance(raw, int) or isinstance(raw, bool):
                raise Unreadable(f"not an integer: {raw!r}")
            return raw
        if hint is str:
            if not isinstance(raw, str):
                raise Unreadable(f"not text: {raw!r}")
            return raw
        if is_dataclass(hint):
            return _dataclass(hint, raw)
    raise Unreadable(f"no decoder for {hint}")


def _dataclass(cls: type, raw: Any) -> Any:
    if not isinstance(raw, Mapping):
        raise Unreadable(f"not a map for {cls.__name__}: {raw!r}")
    hints = _hints(cls)
    values: Dict[str, Any] = {}
    for f in dc_fields(cls):
        name = f.metadata.get("stored_name", f.name)
        if f.name == "envelope":
            values[f.name] = _dataclass(Envelope, raw)
        elif name in raw:
            values[f.name] = _from_store(raw[name], hints[f.name])
    try:
        return cls(**values)
    except TypeError as exc:
        raise Unreadable(f"a {cls.__name__} misses a field: {exc}") from exc


def _typed_from_store(specs: Optional[Tuple[FieldSpec, ...]], raw: Any) -> Dict[str, Any]:
    """Typed fields decoded by their declared kinds; a name the specs do not declare is kept as stored."""
    if specs is None:
        raise Unreadable("an owner this version does not know")
    if not isinstance(raw, Mapping):
        raise Unreadable(f"typed fields are a map: {raw!r}")
    by_name = {spec.name: spec for spec in specs}
    out: Dict[str, Any] = {}
    for name, value in raw.items():
        spec = by_name.get(name)
        out[name] = value if spec is None or value is None else _typed_value(spec, value)
    return out


def _typed_value(spec: FieldSpec, raw: Any) -> Any:
    kind = spec.kind
    if kind is FieldKind.DATE:
        return _day(raw)
    if kind is FieldKind.TIME:
        if not isinstance(raw, str):
            raise Unreadable(f"{spec.name}: not a time of day: {raw!r}")
        try:
            return time.fromisoformat(raw)
        except ValueError as exc:
            raise Unreadable(f"{spec.name}: not a time of day: {raw!r}") from exc
    if kind is FieldKind.INTEGER:
        if not isinstance(raw, int) or isinstance(raw, bool):
            raise Unreadable(f"{spec.name}: not an integer: {raw!r}")
        return raw
    if kind is FieldKind.NUMBER:
        if not isinstance(raw, (int, float)) or isinstance(raw, bool):
            raise Unreadable(f"{spec.name}: not a number: {raw!r}")
        return raw
    if kind is FieldKind.FLAG:
        if not isinstance(raw, bool):
            raise Unreadable(f"{spec.name}: not a flag: {raw!r}")
        return raw
    if kind is FieldKind.IDS:
        if not isinstance(raw, list) or not all(isinstance(v, str) for v in raw):
            raise Unreadable(f"{spec.name}: not a list of ids: {raw!r}")
        return tuple(raw)
    if not isinstance(raw, str):
        raise Unreadable(f"{spec.name}: not text: {raw!r}")
    return raw


def _record(raw: Any, schema: StoreSchema, package: str = "") -> CoachingRecord:
    """A log document decoded to its record; Unreadable for a kind, an owner or a typed field this version cannot
    read."""
    if not isinstance(raw, Mapping):
        raise Unreadable("a record is a map")
    try:
        kind = RecordKind(raw.get("kind"))
    except ValueError as exc:
        raise Unreadable(f"an unknown record kind {raw.get('kind')!r}") from exc
    record: CoachingRecord = _dataclass(CLASSES[kind], raw)
    if isinstance(record, ValueRecord):
        return replace(record, fields=_typed_from_store(schema.value_fields(record.attribute, record.key),
                                                        record.fields))
    if isinstance(record, EvidenceRecord):
        return replace(record, fields=_typed_from_store(schema.evidence_fields(record.evidence_kind), record.fields))
    if isinstance(record, PlanRecord):
        lines = schema.line_fields(package)
        return replace(record, outline=tuple(_typed_from_store(lines, entry) for entry in record.outline))
    if isinstance(record, SittingRecord):
        specs = schema.record_fields(record.box)
        return replace(record, record=_typed_from_store(specs, record.record),
                       amendments=tuple(replace(a, record=_typed_from_store(specs, a.record))
                                        for a in record.amendments))
    return record


def _anchor(raw: Any) -> Anchor:
    if not isinstance(raw, Mapping):
        raise Unreadable(f"an anchor is a map: {raw!r}")
    return Anchor(id=_from_store(raw.get("id"), str), on=_day(raw.get("on")), at=_instant(raw.get("at")))


def _anchors_doc(anchors: Anchors) -> Dict[str, Any]:
    return {"by_step": {step: _to_store(a) for step, a in anchors.by_step.items()},
            "by_value": [{"field": f, "value": v, **_to_store(a)} for (f, v), a in anchors.by_value.items()]}


def _anchors(raw: Any) -> Anchors:
    if raw is None:
        return Anchors()
    if not isinstance(raw, Mapping):
        raise Unreadable(f"anchors are a map: {raw!r}")
    return Anchors(by_step={step: _anchor(a) for step, a in (raw.get("by_step") or {}).items()},
                   by_value={(e["field"], e["value"]): _anchor(e) for e in (raw.get("by_value") or [])})


_PROJECTION_KEYS = PROJECTION_FIELDS
# Two keys of `ProjectionDoc.kept` the adapter reserves, named after document fields it writes itself, so no stored key
# this version keeps can take them: the stored entries this version cannot read, and the stored keys of a readable
# entry this version does not know (by record id). Both are written back as they were.
_RAW_VALUES, _ENTRY_EXTRAS = "values", "key"


def _extras(raw: Mapping[str, Any], written: Mapping[str, Any]) -> Dict[str, Any]:
    """The top-level keys of a stored record this version did not write (a later version's)."""
    return {k: v for k, v in raw.items() if k not in written}


def _projection(name: DocName, raw: Optional[Mapping[str, Any]], schema: StoreSchema) -> Tuple[ProjectionDoc, int]:
    """A projection document and how many of its entries this version cannot read (kept raw)."""
    if raw is None:
        return ProjectionDoc(name), 0
    values: List[ValueRecord] = []
    unread: List[Any] = []
    extras: Dict[str, Dict[str, Any]] = {}
    for entry in raw.get("values") or []:
        try:
            record = _record(entry, schema)
        except Unreadable:
            unread.append(entry)
            continue
        if isinstance(record, ValueRecord):
            values.append(record)
            extra = _extras(entry, _record_doc(record, schema))
            if extra:
                extras[record.envelope.id] = extra
        else:
            unread.append(entry)
    try:
        anchors = _anchors(raw.get("anchors"))
    except (Unreadable, KeyError) as exc:
        logger.error("[CoachingStore] projection %s: anchors unreadable: %s", name.path, exc)
        raise ValueError(f"the anchors of {name.path!r} do not read: {exc}") from exc
    kept = {k: v for k, v in raw.items() if k not in _PROJECTION_KEYS}
    if unread:
        kept[_RAW_VALUES] = unread
    if extras:
        kept[_ENTRY_EXTRAS] = extras
    return ProjectionDoc(name, tuple(values), anchors, kept), len(unread)


def _due(doc: ProjectionDoc, schema: StoreSchema) -> Optional[str]:
    """The day the key's value falls due, for `values_due`'s query; None when it does not."""
    spec = schema.attribute(doc.name.attribute)
    if spec is None or not spec.due_field:
        return None
    days = [v.fields[spec.due_field].isoformat() for v in doc.values
            if isinstance(v.fields.get(spec.due_field), date) and not v.fields.get(spec.due_unless)]
    return min(days, default=None)


def _projection_doc(doc: ProjectionDoc, schema: StoreSchema) -> Dict[str, Any]:
    kept = dict(doc.kept)
    raw_values = list(kept.pop(_RAW_VALUES, []))
    extras: Mapping[str, Mapping[str, Any]] = kept.pop(_ENTRY_EXTRAS, {})
    return {**kept, "attribute": doc.name.attribute, "key": doc.name.key,
            "values": [{**extras.get(v.envelope.id, {}), **_record_doc(v, schema)} for v in doc.values] + raw_values,
            "anchors": _anchors_doc(doc.anchors), "due": _due(doc, schema)}


def _pointer(raw: Optional[Mapping[str, Any]]) -> Optional[PointerMark]:
    """The stored pointer. A stamp this version cannot read reads as no pointer: nothing moves one it cannot place."""
    if raw is None:
        return None
    try:
        line = raw.get("line")
        return PointerMark(line=_from_store(line, str) if line is not None else None,
                           plan=_from_store(raw.get("plan"), str), version=_from_store(raw.get("version"), int),
                           attempt=_from_store(raw.get("attempt"), int))
    except Unreadable as exc:
        logger.warning("[CoachingStore] the pointer does not read: %s", exc)
        return None


def _mirror(raw: Optional[Mapping[str, Any]]) -> Optional[MirrorMark]:
    if raw is None:
        return None
    try:
        return MirrorMark(mode=_from_store(raw.get("mode"), str), generation=_from_store(raw.get("generation"), int),
                          day=_day(raw.get("day")))
    except Unreadable as exc:
        logger.warning("[CoachingStore] the mirror does not read: %s", exc)
        return None


def _plan_run(raw: Optional[Mapping[str, Any]]) -> Optional[PlanRunMark]:
    """The stored mark of the plan run. One this version cannot read reads as none: it holds nothing."""
    if raw is None:
        return None
    try:
        mark: PlanRunMark = _dataclass(PlanRunMark, raw)
        return mark
    except Unreadable as exc:
        logger.warning("[CoachingStore] the plan run's mark does not read: %s", exc)
        return None


def _talk_read(raw: Optional[Mapping[str, Any]]) -> Optional[TalkReadMark]:
    """The stored mark of the talk to be read. One this version cannot read reads as none, and is an error: the turns it
    names are kept for nobody."""
    if raw is None:
        return None
    try:
        mark: TalkReadMark = _dataclass(TalkReadMark, raw)
        return mark
    except Unreadable as exc:
        logger.error("[CoachingStore] the mark of the talk to be read does not read: %s", exc)
        return None


def _root(raw: Optional[Mapping[str, Any]]) -> Optional[ProgrammeRoot]:
    if raw is None:
        return None
    root: ProgrammeRoot = _dataclass(ProgrammeRoot, raw)
    return root


# ----------------------------------------------------------------------------- the store


class FirestoreCoachingStore(CoachingStorePort):
    """See the module docstring. `projects_collection` is `EnvironmentConfig.projects_collection`,
    `client_days_collection` its `coaching_client_days_collection`; `schema` the kernel's and the registered types'
    vocabularies; `meter` receives the documents each read is billed for."""

    def __init__(self, db_client: Any, projects_collection: str, client_days_collection: str, schema: StoreSchema,
                 meter: Callable[[int], None] = lambda documents: None) -> None:
        self._db = db_client
        self._projects = projects_collection
        self._client_days = client_days_collection
        self._schema = schema
        self._meter = meter

    # -- paths and reads

    def _base(self, user_id: str, slug: str) -> Any:
        return self._db.collection(self._projects).document(project_record_id(user_id, slug))

    def _log(self, base: Any, kind: RecordKind) -> Any:
        return base.collection(RECORD_COLLECTIONS[kind])

    def _current(self, base: Any) -> Any:
        return base.collection(CURRENT_COLLECTION)

    def _doc_ref(self, base: Any, name: DocName) -> Any:
        if "/" in name.attribute or (name.key is not None and ("/" in name.key or not name.key)):
            raise ValueError(f"{name.path!r} cannot name a document (a key holds no '/')")
        ref = self._current(base).document(name.attribute)
        return ref if name.key is None else ref.collection(KEYS_COLLECTION).document(name.key)

    def _counter_ref(self, base: Any, counter: str) -> Any:
        return self._current(base).document(ID_COUNTERS).collection(COUNTERS_COLLECTION).document(counter)

    def _billed(self, documents: int) -> None:
        self._meter(max(1, documents))

    async def _get(self, ref: Any, transaction: Any = None) -> Optional[Dict[str, Any]]:
        snap = await ref.get(transaction=transaction)
        self._billed(1)
        return snap.to_dict() if snap.exists else None

    async def _get_many(self, refs: Sequence[Any], transaction: Any = None) -> Dict[str, Optional[Dict[str, Any]]]:
        """Documents of one parent by id (Firestore promises no order, so they pair by id)."""
        if not refs:
            return {}
        found: Dict[str, Optional[Dict[str, Any]]] = {ref.id: None for ref in refs}
        async for snap in self._db.get_all(list(refs), transaction=transaction):
            found[snap.id] = snap.to_dict() if snap.exists else None
        self._meter(len(refs))
        return found

    async def _query(self, query: Any, transaction: Any = None) -> List[Dict[str, Any]]:
        snaps = await query.get(transaction=transaction)
        self._billed(len(snaps))
        return [snap.to_dict() for snap in snaps]

    def _decoded(self, raws: Iterable[Mapping[str, Any]], package: str = "") -> Tuple[List[CoachingRecord], int]:
        records, skipped = [], 0
        for raw in raws:
            try:
                records.append(_record(raw, self._schema, package))
            except Unreadable as exc:
                skipped += 1
                logger.warning("[CoachingStore] a %s record this version cannot read: %s", raw.get("kind"), exc)
        return records, skipped

    async def _docs(self, base: Any, names: Iterable[DocName], transaction: Any = None
                    ) -> Tuple[Dict[DocName, ProjectionDoc], int]:
        by_parent: Dict[Optional[str], List[DocName]] = {}
        for name in names:
            by_parent.setdefault(None if name.key is None else name.attribute, []).append(name)
        docs: Dict[DocName, ProjectionDoc] = {}
        unread = 0
        for group in by_parent.values():
            raws = await self._get_many([self._doc_ref(base, n) for n in group], transaction)
            for name in group:
                doc, skipped = _projection(name, raws[name.key if name.key is not None else name.attribute],
                                           self._schema)
                docs[name], unread = doc, unread + skipped
        return docs, unread

    async def _package(self, base: Any) -> str:
        root = _root(await self._get(base.collection(PROGRAMME_COLLECTION).document(ROOT_DOCUMENT)))
        return root.package if root is not None else ""

    # -- the root

    async def read_root(self, user_id: str, slug: str) -> Optional[ProgrammeRoot]:
        return _root(await self._get(self._base(user_id, slug).collection(PROGRAMME_COLLECTION).document(ROOT_DOCUMENT)))

    async def create_root(self, user_id: str, slug: str, root: ProgrammeRoot) -> ProgrammeRoot:
        ref = self._base(user_id, slug).collection(PROGRAMME_COLLECTION).document(ROOT_DOCUMENT)

        async def _create(transaction: Any) -> ProgrammeRoot:
            stored = _root(await self._get(ref, transaction))
            if stored is not None:
                return stored
            transaction.create(ref, _to_store(root))
            return root

        result: ProgrammeRoot = await run_transaction(self._db, _create, what="coaching create root")
        logger.info("[CoachingStore] %s:%s root %s", user_id[:8], slug, result.package)
        return result

    # -- the commit

    async def commit(self, user_id: str, slug: str, names: CommitNames, apply: Apply) -> Committed:
        base = self._base(user_id, slug)
        current = self._current(base)

        async def _commit(transaction: Any) -> Committed:
            docs, _ = await self._docs(base, names.docs, transaction)
            counters = await self._get_many([self._counter_ref(base, c) for c in names.counters], transaction)
            small_names = [n for n, wanted in ((POINTER, names.pointer), (MIRROR, names.mirror)) if wanted]
            small = await self._get_many([current.document(n) for n in small_names], transaction)
            open_now: Tuple[SittingRecord, ...] = ()
            open_raw: Dict[str, Dict[str, Any]] = {}
            if names.open_sittings:
                open_raw = {raw.get("id", ""): raw for raw in await self._query(self._open_query(base), transaction)}
                found, _ = self._decoded(open_raw.values())
                open_now = tuple(r for r in found if isinstance(r, SittingRecord))
            that_day: Tuple[SittingRecord, ...] = ()
            if names.sittings_on is not None:
                query = self._log(base, RecordKind.SITTING).where(
                    filter=FieldFilter("performed_on", "==", names.sittings_on.isoformat()))
                found, _ = self._decoded(await self._query(query, transaction))
                that_day = tuple(r for r in found if isinstance(r, SittingRecord))
            told: Tuple[EvidenceRecord, ...] = ()
            if names.evidence_on is not None:
                query = self._log(base, RecordKind.EVIDENCE).where(
                    filter=FieldFilter("on", "==", names.evidence_on.isoformat()))
                found, _ = self._decoded(await self._query(query, transaction))
                told = tuple(r for r in found if isinstance(r, EvidenceRecord))
            counting = in_force(told)
            reads = CommitReads(docs, {c: int((counters.get(c) or {}).get("next", 1)) for c in names.counters},
                                open_now, _pointer(small.get(POINTER)), _mirror(small.get(MIRROR)), that_day, counting,
                                tuple(e for e in told if e not in counting))
            writes = apply(reads)
            values = self._checked(writes.records, writes.sittings, open_now, names.sittings_on, that_day)
            copy_id = self._copy_of(writes)
            # Read what the writes touch that `apply` did not ask for: reads end before the first write.
            wanted = {doc_name(self._schema.attributes[v.attribute], v) for v in values} - set(docs)
            more, _ = await self._docs(base, wanted, transaction)
            docs.update(more)
            evidence = [r for r in writes.records if isinstance(r, EvidenceRecord)]
            latest = await self._get(current.document(LATEST_EVIDENCE), transaction) if evidence else None
            newest = await self._newest_left(base, latest, evidence, transaction)
            plans = [r for r in writes.records if isinstance(r, PlanRecord)]
            closes = [s for s in writes.sittings if exit_of(s) is not None]
            notes = [r for r in writes.records if isinstance(r, NoteRecord)]
            anchored: Tuple[Tuple[RecordKind, Sequence[Any]], ...] = (
                (RecordKind.PLAN, plans), (RecordKind.SITTING, closes), (RecordKind.NOTE, notes))
            exits = await self._get_many([current.document(EXIT_DOCUMENTS[k]) for k, rs in anchored if rs],
                                         transaction)
            opened = [s.envelope.id for s in writes.sittings if s.envelope.id not in open_raw]
            await self._free(base, opened, transaction)
            package = await self._package(base) if plans and any(p.outline for p in plans) else ""

            for record in writes.records:
                kind = KIND_OF[type(record)]
                transaction.create(self._log(base, kind).document(record.envelope.id),
                                   _record_doc(record, self._schema, package))
            for part in writes.pack_parts:
                transaction.create(self._part_ref(base, copy_id, part.part), _to_store(part))
            touched = set()
            for value in values:
                attribute = self._schema.attributes[value.attribute]
                name = doc_name(attribute, value)
                docs[name] = fold_value(docs.get(name, ProjectionDoc(name)), value, attribute)
                touched.add(name)
            for name in touched:
                transaction.set(self._doc_ref(base, name), _projection_doc(docs[name], self._schema))
            for counter, number in reads.counters.items():
                if number != int((counters.get(counter) or {}).get("next", 1)):
                    transaction.set(self._counter_ref(base, counter), {"next": number})
            if evidence:
                self._write_latest(transaction, current, latest, evidence, newest)
            for kind, records in anchored:
                if records:
                    self._write_exit(transaction, current, exits.get(EXIT_DOCUMENTS[kind]), kind, records)
            for sitting in writes.sittings:     # a later version's keys of the stored sitting are kept
                ref, doc = (self._log(base, RecordKind.SITTING).document(sitting.envelope.id),
                            _record_doc(sitting, self._schema))
                if sitting.envelope.id in open_raw:
                    transaction.set(ref, {**open_raw[sitting.envelope.id], **doc})
                else:                           # a new one of the day read: create-only
                    transaction.create(ref, doc)
            if writes.pointer is not None:
                transaction.set(current.document(POINTER), _to_store(writes.pointer))
            if writes.mirror is not None:
                transaction.set(current.document(MIRROR), _to_store(writes.mirror))
            return Committed(written=writes.records, answer=writes.answer)

        result: Committed = await run_transaction(self._db, _commit, what="coaching commit")
        if result.written:
            logger.info("[CoachingStore] %s:%s committed %s", user_id[:8], slug,
                        ", ".join(r.envelope.id for r in result.written))
        return result

    async def _free(self, base: Any, keys: List[str], transaction: Any) -> None:
        """The keys of new sittings, read so that the transaction holds them, whatever the query of the day's sittings
        holds of a document another opener creates meanwhile. One taken since the day's sittings were read is contention:
        the commit runs again over the day as it is now, and its opener is answered with the sitting that is open."""
        if keys:
            log = self._log(base, RecordKind.SITTING)
            taken = await self._get_many([log.document(k) for k in keys], transaction)
            if any(raw is not None for raw in taken.values()):
                raise Aborted("the day's sittings changed after they were read")

    def _checked(self, records: Tuple[CoachingRecord, ...], sittings: Tuple[SittingRecord, ...],
                 open_now: Tuple[SittingRecord, ...], day: Optional[date],
                 that_day: Tuple[SittingRecord, ...]) -> List[ValueRecord]:
        """The commit's records and sittings checked before anything is written; its value records."""
        ids = [r.envelope.id for r in records]
        if len(set(ids)) != len(ids) or not all(ids):
            raise ValueError(f"a commit's records need distinct ids: {ids}")
        for record in records:
            if not isinstance(record, COMMIT_KINDS):
                raise ValueError(f"a commit does not append a {type(record).__name__}")
            if isinstance(record, ValueRecord) and record.attribute not in self._schema.attributes:
                raise ValueError(f"{record.envelope.id}: the attribute {record.attribute!r} is not in the schema")
        read = {s.envelope.id: s for s in open_now}
        taken = {s.envelope.id for s in that_day}
        for sitting in sittings:
            old = read.get(sitting.envelope.id)
            if old is None and (sitting.performed_on != day or sitting.envelope.id in taken):
                raise ValueError("a commit changes only the open sittings it read, or adds one of the day it read: "
                                 f"{sitting.envelope.id}")
            problem = new_sitting_problem(sitting) if old is None else sitting_change_problem(old, sitting)
            if problem:
                raise ValueError(f"{sitting.envelope.id}: {problem}")
        return [r for r in records if isinstance(r, ValueRecord)]

    @staticmethod
    def _copy_of(writes: CommitWrites) -> str:
        """The id of the pack copy the commit's parts belong to, checked before anything is written: the parts are
        exactly the ones it names, so no copy lacks a part."""
        if not writes.pack_parts:
            return ""
        copies = [r for r in writes.records if isinstance(r, PackCopy)]
        if len(copies) != 1 or sorted(copies[0].parts) != sorted(p.part for p in writes.pack_parts):
            raise ValueError("a commit's pack parts are the ones its one pack copy names")
        return copies[0].envelope.id

    def _part_ref(self, base: Any, copy_id: str, part: str) -> Any:
        if not part or "/" in part:
            raise ValueError(f"{part!r} cannot name a pack part")
        return self._log(base, RecordKind.PACK_COPY).document(copy_id).collection(PARTS_COLLECTION).document(part)

    async def read_pack_part(self, user_id: str, slug: str, copy_id: str, part: str) -> Optional[PackPart]:
        raw = await self._get(self._part_ref(self._base(user_id, slug), copy_id, part))
        if raw is None:
            return None
        found: PackPart = _dataclass(PackPart, raw)
        return found

    async def _newest_left(self, base: Any, raw: Optional[Mapping[str, Any]], evidence: List[EvidenceRecord],
                           transaction: Any) -> Dict[str, Optional[EvidenceRecord]]:
        """For each kind whose newest record this commit supersedes: the newest one in force without it, None when there
        is none. Read before anything is written, and only for a kind whose newest record is touched."""
        stored = dict((raw or {}).get("by_kind") or {})
        left: Dict[str, Optional[EvidenceRecord]] = {}
        for kind in sorted({r.evidence_kind for r in evidence}):
            newest = (stored.get(kind) or {}).get("id")
            instead = [r for r in evidence if newest and r.supersedes == newest]
            if not instead:
                continue
            if any(not r.withdrawn for r in instead):       # it stands at the same instant, so it is the newest
                left[kind] = None
                continue
            found, _ = self._decoded(await self._query(self._log(base, RecordKind.EVIDENCE).where(
                filter=FieldFilter("evidence_kind", "==", kind)), transaction))
            held = [r for r in found if isinstance(r, EvidenceRecord)]
            left[kind] = max((r for r in in_force([*held, *evidence]) if r.envelope.id not in {
                e.envelope.id for e in evidence}), key=written_order, default=None)
        return left

    def _write_latest(self, transaction: Any, current: Any, raw: Optional[Mapping[str, Any]],
                      evidence: List[EvidenceRecord], newest: Mapping[str, Optional[EvidenceRecord]]) -> None:
        stored = dict((raw or {}).get("by_kind") or {})
        latest: Dict[str, EvidenceRecord] = {}
        for kind, entry in stored.items():
            try:
                record = _record(entry, self._schema)
                if isinstance(record, EvidenceRecord):
                    latest[kind] = record
            except Unreadable:
                continue        # kept as stored below
        for kind, before in newest.items():
            latest.pop(kind, None)
            stored.pop(kind, None)
            if before is not None:
                latest[kind] = before
        for record in sorted(in_force(evidence), key=written_order):
            latest = with_evidence(latest, record)
        written = {r.envelope.id for r in evidence} | {r.envelope.id for r in newest.values() if r is not None}
        by_kind = {**stored, **{k: _record_doc(r, self._schema) for k, r in latest.items()
                                if r.envelope.id in written}}      # an entry not replaced stays as stored
        transaction.set(current.document(LATEST_EVIDENCE), {**(raw or {}), "by_kind": by_kind})

    def _write_exit(self, transaction: Any, current: Any, raw: Optional[Mapping[str, Any]], kind: RecordKind,
                    records: Sequence[Union[PlanRecord, SittingRecord, NoteRecord]]) -> None:
        anchors = _anchors((raw or {}).get("anchors"))
        for record in records:
            anchor = exit_of(record)
            if anchor is not None:
                anchors = with_exit(anchors, record.envelope.by, anchor)
        transaction.set(current.document(EXIT_DOCUMENTS[kind]), {**(raw or {}), "anchors": _anchors_doc(anchors)})

    # -- the projection and the page reads

    async def read_projection(self, user_id: str, slug: str, attributes: Tuple[str, ...],
                              keys: Optional[Mapping[str, Optional[Tuple[str, ...]]]] = None) -> ProjectionRead:
        base = self._base(user_id, slug)
        current = self._current(base)
        names: List[DocName] = []
        for attribute in attributes:
            spec = self._schema.attribute(attribute)
            if spec is None:
                raise ValueError(f"the attribute {attribute!r} is not in the schema")
            if spec.key_kind is not KeyKind.KEYED_OPEN:
                names.append(DocName(attribute))
        small_ids = [LATEST_EVIDENCE, POINTER, MIRROR] + [EXIT_DOCUMENTS[k] for k in EXIT_DOCUMENTS]
        raws = await self._get_many([current.document(a.attribute) for a in names]
                                    + [current.document(i) for i in small_ids])
        docs: Dict[DocName, ProjectionDoc] = {}
        skipped = 0
        for name in names:
            docs[name], unread = _projection(name, raws[name.attribute], self._schema)
            skipped += unread
        for attribute, wanted in (keys or {}).items():
            listing = self._keys(base, attribute)
            if wanted is None:
                for raw in await self._query(listing):
                    name = DocName(attribute, raw.get("key"))
                    docs[name], unread = _projection(name, raw, self._schema)
                    skipped += unread
            else:
                found, unread = await self._docs(base, [DocName(attribute, k) for k in wanted])
                docs.update(found)
                skipped += unread
        latest: Dict[str, EvidenceRecord] = {}
        for entry in ((raws.get(LATEST_EVIDENCE) or {}).get("by_kind") or {}).values():
            try:
                record = _record(entry, self._schema)
            except Unreadable:
                skipped += 1
                continue
            if isinstance(record, EvidenceRecord):
                latest[record.evidence_kind] = record
        exits = {kind.value: _anchors((raws.get(doc) or {}).get("anchors")) for kind, doc in EXIT_DOCUMENTS.items()
                 if raws.get(doc) is not None}
        return ProjectionRead(docs=docs, exits=exits, latest_evidence=latest,
                              pointer=(raws.get(POINTER) or {}).get("line"), mirror=_mirror(raws.get(MIRROR)),
                              skipped=skipped)

    async def values_by_key(self, user_id: str, slug: str, attribute: str, limit: int) -> Page[ValueRecord]:
        listing = self._keys(self._base(user_id, slug), attribute)
        return await self._in_force(attribute, listing.limit(limit))        # by document id, which is the key

    async def values_of(self, user_id: str, slug: str, attribute: str, keys: Tuple[str, ...]) -> Page[ValueRecord]:
        base = self._base(user_id, slug)
        self._keys(base, attribute)                                 # refuses an attribute with no open keys
        names = [DocName(attribute, key) for key in dict.fromkeys(keys)]
        found, unread = await self._docs(base, names)
        return Page(tuple(v for name in names for v in found[name].values), unread)

    async def values_due(self, user_id: str, slug: str, attribute: str, limit: int) -> Page[ValueRecord]:
        spec = self._schema.attribute(attribute)
        if spec is None or not spec.due_field:
            raise ValueError(f"{attribute!r} declares no date its values fall due on")
        dated = self._keys(self._base(user_id, slug), attribute).where(     # none with nothing due (null)
            filter=FieldFilter("due", ">", "")).order_by("due")
        return await self._in_force(attribute, dated.limit(limit))

    async def _in_force(self, attribute: str, query: Any) -> Page[ValueRecord]:
        values: List[ValueRecord] = []
        skipped = 0
        for raw in await self._query(query):
            doc, unread = _projection(DocName(attribute, raw.get("key")), raw, self._schema)
            values.extend(doc.values)
            skipped += unread
        return Page(tuple(values), skipped)

    def _keys(self, base: Any, attribute: str) -> Any:
        """The key documents of a `keyed: open` attribute."""
        spec = self._schema.attribute(attribute)
        if spec is None or spec.key_kind is not KeyKind.KEYED_OPEN:
            raise ValueError(f"{attribute!r} is no keyed attribute of the schema")
        return self._current(base).document(attribute).collection(KEYS_COLLECTION)

    async def history(self, user_id: str, slug: str, attribute: str, key: Optional[str] = None,
                      since: Optional[date] = None) -> Page[ValueRecord]:
        query = self._base(user_id, slug).collection(VALUES_COLLECTION).where(   # literal: the index walk reads it
            filter=FieldFilter("attribute", "==", attribute))
        if since is not None:
            query = query.where(filter=FieldFilter("on", ">=", since.isoformat()))
        query = query.order_by("on", direction=firestore.Query.DESCENDING).order_by(
            "at", direction=firestore.Query.DESCENDING)
        records, skipped = self._decoded(await self._query(query))
        values = tuple(r for r in records if isinstance(r, ValueRecord) and (key is None or r.key == key))
        return Page(values, skipped)

    async def _since(self, base: Any, kind: RecordKind, day: date, package: str = "") -> Tuple[List[Any], int]:
        query = self._log(base, kind).where(filter=FieldFilter("on", ">=", day.isoformat())).order_by("on")
        records, skipped = self._decoded(await self._query(query), package)
        records.sort(key=lambda r: (r.envelope.on, r.envelope.at, r.envelope.id))
        return records, skipped

    async def evidence_since(self, user_id: str, slug: str, day: date, kinds: Optional[Tuple[str, ...]] = None,
                             page_by: Optional[str] = None, every: bool = False) -> Page[EvidenceRecord]:
        records, skipped = await self._since(self._base(user_id, slug), RecordKind.EVIDENCE, day)
        held = tuple(r for r in records if isinstance(r, EvidenceRecord))
        found = [r for r in (held if every else in_force(held))
                 if kinds is None or r.evidence_kind in kinds]
        if page_by is not None:
            found.sort(key=lambda r: (r.fields.get(page_by) is not None, str(r.fields.get(page_by) or "")))
        return Page(tuple(found), skipped)

    async def evidence_record(self, user_id: str, slug: str, record_id: str) -> Optional[EvidenceRecord]:
        if not record_id or "/" in record_id:
            return None
        raw = await self._get(self._log(self._base(user_id, slug), RecordKind.EVIDENCE).document(record_id))
        found, _ = self._decoded([raw] if raw is not None else [])
        return next((r for r in found if isinstance(r, EvidenceRecord)), None)

    async def notes_since(self, user_id: str, slug: str, day: date) -> Page[NoteRecord]:
        records, skipped = await self._since(self._base(user_id, slug), RecordKind.NOTE, day)
        return Page(tuple(r for r in records if isinstance(r, NoteRecord)), skipped)

    async def plans(self, user_id: str, slug: str, kind: PlanKind, for_: str) -> Page[PlanRecord]:
        base = self._base(user_id, slug)
        package = await self._package(base)
        query = self._log(base, RecordKind.PLAN).where(filter=FieldFilter("plan_kind", "==", kind.value)).where(
            filter=FieldFilter("for", "==", for_))
        records, skipped = self._decoded(await self._query(query), package)
        found = sorted((r for r in records if isinstance(r, PlanRecord)), key=lambda p: p.version)
        return Page(tuple(found), skipped)

    async def plan_versions(self, user_id: str, slug: str, kind: Optional[PlanKind] = None) -> Page[PlanRecord]:
        base = self._base(user_id, slug)
        package = await self._package(base)
        query = self._log(base, RecordKind.PLAN)
        if kind is not None:
            query = query.where(filter=FieldFilter("plan_kind", "==", kind.value))
        records, skipped = self._decoded(await self._query(query), package)
        found = sorted((r for r in records if isinstance(r, PlanRecord)), key=lambda p: (p.plan_kind, p.for_, p.version))
        return Page(tuple(found), skipped)

    def _open_query(self, base: Any) -> Any:
        return self._log(base, RecordKind.SITTING).where(filter=FieldFilter("status", "==", SittingStatus.OPEN.value))

    async def open_sittings(self, user_id: str, slug: str) -> Page[SittingRecord]:
        records, skipped = self._decoded(await self._query(self._open_query(self._base(user_id, slug))))
        found = sorted((r for r in records if isinstance(r, SittingRecord)), key=lambda s: s.envelope.id)
        return Page(tuple(found), skipped)

    async def sittings_since(self, user_id: str, slug: str, day: date) -> Page[SittingRecord]:
        query = self._log(self._base(user_id, slug), RecordKind.SITTING).where(
            filter=FieldFilter("performed_on", ">=", day.isoformat()))
        records, skipped = self._decoded(await self._query(query))
        found = sorted((r for r in records if isinstance(r, SittingRecord)),
                       key=lambda s: (s.performed_on, s.opened_at, s.seq))
        return Page(tuple(found), skipped)

    # -- sittings and the code kinds

    async def sitting_conditional(self, user_id: str, slug: str, key: str, expected: Optional[SittingStatus],
                                  change: Change) -> Optional[SittingRecord]:
        base = self._base(user_id, slug)
        ref = self._log(base, RecordKind.SITTING).document(key)
        current = self._current(base)

        async def _change(transaction: Any) -> Optional[SittingRecord]:
            raws = await self._get_many([ref], transaction)
            small = await self._get_many([current.document(POINTER)], transaction)
            raw = raws[key]
            stored: Optional[SittingRecord] = None
            if raw is not None:
                try:
                    decoded = _record(raw, self._schema)
                except Unreadable as exc:
                    logger.error("[CoachingStore] sitting %s does not read: %s", key, exc)
                    raise ValueError(f"the sitting {key!r} does not read in this version: {exc}") from exc
                if not isinstance(decoded, SittingRecord):
                    raise ValueError(f"{key!r} holds no sitting")
                stored = decoded
            if (stored.status if stored is not None else None) != expected:
                return None
            answer = change(stored, _pointer(small.get(POINTER)))
            if answer is None:
                return None
            new = answer.record
            if new.envelope.id != key:
                raise ValueError(f"a sitting is written under its own key: {new.envelope.id} at {key}")
            problem = sitting_change_problem(stored, new)
            if problem:
                raise ValueError(f"{key}: {problem}")
            closing = exit_of(new) is not None and (stored is None or exit_of(stored) is None)
            exit_raw = await self._get(current.document(EXIT_DOCUMENTS[RecordKind.SITTING]), transaction) \
                if closing else None
            transaction.set(ref, {**(raw or {}), **_record_doc(new, self._schema)})   # a later version's keys kept
            if closing:
                self._write_exit(transaction, current, exit_raw, RecordKind.SITTING, [new])
            if answer.pointer is not None:
                transaction.set(current.document(POINTER), _to_store(answer.pointer))
            return new

        result: Optional[SittingRecord] = await run_transaction(self._db, _change, what="coaching sitting conditional")
        logger.info("[CoachingStore] %s:%s sitting %s: %s", user_id[:8], slug, key,
                    result.status.value if result is not None else "not changed")
        return result

    async def append_code_record(self, user_id: str, slug: str, record: CoachingRecord,
                                 key: Optional[str] = None) -> Appended:
        kind = KIND_OF.get(type(record))
        if kind not in _APPENDED_KINDS:
            raise ValueError(f"append_code_record does not take a {type(record).__name__}")
        if key is None and kind in _KEYED_CODE_KINDS:
            raise ValueError(f"a {kind.value} is create-only by its key")
        base = self._base(user_id, slug)
        log = self._log(base, kind)
        counter = self._counter_ref(base, kind.value)

        async def _append(transaction: Any) -> Appended:
            if key is not None:
                stored = await self._get(log.document(key), transaction)
                if stored is not None:
                    return Appended(_record(stored, self._schema), created=False)
                written = replace(record, envelope=replace(record.envelope, id=key))
            else:
                number = int((await self._get(counter, transaction) or {}).get("next", 1))
                written = replace(record, envelope=replace(record.envelope, id=record_id(kind, number)))
                transaction.set(counter, {"next": number + 1})
            transaction.create(log.document(written.envelope.id), _record_doc(written, self._schema))
            return Appended(written, created=True)

        result: Appended = await run_transaction(self._db, _append, what="coaching append code record")
        logger.info("[CoachingStore] %s:%s %s %s %s", user_id[:8], slug, kind.value, result.record.envelope.id,
                    "appended" if result.created else "already there")
        return result

    async def records_on(self, user_id: str, slug: str, kind: RecordKind, since: date) -> Page[CoachingRecord]:
        if kind not in CODE_KINDS:
            raise ValueError(f"records_on reads the code kinds, not {kind.value}")
        records, skipped = await self._since(self._base(user_id, slug), kind, since)
        return Page(tuple(records), skipped)

    # -- the day claim and the client day

    async def claim_day(self, user_id: str, slug: str, day: date, now: datetime, task: str = "") -> Optional[DayClaim]:
        base = self._base(user_id, slug)
        claims_ref = self._current(base).document(CLAIMS)
        ref = self._log(base, RecordKind.DAY_CLAIM).document(day_key(day))

        async def _claim(transaction: Any) -> Optional[DayClaim]:
            raws = await self._get_many([claims_ref], transaction)
            raw = (await self._get_many([ref], transaction))[ref.id]
            last_raw = (raws[CLAIMS] or {}).get("last_claimed_on")
            last = _day(last_raw) if last_raw is not None else None
            if last is not None and day < last:
                return None
            if raw is not None:
                stored = _record(raw, self._schema)
                if not isinstance(stored, DayClaim) or stored.state != ClaimState.RELEASED.value:
                    return None
                claim = replace(stored, state=ClaimState.CLAIMED.value, attempt=stored.attempt + 1,
                                task=task or stored.task, envelope=replace(stored.envelope, at=now))
            else:
                claim = DayClaim(envelope=Envelope(id=day_key(day), kind=RecordKind.DAY_CLAIM.value, form_version=1,
                                                   on=day, at=now, by=ENGINE, actor=Actor.CODE.value),
                                 day=day, state=ClaimState.CLAIMED.value, attempt=1, task=task)
            transaction.set(ref, {**(raw or {}), **_record_doc(claim, self._schema)})
            transaction.set(claims_ref, {**(raws[CLAIMS] or {}),
                                         "last_claimed_on": max(day, last or day).isoformat()})
            return claim

        result: Optional[DayClaim] = await run_transaction(self._db, _claim, what="coaching claim day")
        logger.info("[CoachingStore] %s:%s claim %s: %s", user_id[:8], slug, day.isoformat(),
                    f"attempt {result.attempt}" if result is not None else "refused")
        return result

    async def mark_day(self, user_id: str, slug: str, day: date, expected: ClaimState, state: ClaimState,
                       invited: bool = False) -> bool:
        if not allowed_claim_move(expected, state):
            raise ValueError(f"a day claim never moves from {expected.value} to {state.value}")
        ref = self._log(self._base(user_id, slug), RecordKind.DAY_CLAIM).document(day_key(day))

        async def _mark(transaction: Any) -> bool:
            raw = await self._get(ref, transaction)
            if raw is None or raw.get("state") != expected.value:
                return False
            transaction.set(ref, {**raw, "state": state.value, **({"invited": True} if invited else {})})
            return True

        moved: bool = await run_transaction(self._db, _mark, what="coaching mark day")
        logger.info("[CoachingStore] %s:%s claim %s %s -> %s: %s", user_id[:8], slug, day.isoformat(), expected.value,
                    state.value, "moved" if moved else "not moved")
        return moved

    async def count_client_day(self, user_id: str, day: date, slug: str, limit: int) -> bool:
        ref = self._db.collection(self._client_days).document(f"{user_id}:{day.isoformat()}")

        async def _count(transaction: Any) -> bool:
            raw = await self._get(ref, transaction) or {}
            sent = list(raw.get("sent") or [])
            if slug in sent:
                return True
            if len(sent) >= limit:
                return False
            transaction.set(ref, {**raw, "sent": sent + [slug]})
            return True

        counted: bool = await run_transaction(self._db, _count, what="coaching count client day")
        logger.info("[CoachingStore] %s client day %s: %s %s", user_id[:8], day.isoformat(), slug,
                    "counted" if counted else f"refused at the limit {limit}")
        return counted

    # -- the plan run's mark

    async def plan_run(self, user_id: str, slug: str) -> Optional[PlanRunMark]:
        return _plan_run(await self._get(self._current(self._base(user_id, slug)).document(PLAN_RUN)))

    async def move_plan_run(self, user_id: str, slug: str, move: MoveRun) -> Optional[PlanRunMark]:
        ref = self._current(self._base(user_id, slug)).document(PLAN_RUN)

        async def _move(transaction: Any) -> Optional[PlanRunMark]:
            mark = move(_plan_run(await self._get(ref, transaction)))
            if mark is not None:
                transaction.set(ref, _to_store(mark))
            return mark

        moved: Optional[PlanRunMark] = await run_transaction(self._db, _move, what="coaching move plan run")
        logger.info("[CoachingStore] %s:%s plan run: %s", user_id[:8], slug, moved.state if moved is not None else "stays")
        return moved

    # -- the mark of the talk to be read

    async def talk_read(self, user_id: str, slug: str) -> Optional[TalkReadMark]:
        return _talk_read(await self._get(self._current(self._base(user_id, slug)).document(TALK_READ)))

    async def move_talk_read(self, user_id: str, slug: str, move: MoveTalk) -> Optional[TalkReadMark]:
        ref = self._current(self._base(user_id, slug)).document(TALK_READ)

        async def _move(transaction: Any) -> Optional[TalkReadMark]:
            mark = move(_talk_read(await self._get(ref, transaction)))
            if mark is not None:
                transaction.set(ref, _to_store(mark))
            return mark

        moved: Optional[TalkReadMark] = await run_transaction(self._db, _move, what="coaching move talk read")
        logger.info("[CoachingStore] %s:%s talk read: %s", user_id[:8], slug,
                    f"{moved.state}, {len(moved.waiting)} waiting" if moved is not None else "stays")
        return moved

    # -- the data export

    async def programme_records(self, user_id: str, slug: str) -> AsyncIterator[CoachingRecord]:
        base = self._base(user_id, slug)
        package = await self._package(base)
        for kind in RECORD_COLLECTIONS:
            async for snap in self._log(base, kind).stream():
                self._billed(1)
                records, _ = self._decoded([snap.to_dict()], package)
                for record in records:
                    yield record
