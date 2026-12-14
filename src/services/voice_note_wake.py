"""VoiceNoteWake: the voice-notes wake-up, one Smart turn in the owner's main chat started by code, the way a fired
reminder runs (VOICE_NOTES_RFC §10.4, §10.6).

`wake(user_id, paths)` is what the voice-note type's `hand` calls with the new notes' file paths, oldest first. It reads
the owner's profile fresh (an absent or inactive profile, or one without an account, runs nothing: the repo rule that an
inactive user is refused at every entry point), asks whether his `voice-notes` skill exists (it picks the header's
variant), makes sure his agents are built, then starts the turn through `UserNotificationService.notify`:
- no project and no channel override, so `notify` resolves the owner's primary chat (else the last active channel that
  is not a project workroom), and the session is that chat's: his answer lands in the same conversation;
- kind `DAILY_DIGEST` (the 25-minute budget for multi-step work over material; a wake-up must answer, which a
  `REMINDER` need not), Smart as the recipient, `suppress_transient_retry` (a whole-turn retry would repeat every tool
  call), `origin_detail` `voice_notes_wake`, its own fire key;
- the frame (`voice_note_wake_texts.alert_frame`, the count only) as the alert, and its `[System: ...]` form as what
  history keeps (`system_alert_summary` and `system_alert_history`): no transcript and no path is ever stored;
- the keyed header and the paths as the turn-local `TurnEvent`; no framing suffix (the header says what the turn is
  for and what the owner reads, as the daily email review's and a project draft event's turns do).

The answer is the fire key when the turn **started** (`is_retryable_failure` false: from then on the turn may have read
and said things, so re-running it could repeat them; the repo's notify-retry rule), else None: no channel, nothing run,
or no active profile. A store error before `notify` (the profile, the skill list) raises: the inbox counts that as a
hand-over that did not start. Logs carry the user's id prefix, the count and the outcome, never a path or a text.

Only a type whose items are the owner's own words may wake the bot with them (F6, `Provenance.OWNER_DEVICE`): the
constructor refuses any other policy.
"""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional, Sequence

from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import is_retryable_failure
from ..domain.owner_inbox_policy import InboxTypePolicy, Provenance
from ..domain.turn_event import TurnEvent
from ..domain.voice_note_wake_texts import VOICE_NOTES_WAKE_ORIGIN, alert_frame, event_header, history_line
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService

WAKE_KIND = NotificationKind.DAILY_DIGEST

SkillPresent = Callable[[str], Awaitable[bool]]


class VoiceNoteWake:
    def __init__(self, *, policy: InboxTypePolicy, users: UserRepository,
                 notifications: "UserNotificationService", ensure_agents: Callable[[str], Awaitable[Any]],
                 skill_present: SkillPresent) -> None:
        if policy.invariants.provenance is not Provenance.OWNER_DEVICE:
            raise ValueError("only a type whose items are the owner's own words wakes the bot with them (F6)")
        self._users = users
        self._notifications = notifications
        self._ensure_agents = ensure_agents
        self._skill_present = skill_present

    async def wake(self, user_id: str, paths: Sequence[str]) -> Optional[str]:
        """Start the wake-up turn over `paths`; its fire key when the turn started, None when it never did."""
        who = user_id[:8]
        if not paths:
            raise ValueError("a wake-up names at least one note")
        profile = await self._users.get_user(user_id)       # fresh: a lock may have landed since the note arrived
        if profile is None or not profile.is_active or not profile.account_id:
            logger.warning("[VoiceNoteWake] %s: no active profile with an account; nothing run", who)
            return None
        skill_present = await self._skill_present(user_id)
        await self._ensure_agents(user_id)
        fire_key = f"{VOICE_NOTES_WAKE_ORIGIN}:{uuid.uuid4().hex[:16]}"
        stored = history_line(len(paths))
        result = await self._notifications.notify(
            user_id=user_id, account_id=profile.account_id, system_alert=alert_frame(len(paths)), kind=WAKE_KIND,
            agent_id_override=f"smart_response_agent_{user_id}",
            # A whole-execution retry re-runs every tool call of the turn; `_call_llm`'s per-call retry covers a blip.
            suppress_transient_retry=True, origin_detail=VOICE_NOTES_WAKE_ORIGIN, fire_key=fire_key, framing_suffix="",
            system_alert_summary=stored, system_alert_history=stored,
            turn_event=TurnEvent(event_header(skill_present), tuple(paths)))
        if is_retryable_failure(result):
            logger.warning("[VoiceNoteWake] %s notes=%d: the turn never started (%s); retried", who, len(paths),
                           result.error or "no channel")
            return None
        if result.delivered:
            logger.info("[VoiceNoteWake] %s notes=%d skill=%s: handed", who, len(paths), skill_present)
        else:
            logger.error("[VoiceNoteWake] %s notes=%d: the wake-up turn failed (agent_status=%s, error=%s); it started, "
                         "so the notes count as handed", who, len(paths), result.agent_status, result.error)
        return fire_key
