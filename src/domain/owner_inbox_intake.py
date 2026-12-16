"""The owner inbox's intake: a mailbox. Sources send envelopes into a box through the write-only door `/inbox-mcp`.

The owner's model (2026-12-15): the inbox is a mailbox. It sets no rules for how an envelope is labelled; it receives
envelopes (sometimes parcels), so only the form of what is sent is fixed (`inbox_envelope.py`), and the box has limits.
What an envelope says is the source's own business: the assistant sorts it later with the owner, duplicates included,
so the intake neither validates content nor deduplicates (every envelope accepted is its own item).

A **box** is an owner-inbox item type that opts into the intake by declaring an `InboxIntakeSpec` next to its policy (in
its registration, `composition/owner_inbox_types.py`): its name and consent line (`IntakeBox`), what it is for (`about`,
read by the model that sends), its caps (`IntakeCaps`), the attachment kinds it ACCEPTS (checked by content,
`attachment_kind.kind_of`) and the formats it RECOMMENDS, each with the reason a sender should prefer it. The type
itself (its policy, its prepare and its later skill) is the box's instruction; the spec only describes the door. A
connection is one OAuth grant or one inbox key (`inbox_key.py`, only into a box whose spec sets `bearer_keys`, which must
not wake the bot) bound to one box: it can only send into that box and reads nothing. What arrives this way
is data from outside, never the owner's own words, so a box's type declares `Provenance.OUTSIDE` (`check_policy`).

The answer to each envelope is one of a closed set (`IntakeAnswer`; a full number is masked, not refused:
`ACCEPTED_MASKED`), a refusal with one reason of a closed set
(`RefusalReason`), each a fixed text (`inbox_intake_texts.py`): about that envelope only, never about stored items, no
echo of what was sent, no exception text.

Waived on purpose (one concept, several small types): the answers, the refusal reasons, a verdict, the box, its caps,
a recommended format, the spec, the connection and the envelopes as sent.

Public interface:
    DAY_S, IntakeAnswer, RefusalReason, Verdict, IntakeBox, IntakeCaps, RecommendedFormat, InboxIntakeSpec,
    IntakeConnection, SentEnvelopes
    envelopes_sent(raw) -> SentEnvelopes
"""
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, List, Optional, Tuple

from .attachment_kind import AttachmentKind
from .owner_inbox_policy import InboxTypePolicy, Provenance

DAY_S = 86400       # the window of both daily caps: a UTC day, aligned to the epoch (`WindowCounter`)


class IntakeAnswer(str, Enum):
    """What happened to one envelope; the only answers the door gives."""
    ACCEPTED = "accepted"       # stored in the box as an item of its own
    # stored, with a full card number or IBAN in its text or a text file masked to the last four (`prohibited_content`)
    ACCEPTED_MASKED = "accepted_masked"
    LIMIT = "limit"             # a cap (per call, per connection per day, per box per day) is reached: nothing stored
    REFUSED = "refused"         # the envelope (or the call) is refused for a `RefusalReason`: nothing stored
    ERROR = "error"             # it could not be stored now: nothing is known to be stored


class RefusalReason(str, Enum):
    """Why an envelope, or a whole call, was refused: about what was sent only, never about what the box holds."""
    NO_ENVELOPE = "no_envelope"                     # the call carried no envelope (the whole call)
    CONNECTION = "connection"                       # this connection may not send now (the whole call, or its box)
    NOT_AN_ENVELOPE = "not_an_envelope"             # not an object, or a field of another type than its form says
    EMPTY = "empty"                                 # neither text nor an attachment
    TEXT_TOO_LONG = "text_too_long"
    TOO_MANY_ATTACHMENTS = "too_many_attachments"
    ATTACHMENTS_TOO_LARGE = "attachments_too_large"
    NOT_DECODABLE = "not_decodable"                 # an attachment's data is not base64, or decodes to nothing
    KIND_NOT_ACCEPTED = "kind_not_accepted"         # an attachment's content is no kind this box accepts


