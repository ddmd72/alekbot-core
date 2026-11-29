"""The vocabulary of the index restore from a data export (docs/05_building_blocks/user_cabinet/README.md "Data export",
"Import"). Pure: no I/O, no clock.

An archive made by `GET /api/user/export` gives back only what is slow to rebuild after a purge, and only into the
same user, account, mailbox and drive connected now: the mail index (`mail/indexed_emails.jsonl` with each card's
vector, `mail/indexing_state.jsonl`'s cursors) and the drive transcripts (`drive/transcripts.jsonl`). The Cabinet
reads the archive in the browser and sends its lines in batches (`ImportBatch`); the server keeps no state between
batches, so every batch carries the manifest and is checked whole on its own. `drive/index_records.jsonl` never
reaches the server: the browser turns it into the transcript-to-drive `mapping` a transcript batch carries, and the
server checks every connection it names against the manifest and the connections of now.

Waived on purpose (one concept, a handful of small types): `ImportPart` names a batch's part, `ImportBatch` is one
request, `ImportRefusal` / `ImportRefused` is why a batch is refused, `SkipReason` why one part (or one transcript) is
left out, `PartReport` / `DriveReport` / `ImportReport` what a batch is answered. The parsers turn an archive record
back into what the stores hold, or None when it is not one.
"""
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from pydantic import ValidationError

from .drive_transcript import Segment, StitchedTranscript, StoredTranscript, url_fields
from .email import GMAIL_INDEX_PROVIDER, IndexedEmail, IndexingState
from .email_card_lifecycle import CARD_FIELDS
from .user_data_export import EXPORT_FORMAT, EXPORT_VERSION, MANIFEST_FILE, ExportArea

# One batch request: the route refuses a larger body (413). The browser keeps a batch at about half of it, and a
# single record larger than the cap is reported by the browser as left out (`too_large`).
IMPORT_BATCH_CAP_BYTES = 8 * 1024 * 1024
IMPORT_BATCH_MAX_LINES = 500       # also the mail store's chunk: one transaction per batch

MAIL_FILE = ExportArea.EMAIL_FACTS.value
MAIL_STATE_FILE = ExportArea.EMAIL_INDEXING_STATE.value
TRANSCRIPTS_FILE = ExportArea.DRIVE_TRANSCRIPTS.value
DRIVE_RECORDS_FILE = ExportArea.DRIVE_INDEX_RECORDS.value
# Every archive file the browser opens (cabinet-zip.js IMPORT_FILES); any other file of the archive is never read.
READ_FILES = (MANIFEST_FILE, MAIL_STATE_FILE, MAIL_FILE, DRIVE_RECORDS_FILE, TRANSCRIPTS_FILE)


class ImportPart(str, Enum):
    """What a batch's lines are: mail documents, the mail indexing state, drive transcripts."""
    MAIL = "mail"
    MAIL_STATE = "mail_state"
    TRANSCRIPTS = "transcripts"

_DATETIME_CARD_FIELDS = ("carded_at",)
_CURSORS = ("indexed_through", "oldest_indexed_through", "cursor_reindex")


class ImportRefusal(str, Enum):
    """Why a whole archive is refused (nothing is written)."""
    BAD_FORMAT = "bad_format"          # not a batch, another format or version, a malformed record
    WRONG_USER = "wrong_user"          # the archive is another user's
    WRONG_ACCOUNT = "wrong_account"    # the archive is of another account of this user
    TOO_LARGE = "too_large"            # a batch over IMPORT_BATCH_CAP_BYTES or IMPORT_BATCH_MAX_LINES
    INACTIVE = "inactive"              # the user is locked (CABINET_DEVICE_SESSIONS_RFC §7.8)


class ImportRefused(Exception):
    def __init__(self, reason: ImportRefusal, detail: str = "") -> None:
        super().__init__(f"{reason.value}: {detail}" if detail else reason.value)
        self.reason = reason


class SkipReason(str, Enum):
    """Why a part, a drive or one transcript is not imported."""
    NOT_IN_ARCHIVE = "not_in_archive"      # the archive holds none of it
    NO_CONNECTION = "no_connection"        # no Gmail / no drive of that kind is connected now
    OTHER_ACCOUNT = "other_account"        # connected now, but another mailbox or another drive
    WINDOW_OPEN = "window_open"            # the connected one waits for its deletion (decisions/disconnect_purge_24h.md)
    ALREADY_PRESENT = "already_present"    # the live index has it: never overwritten
    NO_DRIVE = "no_drive"                  # a transcript no archived drive record names
    TOO_LARGE = "too_large"                # one record over the batch cap (the browser leaves it out)


