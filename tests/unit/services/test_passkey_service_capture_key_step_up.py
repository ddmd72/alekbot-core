"""Capture-key enrolment needs a fresh app-key step-up on the session, always (VOICE_NOTES_RFC §8.3; round-3 audit F5): the
key outlives the session that made it, so a briefly held app session without Face ID must not mint one. Its creation
notice has its own text in the four languages and does not claim the key signs in."""
from datetime import timedelta

import pytest

from src.domain.device_session_policy import DeviceSessionPolicy as P
from src.domain.passkey import PasskeyKind
from src.domain.passkey_app_key import AppKeyPurpose, app_key_message
from src.domain.passkey_ceremony import PasskeyFreshRequired
from src.domain.ui_messages import UIMessage
from tests.support.app_key_device import AppKeyDevice
from tests.unit.services.test_passkey_service_app_key import ALEX, APP, INSTALL_A, w, raw  # noqa: F401
from tests.unit.services.test_passkey_service_capture_key import register_capture


async def test_a_capture_key_without_a_step_up_is_refused_even_for_a_user_with_no_keys(w):
    with pytest.raises(PasskeyFreshRequired):
        await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.CAPTURE_KEY)
    assert w.repo.passkeys == {}


async def test_a_google_fresh_session_is_not_enough(w):
    await w.register(AppKeyDevice())           # the app key exists; the session was only just signed in with Google
    with pytest.raises(PasskeyFreshRequired):
        await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.CAPTURE_KEY)


async def test_a_real_app_key_step_up_lets_the_capture_key_in(w):
    device = AppKeyDevice()
    await w.register(device)
    await w.step_up(device)                    # the Face ID of the app key, on this session

    stored = await register_capture(w, AppKeyDevice(), stepped_up=False)

    assert stored.kind is PasskeyKind.CAPTURE_KEY


async def test_a_step_up_that_went_stale_before_the_finish_is_refused_and_nothing_is_stored(w):
    start = await w.service.begin_registration(ALEX, APP, kind=PasskeyKind.CAPTURE_KEY) if await _prove(w) else None
    device = AppKeyDevice()
    message = app_key_message(AppKeyPurpose.REGISTER, raw(start), None)
    w.clock.now += P.CALL_PASSKEY_GRACE + timedelta(seconds=1)
    with pytest.raises(PasskeyFreshRequired):
        await w.service.finish_registration(start.nonce, device.register(message), ALEX, APP,
                                            kind=PasskeyKind.CAPTURE_KEY, install_id=INSTALL_A)
    assert w.repo.passkeys == {}


async def _prove(w) -> bool:
    return await w.repo.record_passkey_assertion(APP.sid, APP.user_id, w.clock.now)


async def test_the_creation_notice_is_the_capture_key_text_not_the_sign_in_one(w):
    await register_capture(w, AppKeyDevice())
    [(_, _, text)] = w.channels.sent
    assert "Capture key added" in text and "signs in" not in text and "voice notes" in text


async def test_an_app_key_still_sends_the_passkey_notice(w):
    await w.register(AppKeyDevice())
    [(_, _, text)] = w.channels.sent
    assert text.startswith("Passkey added")


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
def test_every_language_has_the_capture_key_notice_with_its_two_slots(lang):
    import importlib
    table = importlib.import_module(f"src.locales.{lang}")
    strings = next(v for k, v in vars(table).items() if isinstance(v, dict) and UIMessage.CAPTURE_KEY_ADDED_NOTICE.value in v)
    text = strings[UIMessage.CAPTURE_KEY_ADDED_NOTICE.value]
    assert "{label}" in text and "{time}" in text and text != strings[UIMessage.PASSKEY_ADDED_NOTICE.value]
