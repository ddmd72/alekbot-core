"""The owner inbox's intake: how a box takes records from outside through its write-only door (`/inbox-mcp`).

A **box** is an owner-inbox item type that opts into the intake by declaring an `InboxIntakeSpec` next to its policy (in
its registration, `composition/owner_inbox_types.py`): what a record of the box is (`parse`, the record format and its
validation), how many records it takes (`IntakeCaps`) and the one line the consent page shows about what a connection
to it may do (`IntakeBox`). A connection is one OAuth grant bound to one box: it can only put records into that box and
reads nothing. Records that arrive this way are data from outside, never the owner's own words, so a box's type declares
`Provenance.OUTSIDE` (`InboxIntakeSpec.check_policy`).

The answer to each record is one of a closed set (`IntakeAnswer`), given as a fixed text (`inbox_intake_texts.py`): no
record content, no id of another record, no exception text. `duplicate` is decided per connection: the source's record
id is namespaced by the grant before it reaches the inbox (`connection_source_id`), so it never tells one connection
that another sent the same id.

Waived on purpose (one concept, several small types): the box, its caps, its spec, the parsed record, the refusal, the
answers and the connection.

Public interface:
    IntakeAnswer, IntakeBox, IntakeCaps, IntakeRecord, RecordRefused, InboxIntakeSpec, IntakeConnection
    connection_source_id(grant_id, source_id) -> str
    record_body_hash(payload) -> str
    SentRecords, records_sent(raw) -> SentRecords
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Callable, List, Mapping, Tuple

from .owner_inbox_policy import InboxTypePolicy, Provenance

DAY_S = 86400       # the window of both daily caps: a UTC day, aligned to the epoch (`WindowCounter`)


class IntakeAnswer(str, Enum):
    """What happened to one record; the only answers the door gives."""
    ACCEPTED = "accepted"       # stored in the box
    DUPLICATE = "duplicate"     # this connection already sent a record with this source id: nothing stored
    LIMIT = "limit"             # a cap (per call, per connection per day, per box per day) is reached: nothing stored
    REFUSED = "refused"         # not a record of the box, or the connection may not put now: nothing stored
    ERROR = "error"             # it could not be stored now: nothing is known to be stored


@dataclass(frozen=True)
class IntakeBox:
    """What the consent page and the authorization service know of a box: its id (the item type id), its name and the
    one line that says what a connection to it may do."""
    box: str
    title: str
    consent_line: str


@dataclass(frozen=True)
class IntakeCaps:
    """How many records a box takes: in one call, from one connection in a day, and from all its connections of one user
    in a day. A connection's flood exhausts its own cap first, so the box cap must be the larger: then one connection
    over its cap leaves the others room."""
    per_call: int
    per_connection_per_day: int
    per_box_per_day: int

    def __post_init__(self) -> None:
        if min(self.per_call, self.per_connection_per_day, self.per_box_per_day) < 1:
            raise ValueError("every intake cap is at least 1")
        if self.per_box_per_day <= self.per_connection_per_day:
            raise ValueError("the box cap must exceed the connection cap, or one connection could fill the box")


@dataclass(frozen=True)
class IntakeRecord:
    """One record as the box keeps it: the source's own id, when the thing happened, the payload the item stores and the
    hash that tells a resend from a different record under the same id."""
    source_id: str
    occurred_at: datetime   # timezone-aware
    payload: Mapping[str, Any]
    body_hash: str


class RecordRefused(ValueError):
    """The record is not a record of the box. `reason` is a fixed code for the log, never record content."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class InboxIntakeSpec:
    """A box's intake: `parse` turns one record as sent into an `IntakeRecord` or raises `RecordRefused`; `format_text`
    explains the record to the model that sends it (it joins the tool's description)."""
    box: IntakeBox
    caps: IntakeCaps
    format_text: str
    parse: Callable[[Any], IntakeRecord]

    def check_policy(self, policy: InboxTypePolicy) -> None:
        """A box holds data from outside: its type must declare `Provenance.OUTSIDE`."""
        if policy.invariants.provenance is not Provenance.OUTSIDE:
            raise ValueError(f"the intake box {self.box.box!r} must hold outside data (Provenance.OUTSIDE)")


@dataclass(frozen=True)
class IntakeConnection:
    """Who puts: the verified token's user and account, its grant (the connection), its client and the box it is bound
    to. Never taken from a tool argument."""
    user_id: str
    account_id: str
    grant_id: str
    client_id: str
    client_name: str
    box: str


def connection_source_id(grant_id: str, source_id: str) -> str:
    """The item's source id: the source's own id under its connection, so a duplicate is one connection's own."""
    return f"{grant_id}:{source_id}"


def record_body_hash(payload: Mapping[str, Any]) -> str:
    """The hash of a record's fields (sorted keys): the same record sent again hashes the same."""
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SentRecords:
    """The records of one call as sent, before any is read (the tool's parameter after its liberal normaliser)."""
    records: Tuple[Any, ...]


def records_sent(raw: Any) -> SentRecords:
    """Whatever the client sent as the records, liberally: a list is its elements, a JSON array or object in a string is
    parsed, one object is one record, nothing is none; anything else is one record (which the box then refuses). Never
    raises."""
    if raw is None:
        return SentRecords(())
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return SentRecords(())
        try:
            raw = json.loads(stripped)
        except ValueError:
            return SentRecords((raw,))
    elements: List[Any] = list(raw) if isinstance(raw, (list, tuple)) else [raw]
    return SentRecords(tuple(elements))
