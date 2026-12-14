"""VoiceNoteIntakeService — what happens to one uploaded sealed note, after the route has parsed the HTTP
(docs/10_rfcs/VOICE_NOTES_RFC.md §8; the wire contract is the card's section 3.5, steps 5 to 12).

The phone's upload has no cookie and no session: the capture key's signature over the note's id, the hash of the whole
body and the sealing time is the only credential. The order is cheap and unauthenticated checks first (the route did
length, headers and the body), then: the key (unknown, another kind, revoked) and both signatures, the owner read fresh
(a locked account refuses), the per-key rate limits, the note's age, the envelope's header against the declared note
id, and only then storage. Nothing is read from the sealed bytes beyond the header, and nothing is stored before the
signature verified.

The ack is the last step: the 200 is answered only after the blob is in the media bucket and the owner inbox holds the
item, so a phone that deletes its copy on 200 never loses a note. The blob's name carries the body's hash, so a retry of
the same bytes overwrites the same object and a different body under one note id can never overwrite the first (and its
orphan blob is deleted). Every refusal is a status and a code, never a text; the log names the key and the note by 8
characters and never a body.
"""
import hashlib
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Dict, Optional

from ..domain.owner_inbox import ReceiveOutcome
from ..domain.passkey_ceremony import CaptureKeyRevoked, CaptureKeyUnknown, PasskeyRejected
from ..domain.voice_note import (MAX_NOTE_AGE, MAX_NOTE_CLOCK_AHEAD, UPLOADS_PER_DAY, UPLOADS_PER_HOUR,
                                 VOICE_NOTE_TYPE_ID, NoteSubmitHeaders, NoteSubmitOutcome, VoiceNotePayload,
                                 note_submit_message)
from ..domain.voice_note_envelope import EnvelopeError, key_version_number, parse_header
from ..ports.media_storage_port import MediaStoragePort
from ..ports.window_counter import WindowCounter
from ..utils.logger import logger

if TYPE_CHECKING:
    from .inactive_user_check import InactiveUserCheck
    from .owner_inbox_service import OwnerInboxService
    from .passkey_service import PasskeyService

_HOUR_S, _DAY_S = 3600, 86400
_BLOB_CONTENT_TYPE = "application/octet-stream"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _error(status: int, code: str, retry_after: int | None = None) -> NoteSubmitOutcome:
    return NoteSubmitOutcome(status, {"error": code}, retry_after)


def blob_key(user_id: str, note_id: str, body_sha256_hex: str) -> str:
    """Where a note's sealed bytes live: the body's hash in the name (16 hex characters)."""
    return f"owner-inbox/{user_id}/{VOICE_NOTE_TYPE_ID}/{note_id}/{body_sha256_hex[:16]}.vnote"


