"""
TutorCallHandoff — the one server path a tutor call takes to the learner's Learning project, whichever way the learner
sent it: by asking Lelik during the call (`send_call_to_project`, the relay's end-of-call report then carries
`send_to_project`) or with the button on the call page after the call.

The call's text is the server's own record: the turns the relay reported at the call's end
(`/voice/submit-transcript`), never the page's lines, so a lesson reaches the project word for word either way and
the app's body needs no change (its entries are not read, `parse_call_text_request`). One record per user,
`tutor_call_key` in the voice tickets store, for a day (a call sent the evening after still goes):

- `call_ended` runs at every tutor call's end report, bound or not. When the learner asked Lelik to send it (and the
  call is bound), the record says `sent` first, then the call is saved, so a button pressed meanwhile answers ok and
  sends nothing. Otherwise the record keeps `{turns, opening, started, duration_s}` for the button. A requested send
  that did not go through keeps the call for the button instead.
- `requested` is the button. The page's bye reaches the main service seconds before the relay's report, so it polls
  for the record up to `wait_s`, then claims it atomically (`get_and_delete`): a kept call is saved and the record
  then says `sent`; `sent` answers ok with no second send; nothing is `no_call`; a call that opened without a bound
  project is `no_project`. A send that did not go through puts the call back, so pressing again tries again.

A call bound to a project (its opening names one) that said anything also counts as the learner's activity for the
Learning silence ladder, whether or not it is ever sent: `call_ended` hands the call's start to `call_day`
(`TutorCallService.record_call_day`, which records the learner's day on the project's clock), after the call is kept or
sent; that write never raises here.

Saving is `CallTextFileService.save` with a project request built from the turns (`entries_from_turns`), the opening
the call began with and its start, which goes on to `TutorCallService.send_call`: one send per call.

Public interface:
    TutorCallHandoff(store, files, *, digest_key, call_day=None, wait_s=20.0, poll_s=0.5, now=..., sleep=asyncio.sleep)
    call_ended(user_id, account_id, kind_record, turns, send_requested) -> None     raises on a malformed report or a
                                                                                     store error (the route alerts)
    requested(user_id, account_id) -> CallTextFileOutcome                           never raises
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional, Tuple

from ..domain.call_text_file import TARGET_PROJECT, CallTextFileOutcome, CallTextRequest, entries_from_turns
from ..domain.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from ..domain.voice_mode import VoiceMode
from ..domain.voice_ticket_keys import tutor_call_key
from ..ports.ephemeral_store import EphemeralStore
from ..utils.logger import logger

if TYPE_CHECKING:
    from .call_text_file_service import CallTextFileService

# A day: the learner may send the call the evening after; past it the button answers `no_call`.
TUTOR_CALL_TTL_S = 24 * 3600

_TURNS, _OPENING, _STARTED, _DURATION, _SENT = "turns", "opening", "started", "duration_s", "sent"

# (user_id, slug, the call's start) -> whether the day was written: a bound call's day on its project's clock
# (`TutorCallService.record_call_day`, which never raises).
CallDayRecorder = Callable[[str, str, datetime], Awaitable[bool]]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _moment(raw: Any) -> Optional[datetime]:
    """A reported turn time as an aware datetime (naive is UTC); None when absent or unreadable."""
    if not isinstance(raw, str):
        return None
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _span(turns: Any, now: datetime) -> Tuple[datetime, float]:
    """When the call started and how long it ran: the first turn's start to the last turn's end, read from the report;
    `now` (the report's arrival, the call's end) stands in for a time the report lacks."""
    first = _moment(turns[0].get("started_at")) if turns and isinstance(turns[0], dict) else None
    last = _moment(turns[-1].get("ended_at")) if turns and isinstance(turns[-1], dict) else None
    started = first or now
    ended = last or now
    return started, max(0.0, (ended - started).total_seconds())


class TutorCallHandoff:
    def __init__(
        self,
        store: EphemeralStore,
        files: "CallTextFileService",
        *,
        digest_key: bytes,
        call_day: Optional[CallDayRecorder] = None,
        wait_s: float = 20.0,
        poll_s: float = 0.5,
        now: Callable[[], datetime] = _utcnow,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._store = store
        self._files = files
        self._digest_key = digest_key
        self._call_day = call_day
        self._wait_s = wait_s
        self._poll_s = poll_s
        self._now = now
        self._sleep = sleep

    def _key(self, user_id: str) -> str:
        return tutor_call_key(self._digest_key, user_id)

    async def call_ended(self, user_id: str, account_id: str, kind_record: Optional[Dict[str, Any]], turns: Any,
                         send_requested: bool) -> None:
        """Keep the tutor call that just ended for its project, or send it now when the learner asked Lelik to."""
        entries = entries_from_turns(turns)      # a malformed report raises here, before anything is written
        key = self._key(user_id)
        if not entries:
            # Nothing was said: there is no call to send, and the user's previous call is no longer the last one.
            await self._store.delete(key)
            logger.info("[TutorCallHandoff] %s: the call has no text; nothing kept", user_id[:8])
            return
        opening = kind_record.get(OPENING_FIELD) if isinstance(kind_record, dict) else None
        started, duration = _span(turns, self._now())
        record: Dict[str, Any] = {_TURNS: list(turns), _STARTED: started.isoformat(), _DURATION: duration}
        bound = LessonOpening.from_record(opening)
        if bound is not None:
            record[_OPENING] = opening
        if send_requested and _OPENING in record:
            await self._store.set(key, {_SENT: True}, ttl_s=TUTOR_CALL_TTL_S)
            outcome = await self._save(user_id, account_id, record)
            if outcome.saved:
                logger.info("[TutorCallHandoff] %s: sent to the project as asked during the call", user_id[:8])
                await self._record_day(user_id, bound, started)
                return
            logger.error("[TutorCallHandoff] %s: the call asked for during the call was not sent (%s); kept for the "
                         "button", user_id[:8], outcome.reason)
        elif send_requested:
            logger.warning("[TutorCallHandoff] %s: asked to send a call with no bound project; kept, nothing sent",
                           user_id[:8])
        await self._store.set(key, record, ttl_s=TUTOR_CALL_TTL_S)
        logger.info("[TutorCallHandoff] %s: call kept for the project (turns=%d bound=%s)", user_id[:8], len(turns),
                    _OPENING in record)
        await self._record_day(user_id, bound, started)

    async def _record_day(self, user_id: str, bound: Optional[LessonOpening], started: datetime) -> None:
        """A bound call's day on its project's clock (module docstring); nothing for an unbound call or without a
        recorder."""
        if bound is None or self._call_day is None:
            return
        await self._call_day(user_id, bound.slug, started)

    async def requested(self, user_id: str, account_id: str) -> CallTextFileOutcome:
        """The button: send the user's last tutor call to its project, once. Never raises."""
        try:
            claimed = await self._claim(self._key(user_id))
            if claimed is None:
                logger.info("[TutorCallHandoff] %s: no call to send", user_id[:8])
                return CallTextFileOutcome(saved=False, reason="no_call")
            if claimed.get(_SENT):
                # Already sent (by Lelik's flag or an earlier press): put the mark back, so a later press answers the same.
                await self._store.set(self._key(user_id), {_SENT: True}, ttl_s=TUTOR_CALL_TTL_S)
                logger.info("[TutorCallHandoff] %s: the call was already sent; nothing sent again", user_id[:8])
                return CallTextFileOutcome(saved=True)
            if LessonOpening.from_record(claimed.get(_OPENING)) is None:
                logger.info("[TutorCallHandoff] %s: the call opened with no bound project", user_id[:8])
                return CallTextFileOutcome(saved=False, reason="no_project")
            outcome = await self._save(user_id, account_id, claimed)
            # Sent: the mark answers a later press. Not sent: the call goes back, so pressing again tries again.
            await self._store.set(self._key(user_id), {_SENT: True} if outcome.saved else claimed,
                                  ttl_s=TUTOR_CALL_TTL_S)
            return outcome
        except Exception:
            logger.error("[TutorCallHandoff] %s: sending the call failed", user_id[:8], exc_info=True)
            return CallTextFileOutcome(saved=False, reason="failed")

    async def _claim(self, key: str) -> Optional[Dict[str, Any]]:
        """The record, claimed atomically; polled for up to `wait_s` (the report lands seconds after the page's bye).
        None when nothing came."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._wait_s
        while True:
            if await self._store.get(key) is not None:
                claimed = await self._store.get_and_delete(key)
                if claimed is not None:
                    return claimed
            if loop.time() >= deadline:
                return None
            await self._sleep(self._poll_s)

    async def _save(self, user_id: str, account_id: str, record: Dict[str, Any]) -> CallTextFileOutcome:
        request = CallTextRequest(
            target=TARGET_PROJECT, mode=VoiceMode.TUTOR, duration_s=float(record[_DURATION]),
            entries=entries_from_turns(record[_TURNS]), opening=LessonOpening.from_record(record.get(_OPENING)),
            started=_moment(record[_STARTED]))
        return await self._files.save(user_id, account_id, request)
