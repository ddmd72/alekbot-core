"""The app key's signed message and key id — the contract the iOS app signs to (NATIVE_CALL_APP_RFC §5.3); the app's
repository copies the test vectors of `tests/unit/domain/test_passkey_app_key.py`.

The app key (v2) is a hybrid of two keys in the phone's Secure Enclave: a P-256 key (ECDSA over SHA-256) and an
ML-DSA-65 key (FIPS 204, empty context). Both sign the same bytes, and the server accepts only when both signatures
verify, so the key stays sound while either algorithm does: P-256 alone may not outlive a large quantum computer, and
ML-DSA is young. The bytes are those `app_key_message` builds: a fixed protocol tag, the ceremony purpose, the server's
challenge and, for a step-up only, the session id, one per line. Binding the purpose means a signature made for one
ceremony never passes another; binding the session id means a step-up signature never proves another session. The
challenge is single-use on the server, and the Secure Enclave keeps no counter, so nothing else is bound.

The key's id is `app_key_id`: SHA-256 over the tag line and both public keys, so it names the pair and nothing else.
The stored public key is the two keys concatenated (`join_app_public_key`); `split_app_public_key` refuses any other
length, which is how a record of the removed v1 (a P-256 key alone) can never verify.

An install id is a random value the app keeps in its Keychain and sends with a new key, so that key revokes the same
install's older app keys; `valid_install_id` is its accepted form.

This module holds several public names on purpose: they are one contract and mean nothing apart.
"""
import base64
import hashlib
import re
from enum import Enum
from typing import Optional, Tuple

APP_KEY_TAG = "alek-app-key-v2"
# No COSE id is registered for an ML-DSA-65 + ES256 pair: a value of the IANA COSE Algorithms registry's private-use
# range (below -65536) marks it. Nothing branches on it; the stored key's length and id are what refuse a v1 record.
APP_KEY_ALGORITHM = -65537
P256_PUBLIC_KEY_BYTES = 65                   # X9.62 uncompressed point
MLDSA65_PUBLIC_KEY_BYTES = 1952              # FIPS 204 encoded public key
APP_PUBLIC_KEY_BYTES = P256_PUBLIC_KEY_BYTES + MLDSA65_PUBLIC_KEY_BYTES
INSTALL_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")

_MIN_CHALLENGE_BYTES = 16
_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class AppKeyPurpose(str, Enum):
    """The ceremony a signature is for; the values equal `PasskeyService`'s ceremony purposes."""
    REGISTER = "register"
    SIGN_IN = "sign_in"
    STEP_UP = "step_up"


def _b64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def app_key_message(purpose: AppKeyPurpose, challenge: bytes, session_id: Optional[str]) -> bytes:
    """The bytes both app keys sign: UTF-8 of tag, purpose, base64url (no padding) of `challenge` and `session_id`
    (empty unless a step-up), joined by newlines. ValueError: a step-up without a session id, a register or sign-in
    with one, a session id outside `[A-Za-z0-9_-]+` (so it can never add a line), a challenge under 16 bytes."""
    if len(challenge) < _MIN_CHALLENGE_BYTES:
        raise ValueError("app key challenge is shorter than 16 bytes")
    if purpose is AppKeyPurpose.STEP_UP:
        if session_id is None or not _SESSION_ID_PATTERN.match(session_id):
            raise ValueError("an app key step-up needs a plain session id")
    elif session_id is not None:
        raise ValueError(f"an app key {purpose.value} carries no session id")
    lines = [APP_KEY_TAG, purpose.value, _b64url_nopad(challenge), session_id or ""]
    return "\n".join(lines).encode("utf-8")


def app_key_id(p256_public_key: bytes, mldsa_public_key: bytes) -> bytes:
    """The key's 32-byte id: SHA-256 of `alek-app-key-v2\\n`, the P-256 point and the ML-DSA-65 public key, in that
    order. On the wire it travels as base64url without padding. ValueError: either key of the wrong length."""
    join_app_public_key(p256_public_key, mldsa_public_key)
    return hashlib.sha256(APP_KEY_TAG.encode("ascii") + b"\n" + p256_public_key + mldsa_public_key).digest()


def join_app_public_key(p256_public_key: bytes, mldsa_public_key: bytes) -> bytes:
    """The stored form of the pair: the P-256 point then the ML-DSA-65 key. ValueError: either of the wrong length."""
    if len(p256_public_key) != P256_PUBLIC_KEY_BYTES or len(mldsa_public_key) != MLDSA65_PUBLIC_KEY_BYTES:
        raise ValueError("an app key is a 65-byte P-256 point and a 1952-byte ML-DSA-65 key")
    return p256_public_key + mldsa_public_key


def split_app_public_key(stored: bytes) -> Tuple[bytes, bytes]:
    """(P-256 point, ML-DSA-65 key) of a stored pair. ValueError for any other length (a v1 record among them)."""
    if len(stored) != APP_PUBLIC_KEY_BYTES:
        raise ValueError("not a v2 app key")
    return stored[:P256_PUBLIC_KEY_BYTES], stored[P256_PUBLIC_KEY_BYTES:]


def valid_install_id(value: object) -> bool:
    """Whether `value` is an install id: a str of 16 to 64 URL-safe characters."""
    return isinstance(value, str) and INSTALL_ID_PATTERN.match(value) is not None
