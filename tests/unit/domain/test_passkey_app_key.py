"""The app key's signed message and key id (NATIVE_CALL_APP_RFC §5.3, v2 hybrid): one fixed contract the iOS app
signs to, bound to its ceremony and, for a step-up, to its session, so a signature for one never passes another; the id
of the key pair and the stored form of the pair; and the install id's form. The pinned vectors are the ones the app's
repository copies."""
import base64

import pytest

from src.domain.passkey_app_key import (APP_PUBLIC_KEY_BYTES, AppKeyPurpose, app_key_id, app_key_message,
                                        join_app_public_key, split_app_public_key, valid_install_id)

CHALLENGE = bytes(range(32))
SID = "sid-0001-invented"


P256 = b"\x04" + bytes(range(1, 65))                     # the vectors' keys: bytes of the right lengths, not real keys
MLDSA = bytes(i % 251 for i in range(1952))


def test_the_v2_message_is_the_pinned_contract():         # the vector the app's tests copy
    assert app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID) == (
        b"alek-app-key-v2\nstep_up\nAAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8\nsid-0001-invented")
    assert app_key_message(AppKeyPurpose.SIGN_IN, CHALLENGE, None) == (
        b"alek-app-key-v2\nsign_in\nAAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8\n")
    assert app_key_message(AppKeyPurpose.REGISTER, CHALLENGE, None) == (
        b"alek-app-key-v2\nregister\nAAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8\n")


def test_the_key_id_is_the_pinned_hash_of_the_tag_and_both_keys():   # the vector the app's tests copy
    # SHA-256(b"alek-app-key-v2\n" + P256 + MLDSA); on the wire base64url without padding
    key_id = app_key_id(P256, MLDSA)
    assert key_id.hex() == "05f7c39a7c9dac29cdff10d035c3ebc6a9b09f45d6e74e2a0b72c7890405ea6c"
    assert app_key_id(P256, MLDSA[:-1] + b"\x00") != key_id and app_key_id(b"\x04" + bytes(64), MLDSA) != key_id
    # the vector the app's repository pins, in its wire form
    assert base64.urlsafe_b64encode(app_key_id(b"\x04" + b"\x01" * 64, b"\x02" * 1952)).rstrip(b"=") == (
        b"KR4Z7eXz5vj0jZVw2XcPOJPkizCcLIi3nXVRuGWRTow")


def test_the_stored_pair_is_the_p256_point_then_the_mldsa_key():
    stored = join_app_public_key(P256, MLDSA)
    assert len(stored) == APP_PUBLIC_KEY_BYTES == 2017 and split_app_public_key(stored) == (P256, MLDSA)


@pytest.mark.parametrize("p256, mldsa", [(P256[:-1], MLDSA), (P256, MLDSA[:-1]), (P256 + b"\x00", MLDSA),
                                         (P256, MLDSA + b"\x00")])
def test_a_key_of_the_wrong_length_has_no_id_and_no_stored_form(p256, mldsa):
    with pytest.raises(ValueError):
        app_key_id(p256, mldsa)
    with pytest.raises(ValueError):
        join_app_public_key(p256, mldsa)


@pytest.mark.parametrize("stored", [P256, P256 + MLDSA[:-1], P256 + MLDSA + b"\x00", b""])
def test_a_stored_key_that_is_not_a_v2_pair_does_not_split(stored):     # a v1 record is the 65-byte point alone
    with pytest.raises(ValueError):
        split_app_public_key(stored)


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
