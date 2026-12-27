"""
UserNotificationService — sends background notifications to a user via their last active channel.

Flow (notify):
  1. Load last active channel from NotificationStatePort.
  2. Create a ResponseChannel via NotificationChannelFactoryPort.
  3. Send system_alert to QuickAgent (via AgentCoordinator) to format in user's communication style.
  4. Deliver the formatted response via ResponseChannel.
  5. Save both turns to session history via SessionStore (if configured).

Callers:
  - fire_due_reminders worker (proactive self-reminders)
  - email indexing worker (batch progress / completion)
  - deep_research_failed worker (async research failure notice)
  - AgentWorkerHandler (async document delivery via notify_document_link / notify_file_bytes)
"""
import asyncio
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence, TYPE_CHECKING

from ..domain.agent import AgentMessage, AgentIntent, AgentResponse, AgentStatus, DeliveryItem
from ..domain.confirm_command import BUTTON_LABELS, CONFIRM_BUTTON_PLATFORMS, confirm_button_message, parse_command
from ..domain.drive_note import DRIVE_NOTE_ERASE_DELIVERY
from ..domain.drive_note_receipt import (
    drive_note_call_event, drive_note_call_posted, drive_note_late_event, render_drive_note_erase,
)
from ..domain.external_task_receipt import SEND_BUTTON_PLATFORMS, send_button
from ..domain.external_task_receipt import render as render_external_task_receipt
from ..domain.exceptions import ChannelFileUploadTransient
from ..domain.language import LanguageCode
from ..domain.literal_notice import LiteralNotice
from ..domain.llm import Message, MessagePart
from ..domain.messaging import MEDIA_CONTENT_TYPES, RichContent, SmartResponse, session_id_for
from ..domain.notification_kind import NotificationKind
from ..domain.notify_result import EMPTY_ANSWER_ERROR, NotifyResult
from ..domain.turn_event import TURN_EVENT_KEY, TurnEvent
from ..domain.turn_identity import TURN_ID_CONTEXT_KEY
from ..domain.project_draft_receipt import SAVE_BUTTON_PLATFORMS as PROJECT_SAVE_BUTTON_PLATFORMS
from ..domain.project_draft_receipt import button_label as project_button_label
from ..domain.project_draft_receipt import render as render_project_draft
from ..domain.project_draft_receipt import save_button_message as project_save_button
from ..domain.project_post import ProjectPost
from ..domain.project_close_reminders import CloseReminder, close_reminders_frame, render_close_reminders
from ..domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, PROJECT_RUN_SLUG_KEY, ProjectExecutionSetting
from ..domain.turn_note import ReplyNote
from ..domain.project_turn_keys import (
    LAST_PROMPT_TOKENS_METADATA_KEY, PROJECT_EXECUTION_KEY, PROJECT_TYPE_KEY, RECORD_DAY_KEY, REQUEST_FRAME_METADATA_KEY,
    RUN_EXECUTION_KEY, RUN_FILE_KEY, TALK_FOLLOWS_KEY,
    TOOL_ACTIVITY_METADATA_KEY, TURN_HINTS_METADATA_KEY, TURN_NOTE_METADATA_KEY, USER_MESSAGE_AT_METADATA_KEY, RunFile,
)
from ..domain.fact_review_task import SYSTEM_FRAME_PREFIX
from ..domain.project import message_instant
from ..domain.request_context import RequestContext
from ..domain.ui_messages import UIMessage
from ..domain.user import PerformanceTier
from ..domain.voice_call_note import CALL_NOTE_PREFIX
from ..ports.interactive_message_port import InteractiveMessagePort
from ..ports.notification_channel_factory_port import NotificationChannelFactoryPort
from ..ports.language_service_port import LanguageServicePort
from ..ports.notification_state_port import NotificationStatePort
from ..ports.platform_media_port import PlatformMediaPort
from ..ports.session_store import SessionStore
from ..utils.logger import logger

if TYPE_CHECKING:
    from ..domain.notification import NotificationChannel
    from .inactive_user_check import InactiveUserCheck
    from .localization_service import LocalizationService
    from .project_session_target import ProjectSessionTarget, ProjectTarget
    from .rich_content_service import RichContentService


class MessageRouter(Protocol):
    """Protocol for routing agent messages. Implemented by AgentCoordinator."""

    async def route_message(self, message: AgentMessage) -> AgentResponse: ...


# Lightweight structural protocol for the SLA value object — avoids
# importing infrastructure/notification_sla here (services/ may not
# depend on infrastructure/ per REQ-ARCH-01). Composition wires the
# concrete table at construction time.
#
# tier_overrides is optional per-tier timeout supersession. notify()
# resolves: ``sla.tier_overrides.get(tier, sla.timeout_ms)`` when the
# caller provides ``tier=``; falls back to ``sla.timeout_ms`` otherwise.
class _SLA(Protocol):
    timeout_ms: int
    tier_overrides: Mapping[PerformanceTier, int]


_SLACK = "slack"

# Waits before the 2nd and 3rd upload attempt of a draft's file (Slack's 5xx on an upload is transient, a retry usually
# lands); a module constant so a test shortens it.
_FILE_RETRY_DELAYS = (1.0, 3.0)


def _opening_with_mention(slack_id: str, text: str) -> str:
    """`text` opening with one Slack mention of `slack_id`. The history keeps what was posted, so a model that sees its
    earlier messages open with the mention may write one itself: what it wrote there stands for the one added here, and
    what follows it stays as written, a line break before a list or a heading included. A mention of anybody else, and
    one further on in the text, is never touched."""
    rest = re.sub(rf"\A(?:\s*<@{re.escape(slack_id)}(?:\|[^<>]*)?>)+", "", text)
    if rest == text:
        return f"<@{slack_id}> {text}"
    return f"<@{slack_id}>{' ' if rest[:1].isalnum() else ''}{rest}"


async def _send_draft_file(channel: Any, notice: LiteralNotice, thread_id: Optional[str]) -> None:
    """Upload the notice's file, retrying a transient failure (`ChannelFileUploadTransient`) after each wait of
    `_FILE_RETRY_DELAYS`; a permanent error, or the last failed attempt, is raised."""
    delays = iter(_FILE_RETRY_DELAYS)
    while True:
        try:
            await channel.send_file(content=notice.content, filename=notice.filename, title=notice.title,
                                    thread_id=thread_id)
            return
        except ChannelFileUploadTransient as e:
            delay = next(delays, None)
            if delay is None:
                raise
            logger.warning("⚠️ [ProjectDraft] the draft's file upload failed transiently, retrying in %ss: %s",
                           delay, e)
            await asyncio.sleep(delay)


async def post_task_receipt_to(channel: Any, data: Mapping[str, Any], strings: Callable[[UIMessage], str],
                               buttons: Optional[InteractiveMessagePort], thread_id: Optional[str] = None) -> None:
    """Post an external task's receipt to `channel` (a `ResponseChannel`), the one implementation the chat turn
    (`ConversationHandler`) and the create's own post (`UserNotificationService.post_task_receipt`) share
    (EXTERNAL_TASK_QUEUE_RFC §5.3, "Every create is visible"): the literal notice (the FULL task text byte for byte in
    `task-<id>.txt`, then the worker, the title and the id in a literal message), then, for a held task, its
    `$task send` command alone. On a platform with buttons (`SEND_BUTTON_PLATFORMS`) and with `buttons` wired, the
    command message is the interactive message of `send_button`: the same command text with one «Send» button whose
    press releases the task as the pasted command does, in `thread_id` when there is one. Anywhere else, or when that
    post fails (logged), the command is sent alone, as plain text: the command always reaches the owner. A failure of
    the notice is raised and no command is sent: the owner never confirms text they were not shown."""
    notice, command = render_external_task_receipt(data, strings)
    await channel.send_file(content=notice.content, filename=notice.filename, title=notice.title, thread_id=thread_id)
    await channel.send_literal(notice.message, thread_id)
    if not command:
        return
    platform = getattr(channel, "platform", None)
    if buttons is not None and platform in SEND_BUTTON_PLATFORMS:
        message = send_button(data, strings(UIMessage.EXTERNAL_TASK_SEND_BUTTON))
        if message is not None:
            try:
                if thread_id:
                    await buttons.post_reply(platform, channel.channel_id, message, thread_id)
                else:
                    await buttons.post(platform, channel.channel_id, message)
                return
            except Exception as e:
                logger.error("⚠️ [TaskReceipt] the Send button was not posted, the command goes alone: %s",
                             type(e).__name__, exc_info=True)
    await channel.send_message(command, thread_id)


