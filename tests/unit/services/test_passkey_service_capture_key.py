"""The capture key (VOICE_NOTES_RFC §6.2) in `PasskeyService`: registered from an app session by the app key's ceremony
and verifier (the world of `test_passkey_service_app_key.py`), replaced by a newer capture key of its install without
touching the app key, used only through `verify_note_submission`, and ended by the kill switch."""
import hashlib
import uuid

import pytest

from src.domain.device_session import SessionRevokeReason
from src.domain.passkey import PasskeyKind
from src.domain.passkey_app_key import AppKeyPurpose, app_key_message
from src.domain.passkey_ceremony import CaptureKeyRevoked, CaptureKeyUnknown, PasskeyRejected
from src.domain.voice_note import note_submit_message
from src.services.device_session_service import DeviceSessionService
from tests.support.app_key_device import AppKeyDevice
from tests.support.webauthn_authenticator import b64u
from tests.unit.services.test_passkey_service_app_key import (  # noqa: F401  (the fixture and the fixed cast)
    ALEX, APP, INSTALL_A, T0, WEB, w, raw)

NOTE_ID = uuid.UUID("9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c")
BODY = hashlib.sha256(b"a sealed note").digest()
MESSAGE = note_submit_message(NOTE_ID, BODY, 1797240600)


async def register_capture(w, device, session=APP, install_id=INSTALL_A, *, stepped_up=True):
    if stepped_up:      # a capture key needs a fresh app-key step-up on the session (round-3 audit F5)
        assert await w.repo.record_passkey_assertion(session.sid, session.user_id, w.clock.now)
    start = await w.service.begin_registration(ALEX, session, kind=PasskeyKind.CAPTURE_KEY)
    message = app_key_message(AppKeyPurpose.REGISTER, raw(start), None)
    return await w.service.finish_registration(
        start.nonce, device.register(message), ALEX, session, kind=PasskeyKind.CAPTURE_KEY, install_id=install_id)


def upload(device, message=MESSAGE):
    sig = device.sign(message)
    return {"key_id": sig["key_id"], "message": message, "signature": sig["signature"],
            "mldsa_signature": sig["mldsa_signature"]}


class TestRegistration:
    async def test_an_app_session_registers_a_capture_key_stored_with_its_kind_and_install(self, w):
        stored = await register_capture(w, AppKeyDevice())

        assert stored.kind is PasskeyKind.CAPTURE_KEY and stored.install_id == INSTALL_A
        assert w.repo.passkeys[stored.cred_hash] == stored

    async def test_a_cabinet_session_cannot_register_one(self, w):
        with pytest.raises(PasskeyRejected):
            await w.service.begin_registration(ALEX, WEB, kind=PasskeyKind.CAPTURE_KEY)
        assert w.repo.passkeys == {}

    async def test_a_capture_key_needs_a_valid_install_id(self, w):
        with pytest.raises(PasskeyRejected):
            await register_capture(w, AppKeyDevice(), install_id="short")
        assert w.repo.passkeys == {}

    async def test_a_second_capture_key_of_the_install_revokes_the_first_and_never_the_app_key(self, w):
        app_key = await w.register(AppKeyDevice())
        first = await register_capture(w, AppKeyDevice())
        second = await register_capture(w, AppKeyDevice())

        revoked = {k: v.revoked_at for k, v in w.repo.passkeys.items()}
        assert revoked[first.cred_hash] == T0
        assert revoked[second.cred_hash] is None and revoked[app_key.cred_hash] is None

    async def test_a_new_app_key_never_revokes_the_capture_key(self, w):
        capture = await register_capture(w, AppKeyDevice())
        await w.register(AppKeyDevice())
        assert w.repo.passkeys[capture.cred_hash].revoked_at is None


class TestVerifyNoteSubmission:
    async def test_a_message_signed_by_the_capture_key_is_accepted_and_the_use_recorded(self, w):
        device = AppKeyDevice()
        stored = await register_capture(w, device)
        w.clock.now = T0.replace(hour=12)

        key = await w.service.verify_note_submission(**upload(device))

        assert key.cred_hash == stored.cred_hash and key.user_id == "user-alex"
        assert w.repo.passkeys[stored.cred_hash].last_used_at == w.clock.now

    async def test_an_app_key_never_uploads(self, w):
        device = AppKeyDevice()
        await w.register(device)
        with pytest.raises(CaptureKeyUnknown):
            await w.service.verify_note_submission(**upload(device))

    async def test_an_unknown_key_and_a_malformed_key_id_are_unknown(self, w):
        with pytest.raises(CaptureKeyUnknown):
            await w.service.verify_note_submission(**upload(AppKeyDevice()))
        with pytest.raises(CaptureKeyUnknown):
            await w.service.verify_note_submission(key_id=b64u(b"short"), message=MESSAGE, signature="x",
                                                   mldsa_signature="y")

    async def test_another_message_than_the_one_signed_is_refused(self, w):
        device = AppKeyDevice()
        await register_capture(w, device)
        forged = upload(device)
        forged["message"] = note_submit_message(NOTE_ID, BODY, 1797240601)
        with pytest.raises(PasskeyRejected):
            await w.service.verify_note_submission(**forged)

    async def test_a_ceremony_signature_never_passes_as_an_upload(self, w):
        device = AppKeyDevice()
        await register_capture(w, device)
        ceremony = app_key_message(AppKeyPurpose.SIGN_IN, b"c" * 32, None)
        with pytest.raises(PasskeyRejected):
            await w.service.verify_note_submission(**{**upload(device, ceremony), "message": MESSAGE})

    async def test_a_revoked_key_is_a_distinct_refusal(self, w):
        device = AppKeyDevice()
        stored = await register_capture(w, device)
        await w.repo.revoke_passkey(stored.cred_hash, T0)
        with pytest.raises(CaptureKeyRevoked):
            await w.service.verify_note_submission(**upload(device))

    async def test_a_key_revoked_between_the_lookup_and_the_use_record_is_refused(self, w):
        device = AppKeyDevice()
        stored = await register_capture(w, device)
        touch = w.repo.touch_passkey

        async def revoked_meanwhile(cred_hash, sign_count, now):
            await w.repo.revoke_passkey(cred_hash, now)
            return await touch(cred_hash, sign_count, now)

        w.repo.touch_passkey = revoked_meanwhile
        with pytest.raises(CaptureKeyRevoked):
            await w.service.verify_note_submission(**upload(device))
        assert w.repo.passkeys[stored.cred_hash].revoked_at is not None

    async def test_a_replaced_capture_key_is_revoked(self, w):
        old = AppKeyDevice()
        await register_capture(w, old)
        await register_capture(w, AppKeyDevice())
        with pytest.raises(CaptureKeyRevoked):
            await w.service.verify_note_submission(**upload(old))

    async def test_both_signatures_are_required(self, w):
        device = AppKeyDevice()
        await register_capture(w, device)
        for dropped in ("signature", "mldsa_signature"):
            bad = {**upload(device), dropped: ""}
            with pytest.raises(PasskeyRejected):
                await w.service.verify_note_submission(**bad)


async def test_the_kill_switch_revokes_the_capture_key(w):
    device = AppKeyDevice()
    stored = await register_capture(w, device)

    await DeviceSessionService(w.repo, None, w.notifier, clock=w.clock).revoke_all(  # type: ignore[arg-type]
        "user-alex", SessionRevokeReason.KILL_SWITCH)

    assert w.repo.passkeys[stored.cred_hash].revoked_at is not None
    with pytest.raises(CaptureKeyRevoked):
        await w.service.verify_note_submission(**upload(device))
