"""The native sign-in handoff's values (NATIVE_CALL_APP_RFC §5.2): the app signs in with Google through a system
browser sheet whose cookies it cannot read, so the server hands the sign-in over with a one-time code bound to the
app's PKCE challenge (RFC 7636, method S256 only).

`NATIVE_CODE_TTL_S` is the code's lifetime in the ephemeral store. The sign-in redirects to the app's callback with
`?code=`: `native_app_callback` of the Google callback URI, an https URL on the host that serves the sign-in, at
`NATIVE_APP_CALLBACK_PATH`. The app's browser sheet intercepts it only for an app that the host's
`apple-app-site-association` names (Associated Domains), so another app cannot take the code the way it could claim a
custom URL scheme; a plain browser that reaches it gets a page that burns the code. `NativeGrant` is what a redeemed
code yields: the user and account the exchange starts an `app` session for. No secret is held here: the session is
made at the exchange.

This module holds several public names on purpose: one vocabulary of one handoff.
"""
import base64
import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

NATIVE_CODE_TTL_S = 60
NATIVE_APP_CALLBACK_PATH = "/auth/native/done"

_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")          # base64url, no padding, of a SHA-256 digest
_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")     # RFC 7636 §4.1: unreserved characters


def native_app_callback(oauth_redirect_uri: str) -> str:
    """The app's sign-in callback: `https://<host>[:port]/auth/native/done` on the host of `oauth_redirect_uri` (the
    Google callback, already deploy-correct). Always https: Associated Domains verifies only an https host, whatever
    scheme a local callback uses. ValueError for a URI without a host."""
    parsed = urlsplit(oauth_redirect_uri)
    if not parsed.hostname:
        raise ValueError(f"no host in the sign-in callback URI: {oauth_redirect_uri!r}")
    port = f":{parsed.port}" if parsed.port else ""
    return f"https://{parsed.hostname}{port}{NATIVE_APP_CALLBACK_PATH}"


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
