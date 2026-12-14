"""The vocabulary of the index restore from a data export (docs/05_building_blocks/user_cabinet/README.md "Data export",
"Import"). Pure: no I/O, no clock.

An archive made by `GET /api/user/export` gives back only what is slow to rebuild after a purge, and only into the
same user, account, mailbox and drive connected now: the mail index (`mail/indexed_emails.jsonl` with each card's
vector, `mail/indexing_state.jsonl`'s cursors) and the drive transcripts (`drive/transcripts.jsonl`). The Cabinet
reads the archive in the browser and sends its lines in batches (`ImportBatch`); the server keeps no state between
batches, so every batch carries the manifest and is checked whole on its own. `drive/index_records.jsonl` never
reaches the server: the browser turns it into the transcript-to-drive `mapping` a transcript batch carries, and the
server checks every connection it names against the manifest and the connections of now.

The facts (`memory/facts.jsonl`) come back too, and are the one part exempt from the same-user-and-account rule: a
facts batch needs only a manifest of the right format and version (`check_format`), so an owner can carry their memory
into another account. Into the same user and account a fact keeps its fields; into any other, every fact is stored
under the caller's account and user (`archived_fact`), and the user-private facts of the archive's other members are
left out. A fact is only ever created under its own id, never written over: an id already stored (in this account or
another) is reported, not replaced. The archive's vectors are never trusted; the service embeds every fact again, so a
facts batch is smaller (IMPORT_FACTS_BATCH_LINES).

The two owner-written documents the facts depend on come back with them, each a batch of its one line, sent before the
facts: the confirmed people list (`memory/confirmed_people.jsonl`, `archived_confirmed_people`) and the profile answers
(`memory/profile_answers.jsonl`, `archived_profile_answers`). Each is one document whose id is the archive's account; it
is checked like the facts (`check_format`, any account), read through its domain parser and stored under the caller's
account, whole and only when that account has none.

Waived on purpose (one concept, a handful of small types): `ImportPart` names a batch's part, `ImportBatch` is one
request, `ImportRefusal` / `ImportRefused` is why a batch is refused, `SkipReason` why one part (or one transcript) is
left out, `PartReport` / `DriveReport` / `ImportReport` what a batch is answered. The parsers turn an archive record
back into what the stores hold, or None when it is not one.
"""
import json
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple, Union

from pydantic import ValidationError

from .drive_transcript import Segment, StitchedTranscript, StoredTranscript, url_fields
from .email import GMAIL_INDEX_PROVIDER, IndexedEmail, IndexingState
from .email_card_lifecycle import CARD_FIELDS
from .entities import FactEntity, FactVisibility
from .confirmed_people import CONFIRMED_SOURCES, ConfirmedPeople, parse_confirmed_people
from .fact_lifecycle import LIFECYCLE_EVENTS_CAP
from .fact_review_rules import profile_question_id
from .profile_answers import ProfileAnswers, parse_profile_answers
from .user_data_export import EXPORT_FORMAT, EXPORT_VERSION, MANIFEST_FILE, ExportArea

# One batch request: the route refuses a larger body (413). The browser keeps a batch at about half of it, and a
# single record larger than the cap is reported by the browser as left out (`too_large`).
IMPORT_BATCH_CAP_BYTES = 8 * 1024 * 1024
IMPORT_BATCH_MAX_LINES = 500       # also the mail store's chunk: one transaction per batch
# A facts batch is refused TOO_LARGE above this many lines: each fact costs embedding calls inside the request.
IMPORT_FACTS_BATCH_LINES = 200
# The confirmed people and the profile answers are one document each: a batch of more lines is refused TOO_LARGE.
IMPORT_DOCUMENT_BATCH_LINES = 1

MAIL_FILE = ExportArea.EMAIL_FACTS.value
MAIL_STATE_FILE = ExportArea.EMAIL_INDEXING_STATE.value
TRANSCRIPTS_FILE = ExportArea.DRIVE_TRANSCRIPTS.value
DRIVE_RECORDS_FILE = ExportArea.DRIVE_INDEX_RECORDS.value
FACTS_FILE = ExportArea.FACTS.value
CONFIRMED_PEOPLE_FILE = ExportArea.CONFIRMED_PEOPLE.value
PROFILE_ANSWERS_FILE = ExportArea.PROFILE_ANSWERS.value
# Every archive file the browser opens (cabinet-zip.js IMPORT_FILES); any other file of the archive is never read.
READ_FILES = (MANIFEST_FILE, MAIL_STATE_FILE, MAIL_FILE, DRIVE_RECORDS_FILE, TRANSCRIPTS_FILE, CONFIRMED_PEOPLE_FILE,
              PROFILE_ANSWERS_FILE, FACTS_FILE)


