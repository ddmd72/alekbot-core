"""
SlackChannelHistorySource — fetches channel messages as LLM-ready history.

Reads the last N messages from a Slack channel via conversations.history,
converts them to domain Message objects. Used by ConversationHandler for
bound channel sessions where Slack IS the session store.
"""

import secrets
from typing import Dict, List, Optional

from ...domain.bound_channel_history_turn import (
    FALLBACK_BOT_LABEL, FALLBACK_MEMBER_LABEL, foreign_bot_text, other_member_text,
)
from ...domain.chat_text import unwrapped
from ...domain.llm import Message, MessagePart
from ...domain.ui_messages import UIMessage
from ...locales import uk, en, fr, es
from ...utils.logger import logger

# The bot's "response ready" placeholder in every supported language — these
# must be filtered out of history regardless of the user's UI language at the
# time the message was sent.
_RESPONSE_READY_VARIANTS = frozenset(
    mod.UI_STRINGS[UIMessage.RESPONSE_READY.value] for mod in (uk, en, fr, es)
)


class SlackChannelHistorySource:

    # Messages starting with these prefixes are topic reset markers.
    # History fetch stops when a marker is encountered (everything above is ignored).
    _TOPIC_MARKERS = frozenset({"$new", "$reset"})

    def __init__(self, slack_client, bot_user_id: str) -> None:
        self._client = slack_client
        self._bot_user_id = bot_user_id
        self._own_bot_id: Optional[str] = None     # our app's bot id, from `auth_test`; None until read
        self._own_user_id: str = ""

    async def _member_name(self, slack_user_id: str, names: Dict[str, str]) -> str:
        """A Slack member's display name, read once per fetch; a failed read leaves the generic label."""
        if slack_user_id not in names:
            name = ""
            try:
                info = await self._client.users_info(user=slack_user_id)
                profile = (info.get("user") or {}).get("profile") or {}
                name = profile.get("display_name") or profile.get("real_name") or ""
            except Exception as e:
                logger.warning("[ChannelHistory] member name not read: %s", type(e).__name__)
            names[slack_user_id] = name or FALLBACK_MEMBER_LABEL
        return names[slack_user_id]

    async def _is_own_bot(self, m: dict) -> bool:
        """Our app's message: its user is our bot user, or its `bot_id` is our app's (`auth_test`, read once when the
        configured user id is empty or does not match). A failed lookup is not cached and leaves the message foreign."""
        if self._bot_user_id and m.get("user") == self._bot_user_id:
            return True
        if not m.get("bot_id"):
            return False
        if self._own_bot_id is None:
            try:
                who = await self._client.auth_test()
                self._own_bot_id = who.get("bot_id") or ""
                self._own_user_id = who.get("user_id") or ""
            except Exception as e:
                logger.warning("[ChannelHistory] own identity not read: %s", type(e).__name__)
                return False
        return bool(self._own_bot_id) and m.get("bot_id") == self._own_bot_id or (
            bool(self._own_user_id) and m.get("user") == self._own_user_id)

    async def fetch(
        self, channel_id: str, limit: int = 30, exclude_last: bool = True,
        sender_slack_id: Optional[str] = None,
    ) -> List[Message]:
        """
        Fetch channel messages as LLM history. Oldest-first order.

        Filters out: empty messages, $commands, status messages.
        Stops at topic markers ($new, $reset) — only messages AFTER the marker
        are included in history.
        Role assignment: our own bot's messages → "model"; the current turn's sender (`sender_slack_id`) → "user".
        With a sender named, another human's message and any bot message that is not ours stay "user" turns but
        arrive as outside content, labelled with who wrote them (`bound_channel_history_turn`); without one
        (no sender known) every human message is a plain "user" turn, as before.

        exclude_last: if True, drops the most recent message (the current user input
        that triggered this call — the agent already receives it as the query).
        """
        try:
            resp = await self._client.conversations_history(
                channel=channel_id, limit=limit,
            )
        except Exception as e:
            logger.error(
                "❌ [ChannelHistory] Failed to fetch history for %s: %s",
                channel_id, e, exc_info=True,
            )
            return []

        raw = resp.get("messages", [])
        # Drop the most recent message — it's the current user input
        if exclude_last and raw:
            raw = raw[1:]

        # raw is newest-first from Slack API.
        # Scan from newest to oldest — stop at topic marker.
        trimmed = []
        for m in raw:
            text = (m.get("text") or "").strip().lower()
            if text in self._TOPIC_MARKERS:
                break  # everything older belongs to previous topic
            trimmed.append(m)

        # Build messages oldest-first
        messages: List[Message] = []
        names: Dict[str, str] = {}
        for m in reversed(trimmed):
            text = (m.get("text") or "").strip()
            if not text:
                continue
            # A backtick-wrapped command (the bot's own echo of a copied `` `$skill save CODE` ``) is still a command:
            # the same rule as the adapters' command dispatch.
            if unwrapped(text).startswith("$"):
                continue
            # Skip status/placeholder messages from bot
            if text in _RESPONSE_READY_VARIANTS or text.startswith("🤔"):
                continue
            if sender_slack_id is None:
                # No sender known: the unlabelled history, a bot message is the model's.
                role = "model" if m.get("bot_id") or m.get("user") == self._bot_user_id else "user"
            elif await self._is_own_bot(m):
                role = "model"
            else:
                role = "user"
                if m.get("bot_id") or m.get("user") != sender_slack_id:
                    text = await self._outside_text(m, text, names)
            ts = float(m["ts"]) if "ts" in m else None
            messages.append(Message(role=role, parts=[MessagePart(text=text)], **({"created_at": ts} if ts else {})))

        logger.info(
            "📜 [ChannelHistory] Fetched %d messages from %s (raw=%d, after_marker=%d, limit=%d)",
            len(messages), channel_id, len(raw), len(trimmed), limit,
        )
        return messages

    async def _outside_text(self, m: dict, text: str, names: Dict[str, str]) -> str:
        """A message that is not the sender's own and not ours, as outside content with its author's label."""
        nonce = secrets.token_hex(8)
        if m.get("bot_id"):
            name = m.get("username") or (m.get("bot_profile") or {}).get("name") or FALLBACK_BOT_LABEL
            return foreign_bot_text(name, text, nonce)
        author = m.get("user")
        name = await self._member_name(author, names) if author else FALLBACK_MEMBER_LABEL
        return other_member_text(name, text, nonce)
