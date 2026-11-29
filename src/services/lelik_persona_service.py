from datetime import datetime
from typing import TYPE_CHECKING, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain.config_resolution import EffectiveConfig
from ..domain.lelik_context import LelikContext
from ..domain.llm import Message
from ..domain.messaging import session_id_for
from ..domain.user import UserBotConfig
from ..ports.repository import FactRepository
from ..ports.session_store import SessionStore
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..domain.notification import NotificationChannel
    from .user_notification_service import UserNotificationService

# The primary channel's last K messages, as stored: a model turn's `text` is already its
# response_summary (≤600 chars, written in Alek's character), so the slice costs no LLM call and no latency at pickup.
HISTORY_MESSAGES = 30
# A user turn is stored in full (pastes, forwarded mail) — bound each entry.
MAX_ENTRY_CHARS = 700

# The one profile sensitivity a voice call may carry; discreet and intimate facts stay out of it.
_VOICE_SENSITIVITY = "ordinary"


class LelikPersonaService:
    """Assembles the context Lelik's prompt is built from (§4.8); `LelikAgent` builds the prompt.

    Lelik starts warm: the biographical cache restricted to the ordinary facts whose primary_domain is in
    the user's resolved `voice_fact_domains` (`settings`: USER → ACCOUNT → SYSTEM → built-in, the built-in being the
    registry's voice_open domains; no standing directives), the primary channel's recent history, and the local
    date/time (the user's own `config.timezone`). See decisions/lelik_warm_context.md.
    """

    def __init__(
        self,
        fact_repository: FactRepository,
        session_store: SessionStore,
        notification_service: "UserNotificationService",
        config: UserBotConfig,
        settings: EffectiveConfig,
    ) -> None:
        self._facts = fact_repository
        self._sessions = session_store
        self._notifications = notification_service
        self._config = config
        self._settings = settings

    async def assemble(self, user_id: str, account_id: str) -> LelikContext:
        """Raises on a fact-store failure — the caller fails the call closed."""
        facts = await self._facts.get_biographical_context_cached(account_id)
        return LelikContext(
            biographical_facts=self._only_voice_domains(facts or []),
            conversation_history=await self._recent_history(user_id),
        )

    async def primary_channel(self, user_id: str) -> Optional["NotificationChannel"]:
        # The chain notify_call_summary writes through: Lelik reads, and delegates
        # into, the session his own call summaries land in.
        return await self._notifications.resolve_channel(user_id)

    def _only_voice_domains(self, facts: List[Dict]) -> List[Dict]:
        """A fact reaches the call only when its primary_domain is in the voice list AND it is ordinary; a fact
        without either profile field never does (absent is not ordinary; FACT_PROFILE_RFC §6 row 4)."""
        keys, unknown = self._settings.voice_domain_keys()
        if unknown:
            logger.warning(f"[LelikPersona] Ignoring unknown voice_fact_domains: {sorted(set(unknown))}")
        allowed = set(keys)
        return [
            f for f in facts
            if isinstance(f, dict) and f.get("primary_domain") in allowed and f.get("sensitivity") == _VOICE_SENSITIVITY
        ]

    async def _recent_history(self, user_id: str) -> List[Dict]:
        channel = await self.primary_channel(user_id)
        if channel is None:
            logger.info(f"[LelikPersona] No primary/last-active channel for {user_id[:8]}, no history slice")
            return []
        session = await self._sessions.load_session(session_id_for(user_id, channel.channel_id))
        tz = self._timezone()
        entries = []
        for message in (session.history or [])[-HISTORY_MESSAGES:]:
            entry = self._to_entry(message, tz)
            if entry is not None:
                entries.append(entry)
        return entries

    def _to_entry(self, message: Message, tz: ZoneInfo) -> Optional[Dict]:
        if message.role not in ("user", "model"):
            return None
        text = " ".join(p.text.strip() for p in message.parts if p.text and not p.tool_call).strip()
        if not text:
            return None
        if len(text) > MAX_ENTRY_CHARS:
            text = text[:MAX_ENTRY_CHARS].rstrip() + "…"
        entry = {"role": "user" if message.role == "user" else "alek", "content": text}
        if message.created_at:
            entry["timestamp"] = datetime.fromtimestamp(message.created_at, tz=tz).strftime("%b %d, %H:%M")
        return entry

    def _timezone(self) -> ZoneInfo:
        try:
            return ZoneInfo(self._config.timezone or "UTC")
        except (ZoneInfoNotFoundError, KeyError):
            return ZoneInfo("UTC")
