"""
VoiceCallSetupService — everything a call needs before any audio flows,
whatever the transport (VOICE_WEB_TRANSPORT_RFC §5.5): the one-call-per-user
marker, Lelik's warm session stored on the ticket the relay redeems, and the
call kind.

Extracted from the inline logic in `src/web/voice_webhook_app.py`
(`voice_auth` for the marker/ticket write, `voice_answer` for the persona
assembly + failure handling) so the web entry point (a later task) and the
Twilio webhook can share one implementation instead of two copies drifting
apart.
"""
import asyncio
from typing import TYPE_CHECKING, Awaitable, Callable, Optional

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD
from src.domain.secret_digest import fingerprint
from src.domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD
from src.domain.voice_control_protocol import LOCATION_AT_START_FIELD
from src.domain.coaching_types.learning.voice_learnt_phrases import (
    LEARNT_FIELD,
    learnt_phrases_tool,
    learnt_phrases_tool_declaration,
)
from src.domain.voice_language_pair import INTERPRETER_LANGUAGES_FIELD
from src.domain.voice_mode import UnsupportedVoiceMode, VoiceMode
from src.domain.voice_ticket_keys import call_kind_key, one_call_owner, ticket_key
from src.ports.alert_sink import AlertSinkPort
from src.ports.ephemeral_store import EphemeralStore
from src.utils.logger import logger

if TYPE_CHECKING:  # type-only: services/ must not import agents/ at runtime
    from src.agents.lelik_agent import LelikAgent
    from src.services.coaching_types.learning.tutor_call_service import TutorCallService


# The one-call marker's field naming the call that holds it (`one_call_owner` of its ticket). A marker without it (written
# before the field existed) is released by any call of the user, as before.
ONE_CALL_OWNER_FIELD = "owner"


def one_call_marker_key(user_id: str) -> str:
    return f"voice_one_call:{user_id}"


async def release_one_call_marker(store: EphemeralStore, digest_key: bytes, user_id: str, ticket: str) -> bool:
    """Delete the user's one-call marker unless it names another call as its owner; True when deleted.

    A phone dial takes the marker over from a web call that has not released it yet (VOICE_CALL_CONTROL_CHANNEL_RFC
    §7.5.4), so that call's late end-of-call report must leave the new owner's marker alone. The store has no
    compare-and-delete: a takeover landing between this read and the delete is still lost; the phone path rewrites its
    marker when the dial ends (`/voice/inbound-status`), which usually repairs it (RFC §7.5.4 says when it does not:
    the phone call then runs without a marker, nothing is locked). A marker that cannot be read is
    deleted, as before: a stuck marker locks the user out, a lost one only loosens the one-call limit."""
    key = one_call_marker_key(user_id)
    try:
        marker = await store.get(key)
    except Exception:
        logger.error(f"voice call {fingerprint(ticket)}: reading the one-call marker of {user_id} failed, released "
                     f"unconditionally", exc_info=True)
        marker = None
    owner = marker.get(ONE_CALL_OWNER_FIELD) if isinstance(marker, dict) else None
    if isinstance(owner, str) and owner != one_call_owner(digest_key, ticket):
        logger.info(f"voice call {fingerprint(ticket)}: the one-call marker of {user_id} belongs to another call, "
                    f"left in place")
        return False
    await store.delete(key)
    return True


class VoiceCallSetupError(Exception):
    """Lelik's session could not be prepared; ticket and marker are already released."""


