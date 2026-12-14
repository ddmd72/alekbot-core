"""DeviceSession — one signed-in device of the Cabinet, revocable server-side (CABINET_DEVICE_SESSIONS_RFC §7.1).

The record behind a device's refresh cookie: who owns it, how and when it was signed in, the rotating refresh secret
(only its SHA-256 is stored, `refresh_secret_hash` in `device_session_policy`), and its revocation. The lifetimes that
read these fields are `DeviceSessionPolicy`'s. `label` and `platform_hint` come from the User-Agent: untrusted text,
shown literally and never obeyed.

This module holds the record and the three enums of its fields (`SessionAuthKind`, `SessionClient`,
`SessionRevokeReason`) on purpose: they have no meaning apart from it.
"""
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict


class SessionAuthKind(str, Enum):
    """How the session was signed in: a Google OAuth login, a passkey assertion (§7.3), or an app-key assertion of the
    native call app (NATIVE_CALL_APP_RFC §5.3)."""
    GOOGLE = "google"
    PASSKEY = "passkey"
    APP_KEY = "app_key"


class SessionClient(str, Enum):
    """Which client holds the session: a browser, or the native call app (NATIVE_CALL_APP_RFC §5.3). Set at start,
    never changed."""
    WEB = "web"
    APP = "app"


class SessionRevokeReason(str, Enum):
    """Why a session was revoked: the owner's logout, a row of the devices list, the kill switch (`$devices off`), a
    refresh secret presented after it had been rotated away (a replay), the account lock (§7.8), a newer sign-in of
    the same device taking its place (`superseded`: the same `device_key`), or no activity for
    `DeviceSessionPolicy.IDLE_TTL` (`idle`: written when the list is read)."""
    LOGOUT = "logout"
    DEVICE_LIST = "device_list"
    KILL_SWITCH = "kill_switch"
    REPLAY = "replay"
    ACCOUNT_LOCK = "account_lock"
    SUPERSEDED = "superseded"
    IDLE = "idle"


class DeviceSession(BaseModel):
    """One device session (frozen; change it with `model_copy(update=...)`). Every datetime is tz-aware UTC.

    `expires_at` is the absolute end (`created_at` + `DeviceSessionPolicy.ABSOLUTE_TTL`); `purge_after` is the
    Firestore TTL field (`last_seen_at` + `DeviceSessionPolicy.PURGE_AFTER`). `prev_refresh_hash` and `rotated_at` are
    None until the first rotation; `revoked_at` and `revoke_reason` are None while the session is not revoked.
    `passkey_at` is when a passkey assertion last proved this session (its passkey sign-in, or the step-up a call start
    asks for, §7.3); None until one did. A call start reads it (`DeviceSessionPolicy.passkey_fresh`).
    `facts_unlocked_until` is when the facts PIN's unlock of this session ends (§7.7); None while it was never unlocked
    or after a relock.
    `client` is set at start: `app` by the native exchange and the app-key sign-in, `web` everywhere else; a stored
    record without it reads `web`.
    `geo_city` and `geo_country` are where the sign-in came from (`sign_in_place.SignInPlace`), named at start in the
    user's UI language and never changed; None when the place is unknown or for a record from before it was stored.
    The address they were looked up from is never part of the record.
    `device_key` is which physical device signed in: the SHA-256 of the browser's long-lived device cookie, or of the
    app install's id for an app-key sign-in (`device_session_policy.device_key_of`, `app_device_key_of`); None for a
    sign-in that presents no device identity (the native exchange) and for older records. Sessions with one
    `device_key` are one device: a new sign-in supersedes the others. The raw cookie value is never stored.
    `model_hint` is the model the device's screen suggests (`screen_model`, a vocabulary label or "Mac · W×H"), set
    once after sign-in by the Cabinet page; display only, never identity. None until then and for older records."""

    model_config = ConfigDict(frozen=True)

    sid: str
    user_id: str
    account_id: str
    label: str
    platform_hint: str
    auth_kind: SessionAuthKind
    auth_at: datetime
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    refresh_hash: str
    prev_refresh_hash: Optional[str] = None
    rotated_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    revoke_reason: Optional[SessionRevokeReason] = None
    purge_after: datetime
    passkey_at: Optional[datetime] = None
    facts_unlocked_until: Optional[datetime] = None
    client: SessionClient = SessionClient.WEB
    geo_city: Optional[str] = None
    geo_country: Optional[str] = None
    device_key: Optional[str] = None
    model_hint: Optional[str] = None
