"""PasskeyService — passkey enrolment and passkey sign-in for the Cabinet (CABINET_DEVICE_SESSIONS_RFC §7.3).

Each ceremony is two calls. `begin_*` makes a random challenge, stores it in the `EphemeralStore` for
`CHALLENGE_TTL_S` under the SHA-256 of a random nonce, and returns the nonce (the caller keeps it in a short-lived
httponly cookie) with the browser's options. `finish_*` consumes the stored challenge with `get_and_delete`, so an
unknown, expired or already used nonce is refused, and a challenge serves exactly one finish. The verifier
(`SignerVerifierPort`) checks the browser's response against it; the records live in `DeviceSessionRepository`, whose
`revoke_all` (the kill switch) revokes the passkeys with the sessions.

- **Enrolment** is done from a live session (the caller's gate checked it). Its challenge is bound to that user and
  sid, so a nonce begun in one session cannot finish in another. The new passkey takes the session's label and
  platform hint, and the owner is told ("Passkey added", sent literally: the label is untrusted).
- **Sign-in** uses a discoverable credential: no user is named first. The assertion names its credential; the stored
  passkey gives the key and the counter; the user handle the authenticator returns must be that passkey's user. The
  counter advance is written in one transaction (`touch_passkey`), so a replayed or cloned assertion racing the real
  one loses. It returns the user_id only: the caller runs `resume_session` and starts the device session.
- **Removal** revokes one passkey of the user and tells the owner.
- **Changing the set** (enrol, finish enrolling, remove) of a user who already has a live passkey needs a fresh
  passkey assertion OR a fresh Google sign-in on the caller's own session (`_require_fresh`, read from the store;
  Google lets a device whose passkey store does not sync with the existing passkey enrol its own): otherwise a live session
  alone could remove every passkey, or add its own, and switch the call-start check off. Refused with
  `PasskeyFreshRequired`. A user without a live passkey enrols freely.
- **The call-start step-up** (§7.3, §13 decision 1): a voice call start of a user with a live passkey needs a passkey
  assertion on the session less than `DeviceSessionPolicy.CALL_PASSKEY_GRACE` old (`call_start_allowed`); a user
  without one starts as before. The step-up is a sign-in ceremony bound to the user and the session that began it: the
  assertion must come from a passkey of that user, and it is recorded on that session (`passkey_at`). A passkey
  sign-in counts too (`DeviceSessionService.start` sets `passkey_at`).

- **The app key** (NATIVE_CALL_APP_RFC §5.3) is the second key kind (`PasskeyKind.APP_KEY`), verified by a second
  `SignerVerifierPort` (`app_key_verifier`) the ceremonies choose by `kind`. Its verifier checks the key's two
  signatures (P-256 and ML-DSA-65, both required) over the bound message `app_key_message(purpose, challenge, sid)` (the
  session id only for a step-up), so a signature made for one ceremony or session never passes another. Every challenge record stores its kind and `_take` refuses a record of
  another kind, and `_verified` a stored key of another kind: an app-key response never finishes a WebAuthn ceremony nor
  the reverse. A session proves a call start with its own client's kind (`DeviceSessionPolicy.proof_kind`): registration
  and step-up of the other kind are refused. A new app key carries the app's `install_id` and revokes the same user's
  older app keys of that install (nothing else); the kill switch (`revoke_all`) ends app keys with the passkeys.
- **The capture key** (VOICE_NOTES_RFC §6.2) is a third kind (`PasskeyKind.CAPTURE_KEY`) in the app key's format and
  verifier, registered from an app session by the same ceremony, so the app holds a second key pair that can only sign
  a voice note upload (`verify_note_submission`): a stolen session cannot upload, and revoking it stops uploads. A new
  capture key revokes the same install's older capture keys and never its app key (a key's replacements are of its own
  kind). `revoke_all` ends it with the rest.

Every refusal raises `PasskeyRejected` and is logged without the nonce, the challenge or the response.
"""
import base64
import hashlib
import secrets
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, ClassVar, Dict, List, NoReturn, Optional, Tuple

