"""AppKeyDevice — a software stand-in for the iPhone's Secure Enclave key (NATIVE_CALL_APP_RFC §5.3): one P-256 key made
at test time that signs the way the app does (DER ECDSA over SHA-256 of the message, public key as the 65-byte X9.62
point). It never builds the message: a test passes the bytes `app_key_message` gives, so this helper never decides the
contract. No private key is ever written to disk."""
import hashlib
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tests.support.webauthn_authenticator import b64u


class AppKeyDevice:

    def __init__(self) -> None:
        self._key = ec.generate_private_key(ec.SECP256R1())

    def public_key(self) -> bytes:
        return self._key.public_key().public_bytes(serialization.Encoding.X962,
                                                   serialization.PublicFormat.UncompressedPoint)

    def key_id(self) -> bytes:
        return hashlib.sha256(self.public_key()).digest()

    def _signature(self, message: bytes) -> bytes:
        return self._key.sign(message, ec.ECDSA(hashes.SHA256()))

    def register(self, message: bytes) -> Dict[str, Any]:
        """The registration response: the public key and a signature over the bound message."""
        return {"public_key": b64u(self.public_key()), "signature": b64u(self._signature(message))}

    def sign(self, message: bytes, *, key_id: Optional[bytes] = None) -> Dict[str, Any]:
        """The assertion response for `message`; `key_id` overrides the id the response names (a forgery test)."""
        return {"key_id": b64u(key_id if key_id is not None else self.key_id()),
                "signature": b64u(self._signature(message))}
