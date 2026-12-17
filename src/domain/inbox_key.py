"""An inbox key: the owner inbox intake's credential for a program (a script on a server, an iPhone Shortcut), the
second credential kind of `/inbox-mcp` beside an OAuth grant (`decisions/owner_inbox_single_intake.md`).

A key is `INBOX_KEY_PREFIX` followed by 256 random bits, URL-safe base64 without padding (43 characters), the shape of
a worker key (`external_worker_key.py`). The prefix routes it (the inbox verifier sends a credential with this prefix to
the key path only) and makes it recognisable to secret scanners. It is stored nowhere: the record's document id is
`keyed_digest(SECRET_DIGEST_KEY, INBOX_KEY_DIGEST_PURPOSE, key)`. A key is bound to one box, like a grant. Keys never
expire; a revoked key is deleted, so a key is valid exactly while its record exists.

`connection_id` names the key everywhere outside the store: its daily cap, the logs (`key:<8>`), the Cabinet's revoke.
`label` is the owner's name for the key and is shown in the Cabinet only: the source an item records is
`key_source_name(connection_id)`, never the label, so a label cannot lend a planted item the look of a real source.

`has_inbox_key_shape` runs before any lookup: prefix, exact length and character set, so a malformed key costs no read.

Waived on purpose (one concept, several small types): the record, a minted key, the mint refusal and its exception.
"""
import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict

INBOX_KEY_PREFIX = "alekik_"
INBOX_KEY_RANDOM_BYTES = 32                # 256 bits
INBOX_KEY_RANDOM_CHARS = 43                # unpadded URL-safe base64 of 32 bytes
INBOX_KEY_LENGTH = len(INBOX_KEY_PREFIX) + INBOX_KEY_RANDOM_CHARS
INBOX_KEY_DIGEST_PURPOSE = "inbox_key"
INBOX_KEY_CLIENT_ID = "inbox_key"          # the `client_id` an item sent with a key records
LABEL_MAX_CHARS = 60

_KEY = re.compile(re.escape(INBOX_KEY_PREFIX) + r"[A-Za-z0-9_-]{%d}" % INBOX_KEY_RANDOM_CHARS)


def has_inbox_key_shape(value: str) -> bool:
    """Prefix, exact length and the URL-safe character set; nothing else is looked at."""
    return len(value) == INBOX_KEY_LENGTH and _KEY.fullmatch(value) is not None


def key_source_name(connection_id: str) -> str:
    """The source an item sent with a key records (its `client_name`): a fixed text and the connection, never the
    owner's label."""
    return f"inbox key {connection_id}"


def key_connection_of(client_name: str) -> Optional[str]:
    """The connection an item sent with a key names (the inverse of `key_source_name`); None for any other source
    name. Read only to show the key's label in the Cabinet."""
    prefix = key_source_name("")
    connection = client_name[len(prefix):] if client_name.startswith(prefix) else ""
    return connection or None


def label_of(raw: Any) -> Optional[str]:
    """The owner's label as stored: a string with its whitespace runs collapsed to one space, 1 to `LABEL_MAX_CHARS`
    characters and no control character; None otherwise."""
    if not isinstance(raw, str):
        return None
    label = " ".join(raw.split())
    if not label or len(label) > LABEL_MAX_CHARS or any(ord(c) < 32 or ord(c) == 127 for c in label):
        return None
    return label


def used_on(last_used_at: Optional[datetime], now: datetime) -> bool:
    """Whether the key's last use is already stamped for `now`'s UTC day: `last_used_at` is written at most once a
    day, never per call."""
    return last_used_at is not None and last_used_at.date() == now.date()


class InboxKey(BaseModel):
    """`{prefix}owner_inbox_keys`, doc id `key_digest`."""
    model_config = ConfigDict(frozen=True)

    key_digest: str
    connection_id: str
    user_id: str
    account_id: str
    box: str
    label: str
    created_at: datetime
    last_used_at: Optional[datetime] = None


class InboxKeyRefusal(str, Enum):
    """Why a mint was refused; the Cabinet answers the value as its 400 `error`."""
    BOX_NOT_ALLOWED = "box_not_allowed"     # not a box that admits keys
    LABEL_INVALID = "label_invalid"         # empty, too long, or a control character


class InboxKeyRefused(Exception):
    def __init__(self, reason: InboxKeyRefusal) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True)
class MintedInboxKey:
    """The raw key (shown once) and its stored record."""
    key: str
    record: InboxKey