@dataclass(frozen=True)
class Verdict:
    """One envelope's answer: `reason` is set exactly when the answer is `refused`."""
    answer: IntakeAnswer
    reason: Optional[RefusalReason] = None

    def __post_init__(self) -> None:
        if (self.answer is IntakeAnswer.REFUSED) != (self.reason is not None):
            raise ValueError("a refusal carries a reason and nothing else does")

    @classmethod
    def refused(cls, reason: RefusalReason) -> "Verdict":
        return cls(IntakeAnswer.REFUSED, reason)


@dataclass(frozen=True)
class IntakeBox:
    """What the consent page and the authorization service know of a box: its id (the item type id), its name and the
    one line that says what a connection to it may do."""
    box: str
    title: str
    consent_line: str


@dataclass(frozen=True)
class IntakeCaps:
    """How many envelopes a box takes: in one call, from one connection in a day, and from all its connections of one
    user in a day. A connection's flood exhausts its own cap first, so the box cap must be the larger: then one
    connection over its cap leaves the others room."""
    per_call: int
    per_connection_per_day: int
    per_box_per_day: int

    def __post_init__(self) -> None:
        if min(self.per_call, self.per_connection_per_day, self.per_box_per_day) < 1:
            raise ValueError("every intake cap is at least 1")
        if self.per_box_per_day <= self.per_connection_per_day:
            raise ValueError("the box cap must exceed the connection cap, or one connection could fill the box")


@dataclass(frozen=True)
class RecommendedFormat:
    """A format a box recommends, in words a sending model reads (`what`), with the reason to prefer it (`why`)."""
    what: str
    why: str


@dataclass(frozen=True)
class InboxIntakeSpec:
    """A box's intake: its box, its caps, `about` (what the box takes and what becomes of it, for the sending model),
    the attachment kinds it accepts (by content), the formats it recommends, and whether a program may send into it
    with an inbox key (`bearer_keys`, `domain/inbox_key.py`) beside an OAuth grant."""
    box: IntakeBox
    caps: IntakeCaps
    about: str
    accepted: Tuple[AttachmentKind, ...]
    recommended: Tuple[RecommendedFormat, ...]
    bearer_keys: bool = False

    def __post_init__(self) -> None:
        if not self.accepted or len(set(self.accepted)) != len(self.accepted):
            raise ValueError(f"the intake box {self.box.box!r} must accept at least one kind, each once")

    def check_policy(self, policy: InboxTypePolicy) -> None:
        """A box holds data from outside: its type must declare `Provenance.OUTSIDE`. A box that admits inbox keys must
        not wake the bot (owner rule): whatever sorts a key-fed box runs without outward tools, so its hand-over is the
        inbox secretary's tool-less reading, never a turn of the bot."""
        if policy.invariants.provenance is not Provenance.OUTSIDE:
            raise ValueError(f"the intake box {self.box.box!r} must hold outside data (Provenance.OUTSIDE)")
        if self.bearer_keys and policy.invariants.wakes_bot:
            raise ValueError(f"the intake box {self.box.box!r} admits inbox keys, so it must not wake the bot")


@dataclass(frozen=True)
class IntakeConnection:
    """Who sends: the verified token's user and account, its grant (the connection), its client and the box it is bound
    to. Never taken from a tool argument. For an inbox key, `grant_id` is the key's connection id, `client_id`
    `INBOX_KEY_CLIENT_ID` and `client_name` `key_source_name(connection_id)` (`inbox_key.py`), never the owner's label."""
    user_id: str
    account_id: str
    grant_id: str
    client_id: str
    client_name: str
    box: str


@dataclass(frozen=True)
class SentEnvelopes:
    """The envelopes of one call as sent, before any is read (the tool's parameter after its liberal normaliser)."""
    envelopes: Tuple[Any, ...]


def envelopes_sent(raw: Any) -> SentEnvelopes:
    """Whatever the client sent as the envelopes, liberally: a list is its elements, a JSON array or object in a string
    is parsed, one object is one envelope, nothing is none; anything else is one envelope (which is then refused).
    Never raises."""
    if raw is None:
        return SentEnvelopes(())
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return SentEnvelopes(())
        try:
            raw = json.loads(stripped)
        except ValueError:
            return SentEnvelopes((raw,))
    elements: List[Any] = list(raw) if isinstance(raw, (list, tuple)) else [raw]
    return SentEnvelopes(tuple(elements))
