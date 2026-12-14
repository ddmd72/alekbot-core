"""ChannelLinkService — what linking a new chat account or phone number in the Cabinet needs
(CABINET_DEVICE_SESSIONS_RFC §7.3, §7.7).

- **`refusal`** answers whether session `sid` of the user may link now. It needs a fresh proof on that session, read
  from the store (never the gate's cache): a passkey assertion or a Google sign-in less than `CALL_PASSKEY_GRACE` old
  (`DeviceSessionPolicy.change_proof_fresh`, the rule of a passkey change). Unlike a passkey change it applies to a user
  without a passkey too: such a user proves it with a fresh Google sign-in. Then, for a user who set a facts PIN, the
  facts must be open on that session (`FactsPinService.facts_open`, the facts guard's read; a failed read counts as
  closed). A session store error propagates: the caller refuses.

A new link posts nothing to the chat (decisions/chat_carries_conversation_only.md); the Cabinet's linked-accounts page is
the record.
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, Optional

from ..domain.channel_link import LinkRefusal
from ..domain.device_session_policy import DeviceSessionPolicy
from ..ports.device_session_repository import DeviceSessionRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .facts_pin_service import FactsPinService

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ChannelLinkService:

    def __init__(self, sessions: DeviceSessionRepository, facts_pin: "FactsPinService",
                 notifications: Optional[object] = None, *, clock: Callable[[], datetime] = _utcnow) -> None:
        self._sessions = sessions
        self._facts_pin = facts_pin
        self._clock = clock

    async def refusal(self, user_id: str, account_id: str, sid: str) -> Optional[LinkRefusal]:
        """None when session `sid` of `user_id` may link a new chat account or phone number now; otherwise what it
        still needs: `PROOF_REQUIRED` (checked first) or `FACTS_LOCKED`."""
        now = self._clock()
        stored = await self._sessions.get(sid)
        if (stored is None or stored.user_id != user_id or not DeviceSessionPolicy.is_live(stored, now)
                or not DeviceSessionPolicy.change_proof_fresh(stored, now)):
            logger.warning(f"⛔ Channel link refused: user={user_id[:8]} sid={sid[:8]} has no fresh proof")
            return LinkRefusal.PROOF_REQUIRED
        try:
            is_open = await self._facts_pin.facts_open(user_id, account_id, sid)
        except Exception as exc:
            logger.error(f"💥 Channel link: facts PIN check failed, link refused: user={user_id[:8]}: {exc}",
                         exc_info=True)
            is_open = False
        if not is_open:
            logger.info(f"⛔ Channel link refused: user={user_id[:8]} sid={sid[:8]} facts are closed")
            return LinkRefusal.FACTS_LOCKED
        return None
