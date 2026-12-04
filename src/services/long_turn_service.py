"""Persistence side of a long chat turn (LONG_RUNNING_TURNS_RFC §5.3–5.7).

The channel side (status line, late answer) stays in ConversationHandler; this service
writes the session and the registry. Every session write is an atomic pair.
"""
import asyncio
import time
import uuid
from typing import TYPE_CHECKING, List, Optional

from ..domain.llm import Message, MessagePart
from ..domain.project import ProjectTurn, TurnKind, parse_project_session_id, turns_to_history
from ..domain.long_turn import LongTurnRecord, LongTurnStatus, RetryVerdict
from ..domain.turn_clock import HEARTBEAT_S, NOTICE_AFTER_S, STALE_AFTER_S, TurnClock
from ..ports.long_turn_registry import LongTurnRegistry
from ..ports.session_store import SessionStore
from ..utils.logger import logger
from ..utils.retry import retry_store_write

if TYPE_CHECKING:
    from .project_session_service import ProjectSessionService


# Bound on the chat-since session read: a hung store must not stall a delegation step.
FETCH_SINCE_TIMEOUT_S = 5.0


class LongTurnService:
    def __init__(self, registry: LongTurnRegistry, session_store: SessionStore,
                 projects: Optional["ProjectSessionService"] = None) -> None:
        """`projects`: a `project:` session id (a project channel's history, PROJECT_CHANNELS_RFC §5.2) is read and
        written through it; without it such an id is never given to this service."""
        self._registry = registry
        self._sessions = session_store
        self._projects = projects
        self.notice_after_s = NOTICE_AFTER_S
        self.heartbeat_s = HEARTBEAT_S

    @property
    def registry(self) -> LongTurnRegistry:
        return self._registry

    async def check_retry(self, turn_id: str, live_in_process: bool = True) -> RetryVerdict:
        """Classify a delivery whose turn may already exist.

        `live_in_process=False` says the caller knows the turn is not running in this
        process. Cloud Tasks re-delivers only a failed attempt, and the service runs one
        instance, so a RUNNING record that is not live here belongs to a dead attempt even
        when its last heartbeat is still fresh: it is reported like a stale one.
        """
        record = await self._registry.get(turn_id)
        if record is None:
            return RetryVerdict.NEW
        verdict = record.verdict(now=time.time(), stale_after_s=STALE_AFTER_S)
        if verdict is RetryVerdict.RUNNING and not live_in_process:
            logger.warning("⚠️ [LongTurnService] %s is running but not live here — "
                           "its attempt died", turn_id)
            verdict = RetryVerdict.STALE
        if verdict is RetryVerdict.STALE:
            await self.finish(turn_id, LongTurnStatus.FAILED)
        return verdict

    def new_clock(self, session_id: str) -> TurnClock:
        async def fetch_since(since: float) -> List[Message]:
            try:
                if self._is_project(session_id):
                    history = await asyncio.wait_for(self._without_members(session_id), FETCH_SINCE_TIMEOUT_S)
                    return [m for m in history if m.created_at > since]
                session = await asyncio.wait_for(
                    self._sessions.load_session(session_id), FETCH_SINCE_TIMEOUT_S)
            except asyncio.TimeoutError:
                logger.warning("⚠️ [LongTurnService] chat-since load of %s timed out after %.1fs",
                               session_id, FETCH_SINCE_TIMEOUT_S)
                raise   # the caller treats it as a missed note
            history = session.history if session else []
            return [m for m in history if m.created_at > since]

        return TurnClock.start(fetch_since=fetch_since)

    async def _without_members(self, session_id: str) -> List[Message]:
        """A project session's history without the member turns: the note of what arrived while a long turn ran is a
        system-voice text, and another member's words must never enter it (they reach the next turn as history)."""
        parsed = parse_project_session_id(session_id)
        if parsed is None or self._projects is None:
            raise ValueError(f"not a project session id: {session_id}")
        session = await self._projects.load_session(*parsed)
        if session is None:
            return []
        return turns_to_history([t for t in session.turns if t.kind is not TurnKind.MEMBER])

    def _is_project(self, session_id: str) -> bool:
        return self._projects is not None and parse_project_session_id(session_id) is not None

    async def _append_project_pair(self, session_id: str, turn_id: str, text: str, answer: str,
                                   tool_activity: str = "") -> Optional[ProjectTurn]:
        """A pair into a project session: a background turn (not owner activity), stored once per `turn_id`; the
        stored turn is returned (None for a project that is gone)."""
        parsed = parse_project_session_id(session_id)
        if parsed is None or self._projects is None:
            raise ValueError(f"not a project session id: {session_id}")
        user_id, slug = parsed
        turn: Optional[ProjectTurn] = await retry_store_write(
            lambda: self._projects.append_background_turn(  # type: ignore[union-attr]
                user_id, slug, turn_id=turn_id, text=text, tool_activity=tool_activity, answer=answer,
                prompt_tokens=None),
            label="Project long-turn save",
        )
        return turn

    async def mark(self, *, turn_id: str, user_id: str, session_id: str, title: str,
                   user_parts: List[MessagePart], event_time: float, notice_text: str,
                   clock: TurnClock, started_at: Optional[float] = None) -> None:
        """Record the turn, then write the user message + notice pair. Never raises.

        The registry goes first and each write stands alone: a failed session write must
        not cost the record that retry idempotency and cancel depend on, and the reverse.
        `started_at` is the turn's start (wall time), so the running-jobs elapsed is right.

        A project session gets no pair: the owner's words are stored once, by what closes the
        turn (the answer as an owner turn with the instant Smart stamped them with, or the
        late pair of a failure, whose note quotes them), so the history re-sends them where
        and as this turn's request sent them (PROJECT_CHANNELS_RFC §5.3).
        """
        now = time.time()
        try:
            await self._registry.start(LongTurnRecord(
                turn_id=turn_id, user_id=user_id, session_id=session_id, title=title[:80],
                started_at=started_at if started_at is not None else now, heartbeat_at=now,
            ))
        except Exception as e:
            logger.error("❌ [LongTurnService] registry start(%s) failed: %s", turn_id, e,
                         exc_info=True)
        notice = Message(role="model", parts=[MessagePart(text=notice_text, full_text=notice_text)])
        clock.own_created_ats.add(notice.created_at)
        messages = [Message(role="user", parts=user_parts, created_at=event_time), notice]
        if self._is_project(session_id):
            return
        try:
            await retry_store_write(
                lambda: self._sessions.append_messages_batch(
                    session_id=session_id, owner_id=user_id, messages=messages, raise_on_error=True,
                ),
                label="Long-turn mark save",
            )
        except Exception as e:
            logger.error("❌ [LongTurnService] mark session save(%s) failed: %s", turn_id, e,
                         exc_info=True)

    async def heartbeat(self, turn_id: str, step: str) -> bool:
        return await self._registry.heartbeat(turn_id, step)

    async def finish(self, turn_id: str, status: LongTurnStatus) -> None:
        try:
            await self._registry.finish(turn_id, status)
        except Exception as e:
            logger.error("❌ [LongTurnService] finish(%s, %s) failed: %s", turn_id, status.value, e)

    async def save_late_answer(self, *, session_id: str, owner_id: str, note_text: str,
                               history_text: str, full_text: str, turn_id: Optional[str] = None,
                               inbox_note: str = "") -> Optional[ProjectTurn]:
        """The pair that closes a long turn's question. In a project session it is the `late:` background turn,
        returned once stored, so the handler can take the inbox items the turn showed by its seq; `inbox_note` (the
        `Inbox note:` record Smart wrote, PROJECT_INBOX_RFC §4.6) is stored as the pair's tool activity, so it heads the
        pair's model text as it heads an owner turn's. Any other session: the user/model pair, and None."""
        if self._is_project(session_id):
            return await self._append_project_pair(
                session_id, f"late:{turn_id or uuid.uuid4().hex}", note_text, full_text, tool_activity=inbox_note)
        messages = [
            Message(role="user", parts=[MessagePart(text=note_text)]),
            Message(role="model", parts=[MessagePart(text=history_text, full_text=full_text)]),
        ]
        await retry_store_write(
            lambda: self._sessions.append_messages_batch(
                session_id=session_id, owner_id=owner_id, messages=messages, raise_on_error=True,
            ),
            label="Late answer save",
        )
        return None
