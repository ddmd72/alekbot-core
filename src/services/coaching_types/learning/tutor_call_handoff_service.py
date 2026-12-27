"""
TutorCallHandoff — the server path a tutor call takes to the learner's Learning project, whichever way the learner sent
it: by asking Lelik during the call (`send_call_to_project`, the relay's end-of-call report then carries
`send_to_project`), with the button on the call page after the call, or later with Send on the call's Cabinet card
(decisions/lesson_calls_in_owner_inbox.md).

The call's text is the server's own record: the turns the relay reported at the call's end
(`/voice/submit-transcript`), never the page's lines, so a lesson reaches the project word for word either way and the
app's body needs no change (its entries are not read, `parse_call_text_request`). Every tutor call bound to a project
(its opening names one) that said anything is kept as an owner inbox item of the `lesson_call` type for a week
(`domain/coaching_types/learning/lesson_call`), one item per call (its source id is digested from the call's ticket,
`lesson_call_source`), so a
second call never overwrites the first. Sending is the inbox's `send_one`, one call per press, whoever presses: it hands
on only an item not sent yet, under the type's run lock, and the project file is kept first, so no call is posted twice.

A call of a lesson that broke off and was gone on with within minutes is one call (`lesson_call.goes_on_with`): the second
report puts its turns into the first one's item while that still waits to be sent. When it does not any more, is being sent
right now, or both together are over the size cap, the second is an item of its own, judged by the same sheet. A second report
of a call taken in changes nothing, and its page's button sends the item that took it in.

- `call_ended` runs at every tutor call's end report. An unbound call or one with no text is not kept (there is no
  project to send it to). A bound one is received into the inbox (a call above the size cap is refused: it raises, and
  the route alerts); when the learner asked Lelik to send it, it is sent at once from the report, with no model call
  (the card's title is written later by the type's prepare, and a send never needs it). A send that did not get through
  leaves the call in the list.
- `page_call_ended` runs at a web call's hang-up, which holds the call's ticket: for a tutor call it records which item
  the page's `call_id` is (`lesson_call_page_key`, kept as long as the item), so the page's button sends its own call.
  Never raises.
- `requested` is the button: the page names its call (`call_id` in the body). Its record names the item; an unbound call
  answers `no_project` at once, an unknown one `no_call`. The page's bye reaches the main service seconds before the
  relay's report, so the press waits for the item up to `wait_s`, then sends it (`send_one`). Never raises.

`TutorCallHandoff` is Learning's implementation of the host's `CallHandoff` (`domain/call_handoff.py`), which the voice
routes are typed by.

Public interface:
    TutorCallHandoff(store, inbox, *, digest_key, wait_s=20.0, poll_s=0.5, now=..., sleep=asyncio.sleep)
    call_ended(user_id, account_id, ticket, kind_record, turns, send_requested, pace=None, text_marks=()) -> None   raises on a malformed or
                                                                                           oversized report or a store
                                                                                           error (the route alerts)
    page_call_ended(user_id, call_id, ticket) -> None                                     never raises
    requested(user_id, account_id, call_id) -> CallTextFileOutcome                        never raises
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Sequence

from ....domain.call_text_file import CallTextFileOutcome, entries_from_turns
from ....domain.coaching_types.learning.lesson_call import (
    LESSON_CALL_KEEP, LESSON_CALL_TYPE_ID, LessonCall, LessonCallTooLarge, call_span, goes_on_with, joined_payload,
    lesson_call_payload, payload_hash, sources_joined,
)
from ....domain.owner_inbox import OwnerInboxItem, ReceiveOutcome, SendOutcome, item_id_for
from ....domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from ....domain.voice_call_pace import CallPace
from ....domain.voice_mode import VoiceMode
from ....domain.voice_text_view import TextMark
from ....domain.voice_ticket_keys import call_kind_key, lesson_call_page_key, lesson_call_source
from ....ports.ephemeral_store import EphemeralStore
from ....utils.logger import logger

if TYPE_CHECKING:
    from ...owner_inbox_service import OwnerInboxService

_USER, _SOURCE, _BOUND = "user_id", "source_id", "bound"

# What the call page's button answers for each answer of the press (the page's existing lines: `busy` and `no_call`
# show its generic "not sent" line).
_BUTTON: Dict[SendOutcome, CallTextFileOutcome] = {
    SendOutcome.SENT: CallTextFileOutcome(saved=True),
    SendOutcome.ALREADY_SENT: CallTextFileOutcome(saved=True),
    SendOutcome.NO_PROJECT: CallTextFileOutcome(saved=False, reason="no_project"),
    SendOutcome.NOT_FOUND: CallTextFileOutcome(saved=False, reason="no_call"),
    SendOutcome.BUSY: CallTextFileOutcome(saved=False, reason="busy"),
    SendOutcome.LOCKED: CallTextFileOutcome(saved=False, reason="failed"),
    SendOutcome.FAILED: CallTextFileOutcome(saved=False, reason="failed"),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _with_source(items: List[OwnerInboxItem], source: str) -> Optional[OwnerInboxItem]:
    """The item that took the call `source` in."""
    return next((item for item in items if source in sources_joined(item.payload)), None)


class TutorCallHandoff:
    def __init__(
        self,
        store: EphemeralStore,
        inbox: Optional["OwnerInboxService"],
        *,
        digest_key: bytes,
        wait_s: float = 20.0,
        poll_s: float = 0.5,
        now: Callable[[], datetime] = _utcnow,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._store = store
        self._inbox = inbox
        self._digest_key = digest_key
        self._wait_s = wait_s
        self._poll_s = poll_s
        self._now = now
        self._sleep = sleep

    def _item_id(self, user_id: str, source_id: str) -> str:
        return item_id_for(user_id, LESSON_CALL_TYPE_ID, source_id)

    async def call_ended(self, user_id: str, account_id: str, ticket: str, kind_record: Optional[Dict[str, Any]],
                         turns: Any, send_requested: bool, pace: Optional[CallPace] = None,
                         text_marks: Sequence[TextMark] = ()) -> None:
        """Keep the bound tutor call that just ended for its project, and send it now when the learner asked Lelik to."""
        entries = entries_from_turns(turns)      # a malformed report raises here, before anything is written
        if not entries:
            logger.info("[TutorCallHandoff] %s: the call has no text; nothing kept", user_id[:8])
            return
        opening = LessonOpening.from_record(kind_record.get(OPENING_FIELD) if isinstance(kind_record, dict) else None)
        if opening is None:
            if send_requested:
                logger.warning("[TutorCallHandoff] %s: asked to send a call with no bound project; nothing kept",
                               user_id[:8])
            logger.info("[TutorCallHandoff] %s: the call opened with no bound project; nothing kept", user_id[:8])
            return
        started, duration = call_span(turns, self._now())
        payload = lesson_call_payload(turns, opening, started, duration, pace, text_marks)    # an oversized call raises: alerted
        if self._inbox is None:
            logger.error("[TutorCallHandoff] %s: no owner inbox in this process; the call is not kept", user_id[:8])
            return
        source = lesson_call_source(self._digest_key, ticket)
        item_id = (await self._taken_in(self._inbox, user_id, source, turns, opening, started, duration, pace,
                                        text_marks)
                   if opening.sheet is not None else None)
        if item_id is None:
            item_id = self._item_id(user_id, source)
            received = await self._inbox.receive(LESSON_CALL_TYPE_ID, user_id, account_id, source, payload, started,
                                                 payload_hash(payload))
            logger.info("[TutorCallHandoff] %s: call kept for the project (turns=%d receive=%s)", user_id[:8],
                        len(turns), received.value)
            if received is ReceiveOutcome.CONFLICT:
                logger.error("[TutorCallHandoff] %s: a second, different report of one call; the first is kept",
                             user_id[:8])
                return
        if send_requested:
            sent = await self._inbox.send_one(user_id, item_id)
            log = logger.info if sent in (SendOutcome.SENT, SendOutcome.ALREADY_SENT) else logger.error
            log("[TutorCallHandoff] %s: the call asked for during the call: %s", user_id[:8], sent.value)

    async def _taken_in(self, inbox: "OwnerInboxService", user_id: str, source: str, turns: Any, opening: LessonOpening,
                        started: datetime, duration_s: float, pace: Optional[CallPace],
                        text_marks: Sequence[TextMark]) -> Optional[str]:
        """The item that has this call in it: the one that took it in at an earlier report, or the call it goes on with, which
        takes it in now. None: it is a call of its own, also when what is kept could not be read."""
        try:
            items = await inbox.items_of(user_id, LESSON_CALL_TYPE_ID)
            if any(item.source_id == source for item in items):
                return None
            taken = _with_source(items, source)
            if taken is not None:
                return taken.item_id
            for item in reversed(items):
                if not item.is_final and goes_on_with(LessonCall.from_payload(item.payload), opening, started):
                    joined = joined_payload(item.payload, source, turns, started, duration_s, pace, text_marks)
                    # The hash stays that of the first call's own report, by which a second one of it is a duplicate.
                    if await inbox.extend(item.item_id, joined, item.body_hash):
                        logger.info("[TutorCallHandoff] %s: the call goes on with the kept one %s", user_id[:8], item.label)
                        return item.item_id
                    return None
        except LessonCallTooLarge:
            logger.warning("[TutorCallHandoff] %s: the two halves of a call are too large for one; kept apart", user_id[:8])
        except Exception:
            logger.error("[TutorCallHandoff] %s: whether the call goes on with a kept one is not known; kept apart",
                         user_id[:8], exc_info=True)
        return None

    async def page_call_ended(self, user_id: str, call_id: str, ticket: str) -> None:
        """Record which lesson call the page's `call_id` is (module docstring). Never raises."""
        try:
            kind = await self._store.get(call_kind_key(self._digest_key, ticket))
            if not isinstance(kind, dict) or kind.get("mode") != VoiceMode.TUTOR.value:
                return
            bound = LessonOpening.from_record(kind.get(OPENING_FIELD)) is not None
            await self._store.set(lesson_call_page_key(self._digest_key, call_id), {
                _USER: user_id, _SOURCE: lesson_call_source(self._digest_key, ticket), _BOUND: bound,
            }, ttl_s=int(LESSON_CALL_KEEP.total_seconds()))
        except Exception:
            logger.error("[TutorCallHandoff] %s: the page's call was not recorded; its button will not find it",
                         user_id[:8], exc_info=True)

    async def requested(self, user_id: str, account_id: str, call_id: Optional[str]) -> CallTextFileOutcome:
        """The button: send the page's own call to its project, once. Never raises."""
        try:
            record = (await self._store.get(lesson_call_page_key(self._digest_key, call_id))
                      if isinstance(call_id, str) and call_id else None)
            if not isinstance(record, dict) or record.get(_USER) != user_id:
                record = {}
            source = record.get(_SOURCE)
            if not isinstance(source, str) or not source:
                logger.info("[TutorCallHandoff] %s: the page names no call of the user's", user_id[:8])
                return CallTextFileOutcome(saved=False, reason="no_call")
            if not record.get(_BOUND):
                logger.info("[TutorCallHandoff] %s: the call opened with no bound project", user_id[:8])
                return CallTextFileOutcome(saved=False, reason="no_project")
            if self._inbox is None:
                logger.error("[TutorCallHandoff] %s: no owner inbox in this process; nothing to send", user_id[:8])
                return CallTextFileOutcome(saved=False, reason="failed")
            outcome = await self._send_when_kept(user_id, source)
            logger.info("[TutorCallHandoff] %s: the button: %s", user_id[:8], outcome.value)
            return _BUTTON[outcome]
        except Exception:
            logger.error("[TutorCallHandoff] %s: sending the call failed", user_id[:8], exc_info=True)
            return CallTextFileOutcome(saved=False, reason="failed")

    async def _send_when_kept(self, user_id: str, source: str) -> SendOutcome:
        """`send_one`, pressed again while the call's item, or the one that took the call in, is not there yet (the report
        lands seconds after the page's bye), up to `wait_s`."""
        if self._inbox is None:
            return SendOutcome.FAILED
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._wait_s
        while True:
            outcome = await self._inbox.send_one(user_id, self._item_id(user_id, source))
            if outcome is SendOutcome.NOT_FOUND:
                taken = _with_source(await self._inbox.items_of(user_id, LESSON_CALL_TYPE_ID), source)
                outcome = await self._inbox.send_one(user_id, taken.item_id) if taken is not None else outcome
            if outcome is not SendOutcome.NOT_FOUND or loop.time() >= deadline:
                return outcome
            await self._sleep(self._poll_s)
