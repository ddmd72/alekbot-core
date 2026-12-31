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
from typing import TYPE_CHECKING, Awaitable, Callable, Optional, Tuple

from src.domain.call_local_tool import CALL_LOCAL_TOOLS_FIELD
from src.domain.coaching_hooks import Feed, FeedHook, no_feed
from src.domain.project import Project
from src.domain.secret_digest import fingerprint
from src.domain.voice_call_pace import PACE_CONFIG_FIELD, PACE_REMEMBERED_FIELD
from src.domain.voice_control_protocol import LOCATION_AT_START_FIELD, TEXT_AWAY_AT_START_FIELD
from src.domain.voice_course import CALL_PROJECT_FIELD, VoiceCourseUnavailable
from src.domain.voice_language_pair import INTERPRETER_LANGUAGES_FIELD
from src.domain.voice_mode import UnsupportedVoiceMode, VoiceMode
from src.domain.voice_pace import VoicePace
from src.domain.voice_ticket_keys import call_kind_key, one_call_owner, ticket_key
from src.ports.alert_sink import AlertSinkPort
from src.ports.ephemeral_store import EphemeralStore
from src.utils.logger import logger

if TYPE_CHECKING:  # type-only: services/ must not import agents/ at runtime
    from src.agents.lelik_agent import LelikAgent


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


async def _no_bound_project(user_id: str) -> Optional[Project]:
    """No voice binding is read: every call is unbound (a setup built without the reader)."""
    return None


async def _no_remembered_pace(user_id: str) -> Optional[VoicePace]:
    """No pace is remembered: a tutor call opens at the usual speed (a setup built without the reader)."""
    return None


class VoiceCallSetupError(Exception):
    """Lelik's session could not be prepared; ticket and marker are already released."""


