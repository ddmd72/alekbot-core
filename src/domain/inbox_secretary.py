"""The owner inbox's secretary: what its session decides and writes, without I/O (decisions/inbox_secretary.md,
docs/05_building_blocks/owner_inbox/README.md).

An envelope box (a type of the owner inbox that takes envelopes from outside, `inbox_envelope.py`) is handed on by a
secretary session (`InboxSecretaryService`): each pending letter is read by one tool-less model call, and the session
writes ONE batch file of what it read into the box's folder `references/inbox/<type id>/` (`box_folder`), read-only,
named by the owner-local time the session started (`batch_name`). The bot reads the batches on its own reminder; this
module holds the facts code knows and writes into them.

- **Identity notes** (`identity_notes`): an attachment whose SHA-256 equals an earlier letter's attachment, or a letter
  text equal to an earlier letter's, gets a note naming that letter and its batch. Earlier means the box's handed
  letters (kept `purge_after_final`, with their text and hashes) and the letters read before it in the same session.
  Notes only: nothing is withheld, the model still reads the file.
- **What a reading answers** (`LetterReading`): the model's Markdown (`cut` when it stopped at the length limit), a
  refusal of this letter (it is recorded as not read and closed), or an outage (the letter stays pending).
- **The batch** (`render_batch`): a file header, then per letter a header written by code (label, received time, the
  sender's name, each attachment's number, name, kind, ref, the date its original stops opening, its identity note or
  why it was not read in the secretary's own short words (`unread_reason`, never the chat's tool notes), or that its
  text was cut at `ATTACHMENT_TEXT_MAX`), then the model's Markdown, then the code's cut or not-read line.
- **The read note** (`read_note`): one code per recorded letter for the Cabinet (`OwnerInboxItem.read_note`), the
  letter's own when it was not read, else its first unread attachment's (`unread_code`, the same cause as the batch's
  words, `unread_text`), else none. Never in the batch, never read by a model. Full card numbers and IBANs
  are masked (`prohibited_content.mask_full_numbers`) in what a sender or the model chose: the model's text, the
  sender's name and the attachment names; never in what code made (refs, dates, labels).

Waived on purpose (one concept): the box, the reading, the letter and its notes, the batch's lines.

Public interface:
    SECRETARY_ORIGIN, ORIGINALS_KEEP, LETTER_MARGIN, BATCH_NAME_TRIES
    SecretaryBox(profile, skill)
    box_folder(type_id) -> str
    ReadingStatus, LetterReading(.ok / .refused / .unavailable)
    LetterPart(text | path + mime, name)
    EnvelopeAttachment, Letter, letter_of(item) -> Letter
    Sameness, LetterNotes, identity_notes(letter, earlier) -> LetterNotes
    may_start_letter(elapsed, call_timeout, run_lock) -> bool
    ATTACHMENT_TEXT_MAX, GONE, NOT_OWNED, unread_reason(status) -> str, attachment_label(number, name) -> str
    LETTER_REFUSED, NOTHING_READABLE, GONE_CODE, NOT_OWNED_CODE, CONVERSION_CODE
    unread_code(status) -> str, unread_text(code) -> str, read_note(reading, unread, nothing_readable=) -> str | None
    batch_names(start_local) -> list of str; batch_path(type_id, name) -> str
    RecordedLetter, letter_header(...) -> str, render_batch(...) -> str
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import AbstractSet, Any, Callable, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from .document_limits import MAX_CONVERTED_CHARS
from .document_read import ReadStatus
from .owner_inbox import OwnerInboxItem
from .prohibited_content import mask_full_numbers
from .skill import Skill
from .workspace import SECRETARY_RECORDS_FOLDER

SECRETARY_ORIGIN = "background:inbox_secretary"     # the origin label of every batch (`write_background`, the prune)
# The media bucket's age rule (every object deleted 30 days after it was stored; a bucket setting, not code): an
# envelope's original opens by its ref until then.
ORIGINALS_KEEP = timedelta(days=30)
# What a letter may need beyond its model call (opening its files, writing the batch): a letter starts only while the
# run lock still covers the call and this margin.
LETTER_MARGIN = timedelta(seconds=60)
BATCH_NAME_TRIES = 5                # a taken name moves the batch one minute on, this many names at most
# An attachment read as text is given to the model up to this many characters (the delivered store's presentation cap,
# `document_limits.presentation_cap`); the secretary cuts it itself, so the batch states the cut in its own line.
ATTACHMENT_TEXT_MAX = MAX_CONVERTED_CHARS
# Why an attachment was not read, in the secretary's own words: the batch is read by the bot later, so the open path's
# chat notes ("ask the user to ...", "try again") never reach it.
GONE = "the file is no longer stored"
NOT_OWNED = "the file does not belong to this owner"
_CONVERSION = "the file could not be converted to text"
_UNREAD_REASONS: Mapping[ReadStatus, str] = {
    ReadStatus.TOO_LARGE: "the file is above the size limit",
    ReadStatus.TIMEOUT: "it could not be read in time",
    ReadStatus.STILL_WORKING: "it could not be read in time",
    ReadStatus.NO_TEXT: "no text could be found in the file",
    ReadStatus.UNSUPPORTED: "the file's format cannot be read",
    ReadStatus.ENCRYPTED: "the file is password-protected",
}
# Read-note codes (`OwnerInboxItem.read_note`, localised by the Cabinet): why a handed letter was not (fully) read. The
# letter's own: refused by the reader, or nothing in it could be read (no call made). An attachment's: the same cause
# as its batch reason above, as a stable code (the read status's value, `gone`, `not_owned`, else `conversion`).
LETTER_REFUSED = "letter_refused"
NOTHING_READABLE = "nothing_readable"
GONE_CODE = "gone"
NOT_OWNED_CODE = "not_owned"
CONVERSION_CODE = "conversion"
_UNREAD_TEXTS: Mapping[str, str] = {
    GONE_CODE: GONE, NOT_OWNED_CODE: NOT_OWNED, CONVERSION_CODE: _CONVERSION,
    **{status.value: reason for status, reason in _UNREAD_REASONS.items()},
}
_STAMP = "%Y-%m-%d %H:%M"
_DAY = "%Y-%m-%d"


@dataclass(frozen=True)
class SecretaryBox:
    """What makes an envelope box's type read by the secretary: the prompt profile of its reading (the shared
    secretary token and the box's own), and its default skill, seeded for the owner at the box's first letter."""
    profile: str
    skill: Callable[[], Skill]


def box_folder(type_id: str) -> str:
    """The box's folder of batches: `references/inbox/<type id>/`."""
    return f"{SECRETARY_RECORDS_FOLDER}{type_id}/"


