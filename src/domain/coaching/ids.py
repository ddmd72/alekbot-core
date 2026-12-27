"""The kernel's id maker (COACHING_PLATFORM_RFC §5.2.3, §5.6.4). Pure: stdlib and domain.

Every id code makes starts with a small letter (`val-231`, `goal-3`, `epoch-2`) or a digit (a sitting key
`2027-03-08:lesson:1`, a day claim `2027-03-08`), so no kernel id can parse as a pack item (pack ids start with a
capital) and the reference resolver tells the two apart by the first character. No id contains `/`, so every one is a
valid Firestore document id.

Public interface:
    RECORD_PREFIXES                         record kind -> its id prefix
    record_id(kind, n), entry_id(prefix, n)  `<prefix>-<n>`
    sitting_key(day, box, seq)              `<yyyy-mm-dd>:<box>:<seq>`
    sitting_day(key)                        the client day of such a key, None for a text that begins with none
    day_key(day), contact_key(day, origin)  the day claim's and an inbound contact's keys
    is_kernel_id(text)                      the first-character rule
"""
from __future__ import annotations

import re
from datetime import date
from typing import Mapping, Optional

from .names import RecordKind

RECORD_PREFIXES: Mapping[RecordKind, str] = {
    RecordKind.VALUE: "val",
    RecordKind.EVIDENCE: "ev",
    RecordKind.NOTE: "note",
    RecordKind.PLAN: "plan",
    RecordKind.PLAN_FINDING: "find",
    RecordKind.PACK_COPY: "pc",
    RecordKind.EPOCH: "epoch",
}
_PREFIX = re.compile(r"[a-z][a-z_]*")
_NAME = re.compile(r"[a-z][a-z0-9_]*(:[a-z][a-z0-9_]*)?")


def entry_id(prefix: str, n: int) -> str:
    """The id of the n-th entry (or record) under `prefix`, counted from 1."""
    if not _PREFIX.fullmatch(prefix):
        raise ValueError(f"an id prefix is small letters: {prefix!r}")
    if n < 1:
        raise ValueError(f"ids count from 1: {n}")
    return f"{prefix}-{n}"


def record_id(kind: RecordKind, n: int) -> str:
    """The id of the n-th record of `kind`; a sitting, a day claim and an inbound contact are keyed instead."""
    return entry_id(RECORD_PREFIXES[kind], n)


def sitting_key(day: date, box: str, seq: int) -> str:
    """A sitting record's key: its client day, its box and its sequence number in that box on that day (ruling 12)."""
    if not _NAME.fullmatch(box) or seq < 1:
        raise ValueError(f"a sitting key takes a box name and a sequence from 1: {box!r}, {seq}")
    return f"{day.isoformat()}:{box}:{seq}"


def sitting_day(key: str) -> Optional[date]:
    try:
        return date.fromisoformat(key.partition(":")[0])
    except ValueError:
        return None


def day_key(day: date) -> str:
    return day.isoformat()


def contact_key(day: date, origin: str) -> str:
    if not _NAME.fullmatch(origin):
        raise ValueError(f"an origin is a stored name: {origin!r}")
    return f"{day.isoformat()}:{origin}"


def is_kernel_id(text: str) -> bool:
    """True when `text` has the shape of an id code makes: it starts with a small letter or a digit and holds no
    `/`."""
    return bool(text) and (text[0].islower() or text[0].isdigit()) and "/" not in text
