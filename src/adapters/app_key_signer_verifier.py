"""AppKeySignerVerifier — `SignerVerifierPort` for the native call app's key (NATIVE_CALL_APP_RFC §5.3, CABINET_DEVICE_
SESSIONS_RFC §12): ECDSA P-256 over SHA-256, through `cryptography`. The only module that imports it for this.

The app key lives in the phone's Secure Enclave and signs no WebAuthn structure: it signs the bytes the caller built with
`app_key_message` (tag, ceremony purpose, challenge and, for a step-up, the session id), which arrive here as `challenge`.
So this adapter decides nothing about what is signed; it checks a signature over exactly the bytes it is handed.

The wire forms are what iOS gives: the public key is the 65-byte X9.62 uncompressed point (`SecKeyCopyExternalRepresentation`),
the signature is DER (`.ecdsaSignatureMessageX962SHA256`), and the key's id is the SHA-256 of the public key. A response
is `{"public_key", "signature"}` at registration and `{"key_id", "signature"}` at an assertion, every value base64url.
The key keeps no counter, so `sign_count` stays 0 and the single-use challenge is the only replay guard.

Every refusal, a malformed response included, raises `PasskeyRejected`, logged without the response.
"""
import base64
import hashlib
from typing import Any, Dict, NoReturn, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from ..domain.passkey_app_key import APP_KEY_ALGORITHM
from ..domain.passkey_ceremony import PasskeyAssertion, PasskeyRegistration, PasskeyRejected
from ..ports.signer_verifier import SignerVerifierPort
from ..utils.logger import logger

_KEY_ID_BYTES = 32
_REFUSED = (InvalidSignature, ValueError, KeyError, TypeError)


def _refuse(step: str, exc: Exception) -> NoReturn:
    logger.warning(f"⛔ App key {step} refused: {type(exc).__name__}")
    raise PasskeyRejected(f"app key {step}: {type(exc).__name__}") from exc


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64url(value: Any) -> bytes:
    if not isinstance(value, str):
        raise TypeError("a base64url value must be a string")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _verify(public_key: bytes, signature: bytes, message: bytes) -> None:
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_key)
    key.verify(signature, message, ec.ECDSA(hashes.SHA256()))


class AppKeySignerVerifier(SignerVerifierPort):

    async def registration_options(self, *, user_id: str, user_name: str, display_name: str, challenge: bytes,
                                   exclude_credential_ids: Sequence[bytes]) -> Dict[str, Any]:
        return {"challenge": _b64url(challenge)}

    async def verify_registration(self, response: Dict[str, Any], *, challenge: bytes) -> PasskeyRegistration:
        try:
            public_key = _unb64url(response["public_key"])
            _verify(public_key, _unb64url(response["signature"]), challenge)
        except _REFUSED as exc:
            _refuse("registration", exc)
        return PasskeyRegistration(
            credential_id=hashlib.sha256(public_key).digest(), public_key=public_key, algorithm=APP_KEY_ALGORITHM,
            sign_count=0, backup_eligible=False)

    async def authentication_options(self, *, challenge: bytes) -> Dict[str, Any]:
        return {"challenge": _b64url(challenge)}

    async def credential_id_of(self, response: Dict[str, Any]) -> bytes:
        try:
            key_id = _unb64url(response["key_id"])
            if len(key_id) != _KEY_ID_BYTES:
                raise ValueError("a key id is 32 bytes")
        except _REFUSED as exc:
            _refuse("key id", exc)
        return key_id

    async def verify_authentication(self, response: Dict[str, Any], *, challenge: bytes, public_key: bytes,
                                    sign_count: int) -> PasskeyAssertion:
        key_id = await self.credential_id_of(response)
        try:
            _verify(public_key, _unb64url(response["signature"]), challenge)
        except _REFUSED as exc:
            _refuse("assertion", exc)
        return PasskeyAssertion(credential_id=key_id, sign_count=0, user_handle=None)