async def post_confirm_command_to(channel: Any, command_text: str, strings: Callable[[UIMessage], str],
                                  buttons: Optional[InteractiveMessagePort], owner_platform_id: Optional[str],
                                  thread_id: Optional[str] = None) -> None:
    """Post the command of a command confirmed by code (`$memory save`, `$skill save`, `$drive-notes erase[-all]`) to
    `channel` (a `ResponseChannel`), the one implementation the chat turn (`ConversationHandler`) and a call's drive-note
    erase request (`UserNotificationService.notify_drive_note_receipt`) share (decision `confirm_command_button.md`).
    `command_text` is the command as the message shows it (in backticks). On a platform with buttons
    (`CONFIRM_BUTTON_PLATFORMS`), with `buttons` wired, the owner's platform user id known and a label for the command's
    family, the command message is the interactive message of `confirm_button_message`: the same command text with one
    button whose press confirms as the pasted command does, in `thread_id` when there is one. Anywhere else, or when that
    message cannot be built or posted (logged), the command is sent alone, as plain text: the command always reaches the
    owner. The caller sends nothing here when the preview or the notice before it failed."""
    platform = getattr(channel, "platform", None)
    command = parse_command(command_text)
    label = BUTTON_LABELS.get(command.family) if command is not None else None
    if (buttons is not None and platform in CONFIRM_BUTTON_PLATFORMS and owner_platform_id and command is not None
            and label is not None):
        try:
            message = confirm_button_message(owner_platform_id, command, strings(label))
            if thread_id:
                await buttons.post_reply(platform, channel.channel_id, message, thread_id)
            else:
                await buttons.post(platform, channel.channel_id, message)
            return
        except Exception as e:
            logger.error("⚠️ [ConfirmCommand] the confirm button was not posted, the command goes alone: %s",
                         type(e).__name__, exc_info=True)
    await channel.send_message(command_text, thread_id)


async def post_project_draft_to(channel: Any, data: Mapping[str, Any], strings: Callable[[UIMessage], str],
                                buttons: Optional[InteractiveMessagePort], thread_id: Optional[str] = None,
                                owner_platform_id: Optional[str] = None) -> None:
    """Post a project draft to `channel` (a `ResponseChannel`), the one implementation the chat turn
    (`ConversationHandler`) and the fold's post (`post_project_draft`) share (decision
    `project_owner_texts_by_draft.md`): the literal notice of its kind (for an owner text: the exact new text as its
    file, then the project, the part and the reason in a literal message; for a new project its Brief as the file; a
    bind has no file), then the `$project save` command alone. On a platform with buttons and with `buttons` wired,
    the command message carries one button labelled for its kind («Save», «Create project here», «Create without
    a channel», «Bind here» or «Reopen here», «Add module», «Remove module», «Switch», «Unbind», «Close project»;
    a model switch that offers it also «Switch and start fresh») whose press saves as the pasted command does; when
    that post fails (logged) the command is sent alone. The file is uploaded with up to two retries of a transient
    failure (`_send_draft_file`); when it still fails, the same text is sent inline (a line saying so, then the text
    literally, split across messages in order by the channel) and the delivery goes on. A failure of the notice
    itself, inline text included, is raised and no command is sent: the owner never saves text they were not shown."""
    notice, command = render_project_draft(data, strings)
    if notice.text:
        try:
            await _send_draft_file(channel, notice, thread_id)
        except Exception as e:
            # The owner must see the exact text before saving it: when the file cannot be had, the same text goes
            # inline, literally (the channel splits a long one across messages in order), and the draft stays saveable.
            logger.warning("⚠️ [ProjectDraft] the draft's file did not upload, its text goes inline: %s: %s",
                           type(e).__name__, e)
            await channel.send_message(strings(UIMessage.PROJECT_DRAFT_FILE_FALLBACK), thread_id)
            await channel.send_literal(notice.text, thread_id)
    await channel.send_literal(notice.message, thread_id)
    platform = getattr(channel, "platform", None)
    if buttons is not None and platform in PROJECT_SAVE_BUTTON_PLATFORMS:
        try:
            label = project_button_label(str(data.get("kind") or ""), bool(data.get("channel", True)),
                                         bool(data.get("reopens", False)))
            fresh = strings(UIMessage.PROJECT_SWITCH_FRESH_BUTTON) if data.get("fresh") else None
            message = project_save_button(str(data.get("slug") or ""), str(data.get("code") or ""), strings(label),
                                          fresh, owner_platform_id)
            if thread_id:
                await buttons.post_reply(platform, channel.channel_id, message, thread_id)
            else:
                await buttons.post(platform, channel.channel_id, message)
            return
        except Exception as e:
            logger.error("⚠️ [ProjectDraft] the Save button was not posted, the command goes alone: %s",
                         type(e).__name__, exc_info=True)
    await channel.send_message(command, thread_id)


