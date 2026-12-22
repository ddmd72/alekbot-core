"""The copy of a type's pack into a programme, and the version its evidence names (COACHING_PLATFORM_RFC §5.2.3, §5.5.7).
Pure: stdlib and domain.

**When a copy is made** (`copy_point`, `with_copy`), in the commit of the write that calls for it, never before or after:
- `start`: a write of an attribute the type's `select` reads (`PackSpec.select_by`), when `select` names a pack over the
  values as they stand after the write and the programme has no copy yet. A programme whose pack is known late is
  copied then.
- `frame`: a frame's first programme plan (version 1 of that frame), when `select` names a pack. It `serves` the frame.

The commit writes the `pack_copy` record and every part it names together, so no copy names a part it lacks, and a body
that runs again builds them again from its own reads. Whether a copy exists is read from the id counter of its kind in
the same transaction, so two writes at once leave one first copy. A refused item copies nothing. The coach's answer does
not name the copy: it is code's record.

**The version evidence names** (`version_in_force`): an evidence kind that declares the integer field `pack_version` gets
it from the copy that serves the frame in force, else from the newest copy (before a frame's first plan, the one made at
`start`; `copy_in_force`, which a page that shows a part reads by too); with no copy the evidence is stored without it, never refused. A pack that changes in the middle of a frame
reaches the programme at the next copy.

Public interface:
    copy_point(pack, op, args) -> Optional[str]
    with_copy(pack, point, day, envelope, names, apply) -> (names, apply)
    copy_in_force(copies, frame) -> Optional[PackCopy]
    names_version(kind) -> bool, version_in_force(copies, frame) -> Optional[int]
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

from .envelope import Envelope
from .extension.pack import PackSpec
from .extension.vocabulary import EvidenceKind
from .facts import Facts
from .ids import record_id
from .names import PACK_COPY_AT_FRAME, PACK_COPY_AT_START, PACK_VERSION, PROGRAMME_PLAN, RecordKind
from .projection import DocName
from .records import PackCopy, PackPart, PlanRecord, ValueRecord
from .store_calls import CommitNames, CommitReads, CommitWrites
from .write_call import Op

COPIED_WHY = "the pack {pack}, version {version}, copied for {serves}"
_COPY = RecordKind.PACK_COPY.value
_Apply = Callable[[CommitReads], CommitWrites]


def copy_point(pack: PackSpec, op: Optional[Op], args: Mapping[str, Any]) -> Optional[str]:
    """The copy point the item may reach, None for an item that reaches none (it reads nothing more)."""
    if op is Op.PLAN and str(args.get("kind") or "").strip() == PROGRAMME_PLAN:
        return PACK_COPY_AT_FRAME if PACK_COPY_AT_FRAME in pack.copy_points else None
    if op in (Op.SET, Op.ADD) and str(args.get("attribute") or "").strip() in pack.select_by:
        return PACK_COPY_AT_START if PACK_COPY_AT_START in pack.copy_points else None
    return None


def _served(point: str, reads: CommitReads, writes: CommitWrites) -> Optional[str]:
    """What the copy due with `writes` serves, None when none is due."""
    if not writes.records:
        return None
    if point == PACK_COPY_AT_START:
        return PACK_COPY_AT_START if reads.counters[_COPY] == 1 else None
    return next((r.for_ for r in writes.records if isinstance(r, PlanRecord) and r.version == 1), None)


def _after(pack: PackSpec, day: date, reads: CommitReads, writes: CommitWrites) -> Facts:
    """The values `select` reads, as they stand after `writes`."""
    values: Dict[str, Tuple[ValueRecord, ...]] = {}
    for name in pack.select_by:
        written = tuple(r for r in writes.records if isinstance(r, ValueRecord) and r.attribute == name)
        keys = {r.key for r in written}
        values[name] = tuple(v for v in reads.doc(DocName(name)).values if v.key not in keys) + written
    return Facts(day=day, values=values)


def with_copy(pack: PackSpec, point: str, day: date, envelope: Callable[[str, str], Envelope], names: CommitNames,
              apply: _Apply) -> Tuple[CommitNames, _Apply]:
    """The item's commit with the copy it may call for (module docstring): one counter and the documents of `select_by`
    read beside its own. `envelope(id, why)` is code's envelope for the record."""
    docs = names.docs + tuple(d for d in (DocName(a) for a in pack.select_by) if d not in names.docs)

    def copying(reads: CommitReads) -> CommitWrites:
        writes = apply(reads)
        serves = _served(point, reads, writes)
        code = pack.select(_after(pack, day, reads, writes)) if serves is not None else None
        content = pack.copy(code) if code is not None else None
        if serves is None or code is None or content is None:
            return writes
        parts = tuple(PackPart(part, records) for part, records in content.parts.items())
        why = COPIED_WHY.format(pack=code, version=content.version, serves=serves)
        copy = PackCopy(envelope=envelope(record_id(RecordKind.PACK_COPY, reads.allocate(_COPY)), why), pack=code,
                        pack_version=content.version, serves=serves, parts=tuple(p.part for p in parts))
        return replace(writes, records=writes.records + (copy,), pack_parts=parts)

    return replace(names, docs=docs, counters=names.counters + (_COPY,)), copying


def names_version(kind: EvidenceKind) -> bool:
    return any(spec.name == PACK_VERSION for spec in kind.fields)


def copy_in_force(copies: Sequence[PackCopy], frame: Optional[str]) -> Optional[PackCopy]:
    """The copy the programme works by now; `copies` oldest first (module docstring)."""
    serving = [c for c in copies if frame and c.serves == frame] or list(copies)
    return serving[-1] if serving else None


def version_in_force(copies: Sequence[PackCopy], frame: Optional[str]) -> Optional[int]:
    """The pack version evidence written now is judged by; `copies` oldest first (module docstring)."""
    copy = copy_in_force(copies, frame)
    return copy.pack_version if copy is not None else None
