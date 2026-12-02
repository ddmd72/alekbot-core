"""Hands a channel's ordinary session to the main consolidation whole when the channel becomes a project's workroom
(docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6, "The binding is the start point"), so it does not sit unread until its
90-day expiry.

The existing overflow path does the hand-off: `route` is `OverflowRoutingService.route_overflow`, which queues each chunk
under `handoff_key(session, messages)` create-if-absent, so a chunk handed again after a failed cut is never
consolidated twice. Each chunk is cut from the session only after its hand-off returned; a hand-off that raises stops
there and leaves the rest in the session for the next `$project` to hand off.
"""
from dataclasses import dataclass
from typing import Awaitable, Callable, List, Optional

from ..domain.llm import Message
from ..domain.messaging import session_id_for
from ..ports.session_store import SessionStore
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

Route = Callable[[str, str, List[Message]], Awaitable[None]]


@dataclass(frozen=True)
class HandoffResult:
    handed: int      # messages handed off and cut from the session
    left: int        # messages still in the session after a failed hand-off or cut


class ChannelSessionHandoff:
    """See the module docstring. `batch_size` answers the consolidation batch size, read at each hand-off."""

    def __init__(self, session_store: SessionStore, route: Route, batch_size: Callable[[], Awaitable[int]],
                 users: Optional[UserRepository] = None) -> None:
        self._sessions = session_store
        self._route = route
        self._batch_size = batch_size
        self._users = users       # lists the other users whose sessions a bind hands off; None: only the owner's

    async def hand_off_others(self, owner_id: str, channel_id: str) -> None:
        """Every other user's ordinary session in the channel goes the owner's way: handed to that user's own
        consolidation and cut from the session, so no one's chat history sits unread beside the project's. Best effort:
        a failure is logged (the next BIND retries), never raised."""
        if self._users is None:
            return
        try:
            others = [u.user_id for u in await self._users.list_users() if u.user_id != owner_id]
        except Exception:
            logger.error("[ProjectCommand] users not listed for the hand-off of %s", channel_id, exc_info=True)
            return
        for other in others:
            try:
                result = await self.hand_off(other, session_id_for(other, channel_id))
            except Exception:
                logger.error("[ProjectCommand] hand-off of %s for %s failed", channel_id, other[:8], exc_info=True)
                continue
            if result.left > 0:
                logger.error("[ProjectCommand] hand-off of %s for %s left %d messages", channel_id, other[:8],
                             result.left)

    async def hand_off(self, user_id: str, session_id: str) -> HandoffResult:
        """Hand the whole session off, oldest first, in chunks of the batch size; counts of what left and what stays."""
        messages = list((await self._sessions.load_session(session_id)).history)
        size = max(1, await self._batch_size())
        handed = 0
        for start in range(0, len(messages), size):
            chunk = messages[start:start + size]
            try:
                await self._route(user_id, session_id, chunk)
                cut = await self._sessions.remove_head(session_id, chunk)
            except Exception:
                logger.error("[ProjectCommand] hand-off of %s stopped after %d of %d messages", session_id, handed,
                             len(messages), exc_info=True)
                break
            if not cut:
                logger.warning("[ProjectCommand] hand-off of %s: the session changed meanwhile; stopped after %d of %d "
                               "messages", session_id, handed, len(messages))
                break
            handed += len(chunk)
        if handed:
            logger.info("[ProjectCommand] %d messages of %s handed to consolidation", handed, session_id)
        return HandoffResult(handed=handed, left=len(messages) - handed)
