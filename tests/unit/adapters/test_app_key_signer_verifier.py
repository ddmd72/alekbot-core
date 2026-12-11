"""AppKeySignerVerifier at the library boundary (NATIVE_CALL_APP_RFC §5.3; `docs/how_to/ADAPTER_WIRE_TESTING.md`): the
real `cryptography` ECDSA P-256 and ML-DSA-65 verification over keys generated at test time
(`tests/support/app_key_device.py`), never mocked. Covers the round trip of a registration and an assertion of the v2
hybrid key, the options, a stored v1 record that never verifies, and every refusal (either signature wrong or missing,
either key malformed) mapped to `PasskeyRejected` without the signature reaching the log."""
import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, mldsa

from src.adapters.app_key_signer_verifier import AppKeySignerVerifier
from src.domain.passkey_app_key import APP_KEY_ALGORITHM, AppKeyPurpose, app_key_id, app_key_message
from src.domain.passkey_ceremony import PasskeyRejected
from tests.support.app_key_device import AppKeyDevice
from tests.support.webauthn_authenticator import b64u

VERIFIER = AppKeySignerVerifier()
CHALLENGE = bytes(range(32))
SID, OTHER_SID = "sid-0001-invented", "sid-0002-invented"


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


# ---------------------------------------------------------------- v2: the hybrid pair, both signatures required

REGISTER = app_key_message(AppKeyPurpose.REGISTER, CHALLENGE, None)
STEP_UP = app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, SID)


async def test_a_v2_registration_proves_both_keys_and_names_the_pair():
    device = AppKeyDevice()
    reg = await VERIFIER.verify_registration(device.register(REGISTER), challenge=REGISTER)
    assert (reg.credential_id, reg.public_key, reg.algorithm, reg.sign_count, reg.backup_eligible) == (
        app_key_id(device.p256_public_key(), device.mldsa_public_key()),
        device.p256_public_key() + device.mldsa_public_key(), APP_KEY_ALGORITHM, 0, False)


def _mixed(response: dict, other: dict, field: str) -> dict:
    """`response` with one signature taken from `other` (made over another message or by another key)."""
    return {**response, field: other[field]}


def _registration_case(case: str) -> dict:
    device, other = AppKeyDevice(), AppKeyDevice()
    good, elsewhere = device.register(REGISTER), device.register(STEP_UP)
    if case == "p256_signature_of_another_message":
        return _mixed(good, elsewhere, "signature")
    if case == "mldsa_signature_of_another_message":
        return _mixed(good, elsewhere, "mldsa_signature")
    if case == "mldsa_signature_of_another_key":
        return _mixed(good, other.register(REGISTER), "mldsa_signature")
    if case == "no_p256_signature":
        return {k: v for k, v in good.items() if k != "signature"}
    if case == "no_mldsa_signature":
        return {k: v for k, v in good.items() if k != "mldsa_signature"}
    if case == "no_mldsa_public_key":
        return {k: v for k, v in good.items() if k != "mldsa_public_key"}
    if case == "mldsa_key_one_byte_short":
        return {**good, "mldsa_public_key": b64u(device.mldsa_public_key()[:-1])}
    if case == "mldsa_key_of_ml_dsa_44":
        return {**good, "mldsa_public_key": b64u(mldsa.MLDSA44PrivateKey.generate().public_key().public_bytes_raw())}
    if case == "p256_point_off_curve":
        return {**good, "public_key": b64u(b"\x04" + b"\x01" * 64)}
    assert case == "mldsa_signature_with_a_context"       # the app signs with the empty context
    return {**good, "mldsa_signature": b64u(device._mldsa.sign(REGISTER, b"lelik"))}


@pytest.mark.parametrize("case", ["p256_signature_of_another_message", "mldsa_signature_of_another_message",
                                  "mldsa_signature_of_another_key", "no_p256_signature", "no_mldsa_signature",
                                  "no_mldsa_public_key", "mldsa_key_one_byte_short", "mldsa_key_of_ml_dsa_44",
                                  "p256_point_off_curve", "mldsa_signature_with_a_context"])
async def test_a_v2_registration_needs_both_valid_keys_and_both_signatures(case, caplog):
    response = _registration_case(case)
    with pytest.raises(PasskeyRejected):
        await VERIFIER.verify_registration(response, challenge=REGISTER)
    assert str(response.get("mldsa_signature", "none")) not in caplog.text


def _assertion_case(case: str):
    """(response, stored public key) for one bad v2 assertion."""
    device, other = AppKeyDevice(), AppKeyDevice()
    good, stored = device.sign(STEP_UP), device.public_key()
    elsewhere = device.sign(app_key_message(AppKeyPurpose.STEP_UP, CHALLENGE, OTHER_SID))
    if case == "p256_signature_of_another_session":
        return _mixed(good, elsewhere, "signature"), stored
    if case == "mldsa_signature_of_another_session":
        return _mixed(good, elsewhere, "mldsa_signature"), stored
    if case == "p256_signature_of_another_key":
        return _mixed(good, other.sign(STEP_UP), "signature"), stored
    if case == "no_p256_signature":
        return {k: v for k, v in good.items() if k != "signature"}, stored
    if case == "no_mldsa_signature":
        return {k: v for k, v in good.items() if k != "mldsa_signature"}, stored
    if case == "mldsa_signature_not_base64":
        return {**good, "mldsa_signature": "!!not base64!!"}, stored
    if case == "stored_pair_of_another_device":                       # the id names this device, the record another
        return good, other.public_key()
    if case == "stored_mldsa_key_one_byte_short":
        return good, stored[:-1]
    point = b"\x04" + b"\x01" * 64                                       # off the curve, with a matching key id
    assert case == "stored_p256_point_off_curve"
    forged = {**good, "key_id": b64u(app_key_id(point, device.mldsa_public_key()))}
    return forged, point + device.mldsa_public_key()


@pytest.mark.parametrize("case", ["p256_signature_of_another_session", "mldsa_signature_of_another_session",
                                  "p256_signature_of_another_key", "no_p256_signature", "no_mldsa_signature",
                                  "mldsa_signature_not_base64", "stored_pair_of_another_device",
                                  "stored_mldsa_key_one_byte_short", "stored_p256_point_off_curve"])
async def test_a_v2_assertion_needs_both_signatures_over_the_stored_pair(case, caplog):
    response, stored = _assertion_case(case)
    with pytest.raises(PasskeyRejected):
        await VERIFIER.verify_authentication(response, challenge=STEP_UP, public_key=stored, sign_count=0)
    assert str(response.get("mldsa_signature", "none")) not in caplog.text


async def test_a_stored_v1_record_never_verifies():
    """A v1 record kept the P-256 point alone under the id SHA-256(point); a v1 device signed with that key only. Neither
    a v1 response nor one carrying a valid P-256 signature beside any ML-DSA signature passes against it."""
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    v1_id = hashlib.sha256(point).digest()
    signature = b64u(key.sign(STEP_UP, ec.ECDSA(hashes.SHA256())))
    for response in ({"key_id": b64u(v1_id), "signature": signature},
                     {"key_id": b64u(v1_id), "signature": signature,
                      "mldsa_signature": AppKeyDevice().sign(STEP_UP)["mldsa_signature"]}):
        with pytest.raises(PasskeyRejected):
            await VERIFIER.verify_authentication(response, challenge=STEP_UP, public_key=point, sign_count=0)
