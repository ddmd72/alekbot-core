"""AppKeySignerVerifier at the library boundary (NATIVE_CALL_APP_RFC §5.3; `docs/how_to/ADAPTER_WIRE_TESTING.md`): the
real `cryptography` ECDSA P-256 verification over keys generated at test time (`tests/support/app_key_device.py`), never
mocked. Covers the round trip of a registration and an assertion, the options, and every refusal mapped to
`PasskeyRejected` without the signature reaching the log."""
import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from src.adapters.app_key_signer_verifier import AppKeySignerVerifier
from src.domain.passkey_app_key import AppKeyPurpose, app_key_message
from src.domain.passkey_ceremony import PasskeyRejected
from tests.support.app_key_device import AppKeyDevice
from tests.support.webauthn_authenticator import b64u

VERIFIER = AppKeySignerVerifier()
CHALLENGE = bytes(range(32))
SID, OTHER_SID = "sid-0001-invented", "sid-0002-invented"


async def test_a_registration_proves_possession_and_names_the_key():
    device = AppKeyDevice()
    message = app_key_message(AppKeyPurpose.REGISTER, CHALLENGE, None)
    reg = await VERIFIER.verify_registration(device.register(message), challenge=message)
    assert (reg.credential_id, reg.public_key, reg.algorithm, reg.sign_count, reg.backup_eligible) == (
        hashlib.sha256(device.public_key()).digest(), device.public_key(), -7, 0, False)


async def test_an_assertion_verifies_against_the_stored_key():
    device = AppKeyDevice()
    message = app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID)
    response = device.sign(message)
    assert await VERIFIER.credential_id_of(response) == device.key_id()
    got = await VERIFIER.verify_authentication(response, challenge=message, public_key=device.public_key(),
                                               sign_count=0)
    assert (got.credential_id, got.sign_count, got.user_handle) == (device.key_id(), 0, None)


def _case(case: str):
    """(response, challenge handed to the verifier, stored public key) for one bad response."""
    device, other = AppKeyDevice(), AppKeyDevice()
    message = app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID)
    response, challenge, key = device.sign(message), message, device.public_key()
    if case == "wrong_purpose":
        response = device.sign(app_key_message(AppKeyPurpose.SIGN_IN, CHALLENGE, None))
    elif case == "wrong_session":
        response = device.sign(app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, OTHER_SID))
    elif case == "other_key":
        key = other.public_key()
    elif case == "flipped_bit":
        raw = bytearray(base64.urlsafe_b64decode(response["signature"] + "=="))
        raw[-1] ^= 1
        response = {**response, "signature": b64u(bytes(raw))}
    elif case == "not_der":
        response = {**response, "signature": b64u(b"\x01" * 64)}
    elif case == "no_signature":
        response = {"key_id": response["key_id"]}
    elif case == "bad_base64":
        response = {**response, "signature": "!!not base64!!"}
    elif case == "short_key_id":
        response = {**response, "key_id": b64u(b"\x01" * 31)}
    elif case == "point_off_curve":
        key = b"\x04" + b"\x01" * 64
    return response, challenge, key


@pytest.mark.parametrize("case", ["wrong_purpose", "wrong_session", "other_key", "flipped_bit", "not_der",
                                  "no_signature", "bad_base64", "short_key_id", "point_off_curve"])
async def test_every_bad_response_is_rejected(case, caplog):
    response, challenge, key = _case(case)
    with pytest.raises(PasskeyRejected):
        await VERIFIER.credential_id_of(response)
        await VERIFIER.verify_authentication(response, challenge=challenge, public_key=key, sign_count=0)
    assert str(response.get("signature", "none")) not in caplog.text


@pytest.mark.parametrize("response", [{}, {"public_key": "!!", "signature": "!!"}, {"public_key": 1, "signature": 2},
                                      {"public_key": "AAAA", "signature": "AAAA"}])
async def test_a_bad_registration_is_rejected(response):
    with pytest.raises(PasskeyRejected):
        await VERIFIER.verify_registration(
            response, challenge=app_key_message(AppKeyPurpose.REGISTER, CHALLENGE, None))


async def test_a_registration_signed_for_another_message_is_rejected():
    device = AppKeyDevice()
    signed = device.register(app_key_message(AppKeyPurpose.SIGN_IN, CHALLENGE, None))
    with pytest.raises(PasskeyRejected):
        await VERIFIER.verify_registration(signed, challenge=app_key_message(AppKeyPurpose.REGISTER, CHALLENGE, None))


async def test_a_key_from_another_curve_is_rejected():
    other_curve = ec.generate_private_key(ec.SECP384R1()).public_key()
    point = other_curve.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    with pytest.raises(PasskeyRejected):
        await VERIFIER.verify_authentication({"key_id": b64u(b"\x01" * 32), "signature": "AAAA"},
                                             challenge=b"x", public_key=point, sign_count=0)


async def test_the_options_carry_only_the_challenge():
    assert await VERIFIER.authentication_options(challenge=CHALLENGE) == {
        "challenge": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"}
    assert await VERIFIER.registration_options(
        user_id="user-alex", user_name="alex@example.com", display_name="Alex", challenge=CHALLENGE,
        exclude_credential_ids=[b"x"]) == {"challenge": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"}