class VoiceCallSetupService:
    """Everything a call needs before any audio flows, whatever the transport
    (VOICE_WEB_TRANSPORT_RFC §5.5): the one-call-per-user marker, Lelik's warm session on the
    ticket the relay redeems, and the call kind the pickup note and the summary header follow; for a call its type feeds
    (hook 6, `feed`: a tutor call bound to a Learning project) also the type's block in the instructions, its opening on
    the call-kind record, which the end-of-call report hands on, and its call-local tools in the session config."""

    def __init__(self, ephemeral_store: EphemeralStore, alert_sink: AlertSinkPort,
                 lelik_agent_provider: Callable[[str], Awaitable[Optional["LelikAgent"]]],
                 *, digest_key: bytes, ticket_ttl_s: int = 300, one_call_ttl_s: int = 3600,
                 feed: FeedHook = no_feed,
                 bound_project: Callable[[str], Awaitable[Optional[Project]]] = _no_bound_project,
                 remembered_pace: Callable[[str], Awaitable[Optional[VoicePace]]] = _no_remembered_pace,
                 course_of_call: Optional[Callable[[str], Awaitable[Optional[Project]]]] = None) -> None:
        # Hook 6 and what it is asked about: the open project the user's voice binding names (`VoiceBoundProject`).
        self._feed = feed
        self._bound_project = bound_project
        # The same question for a tutor call that names no course (`VoiceCourses.course_of_call`: the binding, else the
        # only open course); None: the binding alone answers it. The other modes never ask it.
        self._course_of_call = course_of_call
        # How fast an ordinary tutor call starts (`TutorPaceService.remembered`); never raises.
        self._remembered_pace = remembered_pace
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

    async def _fed(self, user_id: str, mode: VoiceMode,
                   chosen: Optional[Project]) -> Tuple[Optional[Project], Optional[Feed]]:
        """Hook 6 and the project it was asked with: `chosen`, the one the caller named for this call, else the open
        project the user's voice binding names (for a tutor call, `course_of_call`). (None, None) without either, without a feed (no read then) or when the
        binding cannot be read: logged, and the call goes on unfed, as a type's own failed render does. A call whose
        caller named the project is never run unfed: it would be somebody else's lesson (`VoiceCourseUnavailable`)."""
        if chosen is not None:
            feed = await self._feed(chosen, mode.value)
            if feed is None:
                raise VoiceCourseUnavailable(chosen.slug)
            return chosen, feed
        if self._feed is no_feed:
            return None, None
        try:
            read = self._course_of_call if mode is VoiceMode.TUTOR and self._course_of_call else self._bound_project
            project = await read(user_id)
        except Exception:
            logger.error(f"voice setup: the voice binding of {user_id} could not be read; the call runs unfed",
                         exc_info=True)
            return None, None
        feed = await self._feed(project, mode.value) if project is not None else None
        return (project, feed) if feed is not None else (None, None)

    async def _pace(self, user_id: str, mode: VoiceMode, feed: Optional[Feed]) -> Optional[dict]:
        """How fast the call starts and whether a change in it is kept for the next one (`PACE_CONFIG_FIELD`); None when
        there is neither. A call whose type names its pace starts there, never at the remembered one, goes back there
        when the caller wants it as before, and keeps nothing: whoever plans the course decides the next one, from the
        call's record. Every other tutor call goes by what the caller last asked for."""
        if feed is not None and feed.pace is not None:
            return {"start": feed.pace.value, "usual": feed.pace.value, "remembered": False}
        if mode is not VoiceMode.TUTOR or self._remembered_pace is _no_remembered_pace:
            return None
        start = await self._remembered_pace(user_id)
        return {"start": start.value if start is not None else None, "remembered": True}

    async def prepare(self, ticket: str, user_id: str, account_id: str, call_kind: str,
                      mode: VoiceMode = VoiceMode.LELIK, *, control_token_sha256: Optional[str] = None,
                      location_at_start: bool = False, interpreter_languages: Optional[dict] = None,
                      project: Optional[Project] = None) -> None:
        """`control_token_sha256` (web calls, VOICE_CALL_CONTROL_CHANNEL_RFC §4.1) rides on the ticket record, so the
        relay gets it with the session config; only the digest, never the token. `location_at_start` (NATIVE_CALL_APP_RFC
        §5.6) writes `LOCATION_AT_START_FIELD` on the record, which orders the relay to offer the `geo_start` feature;
        absent otherwise, so existing records are unchanged. `interpreter_languages` (`{"mine": code, "target": code | None}`)
        is the interpreter call's default pair, written as `INTERPRETER_LANGUAGES_FIELD` for the relay; only an
        interpreter call passes it. `project` is the open project the caller named for this call: it goes before the
        voice binding, and the call is refused (`VoiceCourseUnavailable`, the marker and ticket released) when its type
        gives the call nothing."""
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
            # A call its type feeds (hook 6; a tutor call bound to an open Learning project, a lesson) runs on the
            # provider's lesson profile (Lelik's lesson role), with the type's block appended as data after the prompt;
            # its opening rides the call-kind record, so the end-of-call report knows where the call goes. A call
            # nothing feeds gets none of it.
            fed_from, feed = await self._fed(user_id, mode, project)
            session = await agent.session_config(user_id=user_id, account_id=account_id, mode=mode,
                                                 lesson=feed is not None)
            kind_record = {"call_kind": call_kind, "mode": mode.value}
            pace = await self._pace(user_id, mode, feed)
            if pace is not None:
                control[PACE_CONFIG_FIELD] = pace
                if pace["remembered"]:
                    # The end-of-call report remembers a changed pace only for such a call.
                    kind_record[PACE_REMEMBERED_FIELD] = True
            if feed is not None and fed_from is not None:
                control[CALL_PROJECT_FIELD] = kind_record[CALL_PROJECT_FIELD] = fed_from.slug
                session = {**session, "instructions": f"{session['instructions']}\n\n{feed.block}"}
                kind_record.update(feed.opening)
                if feed.text_away:
                    control[TEXT_AWAY_AT_START_FIELD] = True
                if feed.tools:
                    # A call-local tool and its data travel together (COACHING_PLATFORM_RFC §6.6): the relay declares
                    # each from this key and answers it from its data, so a call declares a tool exactly when it
                    # carries its data. The older keys are no longer written (P8): the relay reads this key since P2.
                    session = {**session, CALL_LOCAL_TOOLS_FIELD: [tool.to_config() for tool in feed.tools]}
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
        except VoiceCourseUnavailable:
            # A refusal too; what could not be read was logged where it was read.
            logger.warning(f"voice setup: the course named for the call of {user_id} cannot take it")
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