class ReadingStatus(str, Enum):
    OK = "ok"                       # the model's Markdown
    REFUSED = "refused"             # this letter cannot be read (refused by the provider, an unusable answer): closed
    UNAVAILABLE = "unavailable"     # the model cannot be used now: the letter stays pending


@dataclass(frozen=True)
class LetterReading:
    """One letter's reading: `markdown` exactly when OK (`cut` when the answer stopped at the length limit), `reason`
    when not."""
    status: ReadingStatus
    markdown: str = ""
    cut: bool = False
    reason: str = ""

    def __post_init__(self) -> None:
        if (self.status is ReadingStatus.OK) != bool(self.markdown.strip()):
            raise ValueError("a reading has Markdown exactly when it is OK")
        if (self.status is ReadingStatus.OK) == bool(self.reason):
            raise ValueError("a reading that is not OK names its reason, and only it")
        if self.cut and self.status is not ReadingStatus.OK:
            raise ValueError("only an OK reading is cut")

    @classmethod
    def ok(cls, markdown: str, cut: bool = False) -> "LetterReading":
        return cls(ReadingStatus.OK, markdown=markdown, cut=cut)

    @classmethod
    def refused(cls, reason: str) -> "LetterReading":
        return cls(ReadingStatus.REFUSED, reason=reason or "refused")

    @classmethod
    def unavailable(cls, reason: str) -> "LetterReading":
        return cls(ReadingStatus.UNAVAILABLE, reason=reason or "unavailable")


@dataclass(frozen=True)
class LetterPart:
    """One part of a letter as the model gets it: a text already marked as outside content (`text`), or a file the
    model reads natively, staged on disk (`path` and `mime`). `name` is the file's name, for the model."""
    text: str = ""
    path: str = ""
    mime: str = ""
    name: str = ""

    def __post_init__(self) -> None:
        if bool(self.text) == bool(self.path):
            raise ValueError("a letter part is a text or a native file, exactly one")
        if bool(self.path) != bool(self.mime):
            raise ValueError("a native file part needs its mime type")


@dataclass(frozen=True)
class EnvelopeAttachment:
    """One attachment as the item keeps it (`inbox_envelope.attachment_ref`), numbered from 1 in the order sent."""
    number: int
    path: str
    kind: str
    name: str
    sha256: str


