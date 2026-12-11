"""The native sign-in handoff's values (NATIVE_CALL_APP_RFC §5.2): the app signs in with Google through a system
browser sheet whose cookies it cannot read, so the server hands the sign-in over with a one-time code bound to the
app's PKCE challenge (RFC 7636, method S256 only).

`NATIVE_CODE_TTL_S` is the code's lifetime in the ephemeral store; `NATIVE_APP_CALLBACK` is the app's custom-scheme
callback the sign-in redirects to with `?code=`. The scheme is printed in every redirect any browser follows, so it
identifies nothing the public repository must hide. `NativeGrant` is what a redeemed code yields: the user and account
the exchange starts an `app` session for. No secret is held here: the session is made at the exchange.

This module holds several public names on purpose: one vocabulary of one handoff.
"""
import base64
import hashlib
import re
from dataclasses import dataclass

NATIVE_CODE_TTL_S = 60
NATIVE_APP_CALLBACK = "lelik-call://signed-in"

_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")          # base64url, no padding, of a SHA-256 digest
_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")     # RFC 7636 §4.1: unreserved characters


def pkce_s256(verifier: str) -> str:
    """The S256 challenge of `verifier`: base64url without padding of SHA-256 of its ASCII (RFC 7636 §4.2)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def valid_pkce_challenge(value: object) -> bool:
    """Whether `value` is an S256 challenge: a str of exactly 43 base64url characters."""
    return isinstance(value, str) and _CHALLENGE.match(value) is not None


def valid_pkce_verifier(value: object) -> bool:
    """Whether `value` is a code verifier: a str of 43 to 128 unreserved characters (RFC 7636 §4.1)."""
    return isinstance(value, str) and _VERIFIER.match(value) is not None


@dataclass(frozen=True)
class NativeGrant:
    """What a redeemed handoff code yields: whose `app` session the exchange starts."""
    user_id: str
    account_id: str
