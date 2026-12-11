"""The app key's signed message — the contract the iOS app signs to (NATIVE_CALL_APP_RFC §5.3); the app's repository
copies the test vector of `tests/unit/domain/test_passkey_app_key.py`.

The app key is a P-256 key in the phone's Secure Enclave (the second key kind, CABINET_DEVICE_SESSIONS_RFC §12). It
signs no WebAuthn structure: it signs the bytes `app_key_message` builds, a fixed protocol tag, the ceremony purpose,
the server's challenge and, for a step-up only, the session id, one per line. Binding the purpose means a signature
made for one ceremony never passes another; binding the session id means a step-up signature never proves another
session. The challenge is single-use on the server, and the Secure Enclave keeps no counter, so nothing else is bound.

An install id is a random value the app keeps in its Keychain and sends with a new key, so that key revokes the same
install's older app keys; `valid_install_id` is its accepted form.

This module holds several public names on purpose: they are one contract and mean nothing apart.
"""
import base64
import re
from enum import Enum
from typing import Optional

APP_KEY_TAG = "alek-app-key-v1"
APP_KEY_ALGORITHM = -7                       # COSE ES256: ECDSA P-256 over SHA-256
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
    """The bytes the app key signs: UTF-8 of tag, purpose, base64url (no padding) of `challenge` and `session_id`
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


def valid_install_id(value: object) -> bool:
    """Whether `value` is an install id: a str of 16 to 64 URL-safe characters."""
    return isinstance(value, str) and INSTALL_ID_PATTERN.match(value) is not None
