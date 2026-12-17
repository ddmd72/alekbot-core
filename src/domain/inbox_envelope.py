"""The envelope: the one form of what a source sends into a box of the owner inbox (`owner_inbox_intake.py`).

An envelope has form only, no content fields: `text` (optional, any content) and `attachments` (optional, a list of
`{name, data}`: `name` is for display only and is sanitized, `data` is the file in base64). At least one of the two.
Any other key is ignored, so an envelope written for an earlier form (with a `source_id`, an amount, a date) is read for
its text and attachments only. There is no id: the intake does not deduplicate (the assistant sorts duplicates later),
and the item's time is our receipt time.

`read_envelope(raw, accepted)` reads one envelope as sent and refuses it whole (`EnvelopeRefused`, one
`RefusalReason`) when its form is wrong or a limit is passed: text over `TEXT_MAX_CHARS` characters, over
`ATTACHMENTS_MAX` attachments, decoded attachments over `ATTACHMENT_BYTES_MAX` bytes together (the MCP SDK takes a
request body of at most 4 MiB, and base64 adds a third), an attachment that is not base64 or decodes to nothing, an
attachment whose CONTENT is no kind in `accepted` (`attachment_kind.kind_of`; its name never decides). The size is
checked from the base64 length before anything is decoded. A full card number or IBAN in the text or in a TEXT
attachment is masked to its last four characters (`prohibited_content.py`), never refused: the envelope as read is the
masked one (`masked` says so), and a masked attachment's bytes, size and SHA-256 are the masked file's.

What is stored: each attachment at `attachment_key` in the media bucket, and an item whose payload holds the text and a
list of attachment refs (`attachment_ref`: path, kind, size, name, sha256), never the bytes (Firestore's 1 MiB document
cap). `envelope_card` is how the Cabinet shows an item (`InboxCard`): a title (the text's first line, else the first
attachment's name), the text's first lines, each attachment's name, kind and size, and the client it came from (an app,
or an inbox key, whose label the Cabinet joins).

Waived on purpose (one concept): the attachment, the envelope and the refusal. Pure, stdlib only.

Public interface:
    TEXT_MAX_CHARS, ATTACHMENTS_MAX, ATTACHMENT_BYTES_MAX, NAME_MAX
    Attachment, Envelope, EnvelopeRefused
    read_envelope(raw, accepted) -> Envelope
    attachment_key(user_id, type_id, item_id, number, attachment) -> str
    is_envelope_attachment_key(ref) -> bool
    attachment_ref(key, attachment) -> dict
    envelope_payload(envelope, refs, client_id, client_name) -> dict
    envelope_card(payload) -> InboxCard
"""
import base64
import binascii
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Collection, Dict, List, Mapping, Sequence, Tuple

from .attachment_kind import KIND_EXTENSIONS, AttachmentKind, kind_of
from .inbox_key import INBOX_KEY_CLIENT_ID, key_connection_of
from .owner_inbox_cabinet_view import InboxCard, InboxCardFile, SenderKind, card_title
from .owner_inbox_intake import RefusalReason
from .prohibited_content import mask_full_numbers, mask_text_file

TEXT_MAX_CHARS = 20_000
ATTACHMENTS_MAX = 5
ATTACHMENT_BYTES_MAX = 2_621_440        # 2.5 MiB decoded, all attachments of one envelope together
NAME_MAX = 200
_LINES_SHOWN = 3
_LINE_MAX = 200
_URLSAFE = str.maketrans("-_", "+/")
# `attachment_key`'s shape, read back: `owner-inbox/<user>/<type>/<item>/<n>-<16 hex>.<a kind's extension>`. A voice
# note's sealed blob (`…/<16 hex>.vnote`, no number, no kind extension) never matches.
_ATTACHMENT_KEY = re.compile(
    r"owner-inbox/[^/]+/[^/]+/[^/]+/[1-9][0-9]*-[0-9a-f]{16}\.(?:"
    + "|".join(sorted(re.escape(ext) for ext in KIND_EXTENSIONS.values())) + r")")


