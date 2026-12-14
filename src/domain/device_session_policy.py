"""DeviceSessionPolicy — the lifetimes of a device session and the refresh decision (CABINET_DEVICE_SESSIONS_RFC §7.1,
§7.2). Pure: every instant is passed in.

Why these numbers (the ASVS V7.1.1 record, RFC §7.2): one user on their own locked devices, every session revocable
server-side within `GATE_CACHE_TTL` and announced when it starts; NIST's 1 h idle / 24 h overall would cost a Google
sign-in per entry point per day, the defect the RFC fixes. Every end is exclusive: at exactly the idle end, the
absolute end or the grace end the later state already holds.

The refresh decision (RFC §7.1 "Refresh"): the presented secret's hash equals the current one → `ROTATE` (a new secret
is issued); it equals the previous one within `ROTATION_GRACE` of the rotation → `GRACE` (two tabs refreshed at once:
an access token only, no new secret, so both end with the newer cookie); the previous one after the grace, or neither
→ `REPLAY` (an old secret came back: the session is revoked); a revoked, idle-ended or absolute-ended session →
`DEAD`, whatever was presented.

A voice call start asks for a passkey assertion not older than `CALL_PASSKEY_GRACE` when the user has a passkey (RFC
§7.3, §13 decision 1): about a second of Face ID guards an unlocked phone in another person's hands, and the grace lets
a redial after a dropped call through without asking again. `passkey_fresh` is that rule on the session's `passkey_at`.

The rule reads the session's client (NATIVE_CALL_APP_RFC §5.3, `call_start_allowed`): a `web` session needs a fresh
assertion when the user has a live WebAuthn passkey; an `app` session always needs a fresh app-key assertion. So a user
whose only key is the app key still calls from the web as before, and the app never starts a call without Face ID.
Each client is proved by its own kind (`proof_kind`): its step-up route accepts only that kind, so `passkey_at` on a
session is always set by the kind its client uses.

This module holds `RefreshOutcome` and the secret hash next to the policy on purpose: they are the policy's vocabulary.
"""
import hashlib
import hmac
from datetime import datetime, timedelta
from enum import Enum
from typing import AbstractSet, ClassVar, Iterable, Optional

from .device_session import DeviceSession, SessionAuthKind, SessionClient, SessionRevokeReason
from .passkey import PasskeyKind


class RefreshOutcome(str, Enum):
    ROTATE = "rotate"
    GRACE = "grace"
    REPLAY = "replay"
    DEAD = "dead"


def refresh_secret_hash(secret: str) -> str:
    """The stored form of a refresh secret: SHA-256 hex of its text. The secret is 32 random bytes in URL-safe text,
    so an unsalted hash is enough (nothing to guess); the record never holds the secret itself."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def device_key_of(cookie_value: str) -> str:
    """The stored `device_key` of a browser's device cookie: SHA-256 hex of its text, prefixed so it never equals a key
    of the other kind. The cookie is 32 random bytes in URL-safe text like the refresh secret, and of lower value (it
    names a device and signs nothing in), so an unsalted hash is enough; the record never holds the cookie itself."""
    return hashlib.sha256(f"device-cookie:{cookie_value}".encode("utf-8")).hexdigest()


def app_device_key_of(app_identity: str) -> str:
    """The stored `device_key` of an app-key sign-in: SHA-256 hex of the app install's id (the key's own id when the
    key carries no install), prefixed apart from the browser's kind."""
    return hashlib.sha256(f"app-install:{app_identity}".encode("utf-8")).hexdigest()


# Why a session ended decides whether its device stays known to its user (the new-sign-in notice is sent only for a
# device the user does not know, `vouches_for_device`). An end that says nothing about trust keeps the device known: the
# owner's logout, a newer sign-in of the same device, no activity. An end that says the owner or the system no longer
# trusts the session does not: a device-list removal, the kill switch (`$devices off`), a replayed refresh secret, the
# account lock. So a device signed out out of distrust is announced again at its next sign-in, and so is every device
# whose last session had already ended when the distrust came (`device_known_to_user`). Together the two sets are every
# reason (a test holds them to the enum), so a new reason must be classified here.
TRUSTED_END_REASONS: frozenset[SessionRevokeReason] = frozenset({
    SessionRevokeReason.LOGOUT, SessionRevokeReason.SUPERSEDED, SessionRevokeReason.IDLE})