@dataclass
class PartReport:
    imported: int = 0
    present: int = 0                        # already in the live index, left as it is
    invalid: int = 0                        # a record that is not one of this part's (another user's, unreadable)
    skipped: Optional[SkipReason] = None    # the whole part was left out
    skipped_counts: Dict[str, int] = field(default_factory=dict)   # transcripts: left out one by one, by reason

    def skip(self, reason: SkipReason) -> None:
        self.skipped_counts[reason.value] = self.skipped_counts.get(reason.value, 0) + 1

    def to_json(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"imported": self.imported, "present": self.present, "invalid": self.invalid,
                               "skipped": self.skipped.value if self.skipped else None}
        if self.skipped_counts:
            out["skipped_counts"] = dict(sorted(self.skipped_counts.items()))
        return out


@dataclass(frozen=True)
class DriveReport:
    """One drive of the archive and what became of it: `matched` (its transcripts may come back) or a skip reason."""
    mount_name: str
    kind: str
    result: str


@dataclass
class ImportReport:
    mail: PartReport = field(default_factory=PartReport)
    mail_state: PartReport = field(default_factory=PartReport)
    transcripts: PartReport = field(default_factory=PartReport)
    drives: List[DriveReport] = field(default_factory=list)

    def to_json(self) -> Dict[str, Any]:
        return {"mail": self.mail.to_json(), "mail_state": self.mail_state.to_json(),
                "transcripts": self.transcripts.to_json(),
                "drives": [{"mount_name": d.mount_name, "kind": d.kind, "result": d.result} for d in self.drives]}


@dataclass(frozen=True)
class ImportBatch:
    """One request of the restore: the archive's manifest, the part, its JSON Lines as sent (each `{"id", "data"}`),
    for mail the archived indexing-state lines (the service picks the Gmail one: its deletion window names the mailbox,
    and the browser names no provider), for transcripts the archived connections whose records named each content key."""
    manifest: Mapping[str, Any]
    part: ImportPart
    lines: Tuple[str, ...]
    states: Tuple[str, ...] = ()
    mapping: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)


def parse_batch(body: Any) -> ImportBatch:
    """The batch a request body stands for; ImportRefused BAD_FORMAT for any other shape, TOO_LARGE for more lines
    than IMPORT_BATCH_MAX_LINES. The manifest itself is checked by `check_manifest`."""
    if not isinstance(body, Mapping) or not isinstance(body.get("manifest"), Mapping):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "no manifest")
    try:
        part = ImportPart(body.get("part"))
    except ValueError as exc:
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "unknown part") from exc
    lines, states, mapping = body.get("lines"), body.get("states") or [], body.get("mapping") or {}
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "lines are not strings")
    if len(lines) > IMPORT_BATCH_MAX_LINES:
        raise ImportRefused(ImportRefusal.TOO_LARGE, "too many lines")
    if not isinstance(states, list) or not all(isinstance(line, str) for line in states):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "states are not strings")
    if len(states) > IMPORT_BATCH_MAX_LINES:
        raise ImportRefused(ImportRefusal.TOO_LARGE, "too many state lines")
    if not isinstance(mapping, Mapping) or not all(
            isinstance(k, str) and isinstance(v, list) and all(isinstance(c, str) for c in v) for k, v in mapping.items()):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "mapping is not key -> connection ids")
    return ImportBatch(manifest=body["manifest"], part=part, lines=tuple(lines), states=tuple(states),
                       mapping={k: tuple(v) for k, v in mapping.items()})


def parse_record(line: str) -> Tuple[str, Mapping[str, Any]]:
    """One archive line as (document id, document); ImportRefused BAD_FORMAT when it is not one."""
    try:
        record = json.loads(line)
    except ValueError as exc:
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "a record is not JSON") from exc
    if not isinstance(record, dict) or not isinstance(record.get("id"), str) or not isinstance(record.get("data"), dict):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "a record is not an id and its data")
    return record["id"], record["data"]


def check_manifest(manifest: Any, user_id: str, account_id: str) -> Mapping[str, Any]:
    """The manifest when it is an `alek-export` version 1 of this user and account; ImportRefused otherwise."""
    if not isinstance(manifest, Mapping) or manifest.get("format") != EXPORT_FORMAT \
            or manifest.get("version") != EXPORT_VERSION:
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "not an alek-export version 1 manifest")
    if manifest.get("user_id") != user_id:
        raise ImportRefused(ImportRefusal.WRONG_USER)
    if manifest.get("account_id") != account_id:
        raise ImportRefused(ImportRefusal.WRONG_ACCOUNT)
    return manifest


def archived_mail_addresses(manifest: Mapping[str, Any], state: Optional[Mapping[str, Any]]) -> Set[str]:
    """The mailboxes the archive's mail came from, lower-cased: the manifest's `mail_addresses` (the Gmail connected
    when the export ran) and the address of the deletion window on the archived indexing state (an export made after
    the disconnect, inside the window, when no Gmail credential is left)."""
    found = {a.strip().lower() for a in manifest.get("mail_addresses") or () if isinstance(a, str) and a.strip()}
    mailbox = (state or {}).get("deletion_mailbox")
    if isinstance(mailbox, str) and mailbox.strip():
        found.add(mailbox.strip().lower())
    return found


