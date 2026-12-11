"""The app key's signed message (NATIVE_CALL_APP_RFC §5.3): one fixed contract the iOS app signs to, bound to its
ceremony and, for a step-up, to its session, so a signature for one never passes another; and the install id's form.
The pinned vector is the one the app's repository copies."""
import pytest

from src.domain.passkey_app_key import AppKeyPurpose, app_key_message, valid_install_id

CHALLENGE = bytes(range(32))
SID = "sid-0001-invented"


def test_the_message_is_the_pinned_contract():            # the vector the app's tests copy
    assert app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID) == (
        b"alek-app-key-v1\nstep_up\nAAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8\nsid-0001-invented")
    assert app_key_message(AppKeyPurpose.SIGN_IN, CHALLENGE, None).endswith(
        b"\nsign_in\nAAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8\n")


def test_purposes_and_sessions_never_collide():
    messages = {app_key_message(AppKeyPurpose.REGISTER, CHALLENGE, None),
                app_key_message(AppKeyPurpose.SIGN_IN, CHALLENGE, None),
                app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID),
                app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID + "x")}
    assert len(messages) == 4


@pytest.mark.parametrize("purpose, sid", [(AppKeyPurpose.STEP_UP, None), (AppKeyPurpose.REGISTER, SID),
                                          (AppKeyPurpose.SIGN_IN, SID), (AppKeyPurpose.STEP_UP, "sid\nforged")])
def test_a_session_id_goes_with_the_step_up_only_and_is_plain(purpose, sid):
    with pytest.raises(ValueError):
        app_key_message(purpose, CHALLENGE, sid)


def test_a_short_challenge_is_refused():
    with pytest.raises(ValueError):
        app_key_message(AppKeyPurpose.SIGN_IN, b"\x00" * 15, None)


@pytest.mark.parametrize("value, ok", [("install-0001-invented", True), ("a" * 64, True), ("a" * 15, False),
                                       ("a" * 65, False), ("install 0001", False), (None, False), (16, False)])
def test_an_install_id_is_16_to_64_url_safe_characters(value, ok):
    assert valid_install_id(value) is ok
