"""AppKeyDevice — a software stand-in for the iPhone's Secure Enclave key pair (NATIVE_CALL_APP_RFC §5.3, app key v2):
one P-256 key and one ML-DSA-65 key made at test time that sign the way the app does (DER ECDSA over SHA-256 of the
message; ML-DSA-65 with the empty context; the P-256 public key as the 65-byte X9.62 point, the ML-DSA key raw). It never
builds the message nor the key id: a test passes the bytes `app_key_message` gives, and the id is `app_key_id`, so this
helper never decides the contract. No private key is ever written to disk."""
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, mldsa

from src.domain.passkey_app_key import app_key_id
from tests.support.webauthn_authenticator import b64u


class AppKeyDevice:

    def __init__(self) -> None:
        self._p256 = ec.generate_private_key(ec.SECP256R1())
        self._mldsa = mldsa.MLDSA65PrivateKey.generate()

    def p256_public_key(self) -> bytes:
        return self._p256.public_key().public_bytes(serialization.Encoding.X962,
                                                    serialization.PublicFormat.UncompressedPoint)

    def mldsa_public_key(self) -> bytes:
        return self._mldsa.public_key().public_bytes_raw()

    def public_key(self) -> bytes:
        """The pair as the server stores it: the P-256 point, then the ML-DSA-65 key."""
        return self.p256_public_key() + self.mldsa_public_key()

    def key_id(self) -> bytes:
        return app_key_id(self.p256_public_key(), self.mldsa_public_key())

    def _signatures(self, message: bytes) -> Dict[str, str]:
        return {"signature": b64u(self._p256.sign(message, ec.ECDSA(hashes.SHA256()))),
                "mldsa_signature": b64u(self._mldsa.sign(message))}

    def register(self, message: bytes) -> Dict[str, Any]:
        """The registration response: both public keys and both signatures over the bound message."""
        return {"public_key": b64u(self.p256_public_key()), "mldsa_public_key": b64u(self.mldsa_public_key()),
                **self._signatures(message)}

    def sign(self, message: bytes, *, key_id: Optional[bytes] = None) -> Dict[str, Any]:
        """The assertion response for `message`; `key_id` overrides the id the response names (a forgery test)."""
        return {"key_id": b64u(key_id if key_id is not None else self.key_id()), **self._signatures(message)}