@dataclass(frozen=True)
class Letter:
    """One envelope of a box, as the secretary reads it: its item's id and label, when it was received, the sender's
    name, its text and attachments, and the batch it was recorded in ("" while it is not)."""
    item_id: str
    label: str
    received_at: datetime
    client_name: str
    text: str
    attachments: Tuple[EnvelopeAttachment, ...] = ()
    batch: str = ""


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def letter_of(item: OwnerInboxItem) -> Letter:
    """The letter an envelope item holds (its payload: `envelope_payload`), its batch the item's `effect_ref`."""
    attachments: List[EnvelopeAttachment] = []
    for number, ref in enumerate(item.payload.get("attachments") or [], start=1):
        if isinstance(ref, Mapping) and _text(ref.get("path")):
            attachments.append(EnvelopeAttachment(
                number=number, path=_text(ref.get("path")), kind=_text(ref.get("kind")), name=_text(ref.get("name")),
                sha256=_text(ref.get("sha256"))))
    return Letter(item_id=item.item_id, label=item.label, received_at=item.received_at,
                  client_name=_text(item.payload.get("client_name")), text=_text(item.payload.get("text")),
                  attachments=tuple(attachments), batch=item.effect_ref or "")


@dataclass(frozen=True)
class Sameness:
    """What an attachment or a text is identical to: attachment `number` (None: the text) of the letter `label`,
    received at `received_at`, recorded in `batch` ("" : the batch being written now)."""
    label: str
    received_at: datetime
    batch: str
    number: Optional[int] = None


@dataclass(frozen=True)
class LetterNotes:
    """A letter's identity notes: per attachment number the earlier attachment it equals, and the earlier letter whose
    text its text equals."""
    attachments: Mapping[int, Sameness] = field(default_factory=dict)
    text: Optional[Sameness] = None


def identity_notes(letter: Letter, earlier: Sequence[Letter]) -> LetterNotes:
    """The notes of `letter` against `earlier` (oldest first: the box's handed letters, then the letters recorded
    before it in this session): each attachment's first earlier attachment with the same SHA-256, and the first
    earlier letter with the same non-blank text."""
    found = {}
    for attachment in letter.attachments:
        if not attachment.sha256:
            continue
        match = next(((before, theirs) for before in earlier if before.item_id != letter.item_id
                      for theirs in before.attachments if theirs.sha256 == attachment.sha256), None)
        if match is not None:
            before, theirs = match
            found[attachment.number] = Sameness(before.label, before.received_at, before.batch, theirs.number)
    text = letter.text.strip()
    same_text = next((before for before in earlier
                      if before.item_id != letter.item_id and text and before.text.strip() == text), None)
    return LetterNotes(attachments=found, text=None if same_text is None else Sameness(
        same_text.label, same_text.received_at, same_text.batch))


def may_start_letter(elapsed: timedelta, call_timeout: timedelta, run_lock: timedelta) -> bool:
    """Whether a session that has run `elapsed` may start one more letter: only while the run lock still covers a
    whole model call and the margin, so a session is never cut by the task's deadline mid-way."""
    return elapsed + call_timeout + LETTER_MARGIN < run_lock


def unread_code(status: Optional[ReadStatus]) -> str:
    """The read-note code of an attachment the open path answered with a note: the read's status when it has its own
    reason, else a failed conversion (a conversion error, no read at all)."""
    if status is None or status not in _UNREAD_REASONS:
        return CONVERSION_CODE
    return status.value


def unread_text(code: str) -> str:
    """The batch's short reason for an attachment's read-note code (an unknown code: a failed conversion)."""
    return _UNREAD_TEXTS.get(code, _CONVERSION)


def unread_reason(status: Optional[ReadStatus]) -> str:
    """The batch's short reason for an attachment the open path answered with a note: by the read's status, never the
    note's text. Any status without its own reason (a conversion error, no read at all) is a failed conversion."""
    return unread_text(unread_code(status))


def read_note(reading: "LetterReading", unread: Mapping[int, str], *, nothing_readable: bool = False) -> Optional[str]:
    """A recorded letter's read note (`OwnerInboxItem.read_note`): the letter's own code when it was not read
    (`NOTHING_READABLE` when nothing in it could be read, else `LETTER_REFUSED`), else the code of its first unread
    attachment by number (`unread`: number -> code), else None (read in full)."""
    if reading.status is ReadingStatus.REFUSED:
        return NOTHING_READABLE if nothing_readable else LETTER_REFUSED
    return unread[min(unread)] if unread else None


def attachment_label(number: int, name: str) -> str:
    """The text part set before each attachment's part in the model's input: its number as the header gives it and its
    name (masked), so the model never numbers files by their order (a file not read is skipped) or by a name the
    provider may drop."""
    return f"Attachment {number}: {_masked(name) or 'attachment'}"


