"""VoiceNoteIntakeService (VOICE_NOTES_RFC §8; the upload contract's steps 5 to 12) over the real `PasskeyService` with the
real hybrid-key verifier answered by `AppKeyDevice`, the real owner inbox store, the real `FirestoreWindowCounter` on the
evaluating fake and an in-memory media store. Assertions are on the STORED outcome: which blobs exist, which items exist."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional

import pytest

from src.adapters.firestore_window_counter import FirestoreWindowCounter
from src.domain.owner_inbox import OwnerInboxState, item_id_for
from src.domain.passkey import PasskeyKind
from src.domain.voice_note import NoteSubmitHeaders, note_submit_message
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from src.services.voice_note_intake_service import VoiceNoteIntakeService, blob_key
from tests.support.app_key_device import AppKeyDevice
from tests.support.firestore_eval import EvalDb
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.recording_task_queue import make_task_queue
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.support.voice_note_sealer import FIXED_NOTE_ID, seal as _seal
from tests.unit.services.test_owner_inbox_service import Accounts, DAILY, ScriptedType, Settings, Users
from tests.unit.services.test_passkey_service_app_key import T0 as PASSKEY_T0, World as PasskeyWorld, w as passkey_world  # noqa: F401
from tests.unit.services.test_passkey_service_capture_key import register_capture
from src.domain.owner_inbox_policy import InboxExecution

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
T_SESSION = PASSKEY_T0
PCM = bytes(3200)


def seal(pcm: bytes, note_id: uuid.UUID = FIXED_NOTE_ID, **kw) -> bytes:
    return _seal(pcm, note_id=note_id, **kw)


class Locks:
    def __init__(self) -> None:
        self.locked: set = set()

    async def is_inactive(self, user_id: str) -> bool:
        return user_id in self.locked


class Rig:
    def __init__(self, passkeys: PasskeyWorld, *, voice_registered: bool = True) -> None:
        self.passkeys = passkeys
        self.device = AppKeyDevice()
        self.inbox = owner_inbox_store()
        self.queue, self.tasks = make_task_queue()
        self.media = InMemoryMediaStorage()
        self.locks = Locks()
        types = {"voice_note": ScriptedType("voice_note", DAILY, InboxExecution.immediate())} if voice_registered else {}
        self.inbox_service = OwnerInboxService(
            store=self.inbox.repo, types=types, task_queue=self.queue, settings=Settings(types),
            owner_zones=OwnerTimezoneResolver(Accounts(), Users()), clock=lambda: NOW)
        self.counter = FirestoreWindowCounter(EvalDb(), SimpleNamespace(worker_task_dedup_collection="rates"))
        self.service = VoiceNoteIntakeService(passkeys=passkeys.service, inactive=self.locks, counter=self.counter,
                                              media=self.media, inbox=self.inbox_service, clock=lambda: NOW)

    async def register(self) -> None:
        await register_capture(self.passkeys, self.device)
        self.passkeys.clock.now = NOW

    def headers(self, body: bytes, *, device: Optional[AppKeyDevice] = None, note_id: uuid.UUID = FIXED_NOTE_ID,
                sealed_at: Optional[int] = None, signed_for: Optional[int] = None) -> NoteSubmitHeaders:
        sealed_at = int(NOW.timestamp()) if sealed_at is None else sealed_at
        message = note_submit_message(note_id, hashlib.sha256(body).digest(),
                                      sealed_at if signed_for is None else signed_for)
        sig = (device or self.device).sign(message)
        return NoteSubmitHeaders(sig["key_id"], note_id, sealed_at, sig["signature"], sig["mldsa_signature"])

    async def upload(self, body: bytes, **kw):
        return await self.service.submit(self.headers(body, **kw), body)

    def blobs(self):
        return sorted(self.media.objects)

    def items(self):
        return list(self.inbox.items.values())


@pytest.fixture
async def rig(passkey_world):
    r = Rig(passkey_world)
    await r.register()
    return r


async def test_an_accepted_note_stores_its_blob_and_one_received_item_then_answers_200(rig):
    body = seal(PCM)

    outcome = await rig.upload(body)

    digest = hashlib.sha256(body).hexdigest()
    key = f"owner-inbox/user-alex/voice_note/{FIXED_NOTE_ID}/{digest[:16]}.vnote"
    assert (outcome.status, outcome.body) == (200, {"status": "accepted", "note_id": str(FIXED_NOTE_ID),
                                                   "key_version": "1"})
    assert rig.blobs() == [key] and rig.media.objects[key][0] == body
    [item] = rig.items()
    assert item["state"] == OwnerInboxState.RECEIVED.value and item["body_hash"] == digest
    assert item["payload"] == {"note_id": str(FIXED_NOTE_ID), "blob_key": key, "body_sha256": digest,
                               "key_version": "1", "recorded_at": "2026-12-14T09:30:00+00:00", "utc_offset_min": 0}
    assert key == blob_key("user-alex", str(FIXED_NOTE_ID), digest)


async def test_a_retry_of_the_same_bytes_answers_duplicate_and_stores_one_item_and_one_blob(rig):
    body = seal(PCM)
    await rig.upload(body)

    again = await rig.upload(body)

    assert (again.status, again.body["status"]) == (200, "duplicate")
    assert len(rig.items()) == 1 and len(rig.blobs()) == 1


async def test_a_different_body_under_the_same_note_id_is_a_409_and_the_first_note_is_untouched(rig):
    first = seal(PCM)
    await rig.upload(first)
    first_blobs, first_item = rig.blobs(), rig.items()

    other = await rig.upload(seal(PCM, chunk_size=1000))

    assert (other.status, other.body) == (409, {"error": "note_id_conflict"})
    assert rig.blobs() == first_blobs and rig.items() == first_item


async def test_an_unknown_key_is_401_and_nothing_is_stored(rig):
    outcome = await rig.upload(seal(PCM), device=AppKeyDevice())
    assert (outcome.status, outcome.body) == (401, {"error": "unknown_key"})
    assert rig.blobs() == [] and rig.items() == []


async def test_an_app_key_cannot_upload(rig):
    app_device = AppKeyDevice()
    rig.passkeys.clock.now = T_SESSION      # the app session's proof is only fresh at its own time
    await rig.passkeys.register(app_device)
    rig.passkeys.clock.now = NOW
    outcome = await rig.upload(seal(PCM), device=app_device)
    assert (outcome.status, outcome.body) == (401, {"error": "unknown_key"})
    assert rig.items() == []


async def test_a_revoked_capture_key_is_a_distinct_401(rig):
    [(cred_hash, _)] = [(h, p) for h, p in rig.passkeys.repo.passkeys.items() if p.kind is PasskeyKind.CAPTURE_KEY]
    await rig.passkeys.repo.revoke_passkey(cred_hash, NOW)
    outcome = await rig.upload(seal(PCM))
    assert (outcome.status, outcome.body) == (401, {"error": "capture_key_revoked"})
    assert rig.blobs() == [] and rig.items() == []


async def test_a_signature_over_another_time_is_422_and_stores_nothing(rig):
    outcome = await rig.upload(seal(PCM), signed_for=int(NOW.timestamp()) - 5)
    assert (outcome.status, outcome.body) == (422, {"error": "bad_signature"})
    assert rig.blobs() == [] and rig.items() == []


async def test_a_signature_over_another_body_is_422(rig):
    body = seal(PCM)
    headers = rig.headers(body)
    outcome = await rig.service.submit(headers, body + b"x")
    assert (outcome.status, outcome.body) == (422, {"error": "bad_signature"})
    assert rig.blobs() == []


async def test_a_locked_account_is_403_and_stores_nothing(rig):
    rig.locks.locked.add("user-alex")
    outcome = await rig.upload(seal(PCM))
    assert (outcome.status, outcome.body) == (403, {"error": "account_locked"})
    assert rig.blobs() == [] and rig.items() == []


async def test_the_31st_upload_of_an_hour_is_429_with_the_seconds_to_the_next_hour(rig):
    for n in range(30):
        nid = uuid.uuid4()
        outcome = await rig.upload(seal(PCM, nid), note_id=nid)
        assert outcome.status == 200, n
    stored = len(rig.items())

    nid = uuid.uuid4()
    outcome = await rig.upload(seal(PCM, nid), note_id=nid)

    assert (outcome.status, outcome.body) == (429, {"error": "rate_limited"})
    assert outcome.retry_after == 3600 - int(NOW.timestamp()) % 3600 and len(rig.items()) == stored


async def test_the_201st_upload_of_a_day_is_429_with_the_seconds_to_the_next_day(rig):
    for _ in range(200):
        await rig.counter.increment(f"vnote_d:{next(iter(rig.passkeys.repo.passkeys))}", 86400, NOW)

    outcome = await rig.upload(seal(PCM))

    assert (outcome.status, outcome.body["error"]) == (429, "rate_limited")
    assert outcome.retry_after == 86400 - int(NOW.timestamp()) % 86400 and rig.items() == []


@pytest.mark.parametrize("delta, status", [
    (-timedelta(days=59), 200), (-timedelta(days=61), 400), (timedelta(hours=23), 200), (timedelta(days=2), 400)])
async def test_the_sealing_time_must_be_within_sixty_days_back_and_one_day_ahead(rig, delta, status):
    outcome = await rig.upload(seal(PCM), sealed_at=int((NOW + delta).timestamp()))
    assert outcome.status == status
    if status == 400:
        assert outcome.body == {"error": "stale_note"} and rig.items() == []


async def test_a_header_with_another_note_id_than_declared_is_400(rig):
    body = seal(PCM, note_id=uuid.uuid4())
    outcome = await rig.upload(body)        # declared FIXED_NOTE_ID, sealed under another
    assert (outcome.status, outcome.body) == (400, {"error": "malformed"})
    assert rig.blobs() == [] and rig.items() == []


async def test_a_body_that_is_not_an_envelope_is_400(rig):
    outcome = await rig.upload(b"not a sealed note at all")
    assert (outcome.status, outcome.body) == (400, {"error": "malformed"})
    assert rig.blobs() == [] and rig.items() == []


async def test_a_storage_outage_is_503_and_creates_no_item(rig):
    async def boom(*args, **kwargs):
        raise ConnectionError("bucket down")

    rig.media.store = boom
    outcome = await rig.upload(seal(PCM))
    assert (outcome.status, outcome.body) == (503, {"error": "unavailable"}) and rig.items() == []


async def test_a_task_queue_failure_after_the_blob_is_503_and_the_retry_then_succeeds(rig):
    real = rig.queue.enqueue_worker_task

    async def down(*args, **kwargs):
        raise ConnectionError("queue down")

    rig.queue.enqueue_worker_task = down
    body = seal(PCM)
    assert (await rig.upload(body)).status == 503
    rig.queue.enqueue_worker_task = real

    retry = await rig.upload(body)

    assert retry.status == 200 and len(rig.items()) == 1 and len(rig.blobs()) == 1


async def test_without_the_voice_note_type_registered_the_upload_is_501(passkey_world):
    rig = Rig(passkey_world, voice_registered=False)
    await rig.register()
    outcome = await rig.upload(seal(PCM))
    assert (outcome.status, outcome.body) == (501, {"error": "not_configured"})