from ..domain.device_session import DeviceSession, SessionClient
from ..domain.device_session_policy import DeviceSessionPolicy
from ..domain.passkey import Passkey, PasskeyKind, credential_hash
from ..domain.passkey_app_key import AppKeyPurpose, app_key_message, valid_install_id
from ..domain.passkey_ceremony import (CaptureKeyRevoked, CaptureKeyUnknown, CeremonyStart, PasskeyFreshRequired,
                                       PasskeyRejected)
from ..domain.ui_messages import UIMessage
from ..domain.user import UserProfile
from ..ports.device_session_repository import DeviceSessionRepository
from ..ports.ephemeral_store import EphemeralStore
from ..ports.signer_verifier import SignerVerifierPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService

_REGISTER, _SIGN_IN, _STEP_UP = "register", "sign_in", "step_up"
_APP_FORMAT_KINDS = (PasskeyKind.APP_KEY, PasskeyKind.CAPTURE_KEY)     # the kinds in the app key's format and verifier


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_nonce() -> str:
    return secrets.token_urlsafe(32)


def _new_challenge() -> bytes:
    return secrets.token_bytes(32)


def _key(nonce: str) -> str:
    return f"passkey_challenge:{hashlib.sha256(nonce.encode('utf-8')).hexdigest()}"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _notice_time(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%H:%M UTC")


def _refuse(what: str) -> NoReturn:
    logger.warning(f"⛔ Passkey ceremony refused: {what}")
    raise PasskeyRejected(what)


class PasskeyService:

    CHALLENGE_TTL_S: ClassVar[int] = 300

    def __init__(self, repo: DeviceSessionRepository, verifier: SignerVerifierPort, challenges: EphemeralStore,
                 notifications: "UserNotificationService", *, app_key_verifier: Optional[SignerVerifierPort] = None,
                 clock: Callable[[], datetime] = _utcnow,
                 new_nonce: Callable[[], str] = _new_nonce, new_challenge: Callable[[], bytes] = _new_challenge) -> None:
        self._repo = repo
        self._verifier = verifier
        self._challenges = challenges
        self._notifications = notifications
        self._app_key_verifier = app_key_verifier
        self._clock = clock
        self._new_nonce = new_nonce
        self._new_challenge = new_challenge

    # ------------------------------------------------------------------ enrolment

    async def begin_registration(self, user: UserProfile, session: DeviceSession, *,
                                 kind: PasskeyKind = PasskeyKind.WEBAUTHN) -> CeremonyStart:
        """Start adding a key of `kind` from `session` (live, the caller's gate checked it) of `user`; the session's
        client must be one that may register that kind (`DeviceSessionPolicy.may_register`). The user's live passkeys
        are excluded, so the browser refuses to register one of them again."""
        verifier = self._verifier_for(kind)
        if session.user_id != user.user_id:
            _refuse(f"session {session.sid[:8]} is not a session of {user.user_id[:8]}")
        if not DeviceSessionPolicy.may_register(session, kind):
            _refuse(f"a {session.client.value} session cannot register a {kind.value} key")
        await self._require_enrolment_proof(user.user_id, session, kind)
        live = [p.credential_id for p in await self._repo.list_passkeys(user.user_id)
                if p.revoked_at is None and p.kind is PasskeyKind.WEBAUTHN]
        challenge, nonce = self._new_challenge(), self._new_nonce()
        name = user.email or user.user_id
        options = await verifier.registration_options(
            user_id=user.user_id, user_name=name, display_name=user.display_name or name, challenge=challenge,
            exclude_credential_ids=live)
        await self._challenges.set(_key(nonce), {"purpose": _REGISTER, "challenge": _b64(challenge), "kind": kind.value,
                                                 "user_id": user.user_id, "sid": session.sid}, self.CHALLENGE_TTL_S)
        return CeremonyStart(nonce=nonce, options=options)

    async def finish_registration(self, nonce: str, response: Dict[str, Any], user: UserProfile,
                                  session: DeviceSession, *, kind: PasskeyKind = PasskeyKind.WEBAUTHN,
                                  install_id: Optional[str] = None) -> Passkey:
        """Verify the new credential for the challenge `nonce` names, store the key and tell the owner. The challenge
        must have been begun by this user in this session, for this `kind`. An app key or a capture key needs the app's
        `install_id` and revokes the user's older keys of the same kind of that install."""
        verifier = self._verifier_for(kind)
        record = await self._take(nonce, _REGISTER, kind)
        if record.get("user_id") != user.user_id or record.get("sid") != session.sid or session.user_id != user.user_id:
            _refuse(f"registration challenge not begun by {user.user_id[:8]} in session {session.sid[:8]}")
        if kind in _APP_FORMAT_KINDS and not valid_install_id(install_id):
            _refuse(f"a {kind.value} needs a valid install id")
        await self._require_enrolment_proof(user.user_id, session, kind)
        verified = await verifier.verify_registration(response, challenge=self._signed(record, kind))
        now = self._clock()
        passkey = Passkey(
            cred_hash=credential_hash(verified.credential_id), credential_id=verified.credential_id,
            user_id=user.user_id, account_id=session.account_id, kind=kind,
            public_key=verified.public_key, algorithm=verified.algorithm, sign_count=verified.sign_count,
            label=session.label, platform_hint=session.platform_hint, backup_eligible=verified.backup_eligible,
            created_at=now, install_id=install_id if kind in _APP_FORMAT_KINDS else None)
        if not await self._repo.add_passkey(passkey):
            _refuse(f"credential {passkey.cred_hash[:8]} is already registered")
        logger.info(f"🔑 Passkey enrolled: user={user.user_id[:8]} key={passkey.cred_hash[:8]} kind={kind.value} "
                    f"synced={passkey.backup_eligible}")
        if kind in _APP_FORMAT_KINDS:
            await self._revoke_older_keys(passkey, now)
        notice = UIMessage.CAPTURE_KEY_ADDED_NOTICE if kind is PasskeyKind.CAPTURE_KEY else UIMessage.PASSKEY_ADDED_NOTICE
        await self._notify(passkey, notice, now)
        return passkey

    # ------------------------------------------------------------------ sign-in

    async def begin_sign_in(self, *, kind: PasskeyKind = PasskeyKind.WEBAUTHN) -> CeremonyStart:
        """Start a sign-in with any key of `kind` (no user named)."""
        verifier = self._verifier_for(kind)
        challenge, nonce = self._new_challenge(), self._new_nonce()
        options = await verifier.authentication_options(challenge=challenge)
        await self._challenges.set(_key(nonce), {"purpose": _SIGN_IN, "challenge": _b64(challenge), "kind": kind.value},
                                   self.CHALLENGE_TTL_S)
        return CeremonyStart(nonce=nonce, options=options)

    async def finish_sign_in(self, nonce: str, response: Dict[str, Any], *,
                             kind: PasskeyKind = PasskeyKind.WEBAUTHN) -> str:
        """Verify the browser's assertion for the challenge `nonce` names and record the passkey's use. Returns the
        passkey's user_id; the caller still runs `resume_session` (active user, whitelist, account) before a session."""
        return (await self.finish_sign_in_key(nonce, response, kind=kind)).user_id

    async def finish_sign_in_key(self, nonce: str, response: Dict[str, Any], *,
                                 kind: PasskeyKind = PasskeyKind.WEBAUTHN) -> Passkey:
        """`finish_sign_in` returning the key that signed in (the app-key sign-in reads its install, the device the
        session belongs to)."""
        record = await self._take(nonce, _SIGN_IN, kind)
        passkey, sign_count = await self._verified(record, response, kind)
        await self._touch(passkey, sign_count)
        logger.info(f"🔑 Passkey sign-in: user={passkey.user_id[:8]} key={passkey.cred_hash[:8]}")
        return passkey

    # ------------------------------------------------------------------ the call-start step-up

    async def live_passkeys(self, user_id: str) -> List[Passkey]:
        """The user's passkeys that are not revoked, oldest first."""
        return [p for p in await self._repo.list_passkeys(user_id) if p.revoked_at is None]

    async def call_start_allowed(self, user_id: str, sid: str) -> bool:
        """Whether session `sid` of `user_id` may start a voice call now (`DeviceSessionPolicy.call_start_allowed`:
        each client proves with its own key kind). Read from the store, never from a cache: a store error propagates
        (the caller refuses)."""
        live_kinds = {p.kind for p in await self.live_passkeys(user_id)}
        session = await self._repo.get(sid)
        return DeviceSessionPolicy.call_start_allowed(session, user_id, live_kinds, self._clock())

    async def session_client(self, sid: str) -> Optional[SessionClient]:
        """Which client holds session `sid` (`DeviceSession.client`), or None when no record is stored. Read from the
        store like `call_start_allowed`; a store error propagates."""
        session = await self._repo.get(sid)
        return session.client if session is not None else None

    async def begin_step_up(self, user_id: str, sid: str, *, kind: PasskeyKind = PasskeyKind.WEBAUTHN) -> CeremonyStart:
        """Start the step-up of session `sid` (live, the caller's gate checked it) of `user_id` with a key of `kind`.
        A stored session of the user whose client proves with another kind is refused; a missing session still gets a
        challenge and is refused at `record_passkey_assertion`."""
        verifier = self._verifier_for(kind)
        stored = await self._repo.get(sid)
        if stored is not None and stored.user_id == user_id:
            proves_with = DeviceSessionPolicy.proof_kind(stored.client)
            if proves_with is not kind:
                _refuse(f"a {stored.client.value} session steps up with a {proves_with.value} key")
        challenge, nonce = self._new_challenge(), self._new_nonce()
        options = await verifier.authentication_options(challenge=challenge)
        await self._challenges.set(_key(nonce), {"purpose": _STEP_UP, "challenge": _b64(challenge), "kind": kind.value,
                                                 "user_id": user_id, "sid": sid}, self.CHALLENGE_TTL_S)
        return CeremonyStart(nonce=nonce, options=options)

    async def finish_step_up(self, nonce: str, response: Dict[str, Any], user_id: str, sid: str, *,
                             kind: PasskeyKind = PasskeyKind.WEBAUTHN) -> None:
        """Verify the assertion for the step-up challenge `nonce` names, begun by `user_id` in session `sid`, from a
        passkey of that user; record the passkey's use and the assertion on the session."""
        record = await self._take(nonce, _STEP_UP, kind)
        if record.get("user_id") != user_id or record.get("sid") != sid:
            _refuse(f"step-up challenge not begun by {user_id[:8]} in session {sid[:8]}")
        passkey, sign_count = await self._verified(record, response, kind)
        if passkey.user_id != user_id:
            _refuse(f"credential {passkey.cred_hash[:8]} is not a passkey of {user_id[:8]}")
        await self._touch(passkey, sign_count)
        if not await self._repo.record_passkey_assertion(sid, user_id, self._clock()):
            _refuse(f"session {sid[:8]} could not record the assertion (absent, not the user's, or ended)")
        logger.info(f"🔑 Passkey step-up: user={user_id[:8]} sid={sid[:8]} key={passkey.cred_hash[:8]}")

    # ------------------------------------------------------------------ the capture key's use

    async def find_capture_key(self, key_id: str) -> Passkey:
        """The live capture key named by `key_id` (base64url), nothing verified: the cheap first half of an upload's
        check, run before the body is read. `CaptureKeyUnknown`: malformed id, no such key, or a key of another kind;
        `CaptureKeyRevoked`: the key was revoked."""
        verifier = self._verifier_for(PasskeyKind.CAPTURE_KEY)
        try:
            cred_hash = credential_hash(await verifier.credential_id_of({"key_id": key_id}))
        except PasskeyRejected as exc:
            raise CaptureKeyUnknown("capture key id is malformed") from exc
        passkey = await self._repo.get_passkey(cred_hash)
        if passkey is None or passkey.kind is not PasskeyKind.CAPTURE_KEY:
            logger.warning(f"⛔ Note upload refused: key={cred_hash[:8]} is not a capture key")
            raise CaptureKeyUnknown(f"credential {cred_hash[:8]} is not a capture key")
        if passkey.revoked_at is not None:
            logger.warning(f"⛔ Note upload refused: capture key {cred_hash[:8]} is revoked")
            raise CaptureKeyRevoked(f"capture key {cred_hash[:8]} is revoked")
        return passkey

    async def verify_note_submission(self, key_id: str, message: bytes, signature: str,
                                     mldsa_signature: str) -> Passkey:
        """The capture key a voice note upload was signed by, once both signatures verified over `message` (the bytes
        `note_submit_message` builds), with its use recorded. `key_id`, `signature` and `mldsa_signature` are the
        base64url texts of the upload's headers. `CaptureKeyUnknown`: no such key, or a key of another kind (an app key
        never uploads); `CaptureKeyRevoked`: the key was revoked; `PasskeyRejected`: a signature that does not verify.
        Reads the store, writes only the key's last use."""
        verifier = self._verifier_for(PasskeyKind.CAPTURE_KEY)
        response = {"key_id": key_id, "signature": signature, "mldsa_signature": mldsa_signature}
        passkey = await self.find_capture_key(key_id)
        cred_hash = passkey.cred_hash
        verified = await verifier.verify_authentication(
            response, challenge=message, public_key=passkey.public_key, sign_count=passkey.sign_count)
        if not await self._repo.touch_passkey(cred_hash, verified.sign_count, self._clock()):
            raise CaptureKeyRevoked(f"capture key {cred_hash[:8]} was revoked meanwhile")
        return passkey

    # ------------------------------------------------------------------ removal

    async def remove(self, user_id: str, cred_hash: str, session: DeviceSession) -> bool:
        """Revoke one passkey of `user_id` and tell the owner; `session` is the caller's own and must carry a fresh
        passkey assertion while the user has a live passkey (`PasskeyFreshRequired` otherwise). False for an unknown
        passkey, one of another user (refused, nothing written) or one already revoked."""
        await self._require_fresh(user_id, session)
        passkey = await self._repo.get_passkey(cred_hash)
        if passkey is None or passkey.user_id != user_id:
            logger.warning(f"⛔ Passkey removal refused: key={cred_hash[:8]} is not a passkey of {user_id[:8]}")
            return False
        now = self._clock()
        if not await self._repo.revoke_passkey(cred_hash, now):
            return False
        await self._notify(passkey, UIMessage.PASSKEY_REMOVED_NOTICE, now)
        return True

    # ------------------------------------------------------------------ helpers

    async def _require_fresh(self, user_id: str, session: DeviceSession) -> None:
        """Refuse unless the user has no live passkey or the caller's own session (re-read from the store, never the
        object the caller holds) was proved less than `CALL_PASSKEY_GRACE` ago by a passkey assertion or a Google sign-in
        (`DeviceSessionPolicy.change_proof_fresh`)."""
        if not await self.live_passkeys(user_id):
            return
        stored = await self._repo.get(session.sid)
        if (stored is not None and stored.user_id == user_id and stored.revoked_at is None
                and DeviceSessionPolicy.change_proof_fresh(stored, self._clock())):
            return
        logger.warning(f"⛔ Passkey change refused: user={user_id[:8]} sid={session.sid[:8]} has no fresh proof")
        raise PasskeyFreshRequired(f"session {session.sid[:8]} has no fresh passkey assertion or Google sign-in")

    async def _require_enrolment_proof(self, user_id: str, session: DeviceSession, kind: PasskeyKind) -> None:
        """What adding a key of `kind` needs. A capture key needs a fresh app-key step-up on the caller's own session
        (the Face ID of `DeviceSessionPolicy.passkey_fresh`, RFC §8.3), always: it outlives the session that made it, so
        a briefly held app session must not be able to mint one. Every other kind keeps `_require_fresh`."""
        if kind is not PasskeyKind.CAPTURE_KEY:
            await self._require_fresh(user_id, session)
            return
        stored = await self._repo.get(session.sid)
        if (stored is not None and stored.user_id == user_id and stored.revoked_at is None
                and DeviceSessionPolicy.passkey_fresh(stored, self._clock())):
            return
        logger.warning(f"⛔ Capture key refused: user={user_id[:8]} sid={session.sid[:8]} has no fresh app-key step-up")
        raise PasskeyFreshRequired(f"session {session.sid[:8]} has no fresh app-key step-up")

    def _verifier_for(self, kind: PasskeyKind) -> SignerVerifierPort:
        """The verifier of `kind`; an app key without its verifier is refused."""
        if kind is PasskeyKind.WEBAUTHN:
            return self._verifier
        if self._app_key_verifier is None:
            _refuse("app keys not configured")
        return self._app_key_verifier

    async def _take(self, nonce: str, purpose: str, kind: PasskeyKind) -> Dict[str, Any]:
        """Consume the challenge record `nonce` names; refused when absent, expired, used, or of another ceremony or
        kind (a record without a kind reads `webauthn`)."""
        record = await self._challenges.get_and_delete(_key(nonce))
        if record is None:
            _refuse(f"{purpose} challenge unknown, expired or already used")
        if record.get("purpose") != purpose:
            _refuse(f"{purpose} challenge is of another ceremony")
        if record.get("kind", PasskeyKind.WEBAUTHN.value) != kind.value:
            _refuse(f"{purpose} challenge is of another kind")
        return record

    async def _verified(self, record: Dict[str, Any], response: Dict[str, Any],
                        kind: PasskeyKind) -> Tuple[Passkey, int]:
        """The live key of `kind` an assertion names and the counter it reported, once the assertion verified against
        the record's challenge (the bound message, for an app key) and the key, and (WebAuthn) its user handle is that
        passkey's user. Nothing is written."""
        verifier = self._verifier_for(kind)
        cred_hash = credential_hash(await verifier.credential_id_of(response))
        passkey = await self._repo.get_passkey(cred_hash)
        if passkey is None or passkey.revoked_at is not None:
            _refuse(f"credential {cred_hash[:8]} is not a live passkey")
        if passkey.kind is not kind:
            _refuse(f"credential {cred_hash[:8]} is not a key of this kind")
        verified = await verifier.verify_authentication(
            response, challenge=self._signed(record, kind), public_key=passkey.public_key,
            sign_count=passkey.sign_count)
        if kind is PasskeyKind.WEBAUTHN and verified.user_handle != passkey.user_id.encode("utf-8"):
            _refuse(f"credential {cred_hash[:8]} answered with another user handle than its passkey's")
        return passkey, verified.sign_count

    async def _revoke_older_keys(self, new: Passkey, now: datetime) -> None:
        """Revoke the same user's live keys of `new`'s kind and install other than `new` (a new key from an install
        replaces that install's older ones of its kind: a capture key never revokes the app key); another user's,
        another install's, another kind's and WebAuthn keys are never touched."""
        revoked = 0
        for key in await self._repo.list_passkeys(new.user_id):
            if (key.kind is new.kind and key.user_id == new.user_id and key.install_id == new.install_id
                    and key.cred_hash != new.cred_hash and key.revoked_at is None
                    and await self._repo.revoke_passkey(key.cred_hash, now)):
                revoked += 1
        if revoked:
            logger.info(f"🔑 {new.kind.value} replaced: user={new.user_id[:8]} key={new.cred_hash[:8]} revoked={revoked}")

    async def _touch(self, passkey: Passkey, sign_count: int) -> None:
        """Record the passkey's use; refused when it was revoked meanwhile or its counter did not advance."""
        if not await self._repo.touch_passkey(passkey.cred_hash, sign_count, self._clock()):
            _refuse(f"credential {passkey.cred_hash[:8]} use not recorded (revoked, or its counter did not advance)")

    @staticmethod
    def _signed(record: Dict[str, Any], kind: PasskeyKind) -> bytes:
        """What the verifier is handed as `challenge`: the raw challenge for WebAuthn; for an app key the bound message
        of the record's purpose (and, for a step-up, its session)."""
        raw = base64.urlsafe_b64decode(record["challenge"])
        if kind is PasskeyKind.WEBAUTHN:
            return raw
        purpose = AppKeyPurpose(record["purpose"])
        return app_key_message(purpose, raw, record["sid"] if purpose is AppKeyPurpose.STEP_UP else None)

    async def _notify(self, passkey: Passkey, message: UIMessage, now: datetime) -> None:
        """A passkey notice; a failure is logged and never fails the ceremony."""
        try:
            sent = await self._notifications.notify_ui_notice(
                passkey.user_id, passkey.account_id, message, label=passkey.label, time=_notice_time(now))
        except Exception as exc:
            logger.error(f"💥 Passkey notice failed: user={passkey.user_id[:8]} key={passkey.cred_hash[:8]}: {exc}",
                         exc_info=True)
            return
        if not sent:
            logger.warning(f"Passkey notice not delivered: user={passkey.user_id[:8]} key={passkey.cred_hash[:8]}")