class ImportPart(str, Enum):
    """What a batch's lines are: mail documents, the mail indexing state, drive transcripts, memory facts, the confirmed
    people list, the profile answers. The last three are the memory parts (`MEMORY_PARTS`)."""
    MAIL = "mail"
    MAIL_STATE = "mail_state"
    TRANSCRIPTS = "transcripts"
    FACTS = "facts"
    CONFIRMED_PEOPLE = "confirmed_people"
    PROFILE_ANSWERS = "profile_answers"


# The parts that may come from an archive of another account (`check_format`, not `check_manifest`).
MEMORY_PARTS = frozenset({ImportPart.FACTS, ImportPart.CONFIRMED_PEOPLE, ImportPart.PROFILE_ANSWERS})
_PART_MAX_LINES = {ImportPart.FACTS: IMPORT_FACTS_BATCH_LINES, ImportPart.CONFIRMED_PEOPLE: IMPORT_DOCUMENT_BATCH_LINES,
                   ImportPart.PROFILE_ANSWERS: IMPORT_DOCUMENT_BATCH_LINES}

_DATETIME_CARD_FIELDS = ("carded_at",)
_CURSORS = ("indexed_through", "oldest_indexed_through", "cursor_reindex")
# Never taken from an archived fact: the vectors (the service embeds the fact again) and the store's own rank field.
_FACT_DROPPED_FIELDS = frozenset({"vector", "tags_vector", "metadata_vector", "label_vector", "context_priority_rank"})
# FactEntity fills these from the clock when absent; an archived fact must carry them (the parsers read no clock).
_FACT_CLOCK_FIELDS = ("created_at", "valid_from", "last_updated", "reported_date")
_DOC_ID_MAX_BYTES = 1500


class ImportRefusal(str, Enum):
    """Why a whole archive is refused (nothing is written)."""
    BAD_FORMAT = "bad_format"          # not a batch, another format or version, a malformed record
    WRONG_USER = "wrong_user"          # the archive is another user's
    WRONG_ACCOUNT = "wrong_account"    # the archive is of another account of this user
    TOO_LARGE = "too_large"            # a batch over IMPORT_BATCH_CAP_BYTES, IMPORT_BATCH_MAX_LINES or, for facts,
                                       # IMPORT_FACTS_BATCH_LINES (the two documents: IMPORT_DOCUMENT_BATCH_LINES)
    OWNER_ONLY = "owner_only"          # a memory part from a caller who is not the account's owner
    INACTIVE = "inactive"              # the user is locked (CABINET_DEVICE_SESSIONS_RFC §7.8)
    EMBEDDING_UNAVAILABLE = "embedding_unavailable"   # facts: nothing of the batch was written; send it again


class ImportRefused(Exception):
    def __init__(self, reason: ImportRefusal, detail: str = "") -> None:
        super().__init__(f"{reason.value}: {detail}" if detail else reason.value)
        self.reason = reason


class SkipReason(str, Enum):
    """Why a part, a drive, one transcript or one fact is not imported."""
    NOT_IN_ARCHIVE = "not_in_archive"      # the archive holds none of it
    NO_CONNECTION = "no_connection"        # no Gmail / no drive of that kind is connected now
    OTHER_ACCOUNT = "other_account"        # connected now, but another mailbox or another drive
    WINDOW_OPEN = "window_open"            # the connected one waits for its deletion (decisions/disconnect_purge_24h.md)
    ALREADY_PRESENT = "already_present"    # the live index has it: never overwritten
    NO_DRIVE = "no_drive"                  # a transcript no archived drive record names
    TOO_LARGE = "too_large"                # one record over the batch cap (the browser leaves it out)
    ID_TAKEN = "id_taken"                  # a fact whose id is stored under another account
    OTHER_USER = "other_user"              # a user-private fact of another member of the archived account