def batch_names(start_local: datetime) -> List[str]:
    """The names a session's batch may take, in order: its owner-local start `YYYY-MM-DD-HHMM`, then the next minutes
    (a name taken by a file the bot made, or by another session in the same minute)."""
    return [f"{start_local + timedelta(minutes=step):%Y-%m-%d-%H%M}" for step in range(BATCH_NAME_TRIES)]


def batch_path(type_id: str, name: str) -> str:
    return f"{box_folder(type_id)}{name}.md"


@dataclass(frozen=True)
class RecordedLetter:
    """A letter as the batch records it: its notes, the attachments that could not be read (number -> why), the
    attachments whose text was cut at `ATTACHMENT_TEXT_MAX`, and its reading (OK or REFUSED; an UNAVAILABLE letter is not
    recorded)."""
    letter: Letter
    notes: LetterNotes
    reading: LetterReading
    unread: Mapping[int, str] = field(default_factory=dict)
    cut: AbstractSet[int] = frozenset()

    def __post_init__(self) -> None:
        if self.reading.status is ReadingStatus.UNAVAILABLE:
            raise ValueError("a letter the model could not read now is not recorded")


def _masked(text: str) -> str:
    return mask_full_numbers(text)[0]


def _local(at: datetime, zone: ZoneInfo) -> str:
    return at.astimezone(zone).strftime(_STAMP)


def _of_letter(same: Sameness, batch: str, zone: ZoneInfo) -> str:
    return f"of letter {same.label} received {_local(same.received_at, zone)} (batch {same.batch or batch})."


def letter_header(letter: Letter, notes: LetterNotes, unread: Mapping[int, str], *, batch: str, zone: str,
                  cut: AbstractSet[int] = frozenset()) -> str:
    """The code-written head of a letter in the batch (and the facts the model reads beside the letter): its label and
    received time, the sender, each attachment with its ref, the day its original stops opening, its identity note, why
    it was not read, or that its text was cut."""
    tz = ZoneInfo(zone)
    opens_until = (letter.received_at + ORIGINALS_KEEP).astimezone(tz).strftime(_DAY)
    lines = [f"## Letter {letter.label} · received {_local(letter.received_at, tz)}",
             f"From: {_masked(letter.client_name) or 'an unnamed source'}"]
    for attachment in letter.attachments:
        name = _masked(attachment.name) or "attachment"
        lines.append(f"{attachment.number}. {name} · {attachment.kind.upper() or 'FILE'} · ref {attachment.path} · "
                     f"opens until {opens_until}")
        same = notes.attachments.get(attachment.number)
        if same is not None:
            lines.append(f"   Identical to attachment {same.number} {_of_letter(same, batch, tz)}")
        if attachment.number in unread:
            lines.append(f"   Not read: {unread[attachment.number]}.")
        if attachment.number in cut:
            lines.append(f"   Text cut at {ATTACHMENT_TEXT_MAX:,} characters; the rest is not in this record — open "
                         f"the original.")
    if notes.text is not None:
        lines.append(f"The letter's text is identical to the text {_of_letter(notes.text, batch, tz)}")
    return "\n".join(lines)


def _record(recorded: RecordedLetter, *, batch: str, zone: str) -> str:
    parts = [letter_header(recorded.letter, recorded.notes, recorded.unread, batch=batch, zone=zone,
                           cut=recorded.cut)]
    reading = recorded.reading
    if reading.status is ReadingStatus.OK:
        parts.append(_masked(reading.markdown.strip()))
        if reading.cut:
            parts.append("Record cut at the length limit; open the original.")
    else:
        parts.append(f"Letter not read: {reading.reason.rstrip('.')}.")
    return "\n\n".join(parts)


def render_batch(*, title: str, name: str, started_at: datetime, delete_after: datetime, zone: str,
                 letters: Sequence[RecordedLetter]) -> str:
    """The batch file: its head (the box's title, the batch's name, when the session started and the day it is
    deleted after, owner-local), then each letter's record in the order read (oldest first)."""
    tz = ZoneInfo(zone)
    count = f"{len(letters)} letter{'' if len(letters) == 1 else 's'}, oldest first"
    head = (f"# {title} · batch {name}\n"
            f"Written by the inbox secretary, session started {_local(started_at, tz)} (owner's time) · {count} · "
            f"deleted after {delete_after.astimezone(tz).strftime(_DAY)}")
    return "\n\n".join([head] + [_record(r, batch=name, zone=zone) for r in letters]) + "\n"
