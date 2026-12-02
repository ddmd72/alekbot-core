"""
SessionMode — determines how ConversationHandler processes a message.

Resolves at the top of handle_message() based on channel binding.
All downstream logic checks mode instead of knowing about bindings.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class SessionMode:
    """
    Processing mode for a conversation message.

    Default (unbound): Router flow, SessionStore history, full persistence.
    Bound: direct delegation, platform API history, no persistence.
    """
    # History source: "session_store" (Firestore) or "platform" (Slack/Telegram API)
    history_source: str = "session_store"

    # Routing: None = Router triage, "intent_name" = direct delegation
    route_intent: Optional[str] = None

    # Persistence flags
    write_session: bool = True
    write_consolidation: bool = True
    update_notification_channel: bool = True

    # Response delivery: True = thread-aware chunked, False = top-level flat
    use_threads: bool = True

    # Project mode (PROJECT_CHANNELS_RFC §5.1): the project's slug and owner, and the two generic history settings the
    # handler puts on the turn's context. `route_intent` stays None, so `is_bound` stays False.
    project_slug: Optional[str] = None
    project_owner_id: Optional[str] = None
    history_session_id: Optional[str] = None
    history_window: Optional[str] = None

    @property
    def is_project(self) -> bool:
        return self.project_slug is not None

    @property
    def is_bound(self) -> bool:
        """Convenience: True if this is a bound channel session."""
        return self.route_intent is not None