@dataclass(frozen=True)
class Attachment:
    """One attachment as read: its display name (sanitized), its kind by content, its bytes and their SHA-256."""
    name: str
    kind: AttachmentKind
    data: bytes
    sha256: str


@dataclass(frozen=True)
class Envelope:
    """One envelope as read: the text ("" when none) and the attachments in the order sent, each with its full numbers
    masked; `masked` when one was."""
    text: str
    attachments: Tuple[Attachment, ...]
    masked: bool = False

    @property
    def body_hash(self) -> str:
        """The hash of the text and of each attachment's bytes, in order (names left out)."""
        body = {"text": self.text, "attachments": [a.sha256 for a in self.attachments]}
        return hashlib.sha256(json.dumps(body, ensure_ascii=False).encode("utf-8")).hexdigest()


class EnvelopeRefused(ValueError):
    """The envelope is refused whole for `reason`, a fixed code: never anything that was sent."""

    def __init__(self, reason: RefusalReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


def read_envelope(raw: Any, accepted: Collection[AttachmentKind]) -> Envelope:
    """One envelope as sent into an `Envelope`; `EnvelopeRefused` when it is not one or passes a limit."""
    if not isinstance(raw, Mapping):
        raise EnvelopeRefused(RefusalReason.NOT_AN_ENVELOPE)
    text = raw.get("text")
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise EnvelopeRefused(RefusalReason.NOT_AN_ENVELOPE)
    if len(text) > TEXT_MAX_CHARS:
        raise EnvelopeRefused(RefusalReason.TEXT_TOO_LONG)
    attachments = _attachments(raw.get("attachments"), accepted)
    if not text.strip() and not attachments:
        raise EnvelopeRefused(RefusalReason.EMPTY)
    text, in_text = mask_full_numbers(text)
    masked = [_masked(a) for a in attachments]
    return Envelope(text=text, attachments=tuple(a for a, _ in masked),
                    masked=bool(in_text or any(count for _, count in masked)))


def _masked(attachment: Attachment) -> Tuple[Attachment, int]:
    """A TEXT attachment with its full numbers masked (its hash the masked bytes'), and how many were; any other kind
    as it is (not read: no parser runs at the door)."""
    if attachment.kind is not AttachmentKind.TEXT:
        return attachment, 0
    data, count = mask_text_file(attachment.data)
    if not count:
        return attachment, 0
    return Attachment(name=attachment.name, kind=attachment.kind, data=data,
                      sha256=hashlib.sha256(data).hexdigest()), count


def _attachments(raw: Any, accepted: Collection[AttachmentKind]) -> Tuple[Attachment, ...]:
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise EnvelopeRefused(RefusalReason.NOT_AN_ENVELOPE)
    if len(raw) > ATTACHMENTS_MAX:
        raise EnvelopeRefused(RefusalReason.TOO_MANY_ATTACHMENTS)
    if not all(isinstance(item, Mapping) for item in raw):
        raise EnvelopeRefused(RefusalReason.NOT_AN_ENVELOPE)
    encoded = [_base64_text(item.get("data")) for item in raw]
    # bounded before anything is decoded: every 4 base64 characters hold 3 bytes
    if sum(len(e) // 4 * 3 for e in encoded) > ATTACHMENT_BYTES_MAX + 2 * len(encoded):
        raise EnvelopeRefused(RefusalReason.ATTACHMENTS_TOO_LARGE)
    decoded = [_decode(e) for e in encoded]
    if sum(len(d) for d in decoded) > ATTACHMENT_BYTES_MAX:
        raise EnvelopeRefused(RefusalReason.ATTACHMENTS_TOO_LARGE)
    read: List[Attachment] = []
    for item, data in zip(raw, decoded):
        kind = kind_of(data)
        if kind is None or kind not in accepted:
            raise EnvelopeRefused(RefusalReason.KIND_NOT_ACCEPTED)
        read.append(Attachment(name=_display_name(item.get("name")), kind=kind, data=data,
                               sha256=hashlib.sha256(data).hexdigest()))
    return tuple(read)


def _base64_text(value: Any) -> str:
    """The base64 characters of an attachment's data, liberally: a `data:` URL's payload, whitespace (MIME line
    breaks) removed, the URL-safe alphabet read as the standard one, missing padding added."""
    if not isinstance(value, str):
        raise EnvelopeRefused(RefusalReason.NOT_DECODABLE)
    text = value.strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    text = "".join(text.split()).translate(_URLSAFE)
    return text + "=" * (-len(text) % 4)


def _decode(text: str) -> bytes:
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise EnvelopeRefused(RefusalReason.NOT_DECODABLE) from None
    if not data:
        raise EnvelopeRefused(RefusalReason.NOT_DECODABLE)
    return data


def _display_name(value: Any) -> str:
    """A name for display only: control and format characters dropped, path separators made `_`, at most `NAME_MAX`
    characters; "" when none was sent."""
    if not isinstance(value, str):
        return ""
    kept = "".join(ch for ch in value if unicodedata.category(ch) not in ("Cc", "Cf"))
    return kept.replace("/", "_").replace("\\", "_").strip()[:NAME_MAX]


def attachment_key(user_id: str, type_id: str, item_id: str, number: int, attachment: Attachment) -> str:
    """Where an attachment's bytes live: under its item, numbered from 1 in the order sent, its hash in the name (16
    hex characters), the extension of its kind."""
    return (f"owner-inbox/{user_id}/{type_id}/{item_id}/{number}-{attachment.sha256[:16]}"
            f".{KIND_EXTENSIONS[attachment.kind]}")


def is_envelope_attachment_key(ref: str) -> bool:
    """Whether `ref` is the key `attachment_key` gives an envelope's attachment (the inverse of its shape): such a key
    opens as a delivered document, under the ownership check on its second segment."""
    return _ATTACHMENT_KEY.fullmatch(ref) is not None


def attachment_ref(key: str, attachment: Attachment) -> Dict[str, Any]:
    """What the item keeps of an attachment: where it is and what it is, never its bytes."""
    return {"path": key, "kind": attachment.kind.value, "size": len(attachment.data), "name": attachment.name,
            "sha256": attachment.sha256}


def envelope_payload(envelope: Envelope, refs: Sequence[Mapping[str, Any]], client_id: str,
                     client_name: str) -> Dict[str, Any]:
    """The item's payload: the text, the attachment refs and the client that sent it."""
    return {"text": envelope.text, "attachments": [dict(ref) for ref in refs], "client_id": client_id,
            "client_name": client_name}


def envelope_card(payload: Mapping[str, Any]) -> InboxCard:
    """A stored envelope as the Cabinet shows it: the title (the text's first non-empty line, else the first
    attachment's name), the text's first non-empty lines (each cut to a length, "…" when more follow), each attachment's
    name, kind and size, and its sender: an inbox key (its connection, for the label join) or an app (its name)."""
    text_lines = [line.strip() for line in str(payload.get("text") or "").splitlines() if line.strip()]
    text = [line if len(line) <= _LINE_MAX else line[:_LINE_MAX] + "…" for line in text_lines[:_LINES_SHOWN]]
    if len(text_lines) > _LINES_SHOWN:
        text.append("…")
    files = [InboxCardFile(name=str(ref.get("name") or ""), kind=str(ref.get("kind") or ""),
                           size=ref["size"] if isinstance(ref.get("size"), int) else None)
             for ref in payload.get("attachments") or [] if isinstance(ref, Mapping)]
    title = card_title(text_lines[0]) if text_lines else next((f.name for f in files if f.name), "")
    client = str(payload.get("client_name") or "")
    if payload.get("client_id") == INBOX_KEY_CLIENT_ID:
        return InboxCard(title=title, text=tuple(text), files=tuple(files), sender_kind=SenderKind.KEY,
                         key_connection=key_connection_of(client))
    return InboxCard(title=title, text=tuple(text), files=tuple(files), sender=client or None,
                     sender_kind=SenderKind.APP if client else None)