class UserNotificationService:

    def __init__(
        self,
        state_repo: NotificationStatePort,
        channel_factory: NotificationChannelFactoryPort,
        coordinator: MessageRouter,
        notification_sla: Mapping[NotificationKind, _SLA],
        platform_media: Optional[Mapping[str, PlatformMediaPort]] = None,
        session_store: Optional[SessionStore] = None,
        localization: Optional["LocalizationService"] = None,
        language: Optional[LanguageServicePort] = None,
        platform_rich_content: Optional[Mapping[str, "RichContentService"]] = None,
        inactive_users: Optional["InactiveUserCheck"] = None,
        task_send_buttons: Optional[InteractiveMessagePort] = None,
        project_target: Optional["ProjectSessionTarget"] = None,
    ):
        self._state_repo = state_repo
        self._channel_factory = channel_factory
        self._coordinator = coordinator
        self._notification_sla = notification_sla
        # One media port per platform (USER_DRIVE_INDEXING_RFC §26.2 review): a file goes through the port of the
        # channel's own platform.
        self._platform_media: Dict[str, PlatformMediaPort] = dict(platform_media or {})
        # One RichContentService per platform: a `file` / `widget` item Smart returns on a background path is delivered
        # as the real file/image through it, exactly as in a chat turn.
        self._platform_rich_content: Dict[str, "RichContentService"] = dict(platform_rich_content or {})
        self._session_store: Optional[SessionStore] = session_store
        # The drive-note receipt posted from a call (DRIVE_FILE_NOTES_RFC §4.9) is rendered here, in the owner's UI
        # language; without localization it is not posted (logged).
        self._localization = localization
        self._language = language
        # The account lock (CABINET_DEVICE_SESSIONS_RFC §7.8): with it, an inactive user has no channel, so no background
        # path posts to them; the lock notice alone bypasses it (`notify_ui_notice_all_channels`). None: no check.
        self._inactive_users = inactive_users
        # The «Send» button of a held external task's receipt that a create posts itself (a voice request,
        # `post_task_receipt`), the «Save» button of a fold's project draft (`post_project_draft`) and the confirm
        # button of a call's drive-note erase request (`notify_drive_note_receipt`); None: the command goes alone.
        self._task_send_buttons = task_send_buttons
        # A channel that is a project's workroom keeps its history in the project session (PROJECT_CHANNELS_RFC §5.2);
        # None: every channel's pair goes to the session store as before.
        self._project_target = project_target

    def register_platform(self, platform: str, *, media: PlatformMediaPort, rich_content: "RichContentService") -> None:
        """Add a platform built after this service (its media port for `notify_file_bytes`, its rich-content delivery for
        `notify` / `notify_answer_copy`); only `register_late_platform` (composition) calls it, for Telegram."""
        self._platform_media[platform] = media
        self._platform_rich_content[platform] = rich_content

    async def _send_rich_content(
        self, response_channel, platform: str, content: RichContent, user_id: str, storage_class: Optional[str] = None,
    ) -> None:
        """Deliver one rich-content item the way a chat turn does (an html page as `user_id`'s capability link).
        Without a registered service every type goes to the channel's own renderer, which shows only a table: a media
        type then degrades to its fallback text, so that gap is logged."""
        service = self._platform_rich_content.get(platform)
        if service is None:
            if content.content_type in MEDIA_CONTENT_TYPES:
                logger.warning(
                    f"[Notification] No rich-content service for platform={platform}: "
                    f"'{content.content_type}' goes out as fallback text, not as a file"
                )
            await response_channel.send_rich_content(content)
            return
        # A Slack channel id stored as a user id (U...) becomes the DM channel (D...) when a message is sent; an
        # upload needs the real one. The answer text normally went first; when none did, open the DM with a marker.
        if (platform == _SLACK and content.content_type in MEDIA_CONTENT_TYPES
                and str(getattr(response_channel, "channel_id", "")).startswith("U")):
            await response_channel.send_message("📎")
        await service.deliver(content, response_channel, user_id=user_id, storage_class=storage_class)

    async def save_channel(self, user_id: str, platform: str, channel_id: str) -> None:
        """
        Persist last active channel for a user.
        Called by ConversationHandler on every incoming message. Best-effort: never raises.
        """
        try:
            await self._state_repo.save(user_id, platform, channel_id)
        except Exception as exc:
            logger.warning(f"[Notification] Failed to save channel for {user_id[:8]}: {exc}")

    async def save_primary(self, user_id: str, platform: str, channel_id: str) -> None:
        """Set the primary notification channel. Called by $primary command."""
        try:
            await self._state_repo.save_primary(user_id, platform, channel_id)
            logger.info(
                f"📌 [Notification] Primary channel set: {platform}/{channel_id} "
                f"for user {user_id[:8]}"
            )
        except Exception as exc:
            logger.warning(f"[Notification] Failed to save primary for {user_id[:8]}: {exc}")

    async def resolve_channel(
        self, user_id: str, channel_id_override: Optional[str] = None,
        platform_override: Optional[str] = None,
    ) -> Optional["NotificationChannel"]:
        """
        Resolve notification destination. Fallback chain:
        1. Explicit override (origin_channel_id from async task)
        2. Primary channel ($primary command)
        3. Last active channel (legacy fallback), unless it is a project's workroom (then None)

        A failed read of the primary or of the last active channel's binding answers None (nothing is posted, logged
        at ERROR), never the next step: the last active channel may be a workroom its members read, and a Cloud Task
        caller retries a delivery that never started (PROJECT_CHANNELS_RFC §5.8).

        None, whatever is stored or overridden, for an inactive user (the account lock, CABINET_DEVICE_SESSIONS_RFC
        §7.8), read fresh at each call; a failed read of the user also answers None (nothing is posted, logged).
        """
        from ..domain.notification import NotificationChannel as NC
        if self._inactive_users is not None:
            try:
                inactive = await self._inactive_users.is_inactive(user_id)
            except Exception as exc:
                logger.error(f"[Notification] User read failed for {user_id[:8]}, nothing posted: {exc}", exc_info=True)
                return None
            if inactive:
                logger.warning(f"🔒 [Notification] User {user_id[:8]} is inactive (account lock): nothing posted")
                return None
        if channel_id_override and platform_override:
            return NC(
                user_id=user_id,
                platform=platform_override,
                channel_id=channel_id_override,
                updated_at=datetime.now(timezone.utc),
            )

        # Try primary first
        try:
            primary = await self._state_repo.get_primary(user_id)
        except Exception as exc:
            logger.error(f"[Notification] Primary channel read failed for {user_id[:8]}, nothing posted: {exc}",
                         exc_info=True)
            return None
        if primary:
            return primary

        # Fallback to last active
        try:
            last = await self._state_repo.get(user_id)
        except Exception as exc:
            logger.warning(f"[Notification] Failed to load channel for {user_id[:8]}: {exc}")
            return None
        # A project's workroom is never a fallback target (PROJECT_CHANNELS_RFC §5.8): its members read it. `$project`
        # refuses to bind without a primary, so this is reached only when a stored primary is gone.
        if last is not None and self._project_target is not None:
            try:
                workroom = await self._project_target.is_workroom(last.channel_id)
            except Exception:
                logger.error("[Notification] last active channel of %s not checked for a workroom; nothing posted",
                             user_id[:8])
                return None
            if workroom:
                logger.info("[Notification] last active channel of %s is a project's workroom; skipped", user_id[:8])
                return None
        return last

    async def notify_raw(
        self,
        user_id: str,
        account_id: str,
        text: str,
        channel_id_override: Optional[str] = None,
        platform_override: Optional[str] = None,
        literal: bool = False,
        attachment: Optional[LiteralNotice] = None,
    ) -> bool:
        """
        Deliver text directly to user's channel. No agent reformatting.

        `literal=True` is for text the bot did not write (a stored fact quoted in a digest): it goes through
        `ResponseChannel.send_literal`, so nothing in it is formatted, linked or obeyed by the platform (`<!channel>`
        is shown). The default sends the text as the bot's own markdown.

        `attachment`: a literal notice's file (`domain.literal_notice`), posted to the same channel before the text;
        when it fails the text is not sent either (False).

        Uses fallback chain: override → primary → last active. Returns whether the text was sent; delivery
        errors are logged and swallowed (USER_DRIVE_INDEXING_RFC §26.2: the drive notice posts its text only
        after its list was sent). Callers that do not need it ignore the result.
        """
        channel_info = await self.resolve_channel(
            user_id, channel_id_override, platform_override,
        )
        if not channel_info:
            logger.info(f"[Notification] No channel stored for user {user_id[:8]}, skipping")
            return False

        response_channel = self._channel_factory.create(
            platform=channel_info.platform,
            channel_id=channel_info.channel_id,
        )
        if not response_channel:
            logger.warning(
                f"[Notification] Cannot create channel: platform={channel_info.platform}"
            )
            return False

        try:
            if attachment is not None:
                await response_channel.send_file(
                    content=attachment.content, filename=attachment.filename, title=attachment.title,
                )
            if literal:
                await response_channel.send_literal(text)
            else:
                # send_long_text so a long raw body threads instead of being truncated;
                # no link_list here (notify_raw delivers verbatim text, no anchor resolution).
                await response_channel.send_long_text(text)
            logger.info(
                f"📬 [Notification] Raw delivery to {channel_info.platform} "
                f"channel={channel_info.channel_id} user={user_id[:8]}"
            )
            return True
        except Exception as exc:
            logger.error(
                f"[Notification] Raw delivery failed for {user_id[:8]} "
                f"(platform={channel_info.platform} channel={channel_info.channel_id}): {exc}",
                exc_info=True,
            )
            return False

    async def notify_ui_notice(self, user_id: str, account_id: str, message: UIMessage, *,
                               channel_id_override: Optional[str] = None, platform_override: Optional[str] = None,
                               **fields: str) -> bool:
        """Post one fixed UI string, in the owner's UI language, to the channel `notify()` would use (primary, else last
        active), or to the overrides when given (a project's notices go to its channel). Sent literally: its fields
        carry stored text (a reminder's name) that the platform must not format or obey. Not written to history.
        Returns whether it was sent; without localization it is not (logged)."""
        if self._localization is None:
            logger.error(f"[Notification] No localization wired: {message.value} not posted for {user_id[:8]}")
            return False
        lang = await self._ui_language(user_id)
        text = self._localization.get_ui_string(lang, message).format(**fields)
        return await self.notify_raw(user_id, account_id, text, channel_id_override=channel_id_override,
                                     platform_override=platform_override, literal=True)

    async def ui_text(self, user_id: str, message: UIMessage, **fields: str) -> Optional[str]:
        """One fixed UI string in the owner's UI language with its fields filled, for a notice that is composed of
        several strings (the project fold's warning lines); None without localization (logged)."""
        if self._localization is None:
            logger.error(f"[Notification] No localization wired: {message.value} not rendered for {user_id[:8]}")
            return None
        return self._localization.get_ui_string(await self._ui_language(user_id), message).format(**fields)

    async def notify_ui_notice_all_channels(self, user_id: str, message: UIMessage, **fields: str) -> int:
        """Post one fixed UI string, in the owner's UI language and literally, to EVERY stored channel of the user: the
        primary and the last active one (once when they are the same channel). Only the account lock sends this
        (CABINET_DEVICE_SESSIONS_RFC §7.8): it reads the stored channels itself, never through `resolve_channel`, so
        the inactive-user refusal that resolution carries does not stop it. Returns how many channels got it; a channel
        that fails is logged and the others still get it. Not written to history."""
        if self._localization is None:
            logger.error(f"[Notification] No localization wired: {message.value} not posted for {user_id[:8]}")
            return 0
        text = self._localization.get_ui_string(await self._ui_language(user_id), message).format(**fields)
        channels = []
        for name, read in (("primary", self._state_repo.get_primary), ("last active", self._state_repo.get)):
            try:
                found = await read(user_id)
            except Exception as exc:
                logger.error(f"[Notification] {name} channel read failed for {user_id[:8]}: {exc}", exc_info=True)
                continue
            if found is not None and all((c.platform, c.channel_id) != (found.platform, found.channel_id)
                                         for c in channels):
                channels.append(found)
        sent = 0
        for channel in channels:
            response_channel = self._channel_factory.create(platform=channel.platform, channel_id=channel.channel_id)
            if not response_channel:
                logger.warning(f"[Notification] Cannot create channel: platform={channel.platform}")
                continue
            try:
                await response_channel.send_literal(text)
            except Exception as exc:
                logger.error(f"[Notification] {message.value} failed on {channel.platform} for {user_id[:8]}: {exc}",
                             exc_info=True)
                continue
            sent += 1
        logger.info(f"📬 [Notification] {message.value} posted to {sent} of {len(channels)} channel(s) "
                    f"for {user_id[:8]}")
        return sent

    async def record_call_summary(
        self,
        user_id: str,
        account_id: str,
        summary: str,
        call_event: str,
    ) -> None:
        """
        Write an end-of-call note (voice companion / Lelik, RFC
        docs/10_rfcs/VOICE_COMPANION_RFC.md §4.9) to session history as an
        unmistakable event pair: `call_event` (the `[System: phone call with
        Lelik, …]` line) as the user turn, the note as the model turn. A bare
        "[System: phone call ended]" followed by a third-person report read to
        Alek as a reply of his own that he never gave. The note is NOT posted to
        the chat (decisions/chat_carries_conversation_only.md): the history is
        what Alek and Lelik's next call read, and the memory inbox gets the note
        from the call consumer apart from this write.

        Always resolves to the primary/last-active channel's session - there is
        no channel_id_override/session_id to thread through. Lelik has no
        companion memory store (RFC §4.9), so this history append is the only
        durable trace a call ever leaves.
        """
        note = f"{CALL_NOTE_PREFIX}{summary}"
        if not self._session_store:
            return
        channel_info = await self.resolve_channel(user_id, None, None)
        if not channel_info:
            logger.info(f"[Notification] No channel stored for user {user_id[:8]}, skipping call summary history")
            return
        try:
            session_id = session_id_for(user_id, channel_info.channel_id)
            await self._session_store.append_messages_batch(
                session_id=session_id,
                owner_id=user_id,
                messages=[
                    Message(role="user", parts=[MessagePart(text=call_event)]),
                    Message(role="model", parts=[MessagePart(text=note, full_text=note)]),
                ],
            )
            logger.info(f"[Notification] Call summary written to history of {channel_info.platform} "
                        f"channel={channel_info.channel_id} user={user_id[:8]}")
        except Exception as exc:
            logger.error(
                f"[Notification] Call summary history write failed for {user_id[:8]} "
                f"(platform={channel_info.platform}): {exc}",
                exc_info=True,
            )

    async def notify_drive_note_receipt(self, user_id: str, account_id: str, item: DeliveryItem, *,
                                        call: bool = True, channel_id_override: Optional[str] = None,
                                        platform_override: Optional[str] = None) -> None:
        """Handle a drive-note item that Alek produced during a call with Lelik, or whose write landed late
        (DRIVE_FILE_NOTES_RFC §4.9, D18). An erase REQUEST is posted to the owner's chat (its line, then the command
        alone, on Slack with its confirm button): a call to action. A note receipt is NOT posted
        (decisions/chat_carries_conversation_only.md); both append a history pair - `[System: drive note saved during
        a call with Lelik: <path> ref=… v<n>]`, then a neutral line (never the note's words: the consolidator reads a
        model turn's text and an erase cannot scrub history) - so "undo that" later in the chat resolves the ref. The
        command never enters history. Resolves the primary / last-active channel, like record_call_summary.
        `call=False` is a LATE write on a chat turn (the write landed after the answer, design Δ10): chat wording in
        the history pair, and the run's origin channel (`channel_id_override` / `platform_override`) when it has one.
        The erase line is sent literally (a path is not the bot's); the command alone is the bot's own text, sent as a
        message, on Slack with its confirm button (`post_confirm_command_to`; the owner's Slack identity is read from
        his user record). Every failure is logged and swallowed: the note is stored whatever happens here."""
        erase = item.type == DRIVE_NOTE_ERASE_DELIVERY
        posts: List[str] = []
        strings = None
        if erase:
            if self._localization is None:
                logger.error(f"[Notification] No localization wired: drive note {item.type} not posted for {user_id[:8]}")
                return
            lang = await self._ui_language(user_id)
            localization = self._localization

            def strings(message: UIMessage) -> str:
                return localization.get_ui_string(lang, message)

            try:
                line, command = render_drive_note_erase(item.data, strings)
                posts = [line, command]
            except Exception as exc:
                logger.error(f"[Notification] drive note {item.type} could not be rendered for {user_id[:8]}: {exc}",
                             exc_info=True)
                return
        try:
            kept = drive_note_call_posted(item.type, item.data)
        except Exception as exc:
            logger.error(f"[Notification] drive note {item.type} could not be rendered for {user_id[:8]}: {exc}",
                         exc_info=True)
            return
        channel_info = await self.resolve_channel(user_id, channel_id_override, platform_override)
        if not channel_info:
            # RFC §4.9: an erase request then never reaches the owner, so an operator must hear of it
            logger.error(f"[Notification] No channel for {user_id[:8]}: drive note {item.type} not handled")
            return
        if erase:
            response_channel = self._channel_factory.create(platform=channel_info.platform,
                                                            channel_id=channel_info.channel_id)
            if not response_channel:
                logger.warning(f"[Notification] Cannot create channel for a drive note: "
                               f"platform={channel_info.platform}")
                return
            try:
                await response_channel.send_literal(posts[0])
                await post_confirm_command_to(response_channel, posts[1], strings, self._task_send_buttons,
                                              await self._owner_platform_id(user_id, channel_info.platform))
            except Exception as exc:
                logger.error(f"[Notification] drive note {item.type} delivery failed for {user_id[:8]} "
                             f"(platform={channel_info.platform}): {exc}", exc_info=True)
                return
            logger.info(f"📬 [Notification] drive note {item.type} delivered to {channel_info.platform} "
                        f"channel={channel_info.channel_id} user={user_id[:8]}")
        if not self._session_store:
            return
        try:
            await self._session_store.append_messages_batch(
                session_id=f"{user_id}:{channel_info.channel_id}",
                owner_id=user_id,
                messages=[
                    Message(role="user", parts=[MessagePart(text=(drive_note_call_event if call else drive_note_late_event)(
                        item.type, item.data))]),
                    Message(role="model", parts=[MessagePart(text=kept, full_text=kept)]),
                ],
            )
        except Exception as exc:
            logger.error(f"[Notification] drive note history pair failed for {user_id[:8]}: {exc}", exc_info=True)

    async def ui_strings(self, user_id: str) -> Optional[Callable[[UIMessage], str]]:
        """The owner's localized UI strings as a lookup, for code that renders a literal notice itself; None when no
        localization is wired."""
        if self._localization is None:
            return None
        lang = await self._ui_language(user_id)
        localization = self._localization
        return lambda message: localization.get_ui_string(lang, message)

    async def _owner_platform_id(self, user_id: str, platform: str) -> Optional[str]:
        """The owner's own user id on `platform`, for a confirm button only the owner may press: on a platform with
        buttons, their identity in the user record (`ProjectSessionTarget.owner_slack_id`, a failed read is None);
        None anywhere else or without the reader, and the command then goes alone."""
        if platform not in CONFIRM_BUTTON_PLATFORMS or self._project_target is None:
            return None
        return await self._project_target.owner_slack_id(user_id)

    async def _ui_language(self, user_id: str) -> LanguageCode:
        if self._language is None:
            return LanguageCode.EN
        try:
            return await self._language.resolve_ui_language(user_id)
        except Exception as exc:
            logger.warning(f"[Notification] UI language lookup failed for {user_id[:8]}: {exc}")
            return LanguageCode.EN

    async def notify_answer_copy(self, user_id: str, account_id: str, answer: SmartResponse) -> None:
        """A copy of an answer Alek gave during a phone call (VOICE_COMPANION §4.10 rule 2):
        links and tables are reading-shaped and always reach chat. Delivery only; the call
        reaches history through its end-of-call summary."""
        channel_info = await self.resolve_channel(user_id)
        if not channel_info:
            logger.info(f"[Notification] No channel for {user_id[:8]}, answer copy skipped")
            return
        response_channel = self._channel_factory.create(platform=channel_info.platform, channel_id=channel_info.channel_id)
        if not response_channel:
            logger.warning(f"[Notification] Cannot create channel for answer copy: platform={channel_info.platform}")
            return
        try:
            await self._send_answer_text(response_channel, channel_info, f"{CALL_NOTE_PREFIX}{answer.text}", answer.link_list or [])
            if answer.structured_data:
                await self._send_rich_content(response_channel, channel_info.platform, answer.structured_data, user_id)
        except Exception as exc:
            logger.error(f"[Notification] Answer copy failed for {user_id[:8]}: {exc}", exc_info=True)

    @staticmethod
    async def _send_answer_text(response_channel, channel_info, text: str, link_list: list) -> None:
        # Mention a Slack DM user so the message makes a sound.
        if channel_info.platform == "slack" and channel_info.channel_id.startswith("U"):
            text = _opening_with_mention(channel_info.channel_id, text)
        await response_channel.send_long_text(text, link_list=link_list or None)

    async def notify(
        self,
        user_id: str,
        account_id: str,
        system_alert: str,
        *,
        kind: NotificationKind,
        tier: Optional[PerformanceTier] = None,
        agent_id_override: Optional[str] = None,
        session_id: Optional[str] = None,
        save_history: bool = True,
        system_alert_summary: Optional[str] = None,
        system_alert_history: Optional[str] = None,
        framing_suffix: str = " Your response to this message will be read by the user. Inform them of the event details in your usual manner of communication.",
        thinking_effort: Optional[str] = None,
        task_complexity: Optional[str] = None,
        email_for_triage: Optional[list] = None,
        channel_id_override: Optional[str] = None,
        platform_override: Optional[str] = None,
        suppress_transient_retry: bool = False,
        storage_class: Optional[str] = None,
        origin_detail: Optional[str] = None,
        fire_key: Optional[str] = None,
        project_slug: Optional[str] = None,
        turn_event: Optional[TurnEvent] = None,
        record_day: Optional[str] = None,
        run_file: Optional[RunFile] = None,
        turn_id: Optional[str] = None,
        post: bool = True,
        run_execution: Optional[ProjectExecutionSetting] = None,
        talk_follows: bool = True,
    ) -> NotifyResult:
        """
        Send a background notification to the user's channel.

        Returns a :class:`NotifyResult` reporting whether delivery
        actually completed; callers decide what to do with non-delivery
        (retry, mark idempotency state, escalate).

        Args:
            kind: classification of this notification (drives the SLA
                budget — ``timeout_ms`` propagated to ``AgentMessage``).
                Required keyword-only — every caller picks explicitly,
                no implicit default.
            tier: optional ``PerformanceTier`` that the underlying agent
                will execute on. When the SLA for ``kind`` declares
                tier-specific overrides (e.g. REMINDER), passing tier
                selects the matching budget; otherwise ignored.
                Callers that know the tier (e.g. reminder worker reading
                ``note.complexity``) should pass it; others may omit.
            system_alert_history: the alert as history keeps it, when that must differ from the alert the turn reads
                (the external task alert leaves out the bot-written note it quotes, so the note never enters saved
                history); None keeps the alert itself.
            session_id: if provided, reuses the original conversation
                session (e.g. deep research delivering back to the
                user's thread). Defaults to a session keyed on the
                resolved channel id.
            channel_id_override: if provided, delivers to this channel
                instead of primary/last-active. Used for async results
                that go back to the originating channel.
            origin_detail / fire_key: who started this run, stamped on the workspace writes it makes
                (AGENT_WORKSPACE_RFC §9): context `run_origin` = "background:<origin_detail>" (falls back to
                the kind), `run_fire_key` = fire_key for a reminder fire.
            suppress_transient_retry: set by the Cloud-Task-backed background
                callers (reminder, daily email review, deep-research notice).
                Suppresses the agent's in-process whole-execution retry, which
                would re-run every tool call of the turn; the per-call retry in
                ``_call_llm`` still covers a provider blip. The reminder and
                daily-review tasks answer 5xx (Cloud Tasks retries) only when
                ``turn_started`` is False; the deep-research notice only when
                nothing was sent.
            turn_event: what code tells the run about the event that started it, beyond the frame
                (`domain.turn_event`): the orchestrator adds it to this turn's request, its header keyed; never stored.
            record_day: the day (`YYYY-MM-DD`) the run's project record writes are dated by, in place of the run's
                own day (context `RECORD_DAY_KEY`): a tutor call's review dates its results by the call's day.
            run_file: the one file whose words the run may quote as a person's (context `RUN_FILE_KEY`): a sent call's
                own lines, in a project that is a coaching programme.
            turn_id: the id the run's records name their turn by (context `TURN_ID_CONTEXT_KEY`); the same for a retry
                of the same event. None: the run has none, as every notification before it.
            run_execution: the setting this one run goes on in place of its project's (context
                `RUN_EXECUTION_KEY`). Read only where the run carries a project's setting; None: the project's.
            talk_follows: False for a run in a project's workroom that the owner is not expected to answer soon (a call's
                review): its prompt goes to the short cache and no ping keeps it. True: the prompt is kept as after an
                owner turn. A run of which nothing is posted (`post`) is never followed.
            post: False for a run made for its own work alone (a coaching programme's plan run): whatever it answers,
                nothing is sent and no turn is stored, and it may end with no answer; what a project's run noted for the
                next one is kept as a silent run's is. The result says ``delivered=False`` with the agent's status.
            project_slug: the run is a project's own (a project reminder, PROJECT_CHANNELS_RFC §5.8): it fires in the
                project's bound channel on the project session with the project's setting; with no channel it goes the
                ordinary way (primary). A failed read of the project or its binding is not delivered and the turn never
                started (``project_read_failed``, retryable). The channel is checked again just before the post: one
                that stopped being the project's gets the post in the owner's primary instead, and the turn is still
                stored in the project's session.
        """
        talk_follows = talk_follows and post
        sla = self._notification_sla[kind]
        workroom: Optional["ProjectTarget"] = None
        if project_slug and self._project_target is None:
            logger.warning("[Notification] project %s run without a project target: the ordinary way", project_slug)
        elif project_slug and self._project_target is not None:
            try:
                workroom = await self._project_target.workroom(user_id, project_slug)
            except Exception as exc:
                logger.error(f"[Notification] project {project_slug} not read for {user_id[:8]}, nothing run: {exc}",
                             exc_info=True)
                return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="project_read_failed")
            if workroom is not None:
                channel_id_override, platform_override = workroom.channel_id, _SLACK   # `$project` is Slack-only
                # The project's tier runs the turn (its pinned setting, which `workroom` always carries: a project
                # record cannot lack it), so it sets the clock too.
                tier = workroom.execution.tier
        # Resolve effective timeout: tier override wins if both the
        # caller passed a tier AND the SLA declares an override for it.
        if tier is not None and tier in sla.tier_overrides:
            effective_timeout_ms = sla.tier_overrides[tier]
        else:
            effective_timeout_ms = sla.timeout_ms

        channel_info = await self.resolve_channel(
            user_id, channel_id_override, platform_override,
        )
        if not channel_info:
            logger.info(f"[Notification] No channel stored for user {user_id[:8]}, skipping")
            return NotifyResult(
                delivered=False,
                agent_status=AgentStatus.SUCCESS,
                error="no_channel",
            )

        response_channel = self._channel_factory.create(
            platform=channel_info.platform,
            channel_id=channel_info.channel_id,
        )
        if not response_channel:
            logger.warning(
                f"[Notification] Cannot create channel: platform={channel_info.platform}"
            )
            return NotifyResult(
                delivered=False,
                agent_status=AgentStatus.SUCCESS,
                error=f"channel_factory_returned_none:{channel_info.platform}",
            )

        recipient = agent_id_override or f"quick_response_agent_{user_id}"
        effective_session_id = session_id if session_id is not None else session_id_for(user_id, channel_info.channel_id)
        # A project's own run keeps the project it was resolved for: a binding moved between two reads never redirects
        # its history.
        project = workroom if workroom is not None else (
            await self._project_target.resolve(channel_info.channel_id, user_id)
            if self._project_target is not None else None)
        # A background run delivered into a project's workroom runs on the project's pinned setting, as the project's
        # own run does. An unreadable record runs no model rather than an unpinned one (nothing started: retryable).
        running = workroom
        if workroom is None and project is not None and self._project_target is not None:
            try:
                running = await self._project_target.with_execution(project)
            except Exception as exc:
                logger.error(f"[Notification] project {project.slug} not read for {user_id[:8]}, nothing run: {exc}",
                             exc_info=True)
                return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="project_read_failed")
        framed = MessagePart(text=f"[System: {system_alert}{framing_suffix}]")
        live_parts = [framed]
        sent_text = ""
        if project is not None:
            # A project run's user message is stored as it was sent (PROJECT_CHANNELS_RFC §5.3): its own words are what
            # the history keeps, so the next owner turn re-sends them byte for byte; an alert whose history form
            # differs (`system_alert_history`) sends that form as its own words and the live one after it, turn-local.
            sent_text, live_parts = self._project_message(framed.text, system_alert_history, framing_suffix)
        message = AgentMessage.create(
            sender="notification_service",
            recipient=recipient,
            intent=AgentIntent.QUERY,
            payload={"text": ""},
            context={
                "user_id": user_id,
                "account_id": account_id,
                "session_id": effective_session_id,
                "thread_id": None,
                "current_message_parts": live_parts,
                # Where this run spoke: a document it hands to async delivery lands here, not on whatever channel is
                # last active by the time the document is ready (P13-D2).
                "origin_channel_id": channel_info.channel_id,
                "origin_platform": channel_info.platform,
                # A project channel: the run reads the project session in full (PROJECT_CHANNELS_RFC §5.2).
                **({HISTORY_SESSION_ID_KEY: project.session_id, HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL}
                   if project is not None else {}),
                # Any run into a project's workroom is pinned to the project's setting, as an owner turn there is.
                **({PROJECT_EXECUTION_KEY: running.execution.model_dump(mode="json"),
                    PROJECT_TYPE_KEY: running.project_type,
                    **({RUN_EXECUTION_KEY: run_execution.model_dump(mode="json")} if run_execution is not None else {}),
                    **({} if talk_follows else {TALK_FOLLOWS_KEY: False})}
                   if running is not None and running.execution is not None else {}),
                **({"thinking_effort": thinking_effort} if thinking_effort else {}),
                **({"task_complexity": task_complexity} if task_complexity else {}),
                **({"email_for_triage": email_for_triage} if email_for_triage else {}),
                # Propagated to any document the agent generates in this run, so the
                # delivery funnel files it under the right prefix (gating + TTL).
                **({"storage_class": storage_class} if storage_class else {}),
                # Cloud-Task-backed delivery: outer queue retry covers transients,
                # so the agent must not also retry in-process (avoids layer1 × layer2).
                **({"suppress_transient_retry": True} if suppress_transient_retry else {}),
                # Who started this run, for the workspace's origin labels (AGENT_WORKSPACE_RFC §9). The context
                # is built fresh per call, so an origin never leaks from the caller.
                "run_origin": f"background:{origin_detail or kind.value}",
                **({"run_fire_key": fire_key} if fire_key else {}),
                # A project's own run names its project whether or not it has a workroom: the spend tag and the inbox's
                # room read it (PROJECT_INBOX_RFC §4.2).
                **({PROJECT_RUN_SLUG_KEY: project_slug} if project_slug else {}),
                **({TURN_EVENT_KEY: turn_event.to_context()} if turn_event is not None else {}),
                **({RECORD_DAY_KEY: record_day} if record_day else {}),
                **({RUN_FILE_KEY: run_file.to_context()} if run_file is not None else {}),
                **({TURN_ID_CONTEXT_KEY: turn_id} if turn_id else {}),
                # A reminder may end with no reply (its framing says so); the agent then keeps text beside an empty
                # answer from becoming the reply and logs the empty end at INFO. No other kind may end silent, but a run
                # of which nothing is posted (`post`).
                **({"silence_allowed": True} if kind is NotificationKind.REMINDER or not post else {}),
            },
            timeout_ms=effective_timeout_ms,
        )

        sent = False
        turn_started = False
        run_started_at = datetime.now(timezone.utc)   # the run's start mark, before it runs (the turn note's order)
        try:
            async with RequestContext(user_id=user_id, account_id=account_id):
                turn_started = True
                response = await self._coordinator.route_message(message)
            if response.status != AgentStatus.SUCCESS:
                error = getattr(response, "error", None)
                if error == EMPTY_ANSWER_ERROR and message.context.get("silence_allowed"):
                    logger.info("[Notification] run of %s ended with no reply, as it may (%s)", user_id[:8],
                                origin_detail or kind.value)
                else:
                    logger.warning(
                        f"[Notification] Agent returned {response.status} for user {user_id[:8]}"
                    )
                if save_history:
                    await self._keep_silent_note(project, response, run_started_at)
                return NotifyResult(
                    delivered=False,
                    agent_status=response.status,
                    error=error,
                    turn_started=True,
                )
            if not post:
                if save_history:
                    await self._keep_silent_note(project, response, run_started_at)
                logger.info("[Notification] run of %s ended, nothing posted (%s)", user_id[:8], origin_detail or kind.value)
                return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, turn_started=True)

            result = response.result
            text = ""
            link_list: list = []
            rich_content = None
            if isinstance(result, SmartResponse):
                text = result.text
                link_list = result.link_list or []
                rich_content = result.structured_data
            else:
                text = str(result) if result else ""

            if workroom is not None and self._project_target is not None and (text or rich_content):
                moved = await self._primary_if_moved(self._project_target, workroom, user_id)
                if isinstance(moved, NotifyResult):
                    return moved
                if moved is not None:
                    channel_info, response_channel = moved

            if text:
                # The channel owns the single-vs-thread decision: it measures the
                # RENDERED length (after link resolution + formatting), so a body
                # that fits raw but overflows once [N] anchors expand into full
                # links is threaded instead of truncated.
                sent = True
                if (workroom is not None and self._project_target is not None
                        and channel_info.channel_id == workroom.channel_id):
                    text = await self._with_owner_mention(self._project_target, user_id, text)
                await self._send_answer_text(response_channel, channel_info, text, link_list)
                logger.info(
                    f"📬 [Notification] Sent to {channel_info.platform} "
                    f"channel={channel_info.channel_id} user={user_id[:8]} kind={kind.value}"
                )

                if project is not None and self._project_target is not None and save_history:
                    try:
                        meta = getattr(response, "metadata", None) or {}
                        stored_alert = system_alert if system_alert_history is None else system_alert_history
                        said = meta.get(USER_MESSAGE_AT_METADATA_KEY)
                        note = meta.get(TURN_NOTE_METADATA_KEY)
                        hints = meta.get(TURN_HINTS_METADATA_KEY)
                        turn = await self._project_target.append_background(
                            project, turn_id=fire_key or f"notify:{uuid.uuid4().hex}", text=stored_alert, answer=text,
                            sent_text=sent_text,
                            message_at=message_instant(said) if isinstance(said, (int, float))
                            and not isinstance(said, bool) else None,
                            tool_activity=meta.get(TOOL_ACTIVITY_METADATA_KEY) or "",
                            prompt_tokens=meta.get(LAST_PROMPT_TOKENS_METADATA_KEY),
                            note=note if isinstance(note, ReplyNote) else None, run_started_at=run_started_at,
                            **({"hints": hints} if isinstance(hints, str) and hints else {}))
                        if talk_follows:
                            await self._project_target.keep_warm(running or project, turn, meta.get(REQUEST_FRAME_METADATA_KEY))
                        if workroom is not None:
                            logger.info("[ProjectTurn] background turn stored for %s (%s)", workroom.slug,
                                        origin_detail or kind.value)
                    except Exception as exc:
                        logger.warning("[Notification] Failed to save project history: %s", exc)
                elif self._session_store and save_history:
                    try:
                        meta = getattr(response, "metadata", None) or {}
                        history_summary = meta.get("response_summary") or text
                        stored_alert = system_alert if system_alert_history is None else system_alert_history
                        await self._session_store.append_messages_batch(
                            session_id=effective_session_id,
                            owner_id=user_id,
                            messages=[
                                # When the caller supplies a compact summary, tier the user
                                # turn like a file part: text=short label, full_text=full alert.
                                # Recent turns keep the full alert; aged-out turns shrink to the
                                # label (see BaseAgent._apply_history_tiering). Without a summary,
                                # full_text stays None → no tiering (unchanged behaviour).
                                Message(role="user", parts=[MessagePart(
                                    text=system_alert_summary or stored_alert,
                                    full_text=stored_alert if system_alert_summary else None,
                                )]),
                                Message(role="model", parts=[MessagePart(text=history_summary, full_text=text)]),
                            ],
                        )
                    except Exception as exc:
                        logger.warning("[Notification] Failed to save history: %s", exc)

            if rich_content:
                sent = True
                await self._send_rich_content(
                    response_channel, channel_info.platform, rich_content, user_id, storage_class)

            return NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=sent, turn_started=True)

        except Exception as exc:
            logger.error(
                f"[Notification] Failed to send notification for {user_id[:8]} "
                f"(platform={channel_info.platform} channel={channel_info.channel_id} "
                f"kind={kind.value}): {exc}",
                exc_info=True,
            )
            return NotifyResult(
                delivered=False,
                agent_status=AgentStatus.FAILED,
                error=str(exc),
                sent=sent,
                turn_started=turn_started,
            )

    @staticmethod
    def _project_message(framed: str, history_alert: Optional[str], framing_suffix: str) -> tuple:
        """A project run's user message: `(sent_text, parts)`. The own words are the framed alert, or, when the history
        keeps another form of it (`history_alert`: an external task's alert without the bot-written note, a draft
        event's frame), that form framed the same way (a form that already opens with `[System:` is the frame) and the
        live alert after it as a turn-local part, so nothing the history leaves out is stored and the next request's
        history still re-sends this request's own words."""
        if history_alert is None:
            return framed, [MessagePart(text=framed)]
        own = (history_alert if history_alert.lstrip().startswith(SYSTEM_FRAME_PREFIX)
               else f"[System: {history_alert}{framing_suffix}]")
        if own == framed:
            return framed, [MessagePart(text=framed)]
        return own, [MessagePart(text=own), MessagePart(text=framed, turn_local=True)]

    async def _keep_silent_note(self, project: Optional["ProjectTarget"], response: AgentResponse,
                                run_started_at: datetime) -> None:
        """What a project run that chose to end with no reply noted for the next one. Nothing is posted and no turn is
        stored; a failed write is logged, the run's result stays what it was."""
        note = (response.metadata or {}).get(TURN_NOTE_METADATA_KEY)
        if self._project_target is None or project is None or not isinstance(note, ReplyNote):
            return
        try:
            await self._project_target.keep_silent_note(project, note, run_started_at)
        except Exception as exc:
            logger.warning("[Notification] the note of a silent run in %s was not kept: %s", project.slug, exc)

    @staticmethod
    async def _with_owner_mention(target: "ProjectSessionTarget", user_id: str, text: str) -> str:
        """A project's reminder posted in its workroom (a channel others read; Slack-only, `$project` binds nothing
        else) opens with the owner's Slack mention so it makes a sound for them. No stored Slack identity or a failed
        read leaves the text as it is."""
        slack_id = await target.owner_slack_id(user_id)
        return _opening_with_mention(slack_id, text) if slack_id else text

    async def _primary_if_moved(self, target: "ProjectSessionTarget", workroom: "ProjectTarget", user_id: str) -> Any:
        """Just before a project run's post (PROJECT_CHANNELS_RFC §5.8): None while the workroom's channel is still the
        project's; otherwise the owner's primary as `(channel_info, response_channel)`, or a not-delivered
        `NotifyResult` when there is none. A failed check counts as moved: the post never lands where the project's
        context may no longer be."""
        try:
            if await target.holds(workroom):
                return None
        except Exception as exc:
            logger.error(f"[Notification] workroom of {workroom.slug} not re-checked for {user_id[:8]}: {exc}",
                         exc_info=True)
        logger.warning("[ProjectTurn] channel %s is no longer the workroom of %s; the post goes to the primary",
                       workroom.channel_id, workroom.slug)
        primary = await self.resolve_channel(user_id)
        if primary is None:
            return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="no_channel",
                                turn_started=True)
        response_channel = self._channel_factory.create(platform=primary.platform, channel_id=primary.channel_id)
        if not response_channel:
            return NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS,
                                error=f"channel_factory_returned_none:{primary.platform}", turn_started=True)
        return primary, response_channel

    async def post_task_receipt(self, user_id: str, account_id: str, data: Mapping[str, Any], *,
                                channel_id_override: Optional[str] = None,
                                platform_override: Optional[str] = None) -> bool:
        """The receipt of an external task that the create posts itself, the moment the task is stored
        (decision record `external_task_voice_entry.md`), so the owner sees it whatever the rest of the run does: a
        task held at the owner's request in a voice call gets the notice and its command, with the «Send» button on Slack
        (`post_task_receipt_to`, the chat turn's own path). In the owner's UI language, to the run's channel (the
        overrides; else primary, then last active). Not written to history, like the chat turn's receipt. Returns
        whether the notice was posted; without localization, without a channel, or when the file fails, nothing is
        posted (logged)."""
        strings = await self.ui_strings(user_id)
        if strings is None:
            logger.error(f"[Notification] No localization wired: task notice not posted for {user_id[:8]}")
            return False
        channel_info = await self.resolve_channel(user_id, channel_id_override, platform_override)
        if not channel_info:
            logger.info(f"[Notification] No channel stored for user {user_id[:8]}, task notice not posted")
            return False
        response_channel = self._channel_factory.create(
            platform=channel_info.platform, channel_id=channel_info.channel_id)
        if not response_channel:
            logger.warning(f"[Notification] Cannot create channel for a task notice: platform={channel_info.platform}")
            return False
        try:
            await post_task_receipt_to(response_channel, data, strings, self._task_send_buttons)
        except Exception as exc:
            logger.error(f"[Notification] Task notice not posted for {user_id[:8]} "
                         f"(platform={channel_info.platform} channel={channel_info.channel_id}): {type(exc).__name__}")
            return False
        logger.info(f"📬 [Notification] Task notice posted for {user_id[:8]}")
        return True

    async def post_project_draft(self, user_id: str, data: Mapping[str, Any], *, channel_id: Optional[str]) -> bool:
        """A project draft that the fold proposed (decision `project_owner_texts_by_draft.md`), posted the way the chat
        turn posts one (`post_project_draft_to`), in the owner's UI language, to the
        project's channel (`channel_id`, Slack), else to the primary. When the notice fails, the owner is told the
        draft could not be shown and no command is sent. Not written to history. Returns whether the draft was
        posted; without localization or a channel nothing is posted (logged)."""
        strings = await self.ui_strings(user_id)
        if strings is None:
            logger.error(f"[Notification] No localization wired: project draft not posted for {user_id[:8]}")
            return False
        channel_info = await self.resolve_channel(user_id, channel_id, _SLACK if channel_id else None)
        if not channel_info:
            logger.info(f"[Notification] No channel for user {user_id[:8]}, project draft not posted")
            return False
        response_channel = self._channel_factory.create(
            platform=channel_info.platform, channel_id=channel_info.channel_id)
        if not response_channel:
            logger.warning(f"[Notification] Cannot create channel for a project draft: platform={channel_info.platform}")
            return False
        try:
            await post_project_draft_to(response_channel, data, strings, self._task_send_buttons,
                                        owner_platform_id=await self._owner_platform_id(user_id, channel_info.platform))
        except Exception as exc:
            logger.error(f"[Notification] Project draft not posted for {user_id[:8]} "
                         f"(platform={channel_info.platform} channel={channel_info.channel_id}): {type(exc).__name__}")
            try:
                await response_channel.send_message(strings(UIMessage.PROJECT_DRAFT_DELIVERY_FAILED))
            except Exception as notice_exc:
                logger.error(f"[Notification] Project draft failure notice not posted for {user_id[:8]}: "
                             f"{type(notice_exc).__name__}")
            return False
        logger.info(f"📬 [Notification] Project draft posted for {user_id[:8]}")
        return True

    async def post_closed_project_reminders(self, user_id: str, slug: str,
                                            reminders: Sequence[CloseReminder]) -> bool:
        """The open reminders of the project `slug` the owner just closed, posted to his primary chat in his UI language
        (literally: the labels are stored text) with the question what to keep, move or cancel, then stored in the
        primary session as the pair `close_reminders_frame` (user) + the message (model), the memory-review shape
        (`domain/project_close_reminders.py`), so Smart reads it on his next turn there. Nothing without reminders,
        localization, an active owner or a primary chat (logged); a pair that is not stored after the post is logged.
        Returns whether the message was posted."""
        if not reminders:
            return False
        strings = await self.ui_strings(user_id)
        if strings is None:
            logger.error(f"[Notification] No localization wired: reminders of closed {slug} not posted for {user_id[:8]}")
            return False
        primary = await self._active_primary(user_id)
        if primary is None:
            logger.warning(f"[Notification] No primary chat for {user_id[:8]}: reminders of closed {slug} not posted")
            return False
        response_channel = self._channel_factory.create(platform=primary.platform, channel_id=primary.channel_id)
        if not response_channel:
            logger.warning(f"[Notification] Cannot create channel for closed-project reminders: platform={primary.platform}")
            return False
        text = render_close_reminders(slug, reminders, strings)
        try:
            await response_channel.send_literal(text)
        except Exception as exc:
            logger.error(f"[Notification] Reminders of closed {slug} not posted for {user_id[:8]}: "
                         f"{type(exc).__name__}: {exc}", exc_info=True)
            return False
        logger.info(f"📬 [Notification] {len(reminders)} reminder(s) of closed {slug} posted for {user_id[:8]}")
        if self._session_store is None:
            logger.error(f"[Notification] No session store: the reminders of closed {slug} are not in history")
            return True
        try:
            await self._session_store.append_messages_batch(
                session_id=session_id_for(user_id, primary.channel_id),
                owner_id=user_id,
                messages=[Message(role="user", parts=[MessagePart(text=close_reminders_frame(slug))]),
                          Message(role="model", parts=[MessagePart(text=text, full_text=text)])],
                raise_on_error=True)
        except Exception:
            logger.error(f"[Notification] Reminders pair of closed {slug} not stored for {user_id[:8]}", exc_info=True)
        return True

    async def post_to_workroom(self, user_id: str, slug: str, text: str, *, turn_id: str, frame: str) -> ProjectPost:
        """`text` as it is, posted into the channel of the project `slug` with the owner's mention, and stored as one
        background turn of its session under `turn_id`: `frame` (a `[System: …]` line saying why the message stands
        there) on the user's side, `text` as the answer, so a reply to it is read with it. No agent runs. The session
        may have been folded since the text was written: the turn goes into the generation that is current. Never raises:
        the answer says whether anything can have reached the owner, and a turn that is not stored after the post is
        logged."""
        who = f"{slug} of {user_id[:8]}"
        if self._project_target is None:
            logger.error(f"[Notification] No project sessions wired: nothing posted into {who}")
            return ProjectPost.NO_ROOM
        try:
            if self._inactive_users is not None and await self._inactive_users.is_inactive(user_id):
                logger.warning(f"🔒 [Notification] User {user_id[:8]} is inactive (account lock): nothing posted")
                return ProjectPost.NO_ROOM
            room = await self._project_target.workroom(user_id, slug)
            channel = (self._channel_factory.create(platform=_SLACK, channel_id=room.channel_id)
                       if room is not None and room.channel_id else None)
            if room is None or channel is None:
                logger.warning(f"[Notification] No workroom to post into: {who}")
                return ProjectPost.NO_ROOM
            shown = await self._with_owner_mention(self._project_target, user_id, text)
        except Exception as exc:
            logger.error(f"[Notification] The workroom of {who} not read: {type(exc).__name__}: {exc}", exc_info=True)
            return ProjectPost.NOT_STARTED
        try:
            await channel.send_long_text(shown)
        except Exception as exc:
            logger.error(f"[Notification] The post into {who} broke off: {type(exc).__name__}: {exc}", exc_info=True)
            return ProjectPost.UNSURE
        logger.info(f"📬 [Notification] Posted into the workroom of {who}")
        try:
            await self._project_target.append_background(room, turn_id=turn_id, text=frame, answer=text)
        except Exception as exc:
            logger.error(f"[Notification] The post into {who} is not in its history: {exc}", exc_info=True)
        return ProjectPost.SENT

    async def _active_primary(self, user_id: str) -> Optional["NotificationChannel"]:
        """The owner's primary chat when he is active; None otherwise and on a failed read (logged)."""
        try:
            if self._inactive_users is not None and await self._inactive_users.is_inactive(user_id):
                logger.warning(f"🔒 [Notification] User {user_id[:8]} is inactive (account lock): nothing posted")
                return None
            return await self._state_repo.get_primary(user_id)
        except Exception as exc:
            logger.error(f"[Notification] Primary chat of {user_id[:8]} not read: {exc}", exc_info=True)
            return None

    async def notify_document_link(
        self,
        user_id: str,
        account_id: str,
        url: str,
        label: str,
        channel_id_override: Optional[str] = None,
        platform_override: Optional[str] = None,
        key: Optional[str] = None,
    ) -> None:
        """
        Send a named document link to the user's channel.
        Uses fallback chain: override → primary → last active.

        key — internal storage object key. When provided, it (not the user-facing
        URL) is written to conversation history so the agent can re-read the
        document later via open_file (server-side, not via an external URL fetch).
        """
        channel_info = await self.resolve_channel(
            user_id, channel_id_override, platform_override,
        )
        if not channel_info:
            logger.info(f"[Notification] No channel stored for user {user_id[:8]}, skipping document link delivery")
            return

        response_channel = self._channel_factory.create(
            platform=channel_info.platform,
            channel_id=channel_info.channel_id,
        )
        if not response_channel:
            logger.warning(
                f"[Notification] Cannot create channel for document link: platform={channel_info.platform}"
            )
            return

        try:
            await response_channel.send_document_link(url=url, label=label)
            logger.info(
                f"📎 [Notification] Document link delivered to {channel_info.platform} "
                f"channel={channel_info.channel_id} user={user_id[:8]} label={label}"
            )
            doc_project = (await self._project_target.resolve(channel_info.channel_id, user_id)
                           if self._project_target is not None else None)
            if self._session_store or doc_project is not None:
                if key and key.startswith("video_generation/"):
                    # Video can't be "read" as text — open_file resends it as a
                    # native file attachment instead (FileManagementAgent._fetch_video).
                    history_note = (
                        f"[Video delivered to user: {label}.\n"
                        f"If the user asks to resend or forward this video and open_file is among your commissions, commission it with delegate_to_specialist: "
                        f'intent "open_file", in query that the user wants this video again, and context '
                        f'{{"file_ref": "{key}"}}. The video is sent to them again as a file attachment, not as text.]'
                    )
                elif key:
                    # Internal key → agent re-reads server-side via open_file (no
                    # external fetch, not bound to the user link's TTL).
                    history_note = (
                        f"[Document delivered to user: {label}.\n"
                        f"If the user asks about it and open_file is among your commissions, its full content can be read again: commission it with "
                        f'delegate_to_specialist: intent "open_file", in query what the user wants from the '
                        f'document, and context {{"file_ref": "{key}"}}.]'
                    )
                else:
                    history_note = (
                        f"[Document delivered to user: {label} — {url}\n"
                        f"If the user asks about it and fetch_url is among your commissions, its full content can be read: commission it with "
                        f'delegate_to_specialist: intent "fetch_url", in query what to find on the page, and '
                        f'context {{"url": "{url}"}}.]'
                    )
                if doc_project is not None and self._project_target is not None:
                    await self._project_target.append_background(
                        doc_project, turn_id=f"doc:{uuid.uuid4().hex}",
                        text=f"[System: async document ready — {label}]", answer=history_note)
                    return
                doc_session_id = session_id_for(user_id, channel_info.channel_id)
                # Past the project branch above `self._session_store` is set (the enclosing `if`).
                await self._session_store.append_messages_batch(
                    session_id=doc_session_id,
                    owner_id=user_id,
                    messages=[
                        Message(role="user", parts=[MessagePart(text=f"[System: async document ready — {label}]")]),
                        Message(role="model", parts=[MessagePart(text=history_note, full_text=history_note)]),
                    ],
                )
        except Exception as exc:
            logger.error(
                f"[Notification] Document link delivery failed for {user_id[:8]} "
                f"(platform={channel_info.platform}): {exc}",
                exc_info=True,
            )

    async def notify_file_bytes(
        self,
        user_id: str,
        account_id: str,
        file_bytes: bytes,
        filename: str,
        title: str,
        channel_id_override: Optional[str] = None,
        platform_override: Optional[str] = None,
    ) -> bool:
        """
        Upload a file to the user's channel via PlatformMediaPort.
        Uses fallback chain: override → primary → last active. Returns whether the file was uploaded; errors
        are logged and swallowed (callers that do not need the result ignore it).

        The port is the one registered for the channel's platform; a platform with none returns False before
        anything is posted, so no placeholder is left in a chat whose file never follows.

        Channel ID resolution (Slack only):
        The stored channel_id may be a Slack user ID (U...) — see ConversationHandler.
        chat.postMessage accepts user IDs and returns the real DM channel ID (D...) in
        the response. We send a placeholder emoji via response_channel.send_message(),
        which normalises channel_id to D... (SlackResponseChannel.send_message updates
        self.channel_id from the API response). The resolved ID is then passed to
        platform_media.upload_file(), which requires a proper channel ID. Telegram's
        stored chat id is used as it is.
        """
        if not self._platform_media:
            logger.warning(
                f"[Notification] notify_file_bytes: platform_media not configured for {user_id[:8]}"
            )
            return False

        channel_info = await self.resolve_channel(
            user_id, channel_id_override, platform_override,
        )
        if not channel_info:
            logger.info(f"[Notification] No channel stored for user {user_id[:8]}, skipping file delivery")
            return False

        media = self._platform_media.get(channel_info.platform)
        if media is None:
            logger.warning(
                f"[Notification] notify_file_bytes: no media port for platform={channel_info.platform} "
                f"(user {user_id[:8]}); nothing posted"
            )
            return False

        response_channel = None
        if channel_info.platform == _SLACK:
            response_channel = self._channel_factory.create(
                platform=channel_info.platform,
                channel_id=channel_info.channel_id,
            )
            if not response_channel:
                logger.warning(
                    f"[Notification] Cannot create channel for file delivery: platform={channel_info.platform}"
                )
                return False

        try:
            resolved_channel_id = channel_info.channel_id
            if response_channel is not None:
                # Sending a message resolves a Slack user ID (U...) to the real DM channel ID (D...).
                # SlackResponseChannel.send_message() updates self.channel_id from the API response.
                await response_channel.send_message("📎")
                resolved_channel_id = response_channel.channel_id

            await media.upload_file(
                file_bytes=file_bytes,
                filename=filename,
                title=title,
                channel_id=resolved_channel_id,
            )
            logger.info(
                f"📎 [Notification] File delivered to {channel_info.platform} "
                f"channel={resolved_channel_id} user={user_id[:8]} filename={filename}"
            )
            return True
        except Exception as exc:
            logger.error(
                f"[Notification] File delivery failed for {user_id[:8]} "
                f"(platform={channel_info.platform} channel={channel_info.channel_id}): {exc}",
                exc_info=True,
            )
            return False