def gmail_state_record(record_id: str, data: Mapping[str, Any], user_id: str) -> bool:
    """The archived record is this user's Gmail indexing state."""
    return (record_id == f"{user_id}_{GMAIL_INDEX_PROVIDER}" and data.get("user_id") == user_id
            and data.get("provider") == GMAIL_INDEX_PROVIDER)


def indexing_cursors(data: Mapping[str, Any], user_id: str) -> Optional[IndexingState]:
    """The three cursors of an archived Gmail indexing state (None when it holds none or one is unreadable). The
    deletion window, the reconnect flags and anything else of the archived state are never carried over."""
    cursors: Dict[str, Optional[datetime]] = {}
    for name in _CURSORS:
        value = data.get(name)
        if value is None:
            cursors[name] = None
            continue
        parsed = _datetime(value)
        if parsed is None:
            return None
        cursors[name] = parsed
    if all(v is None for v in cursors.values()):
        return None
    return IndexingState(user_id=user_id, provider=GMAIL_INDEX_PROVIDER, indexed_through=cursors["indexed_through"],
                         oldest_indexed_through=cursors["oldest_indexed_through"],
                         cursor_reindex=cursors["cursor_reindex"])


def mail_document(record_id: str, data: Mapping[str, Any], user_id: str) -> Optional[Dict[str, Any]]:
    """The stored mail document an archive record stands for: the v1 record (`IndexedEmail`, as `save_batch` writes
    it) and the card fields (`CARD_FIELDS`), with `card_vector` as a list of floats read back exactly. Any other field
    of the archived document is left out. None when the record is not this user's Gmail mail under its own id."""
    try:
        email = IndexedEmail.model_validate({k: data[k] for k in IndexedEmail.model_fields if k in data})
    except ValidationError:
        return None
    if email.user_id != user_id or record_id != f"{user_id}_{email.email_id}" or email.source != GMAIL_INDEX_PROVIDER:
        return None
    document: Dict[str, Any] = email.model_dump()
    for name in CARD_FIELDS:
        if name not in data:
            continue
        value = data[name]
        if name in _DATETIME_CARD_FIELDS and value is not None:
            value = _datetime(value)
            if value is None:
                return None
        if name == "card_vector" and value is not None:
            if not isinstance(value, list) or not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                      for x in value):
                return None
            value = [float(x) for x in value]
        document[name] = value
    return document


def transcript_owner(record: Mapping[str, Any], user_id: str) -> Optional[str]:
    """The content key of an archived transcript of this user, else None."""
    key = record.get("content_key")
    return key if record.get("user_id") == user_id and isinstance(key, str) and key else None


def stored_transcript(data: Mapping[str, Any], user_id: str, now: datetime) -> Optional[StoredTranscript]:
    """The stored transcript an archived one stands for (the export folds its parts into `segments`), last used `now`
    so the orphan sweep keeps it while the reconnected drive is re-listed (TRANSCRIPT_ORPHAN_TTL), never retained (the
    old disconnect mark is not carried). None when it is not this user's or it is unreadable."""
    key = transcript_owner(data, user_id)
    if key is None or url_fields(content_key=key):
        return None
    try:
        transcript: Optional[StitchedTranscript] = None
        if data.get("has_transcript"):
            transcript = StitchedTranscript(
                segments=tuple(_segment(s) for s in data.get("segments") or ()),
                language_codes=tuple(str(c) for c in data.get("language_codes") or ()),
                speakers=int(data.get("speakers", 0)), duration_s=float(data.get("duration_s", 0.0)),
                uncertain_seam=bool(data.get("uncertain_seam", False)), truncated=bool(data.get("truncated", False)))
        return StoredTranscript(
            content_key=key, transcript=transcript, stub=str(data.get("stub") or ""),
            summary=str(data.get("summary") or ""), summary_language=str(data.get("summary_language") or ""),
            transcribe_version=int(data.get("transcribe_version", 0)), render_version=int(data.get("render_version", 0)),
            summary_version=int(data.get("summary_version", 0)), last_used_at=now)
    except (TypeError, ValueError, AttributeError):
        return None


def _segment(data: Any) -> Segment:
    if not isinstance(data, Mapping) or not isinstance(data.get("text", ""), str):
        raise ValueError("not a segment")
    speaker = data.get("speaker")
    return Segment(start_s=float(data.get("start_s", 0.0)), speaker=None if speaker is None else int(speaker),
                   text=data.get("text", ""), interpolated=bool(data.get("interpolated", False)),
                   gap=bool(data.get("gap", False)))


def _datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
