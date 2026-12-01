"""The vocabulary of the GDPR data export (docs/05_building_blocks/user_cabinet/README.md "Data export").

Waived on purpose (one concept, five small types): `ExportArea` names every per-user store the archive carries and the
archive file it lands in, `ExportScope` is whose data is read, `ExportDocument` is one stored document,
`UploadedFileInfo` is what the archive keeps of an uploaded file (its metadata only), `ExportChunk` is a piece of an
archive file on its way out. `to_jsonable`
and `strip_secrets` turn a stored document into what the archive may hold: JSON types only, no secret field.
"""
import base64
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, FrozenSet, Mapping, Optional, Sequence

EXPORT_FORMAT = "alek-export"
EXPORT_VERSION = 1
PASSPHRASE_MIN_LENGTH = 12           # the encrypted export refuses a shorter passphrase; the Cabinet shows the same number
MANIFEST_FILE = "manifest.json"
PROFILE_FILE = "profile.json"
SETTINGS_FILE = "settings.json"      # the feature switches the user set
CONSENTS_FILE = "consents.json"      # the consent records: kind, version, accepted_at
RECORD_FORMAT = "jsonl: one {\"id\": <document id>, \"data\": <document>} object per line"

# Field names no archive entry may carry, at any depth: tokens, digests, keys and the pointers to a stored credential.
SECRET_FIELDS: FrozenSet[str] = frozenset({
    "access_token", "refresh_token", "id_token", "client_secret", "client_secret_digest", "secret", "password",
    "api_key", "key_digest", "pin_digest", "duress_digest", "refresh_hash", "webhook_secret", "signing_key",
    "credential_id", "ciphertext", "encrypted_key", "wrapped_key",
    "provenance_key",     # a project's key for model-written text (PROJECT_CHANNELS_RFC §5.3): never leaves the system
    "generation_key",     # the key of a project's current generation (rotated at each cut): the same
})


class ExportArea(str, Enum):
    """Every per-user store the export reads through `UserDataExportSource`, with its archive file."""

    FACTS = "memory/facts.jsonl"
    FACT_DRAFTS = "memory/fact_drafts.jsonl"
    PERSON_CARDS = "memory/person_cards.jsonl"
    CONFIRMED_PEOPLE = "memory/confirmed_people.jsonl"
    PROFILE_ANSWERS = "memory/profile_answers.jsonl"
    MEMORY_INBOX = "memory/inbox.jsonl"
    MEMORY_INBOX_STATE = "memory/inbox_state.jsonl"
    SESSIONS = "conversations/sessions.jsonl"
    REMINDERS = "reminders.jsonl"
    TASK_INDEX = "tasks/index.jsonl"
    TASK_CONFIG = "tasks/config.jsonl"
    SKILLS = "skills/skills.jsonl"
    SKILL_DRAFTS = "skills/skill_drafts.jsonl"
    EMAIL_FACTS = "mail/indexed_emails.jsonl"
    EMAIL_INDEXING_STATE = "mail/indexing_state.jsonl"
    DRIVE_SETTINGS = "drive/settings.jsonl"
    DRIVE_INDEX_RECORDS = "drive/index_records.jsonl"
    DRIVE_TRANSCRIPTS = "drive/transcripts.jsonl"
    DRIVE_NOTES = "drive/notes.jsonl"


@dataclass(frozen=True)
class ExportScope:
    user_id: str
    account_id: str


@dataclass(frozen=True)
class ExportDocument:
    """One stored document: its id and its fields (store types: datetimes, vectors, nested maps), with the documents
    of its subcollections already folded in by the store (`versions`, `files`, `parts`) under their own key."""

    doc_id: str
    data: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class UploadedFileInfo:
    name: str
    content_type: str
    size: int
    updated: Optional[datetime]


@dataclass(frozen=True)
class ExportChunk:
    """Bytes of the archive file `name`; consecutive chunks of one name are one file, in order."""

    name: str
    data: bytes


def strip_secrets(value: Any) -> Any:
    """`value` without any key of `SECRET_FIELDS`, at any depth (a copy; the input is untouched)."""
    if isinstance(value, Mapping):
        return {k: strip_secrets(v) for k, v in value.items() if k not in SECRET_FIELDS}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [strip_secrets(v) for v in value]
    return value


def to_jsonable(value: Any) -> Any:
    """JSON types only: datetimes and dates in ISO 8601, enums by value, bytes as base64, vectors and other sequences as
    lists of numbers, mappings with string keys. Floats are kept as they are, so a vector reads back exactly."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Enum):
        return to_jsonable(value.value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, Mapping):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (Sequence, set, frozenset)):
        return [to_jsonable(v) for v in value]
    return str(value)