DISTRUST_END_REASONS: frozenset[SessionRevokeReason] = frozenset({
    SessionRevokeReason.DEVICE_LIST, SessionRevokeReason.KILL_SWITCH, SessionRevokeReason.REPLAY,
    SessionRevokeReason.ACCOUNT_LOCK})


def vouches_for_device(session: DeviceSession) -> bool:
    """Whether `session` makes its `device_key` known to its user: it is not revoked, or it ended for a reason in
    `TRUSTED_END_REASONS`. A revoked session with no recorded reason vouches for nothing."""
    return session.revoked_at is None or session.revoke_reason in TRUSTED_END_REASONS


def device_known_to_user(device_sessions: Iterable[DeviceSession], user_sessions: Iterable[DeviceSession]) -> bool:
    """Whether a device is known to its user, so a new sign-in from it is not announced. `device_sessions` are the
    user's earlier sessions with the device's `device_key`, `user_sessions` all the user's earlier sessions.

    The device's latest session decides (each re-sign-in supersedes the one before, so an older superseded session says
    nothing once a newer one was distrusted): it must vouch for the device (`vouches_for_device`). A live one does. An
    ended one does only if it ended after the user's latest distrust (the latest `revoked_at` among the user's sessions
    revoked for a reason in `DISTRUST_END_REASONS`): a device whose session had already ended when the owner removed a row
    or ran the kill switch, such as one that signed itself out first, is announced again. No distrust ever: no cutoff."""
    latest = max(device_sessions, key=lambda s: s.created_at, default=None)
    if latest is None or not vouches_for_device(latest):
        return False
    if latest.revoked_at is None:
        return True
    cutoff = max((s.revoked_at for s in user_sessions
                  if s.revoked_at is not None and s.revoke_reason in DISTRUST_END_REASONS), default=None)
    return cutoff is None or latest.revoked_at > cutoff


def _same(stored: Optional[str], presented: str) -> bool:
    return stored is not None and hmac.compare_digest(stored, presented)


