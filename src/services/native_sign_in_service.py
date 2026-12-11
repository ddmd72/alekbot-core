"""The one-time handoff code of the native sign-in (NATIVE_CALL_APP_RFC §5.2).

The app signs in with Google inside a system browser sheet whose cookies it cannot read, so the callback cannot give it
a session. Instead it hands the app a short-lived, single-use code that is bound to the PKCE challenge the app chose when
it started; the app redeems it at the exchange together with the matching verifier, and only then is a device session
made (by the caller, never here). No secret rests in the store: a user id, an account id and a public challenge, under
the hash of the code.
"""
import hashlib
import hmac
import secrets
from typing import Callable, ClassVar, Optional

from ..domain.native_handoff import (
    NATIVE_CODE_TTL_S, NativeGrant, pkce_s256, valid_pkce_challenge, valid_pkce_verifier,
)
from ..ports.ephemeral_store import EphemeralStore
from ..utils.logger import logger


def _new_code() -> str:
    return secrets.token_urlsafe(32)


def _key(code: str) -> str:
    return f"native_sign_in:{hashlib.sha256(code.encode('utf-8')).hexdigest()}"


class NativeSignInService:
    """Issues and redeems the handoff code over the ephemeral store the passkey challenges live in. The store holds the
    code only as its hash; a refusal is logged without the code or the verifier."""

    CODE_TTL_S: ClassVar[int] = NATIVE_CODE_TTL_S

    def __init__(self, store: EphemeralStore, *, new_code: Callable[[], str] = _new_code) -> None:
        self._store = store
        self._new_code = new_code

    async def issue(self, user_id: str, account_id: str, challenge: str) -> str:
        """A fresh code for the signed-in user, bound to `challenge`. Raises ValueError for a challenge that is not an
        S256 value (nothing is stored)."""
        if not valid_pkce_challenge(challenge):
            raise ValueError("not a PKCE S256 challenge")
        code = self._new_code()
        await self._store.set(_key(code), {"user_id": user_id, "account_id": account_id, "challenge": challenge},
                              self.CODE_TTL_S)
        return code

    async def redeem(self, code: str, verifier: str) -> Optional[NativeGrant]:
        """The grant of `code` when `verifier` matches its challenge, else None. The code is taken first, so it is
        single use and a wrong verifier burns it."""
        if not isinstance(code, str) or not code or not valid_pkce_verifier(verifier):
            logger.warning("⛔ Native sign-in redeem refused: malformed code or verifier")
            return None
        stored = await self._store.get_and_delete(_key(code))
        if stored is None:
            logger.warning("⛔ Native sign-in redeem refused: unknown, expired or used code")
            return None
        if not hmac.compare_digest(pkce_s256(verifier), str(stored.get("challenge", ""))):
            logger.warning("⛔ Native sign-in redeem refused: verifier does not match")
            return None
        return NativeGrant(stored["user_id"], stored["account_id"])

    async def burn(self, code: object) -> bool:
        """Take `code` out of the store without redeeming it (the callback page reached in a plain browser, where the
        app's sheet did not intercept it); True when a live code was burned. Nothing about it is returned or logged."""
        if not isinstance(code, str) or not code:
            return False
        burned = await self._store.get_and_delete(_key(code)) is not None
        if burned:
            logger.warning("⛔ Native sign-in code burned: the callback reached a browser, not the app")
        return burned
