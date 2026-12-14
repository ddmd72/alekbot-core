"""The voice note owner-inbox type's vocabulary (docs/10_rfcs/VOICE_NOTES_RFC.md §8, §10): its id and policy, the
payload an item carries, the message the phone signs to upload a note, and the workspace file a kept note lands in.

Waived on purpose (one concept, small pieces): the policy, the payload model and the two pure functions are the type's
contract with the phone and the inbox and mean nothing apart.

The policy. A note is processed once a day at 08:30 (a code-only proposal, nothing to batch), goes to the Cabinet after
a week undecided and expires after 90 days. Its text may reach chat. Accepting executes at once (`keep`: append the
transcript to the month's workspace file). The owner may also defer, and discard from the Cabinet only (the proposal a
chat digest offers is `accept` and `defer`).

The signed message. The upload is signed by the capture key like the app key signs a ceremony, but its message must carry
the note id, a hash of the whole body and a time, which `app_key_message` (a fixed four-line shape) cannot. So the note
has its own message, with the same tag line and the purpose `note_submit`, which is deliberately not a member of
`AppKeyPurpose`: a signature made for a ceremony never passes as an upload and the reverse.
"""
import base64
import hashlib
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Optional, Sequence

from pydantic import BaseModel, ConfigDict

from .owner_inbox_policy import (ChatDetail, InboxExecution, InboxInvariants, InboxOption, InboxSchedule, InboxSettings,
                                 InboxTypePolicy, OptionEffect)
from .passkey_app_key import APP_KEY_TAG
from .voice_note_envelope import CHANNELS, SAMPLE_BYTES, SAMPLE_RATES
from .workspace import VOICE_NOTES_FOLDER

VOICE_NOTE_TYPE_ID = "voice_note"
NOTE_SUBMIT_PURPOSE = "note_submit"
VOICE_NOTE_KEEP_ACTION = "keep"
VOICE_NOTE_PROPOSAL_OPTIONS = ("accept", "defer")
VOICE_NOTE_ORIGIN = "background:voice_note"     # the origin label of a note's file (`write_background`)
_NOTE_LABEL_CHARS = 8

MAX_NOTE_SECONDS = 300                      # the phone stops a recording at 5 minutes (RFC §5)
_MAX_NOTE_PCM_BYTES = MAX_NOTE_SECONDS * max(SAMPLE_RATES) * CHANNELS * SAMPLE_BYTES     # 14,400,000 at 24 kHz
# The body cap, checked on Content-Length before a byte is read (RFC §8.3): the longest note at the highest rate, plus
# 1 MiB for the envelope (a header of at most 1178 bytes, 20 bytes of framing per chunk) and a stop that overshoots the
# 5 minutes: 15,448,576 bytes. It stays under Quart's default MAX_CONTENT_LENGTH (16 MiB), which the route does not
# raise: a cap above it would be refused by Quart with its own 413 before the route reads the body.
MAX_UPLOAD_BYTES = _MAX_NOTE_PCM_BYTES + 1024 * 1024
UPLOADS_PER_HOUR = 30                       # per capture key
UPLOADS_PER_DAY = 200
MAX_NOTE_AGE = timedelta(days=60)           # a note sealed longer ago is stale
MAX_NOTE_CLOCK_AHEAD = timedelta(days=1)    # or sealed further ahead of the server's clock than this

VOICE_NOTE_POLICY = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),), to_cabinet_days=7, expire_days=90),
    invariants=InboxInvariants(
        chat_detail=ChatDetail.FULL,
        execution=InboxExecution.immediate(),
        options=(InboxOption("accept", OptionEffect.ACCEPT), InboxOption("defer", OptionEffect.DEFER),
                 InboxOption("discard", OptionEffect.DISCARD))))


class VoiceNotePayload(BaseModel):
    """The payload keys the type writes: at receipt the first six, after prepare the rest."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    note_id: str
    blob_key: str
    body_sha256: str
    key_version: str
    recorded_at: str                # ISO 8601, UTC
    utc_offset_min: int
    transcript: Optional[str] = None
    cut_short: Optional[bool] = None
    duration_s: Optional[float] = None
    file_path: Optional[str] = None     # the note's verbatim workspace file (RFC §10.2)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def note_submit_message(note_id: uuid.UUID, body_sha256: bytes, sealed_at: int) -> bytes:
    """The bytes the capture key signs to upload a note: UTF-8 of five lines joined by newlines, no trailing newline: the
    app key tag, `note_submit`, the note id (lowercase, hyphenated), base64url without padding of the SHA-256 of the whole
    request body, and the sealing time in unix seconds. ValueError: a digest that is not 32 bytes."""
    if len(body_sha256) != hashlib.sha256().digest_size:
        raise ValueError("the body digest is a SHA-256")
    return "\n".join([APP_KEY_TAG, NOTE_SUBMIT_PURPOSE, str(note_id), _b64url(body_sha256), str(sealed_at)]).encode("utf-8")


def voice_note_file_path(recorded_local: date) -> str:
    """The workspace file a note recorded on this owner-local date is kept in: one per month. Under `references/` because
    every workspace path starts with one of its four folders."""
    return f"references/voice-notes/{recorded_local:%Y-%m}.md"


def voice_note_path(recorded_local: datetime, note_id: str) -> str:
    """The note's own verbatim file (RFC §10.2): `references/voice-notes/<YYYY-MM>/<YYYY-MM-DD>-<HHMM>-<id8>.md`, the
    owner-local recording time and the first 8 characters of the note id: unique, sorted by time, within the workspace's
    path rule (the note id is a lowercase UUID). Under the code-owned folder `workspace.VOICE_NOTES_FOLDER`."""
    return (f"{VOICE_NOTES_FOLDER}{recorded_local:%Y-%m}/{recorded_local:%Y-%m-%d}-{recorded_local:%H%M}-"
            f"{note_id[:_NOTE_LABEL_CHARS].lower()}.md")


def voice_note_file_text(*, recorded_local: datetime, utc_offset_min: int, duration_s: float,
                         languages: Optional[Sequence[str]], cut_short: bool, note_id: str, transcript: str) -> str:
    """The note's file (RFC §10.2): a code-written head (the recording time on the phone's clock with its UTC offset,
    the length, the transcription languages, "cut short" when so, the note id), a blank line, then the transcript
    exactly as the transcriber returned it."""
    sign = "+" if utc_offset_min >= 0 else "-"
    hours, minutes = divmod(abs(utc_offset_min), 60)
    head = [f"Recorded: {recorded_local:%Y-%m-%d %H:%M} (UTC{sign}{hours:02d}:{minutes:02d})",
            f"Length: {duration_s} s",
            f"Transcription languages: {', '.join(languages) if languages else 'detected'}"]
    if cut_short:
        head.append("Cut short: the recording ended before the owner finished")
    head.append(f"Note id: {note_id}")
    return "\n".join(head) + "\n\n" + transcript


@dataclass(frozen=True)
class NoteSubmitHeaders:
    """The parsed headers of an upload (the route has checked their shape): the capture key id and both signatures as
    the base64url text the phone sent, the note id, the sealing time, and the two optional diagnostics."""
    key_id: str
    note_id: uuid.UUID
    sealed_at: int
    signature: str
    mldsa_signature: str
    queued_count: Optional[int] = None
    oldest_queued_s: Optional[int] = None


@dataclass(frozen=True)
class NoteSubmitOutcome:
    """What an upload answers: the HTTP status, the JSON body and, for a 429, the seconds to wait."""
    status: int
    body: Dict[str, Any]
    retry_after: Optional[int] = None