class DeviceSessionPolicy:
    ACCESS_TTL: ClassVar[timedelta] = timedelta(minutes=15)       # the access JWT, refreshed silently
    # No refresh for this long ends the session (the list revokes it as `idle`): a browser that lost its cookie never
    # uses its old session again, so without this end such sessions would sit in the devices list for a month.
    IDLE_TTL: ClassVar[timedelta] = timedelta(days=14)
    ABSOLUTE_TTL: ClassVar[timedelta] = timedelta(days=30)        # the session ends whatever its activity
    ROTATION_GRACE: ClassVar[timedelta] = timedelta(seconds=60)   # two tabs refreshing at once
    GATE_CACHE_TTL: ClassVar[timedelta] = timedelta(seconds=30)   # the revocation latency bound of the gate
    PURGE_AFTER: ClassVar[timedelta] = timedelta(days=30)         # the record's TTL after its last use
    CALL_PASSKEY_GRACE: ClassVar[timedelta] = timedelta(minutes=5)  # a call start's passkey assertion stays fresh

    @classmethod
    def access_expiry(cls, now: datetime) -> datetime:
        """When an access token minted at `now` expires."""
        return now + cls.ACCESS_TTL

    @classmethod
    def absolute_end(cls, created_at: datetime) -> datetime:
        """`expires_at` of a session created at `created_at`."""
        return created_at + cls.ABSOLUTE_TTL

    @classmethod
    def purge_after(cls, last_seen_at: datetime) -> datetime:
        """`purge_after` of a session last used at `last_seen_at`."""
        return last_seen_at + cls.PURGE_AFTER

    @classmethod
    def is_live(cls, session: DeviceSession, now: datetime) -> bool:
        """Not revoked, and before both its idle end and its absolute end."""
        return (session.revoked_at is None
                and now < session.last_seen_at + cls.IDLE_TTL
                and now < session.expires_at)

    @classmethod
    def idle_ended(cls, session: DeviceSession, now: datetime) -> bool:
        """Not revoked, and at or past its idle end (`IDLE_TTL` after `last_seen_at`): the list revokes it as `idle`."""
        return session.revoked_at is None and now >= session.last_seen_at + cls.IDLE_TTL

    @classmethod
    def passkey_fresh(cls, session: DeviceSession, now: datetime) -> bool:
        """Whether a passkey assertion proved `session` less than `CALL_PASSKEY_GRACE` before `now`."""
        return session.passkey_at is not None and now < session.passkey_at + cls.CALL_PASSKEY_GRACE

    @classmethod
    def proof_kind(cls, client: SessionClient) -> PasskeyKind:
        """The key kind whose assertion proves a session of `client`: WebAuthn for the browser, the app key for the
        native app."""
        return PasskeyKind.APP_KEY if client is SessionClient.APP else PasskeyKind.WEBAUTHN

    @classmethod
    def may_register(cls, session: DeviceSession, kind: PasskeyKind) -> bool:
        """Whether `session` may add a key of `kind`: a browser session a WebAuthn passkey; an app session its app key
        and its capture key (VOICE_NOTES_RFC §6.2). A browser session registers neither of the app's keys."""
        if session.client is SessionClient.APP:
            return kind in (PasskeyKind.APP_KEY, PasskeyKind.CAPTURE_KEY)
        return kind is PasskeyKind.WEBAUTHN

    @classmethod
    def call_start_allowed(cls, session: Optional[DeviceSession], user_id: str, live_kinds: AbstractSet[PasskeyKind],
                           now: datetime) -> bool:
        """Whether `user_id` may start a voice call from `session` at `now`, given the kinds of the user's live keys.
        An `app` session of the user needs a fresh assertion whatever keys are live; otherwise a fresh assertion is
        needed only when a WebAuthn passkey is live (today's web rule, unchanged), and then only the user's own session
        can carry it. An unknown or foreign session counts as no proof."""
        own = session is not None and session.user_id == user_id
        if own and session is not None and session.client is SessionClient.APP:
            return cls.passkey_fresh(session, now)
        if PasskeyKind.WEBAUTHN not in live_kinds:
            return True
        return own and session is not None and cls.passkey_fresh(session, now)

    @classmethod
    def change_proof_fresh(cls, session: DeviceSession, now: datetime) -> bool:
        """Whether `session` may change the user's passkeys at `now` (RFC §7.3): a passkey assertion less than
        `CALL_PASSKEY_GRACE` old (`passkey_fresh`) OR a Google sign-in (`auth_kind` GOOGLE) whose `auth_at` is less
        than `CALL_PASSKEY_GRACE` old. Google is the root of trust (§7.6), so a device whose passkey store does not sync
        with the user's existing passkey can still enrol its own."""
        if cls.passkey_fresh(session, now):
            return True
        return session.auth_kind == SessionAuthKind.GOOGLE and now < session.auth_at + cls.CALL_PASSKEY_GRACE

    @classmethod
    def decide_refresh(cls, session: DeviceSession, presented_hash: str, now: datetime) -> RefreshOutcome:
        """What a refresh presenting `presented_hash` (the hash of the cookie's secret) at `now` does to `session`."""
        if not cls.is_live(session, now):
            return RefreshOutcome.DEAD
        if _same(session.refresh_hash, presented_hash):
            return RefreshOutcome.ROTATE
        if (_same(session.prev_refresh_hash, presented_hash) and session.rotated_at is not None
                and now < session.rotated_at + cls.ROTATION_GRACE):
            return RefreshOutcome.GRACE
        return RefreshOutcome.REPLAY