class VoiceNoteIntakeService:

    def __init__(self, *, passkeys: "PasskeyService", inactive: "InactiveUserCheck", counter: WindowCounter,
                 media: MediaStoragePort, inbox: "OwnerInboxService", key_version: Optional[str] = None,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._passkeys = passkeys
        self._inactive = inactive
        self._counter = counter
        self._media = media
        self._inbox = inbox
        self._key_version = key_version      # the configured KMS key version's number; None: any version is stored
        self._clock = clock

    async def check_key(self, key_id: str) -> Optional[NoteSubmitOutcome]:
        """The refusal for an upload whose capture key is unknown, of another kind or revoked, or None: asked by the route
        BEFORE the body is read, so a stranger's 12 MiB is never buffered (round-3 audit F3)."""
        try:
            await self._passkeys.find_capture_key(key_id)
        except CaptureKeyUnknown:
            return _error(401, "unknown_key")
        except CaptureKeyRevoked:
            return _error(401, "capture_key_revoked")
        return None

    async def submit(self, headers: NoteSubmitHeaders, body: bytes) -> NoteSubmitOutcome:
        """Steps 5 to 12 of an upload whose length, headers and body the route accepted."""
        digest = hashlib.sha256(body).digest()
        message = note_submit_message(headers.note_id, digest, headers.sealed_at)
        try:
            key = await self._passkeys.verify_note_submission(
                headers.key_id, message, headers.signature, headers.mldsa_signature)
        except CaptureKeyUnknown:
            return _error(401, "unknown_key")
        except CaptureKeyRevoked:
            return _error(401, "capture_key_revoked")
        except PasskeyRejected:
            return _error(422, "bad_signature")
        label = key.cred_hash[:8]
        if await self._inactive.is_inactive(key.user_id):
            logger.warning(f"⛔ [VoiceNote] key={label} upload refused: the account is locked")
            return _error(403, "account_locked")
        now = self._clock()
        wait = await self._rate_limited(key.cred_hash, now)
        if wait is not None:
            logger.warning(f"⛔ [VoiceNote] key={label} rate limited, retry in {wait}s "
                           f"queued={headers.queued_count} oldest_s={headers.oldest_queued_s}")
            return _error(429, "rate_limited", wait)
        sealed_at = datetime.fromtimestamp(headers.sealed_at, tz=timezone.utc)
        if sealed_at < now - MAX_NOTE_AGE or sealed_at > now + MAX_NOTE_CLOCK_AHEAD:
            return _error(400, "stale_note")
        try:
            header, _ = parse_header(body)
        except EnvelopeError as exc:
            logger.warning(f"⛔ [VoiceNote] key={label} note={str(headers.note_id)[:8]} envelope refused: {exc.code}")
            return _error(400, "malformed")
        if header.note_id != headers.note_id:
            return _error(400, "malformed")
        if not self._version_is_served(header.key_version):
            logger.warning(f"⛔ [VoiceNote] key={label} note={str(headers.note_id)[:8]} sealed to a key version "
                           f"the server does not serve")
            return _error(410, "key_retired")
        return await self._store(headers, key.user_id, key.account_id, header.key_version, header.recorded_at,
                                 header.utc_offset_min, digest.hex(), body)

    def _version_is_served(self, sealed_to: str) -> bool:
        """The configured version or any earlier one (RFC §6.3 grace period); a newer or non-numeric one is not.
        Retiring an old version is done in KMS: the opener then fails the item. No configured version: any is stored."""
        if self._key_version is None:
            return True
        sealed, current = key_version_number(sealed_to), key_version_number(self._key_version)
        return sealed is not None and current is not None and sealed <= current

    async def _rate_limited(self, cred_hash: str, now: datetime) -> int | None:
        """Seconds to wait when this key is over an hourly or a daily limit, else None."""
        for prefix, window_s, limit in (("vnote_h", _HOUR_S, UPLOADS_PER_HOUR), ("vnote_d", _DAY_S, UPLOADS_PER_DAY)):
            if await self._counter.increment(f"{prefix}:{cred_hash}", window_s, now) > limit:
                return window_s - int(now.timestamp()) % window_s
        return None

    async def _store(self, headers: NoteSubmitHeaders, user_id: str, account_id: str, key_version: str,
                     recorded_at: datetime, utc_offset_min: int, body_hex: str, body: bytes) -> NoteSubmitOutcome:
        note_id = str(headers.note_id)
        key = blob_key(user_id, note_id, body_hex)
        payload = VoiceNotePayload(note_id=note_id, blob_key=key, body_sha256=body_hex, key_version=key_version,
                                   recorded_at=recorded_at.isoformat(), utc_offset_min=utc_offset_min)
        try:
            await self._media.store(body, key, _BLOB_CONTENT_TYPE)
            outcome = await self._inbox.receive(
                VOICE_NOTE_TYPE_ID, user_id, account_id, note_id, payload.model_dump(mode="json", exclude_none=True),
                recorded_at, body_hex)
        except ValueError:
            logger.error(f"💥 [VoiceNote] note={note_id[:8]} the voice note type is not registered")
            return _error(501, "not_configured")
        except Exception as exc:
            logger.error(f"💥 [VoiceNote] note={note_id[:8]} not stored: {type(exc).__name__}: {exc}")
            return _error(503, "unavailable")
        if outcome is ReceiveOutcome.CONFLICT:
            await self._drop_orphan(key, note_id)
            logger.warning(f"⛔ [VoiceNote] note={note_id[:8]} conflict: the id is known with another body")
            return _error(409, "note_id_conflict")
        status = "accepted" if outcome is ReceiveOutcome.CREATED else "duplicate"
        logger.info(f"✅ [VoiceNote] note={note_id[:8]} {status} bytes={len(body)} queued={headers.queued_count} "
                    f"oldest_s={headers.oldest_queued_s}")
        answer: Dict[str, object] = {"status": status, "note_id": note_id, "key_version": self._key_version or key_version}
        return NoteSubmitOutcome(200, answer)

    async def _drop_orphan(self, key: str, note_id: str) -> None:
        """The blob of a conflicting body: named by its own hash, so deleting it never touches the first note's."""
        try:
            await self._media.delete(key)
        except Exception as exc:
            logger.warning(f"[VoiceNote] note={note_id[:8]} orphan blob not deleted: {type(exc).__name__}")