@dataclass
class PartReport:
    imported: int = 0
    present: int = 0                        # already in the live index, left as it is
    invalid: int = 0                        # a record that is not one of this part's (another user's, unreadable)
    skipped: Optional[SkipReason] = None    # the whole part was left out
    skipped_counts: Dict[str, int] = field(default_factory=dict)   # transcripts, facts: left out one by one, by reason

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
    facts: PartReport = field(default_factory=PartReport)
    confirmed_people: PartReport = field(default_factory=PartReport)     # imported / present / invalid: 0 or 1
    profile_answers: PartReport = field(default_factory=PartReport)      # imported / present / invalid: 0 or 1
    drives: List[DriveReport] = field(default_factory=list)

    def to_json(self) -> Dict[str, Any]:
        return {"mail": self.mail.to_json(), "mail_state": self.mail_state.to_json(),
                "transcripts": self.transcripts.to_json(), "facts": self.facts.to_json(),
                "confirmed_people": self.confirmed_people.to_json(),
                "profile_answers": self.profile_answers.to_json(),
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
    than IMPORT_BATCH_MAX_LINES (for facts, IMPORT_FACTS_BATCH_LINES; for the confirmed people and the profile answers,
    IMPORT_DOCUMENT_BATCH_LINES). The manifest itself is checked by `check_manifest` (the memory parts: `check_format`)."""
    if not isinstance(body, Mapping) or not isinstance(body.get("manifest"), Mapping):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "no manifest")
    try:
        part = ImportPart(body.get("part"))
    except ValueError as exc:
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "unknown part") from exc
    lines, states, mapping = body.get("lines"), body.get("states") or [], body.get("mapping") or {}
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "lines are not strings")
    if len(lines) > _PART_MAX_LINES.get(part, IMPORT_BATCH_MAX_LINES):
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


def check_format(manifest: Any) -> Mapping[str, Any]:
    """The manifest when it is an `alek-export` version 1, of any user and account; ImportRefused BAD_FORMAT
    otherwise. Its `user_id` and `account_id` are not checked (the memory parts read them: `archived_fact`,
    `archived_confirmed_people`, `archived_profile_answers`)."""
    if not isinstance(manifest, Mapping) or manifest.get("format") != EXPORT_FORMAT \
            or manifest.get("version") != EXPORT_VERSION:
        raise ImportRefused(ImportRefusal.BAD_FORMAT, "not an alek-export version 1 manifest")
    return manifest


def check_manifest(manifest: Any, user_id: str, account_id: str) -> Mapping[str, Any]:
    """The manifest when it is an `alek-export` version 1 of this user and account; ImportRefused otherwise
    (BAD_FORMAT as `check_format`, then WRONG_USER, WRONG_ACCOUNT)."""
    checked = check_format(manifest)
    if checked.get("user_id") != user_id:
        raise ImportRefused(ImportRefusal.WRONG_USER)
    if checked.get("account_id") != account_id:
        raise ImportRefused(ImportRefusal.WRONG_ACCOUNT)
    return checked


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


def archived_fact(record_id: str, data: Mapping[str, Any], *, archive_user_id: str, archive_account_id: str,
                  user_id: str, account_id: str) -> Union[FactEntity, SkipReason, None]:
    """The fact an archived `memory/facts.jsonl` record stands for, to be created by the caller `user_id` in
    `account_id`; the archive is `archive_user_id`'s export of `archive_account_id` (its manifest).

    Returns the FactEntity to store (all four vectors None: the caller embeds it), a SkipReason (OTHER_USER: a
    user-private fact whose `created_by_user_id` is not the archive's user), or None for a record that is not a valid
    fact (counted `invalid`):
    - the record's `data["id"]` must equal `record_id`, a valid Firestore document id (non-empty, no "/", not "." or
      "..", not `__…__`, at most 1500 bytes UTF-8);
    - `vector`, `tags_vector`, `metadata_vector`, `label_vector`, `context_priority_rank` and every key that is not a
      FactEntity field are dropped before validation (so a legacy `owner_id`-only record is invalid);
    - `created_at`, `valid_from`, `last_updated` and `reported_date` must be present (FactEntity would fill them from
      the clock); every other field is accepted as FactEntity validates it (datetimes as the export's ISO strings);
      a ValidationError is None;
    - visibility reads as the store reads it: missing is account-shared, "private" is user-private;
    - into the same user and account, a record of another account is None and the fields are kept as archived; into
      any other, `account_id` and `created_by_user_id` become the caller's on every fact;
    - `lifecycle_events` keeps its newest LIFECYCLE_EVENTS_CAP entries, each `at` read back as a datetime when it is
      an ISO string.
    Pure: no I/O, no clock."""
    if data.get("id") != record_id or not _valid_document_id(record_id):
        return None
    fields: Dict[str, Any] = {k: v for k, v in data.items()
                              if k in FactEntity.model_fields and k not in _FACT_DROPPED_FIELDS}
    if any(fields.get(name) is None for name in _FACT_CLOCK_FIELDS):
        return None
    visibility = fields.get("visibility")
    if visibility is None:
        fields["visibility"] = FactVisibility.ACCOUNT_SHARED.value
    elif visibility == "private":
        fields["visibility"] = FactVisibility.USER_PRIVATE.value
    events = fields.get("lifecycle_events")
    if isinstance(events, list):
        fields["lifecycle_events"] = [_archived_event(e) for e in events[-LIFECYCLE_EVENTS_CAP:]]
    try:
        fact = FactEntity.model_validate(fields)
    except ValidationError:
        return None
    same = (archive_user_id, archive_account_id) == (user_id, account_id)
    if same and fact.account_id != account_id:
        return None
    if fact.visibility is FactVisibility.USER_PRIVATE and fact.created_by_user_id != archive_user_id:
        return SkipReason.OTHER_USER
    if not same:
        fact = fact.model_copy(update={"account_id": account_id, "created_by_user_id": user_id})
    return fact


def archived_confirmed_people(record_id: str, data: Mapping[str, Any], *,
                              archive_account_id: str) -> Optional[Tuple[ConfirmedPeople, str]]:
    """The confirmed people list an archived `memory/confirmed_people.jsonl` record stands for, with the `source` of its
    confirmation, to be stored under the caller's account; None (counted `invalid`) unless:
    - the record id and the document's `account_id` are both the archive's account (the export writes the account's
      own document, id == account);
    - `source` is one of CONFIRMED_SOURCES;
    - `parse_confirmed_people` reads it (each person's `entry_id` and `next_entry_id` kept as archived).
    The list holds no user or account id of its own: `account_id` is the only field naming the account, and the store
    writes the caller's. The names stay as the owner wrote them (the user entry is the owner by name, the same person
    whichever account the archive was made in). `confirmed_at` is not taken: the store stamps the time of its write.
    Pure: no I/O, no clock."""
    if record_id != archive_account_id or data.get("account_id") != archive_account_id:
        return None
    source = data.get("source")
    if not isinstance(source, str) or source not in CONFIRMED_SOURCES:
        return None
    try:
        return parse_confirmed_people(data), source
    except (ValueError, TypeError):
        return None


def archived_profile_answers(record_id: str, data: Mapping[str, Any], *, archive_account_id: str,
                             account_id: str) -> Optional[ProfileAnswers]:
    """The profile answers an archived `memory/profile_answers.jsonl` record stands for, to be stored under the caller's
    `account_id`; None (counted `invalid`) unless the record id and the document's `account_id` are both the archive's
    account and `parse_profile_answers` reads it, each `answered_at` read back from the export's ISO string.
    - `account_id` is stored as the caller's (by the store); `updated_at` is not taken (the store stamps its write).
    - Each answer's `question_id` is derived from the account and the point's key (`profile_question_id`): into
      another account it is derived again for the caller's account, so no answer names the archive's.
    - `lineage_id` (a fact lineage) and the person answer's `name` (a confirmed list entry) are kept: the restored facts
      keep their lineages, and the list comes back with them.
    Pure: no I/O, no clock."""
    if record_id != archive_account_id or data.get("account_id") != archive_account_id:
        return None
    document: Dict[str, Any] = {}
    for kind in ("places", "people", "dates"):
        items = data.get(kind)
        if isinstance(items, list):
            document[kind] = [_with_answered_at(item) for item in items]
        elif items is not None:
            return None
    try:
        answers = parse_profile_answers(document)
    except (ValueError, TypeError):
        return None
    if archive_account_id == account_id:
        return answers

    def moved(answer: Any) -> Any:
        return replace(answer, question_id=profile_question_id(account_id, answer.key))
    return ProfileAnswers({k: moved(a) for k, a in answers.places.items()},
                          {k: moved(a) for k, a in answers.people.items()},
                          {k: moved(a) for k, a in answers.dates.items()})


def _with_answered_at(item: Any) -> Any:
    if not isinstance(item, Mapping) or not isinstance(item.get("answered_at"), str):
        return item
    at = _datetime(item["answered_at"])
    return {**item, "answered_at": at} if at is not None else dict(item)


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


def _valid_document_id(doc_id: str) -> bool:
    return (bool(doc_id) and "/" not in doc_id and doc_id not in (".", "..")
            and not (len(doc_id) >= 4 and doc_id.startswith("__") and doc_id.endswith("__"))
            and len(doc_id.encode("utf-8")) <= _DOC_ID_MAX_BYTES)


def _archived_event(event: Any) -> Any:
    if not isinstance(event, Mapping) or not isinstance(event.get("at"), str):
        return event
    at = _datetime(event["at"])
    return {**event, "at": at} if at is not None else dict(event)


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
