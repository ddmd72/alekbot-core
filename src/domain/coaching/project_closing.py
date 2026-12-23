"""The close of a programme's project and its opening again, as the programme's own record holds them (COACHING_PLATFORM_RFC
§5.7 row 5). Pure.

The host keeps a close on the project's record and clears it when the project is opened again, so without this nothing a
coach reads says that there was one: a course goes on after weeks as if nothing had happened. Every type's programme has
the same gap, so the kernel writes it, never a type: one value of `project_closed` at the opening (hook 5's kernel part,
`programme_lifecycle.py`), by code alone, with `closed_on`, the outcome it was closed with and `opened_on`. Nothing is
written at the close: until the opening nobody reads the programme, and the host's record still holds the close then.

Both days are the client's, the first of the instant the host stored. An opening told twice on one day writes one value.
The log of the attribute keeps every pair, its latest stands on `client/programme.md`, and a chat's summary says it for
the recent days after the opening (`strands.programme`). It is a fact with two days and says nothing of what to do about it.

Public interface:
    opening_writes(reads, at, closed_on, outcome, opened_on) -> CommitWrites     nothing when the value in force says it
    OPENING_NAMES                       what its commit reads
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Final

from .envelope import FORM_VERSION, Envelope
from .ids import record_id
from .names import ENGINE, PROJECT_CLOSED, Actor, RecordKind
from .projection import DocName
from .records import ValueRecord
from .store_calls import CommitNames, CommitReads, CommitWrites

_DOC: Final[DocName] = DocName(PROJECT_CLOSED)
OPENING_NAMES: Final[CommitNames] = CommitNames(docs=(_DOC,), counters=(RecordKind.VALUE.value,))
OPENED_WHY: Final[str] = "the client opened the closed project again"


def opening_writes(reads: CommitReads, at: datetime, closed_on: date, outcome: str, opened_on: date) -> CommitWrites:
    value, fields = reads.doc(_DOC).value(), {"closed_on": closed_on, "outcome": outcome, "opened_on": opened_on}
    if value is not None and dict(value.fields) == fields:
        return CommitWrites()
    rid = record_id(RecordKind.VALUE, reads.allocate(RecordKind.VALUE.value))
    return CommitWrites(records=(ValueRecord(
        envelope=Envelope(id=rid, kind=RecordKind.VALUE.value, form_version=FORM_VERSION, on=opened_on, at=at, by=ENGINE,
                          actor=Actor.CODE.value, why=OPENED_WHY),
        attribute=PROJECT_CLOSED, fields=fields),))