class VoiceCallSetupService:
    """Everything a call needs before any audio flows, whatever the transport
    (VOICE_WEB_TRANSPORT_RFC §5.5): the one-call-per-user marker, Lelik's warm session on the
    ticket the relay redeems, and the call kind the pickup note and the summary header follow; for a tutor call bound to
    a Learning project also its opening (`domain/coaching_types/learning/tutor_lesson_opening.py`) on the call-kind
    record, which the end-of-call
    report hands to `TutorCallHandoff`."""

    def __init__(self, ephemeral_store: EphemeralStore, alert_sink: AlertSinkPort,
                 lelik_agent_provider: Callable[[str], Awaitable[Optional["LelikAgent"]]],
                 *, digest_key: bytes, ticket_ttl_s: int = 300, one_call_ttl_s: int = 3600,
                 tutor_calls: Optional["TutorCallService"] = None) -> None:
        self._tutor = tutor_calls
        self._store = ephemeral_store
        self._digest_key = digest_key
        self._alerts = alert_sink
        self._lelik = lelik_agent_provider
        self._ticket_ttl_s = ticket_ttl_s
        self._one_call_ttl_s = one_call_ttl_s

    @staticmethod
    def _marker_key(user_id: str) -> str:
        return one_call_marker_key(user_id)

    async def claim(self, user_id: str, holder: dict, ttl_s: int) -> bool:
        """Take the user's one-call marker; False (nothing written) when a live one exists. One atomic store claim."""
        if not await self._store.set_if_absent(self._marker_key(user_id), {"in_flight": True, **holder}, ttl_s=ttl_s):
            logger.warning(f"voice setup: refused - {user_id} already has a call in flight")
            return False
        return True

    async def holder(self, user_id: str) -> Optional[dict]:
        return await self._store.get(self._marker_key(user_id))

    def owner_of(self, ticket: str) -> dict:
        """The marker fields that name the call of `ticket` as the holder (merged into a `claim`'s holder)."""
        return {ONE_CALL_OWNER_FIELD: one_call_owner(self._digest_key, ticket)}

    async def wait_released(self, user_id: str, wait_s: float, poll_s: float) -> bool:
        """Poll until the user's one-call marker is gone; False when it is still held after `wait_s`."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait_s
        while await self.holder(user_id) is not None:
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(poll_s)
        return True

    async def prepare(self, ticket: str, user_id: str, account_id: str, call_kind: str,
                      mode: VoiceMode = VoiceMode.LELIK, *, control_token_sha256: Optional[str] = None,
                      location_at_start: bool = False, interpreter_languages: Optional[dict] = None) -> None:
        """`control_token_sha256` (web calls, VOICE_CALL_CONTROL_CHANNEL_RFC §4.1) rides on the ticket record, so the
        relay gets it with the session config; only the digest, never the token. `location_at_start` (NATIVE_CALL_APP_RFC
        §5.6) writes `LOCATION_AT_START_FIELD` on the record, which orders the relay to offer the `geo_start` feature;
        absent otherwise, so existing records are unchanged. `interpreter_languages` (`{"mine": code, "target": code | None}`)
        is the interpreter call's default pair, written as `INTERPRETER_LANGUAGES_FIELD` for the relay; only an
        interpreter call passes it."""
        control: dict = {"control_token_sha256": control_token_sha256} if control_token_sha256 else {}
        if location_at_start:
            control[LOCATION_AT_START_FIELD] = True
        if interpreter_languages is not None and mode is VoiceMode.INTERPRETER:
            control[INTERPRETER_LANGUAGES_FIELD] = interpreter_languages
        # The ticket writes sit inside the same failure handling as the persona assembly: on the
        # phone path the marker is already at its full call TTL here, so a store failure that
        # escaped without a release would lock the owner out of calling for an hour.
        try:
            agent = await self._lelik(user_id)
            if agent is None:
                raise RuntimeError("voice companion is not configured on this deployment")
            # A tutor call bound to an open Learning project is a lesson: its prompt is the provider's lesson profile
            # (Lelik's lesson role), and the project's block is appended as data after the prompt; its opening (the
            # project's slug and the must_say_today list) rides the call-kind record, so the end-of-call report knows
            # which project the call goes to and which words its review scores. An unbound call gets none of it.
            tutor = await self._tutor.call_context(user_id) if mode is VoiceMode.TUTOR and self._tutor is not None else None
            session = await agent.session_config(user_id=user_id, account_id=account_id, mode=mode,
                                                 lesson=tutor is not None)
            kind_record = {"call_kind": call_kind, "mode": mode.value}
            if tutor is not None:
                session = {**session, "instructions": f"{session['instructions']}\n\n{tutor.block}"}
                kind_record[OPENING_FIELD] = tutor.opening.to_record()
                if tutor.learnt is not None:
                    # The call-local tool and its data travel together: the relay answers `learnt_phrases` from this
                    # list, so a call declares the tool exactly when it carries the list
                    # (domain/coaching_types/learning/voice_learnt_phrases).
                    # Both shapes (COACHING_PLATFORM_RFC §6.6): the older keys (the declaration in `tools`, the list
                    # under `LEARNT_FIELD`) for a relay a release behind, and the neutral call-local tool, which a relay
                    # of this release reads alone.
                    session = {**session, "tools": [*session.get("tools", []), learnt_phrases_tool_declaration()],
                               LEARNT_FIELD: tutor.learnt.to_config(),
                               CALL_LOCAL_TOOLS_FIELD: [learnt_phrases_tool(tutor.learnt).to_config()]}
            # identity wins over anything the session carried: /voice/delegate trusts these ids.
            await self._store.set(ticket_key(self._digest_key, ticket), {
                **session, "user_id": user_id, "account_id": account_id, "call_kind": call_kind, "mode": mode.value,
                **control,
            }, ttl_s=self._ticket_ttl_s)
            await self._store.set(call_kind_key(self._digest_key, ticket), kind_record, ttl_s=self._one_call_ttl_s)
        except UnsupportedVoiceMode:
            # A refusal, not a fault: free the marker and ticket, no alert; the caller answers 409.
            logger.warning(f"voice setup: mode {mode.value!r} unavailable for {user_id}")
            await self.release(ticket, user_id)
            raise
        except Exception as exc:
            logger.error(f"voice setup: call preparation failed for {user_id} (ticket {fingerprint(ticket)}): {exc}",
                         exc_info=True)
            try:
                await self.release(ticket, user_id)
            except Exception:
                # Same store that just failed: the marker then expires on its own TTL.
                logger.error(f"voice setup: release after a failed preparation also failed for {user_id}",
                             exc_info=True)
            await self._alerts.post(f"Voice: call preparation failed for user {user_id}: {exc}")
            raise VoiceCallSetupError(str(exc)) from exc

    async def release(self, ticket: str, user_id: str) -> None:
        """Delete the ticket, and the one-call marker while it is still this call's (`release_one_call_marker`)."""
        await self._store.delete(ticket_key(self._digest_key, ticket))
        await release_one_call_marker(self._store, self._digest_key, user_id, ticket)
