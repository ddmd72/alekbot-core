"""
Platform-agnostic conversation handler.
Contains all business logic for processing messages from any platform.
"""
from __future__ import annotations

import base64
import os
import re
import json
import asyncio
import time
import uuid
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Callable, Coroutine, List, Optional, Any, TYPE_CHECKING

from ..domain.messaging import MessageContext, ResponseChannel, SmartResponse, RichContent
from ..domain.ui_messages import StatusType, UIMessage
from .device_list_text import devices_list_text
from ..domain.consolidation_run import ConsolidationRun
from ..domain.language import LanguageCode
from ..domain.agent import AgentErrorCode, AgentMessage, AgentIntent, AgentResponse, AgentStatus, DeliveryItem
from ..domain.long_turn import LongTurnStatus, RetryVerdict
from ..domain.turn_clock import (
    CURRENT_TURN_CLOCK, HARD_STOP_MARGIN_S, LONG_TURN_BUDGET_S, TurnClock, render_late_answer_note,
)
from ..domain.memory_telemetry import SCOPE_CHAT_TURN
from ..domain.notification_kind import NotificationKind
from ..domain.llm import Message, MessagePart, NativeItems
from ..domain.user_guide import PROJECTS_SECTION_ID, render_markdown
from ..locales.user_guide import guide_for
from ..domain.turn_identity import TURN_ID_CONTEXT_KEY
from ..domain.exceptions import ProjectDraftRefused, SkillNameReserved
from ..domain.confirm_command import (
    DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL, MEMORY_SAVE, SKILL_SAVE, ConfirmationResult, Family,
)
from ..domain.drive_note import (
    DRIVE_NOTE_ERASE_DELIVERY, DRIVE_NOTE_RECEIPT_DELIVERY, DriveNoteRefused, NoteRefusal,
)
from ..domain.chat_text import unwrapped
from ..domain.geo_mark import LINK_TTL_S, GeoFix, GeoLinkBinding
from ..domain.history_context_block import context_missing_from, history_context_block
from ..domain.device_session import SessionRevokeReason
from ..domain.facts_pin_chat import is_code_command, reply_for
from ..domain.facts_pin_policy import PinSurface
from ..domain.drive_note_receipt import render_drive_note_erase
from ..domain.external_task_receipt import EXTERNAL_TASK_RECEIPT_DELIVERY, send_refusal_reply
from ..domain.project_draft import SaveRefusal
from ..domain.project_draft_receipt import (
    PROJECT_DRAFT_DELIVERY, refusal_answer, refusal_reply, saved_answer,
)
from ..domain.external_task_refusal import ExternalTaskRefused
from ..domain.memory_fact import (
    MEMORY_PREVIEW_DELIVERY,
    MemoryFactDraft,
    ProposedFact,
    render_preview_notice,
)
from ..domain.literal_notice import LiteralNotice
from ..domain.project_command import (
    ProjectCommand, ProjectCommandError, ProjectCommandKind, ProjectReply, parse_project_command,
)
from ..domain.skill import (
    SKILL_CONTEXT_KEY,
    SKILL_PREVIEW_DELIVERY,
    fold_skill_contexts,
    human_size,
    is_valid_skill_name,
    render_skill_md,
    short_description,
    skill_contexts_missing_from,
    skill_file_name,
)
from ..infrastructure.agent_coordinator import AgentCoordinator
from .command_services import CommandServices
from ..ports.conversation_handler_port import ConversationHandlerPort
from ..services.localization_service import LocalizationService
from ..services.command_confirmation.registry import command_confirmations
from ..services.project_session_target import ProjectSessionTarget

if TYPE_CHECKING:
    from ..composition.user_agent_factory import UserAgentFactory
    from ..ports.audio_transcription_port import AudioTranscriptionPort
    from ..services.file_conversion_service import FileConversionService
    from ..services.short_link_service import ShortLinkService
    from ..services.long_turn_service import LongTurnService
    from ..services.fact_answer_service import FactAnswerService
    from ..services.drive_note_service import DriveNoteService
    from ..services.geo_mark_service import GeoMarkService
from ..utils.memory_scope import memory_scope
from ..utils.file_conversion import (
    download_alert, storage_unavailable_alert, transcription_alert,
)
from ..utils.logger import logger
from ..utils.retry import retry_store_write
from ..utils.telemetry import start_span
from ..utils.logging_context import set_log_context
from ..domain.settings import ConsolidationSettings
from ..services.rich_content_service import RichContentService
from ..services.user_notification_service import (
    UserNotificationService,
    post_confirm_command_to,
    post_project_draft_to,
    post_task_receipt_to,
)
from ..services.document_delivery_service import DocumentDeliveryService
from ..services.channel_binding_service import ChannelBindingService
from ..domain.channel_binding import BINDING_KIND_AGENT, ChannelBinding
from ..domain.session_mode import SessionMode
from ..domain.project import (
    UNANSWERED_FALLBACK, UNANSWERED_LONG_TURN, HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, Project, ProjectTurn,
    RequestFrame, message_instant, owner_words, project_session_id,
)
from ..domain.project_fold_task_keys import FoldTrigger
from ..domain.bound_channel_history_turn import plain_label
from ..domain.project_member_turn import cap_member_text, member_prompt_text
from ..domain.project_inbox import OWNER_TEXT_KEY, PROJECT_INBOX_KEY, InboxShown, items_to_context, shown_from_metadata
from ..domain.turn_note import ReplyNote
from ..domain.project_turn_keys import (
    FALLBACK_ANSWER_METADATA_KEY, HISTORY_MARK_METADATA_KEY, LAST_PROMPT_TOKENS_METADATA_KEY, NATIVE_ITEMS_METADATA_KEY,
    PROJECT_EXECUTION_KEY, PROJECT_TYPE_KEY, REQUEST_FRAME_METADATA_KEY, SPOKEN_TURN_KEY, TOOL_ACTIVITY_METADATA_KEY,
    TURN_HINTS_METADATA_KEY,
    TURN_NOTE_METADATA_KEY,
    TURN_SPOKEN_METADATA_KEY,
    USER_MESSAGE_AT_METADATA_KEY,
)
from ..utils.telemetry import get_trace_ids

_LABEL_MAX = 80
# Set on a project owner turn's context when the project record could not be read: the turn is not routed (no model
# runs, neither Smart on the ordinary resolution nor the Quick fallback); the owner is told with a fixed notice.
_PROJECT_RECORD_UNREADABLE_KEY = "project_record_unreadable"


class _ProjectRecordUnreadable(Exception):
    """The project record of an owner turn could not be read."""


def _plain_label(label: str) -> str:
    """A session label (the browser's User-Agent text, untrusted) for a chat line: one line, no markup characters, capped."""
    cleaned = re.sub(r"[\x00-\x1f\x7f`<>]+", " ", label).strip()
    return cleaned[:_LABEL_MAX]


def _local_hhmm(epoch_s: float, tz_name: str) -> str:
    """`HH:MM` of an instant in the user's time zone; an empty or unknown zone name is UTC."""
    try:
        zone: Any = ZoneInfo(tz_name) if tz_name else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone.utc
    return datetime.fromtimestamp(epoch_s, tz=zone).strftime("%H:%M")


_MEMORY_CODE = re.compile(r"[0-9a-f]{4}")   # secrets.token_hex(2): the only shape a memory draft code has


@dataclass
class _LongTurn:
    """One chat turn's long-turn state, shared by the agent child task and its watcher.

    `lock` serialises the 90 s mark against the agent finishing: whichever side takes it
    first decides whether the answer goes the normal way or as a late answer.
    """
    turn_id: str
    clock: TurnClock
    agent_task: "asyncio.Task"
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    marked: bool = False
    cancelled: bool = False
    started_at: float = field(default_factory=time.time)   # wall time the turn began
    history_session_id: Optional[str] = None   # a project channel's session: the pair that closes the turn goes there


def strtobool(val: str) -> bool:
    """
    Convert string to boolean (replacement for deprecated distutils.util.strtobool).
    
    Python 3.12+ removed distutils from standard library.
    This is a drop-in replacement.
    
    Args:
        val: String to convert ('y', 'yes', 't', 'true', 'on', '1' → True)
                              ('n', 'no', 'f', 'false', 'off', '0' → False)
    
    Returns:
        Boolean value
        
    Raises:
        ValueError: If string is not a valid boolean representation
    """
    val = val.lower()
    if val in ('y', 'yes', 't', 'true', 'on', '1'):
        return True
    elif val in ('n', 'no', 'f', 'false', 'off', '0'):
        return False
    else:
        raise ValueError(f"invalid truth value {val!r}")


class ConversationHandler(ConversationHandlerPort):
    """
    Platform-agnostic conversation orchestrator.

    Handles message processing, UI updates, and learning loop
    without knowing if it's Slack, Telegram, or any other platform.

    This is the Application Layer in Hexagonal Architecture.
    """

    def __init__(
        self,
        coordinator: AgentCoordinator,
        agent_factory: "UserAgentFactory",
        consolidation_queue: Optional[Any] = None,
        global_config: Optional[ConsolidationSettings] = None,
        audio_service: Optional[AudioTranscriptionPort] = None,
        rich_content_service: Optional[RichContentService] = None,
        notification_service: Optional[UserNotificationService] = None,
        doc_delivery_service: Optional[DocumentDeliveryService] = None,
        # `$consolidate` runner: ConsolidationService.consolidate_now, wired in composition/.
        overflow_callback: Optional[Callable[..., Coroutine[Any, Any, ConsolidationRun]]] = None,
        localization: Optional[LocalizationService] = None,
        file_conversion_service: Optional["FileConversionService"] = None,
        channel_binding_service: Optional[ChannelBindingService] = None,
        channel_history_source: Optional[Any] = None,
        short_link_service: Optional["ShortLinkService"] = None,
        fallback_service: Optional[Any] = None,
        long_turn_service: Optional["LongTurnService"] = None,
        fact_answers: Optional["FactAnswerService"] = None,
        commands: Optional[CommandServices] = None,   # the services behind the `$` commands
    ):
        commands = commands or CommandServices()
        self.coordinator = coordinator
        self.agent_factory = agent_factory
        self._file_conversion_service = file_conversion_service
        self.consolidation_queue = consolidation_queue
        self.global_config = global_config or ConsolidationSettings()
        self.audio_service = audio_service
        self._rich_content_service = rich_content_service
        self._notification_service = notification_service
        self._doc_delivery_service = doc_delivery_service
        self._overflow_callback = overflow_callback
        self._localization = localization
        self._fallback_service = fallback_service
        self._channel_binding = channel_binding_service
        self._channel_history = channel_history_source
        self._accounts = commands.accounts   # the account's owners: the one who may change a binding with no binder
        self._short_link_service = short_link_service
        self._skill_service = commands.skills
        self._skill_reader = commands.skill_reader   # `$skill NAME`
        self._long_turns = long_turn_service
        self._projects = commands.projects   # project channels (PROJECT_CHANNELS_RFC §5.1)
        self._project_folds = commands.project_folds   # the fold's triggers (§5.5)
        self._project_keepalive = commands.project_keepalive   # the prompt-cache keep-alive's pings
        self._project_commands = commands.project_commands   # `$project` (§5.6)
        self._project_drafts = commands.project_drafts   # `$project save` (decision project_owner_texts_by_draft.md)
        self._memory_facts = commands.memory_facts
        self._owner_inbox = commands.owner_inbox   # `$inbox` and the replies to its picker (VOICE_NOTES_RFC §9.7)
        self._external_tasks = commands.external_tasks   # `$task send` (EXTERNAL_TASK_QUEUE_RFC §5.3)
        self._task_send_buttons = commands.task_send_buttons   # the Slack Send button on a held task's command message
        self._fact_answers = fact_answers
        # owner notes on drive files (DRIVE_FILE_NOTES_RFC §4.8): the `$drive-notes` erase commands; None with the
        # notes kill switch off (the command then answers that notes are unavailable)
        self._drive_notes = commands.drive_notes
        # geo marks (GEO_MARKS_RFC §4.5, §4.6): `$geo` and the platform-native share; None answers "unavailable"
        self._geo_marks = commands.geo_marks
        self._device_sessions = commands.device_sessions   # `$devices` (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6)
        self._guide_page_base = commands.guide_page_url   # `$guide`'s link line; None leaves the file without one
        self._facts_pin = commands.facts_pin   # `$<digits>`, `$pin cancel` (CABINET_DEVICE_SESSIONS_RFC §7.9, §7.7)
        # The commands confirmed by code by family (decision confirm_command_button.md): the composition's registry, the
        # one the confirm button's click handler answers from; without it, built here from the services above. The
        # confirm button is posted only with the composition's registry (its click path answers it).
        self._confirmations = commands.confirmations if commands.confirmations is not None else command_confirmations(
            memory_facts=self._memory_facts, skills=self._skill_service, drive_notes=self._drive_notes,
            sessions=lambda: self.agent_factory.get_session_store(),
            projects=(ProjectSessionTarget(channel_binding_service.port, self._projects)
                      if channel_binding_service is not None and self._projects is not None else None))
        self._confirm_buttons = self._task_send_buttons if commands.confirmations is not None else None
        # turn_ids whose long-turn flow runs in this process (final review C1). With one
        # instance, a RUNNING record not in here belongs to an attempt that died. Plain
        # set ops with no await between test and change, so no lock is needed.
        self._live_turns: set[str] = set()
        # Strong refs for fire-and-forget tasks (e.g. notification-channel save below) —
        # asyncio only holds a weak ref to a Task, so an untracked one can be GC'd mid-flight.
        self._background_tasks: set[asyncio.Task] = set()

    async def _deliver_rich_content(
        self,
        content,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
        user_id: Optional[str] = None,
    ) -> None:
        """
        Route rich content to the appropriate delivery path (RichContentService.deliver owns the
        routing; without the service every type goes to ResponseChannel.send_rich_content).
        `user_id` is the owner an html page's `/f/<token>` link is minted for.
        """
        if self._rich_content_service:
            await self._rich_content_service.deliver(content, response_channel, thread_id, user_id=user_id)
        else:
            await response_channel.send_rich_content(content, thread_id=thread_id)

    async def _deliver_item(
        self,
        item: DeliveryItem,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
        user_id: str,
        owner_platform_id: Optional[str] = None,
    ) -> None:
        """Dispatch a DeliveryItem to its appropriate handler. `owner_platform_id` is the owner's own user id on the
        channel's platform: a command confirmed by code gets its confirm button only with it."""
        if item.type == "html_gcs_link":
            if not self._rich_content_service:
                logger.warning("⚠️ [ConversationHandler] html_gcs_link item but no RichContentService configured")
                return
            try:
                url = await self._rich_content_service._store_html(
                    item.data["html"],
                    item.data.get("filename", "content.html"),
                    user_id,
                )
                if url:
                    link_text = item.data.get("link_text", "View details")
                    await response_channel.send_message(f"<{url}|{link_text}>", thread_id)
            except Exception as e:
                logger.warning("⚠️ [ConversationHandler] Failed to deliver html_gcs_link: %s", e)
        elif item.type == "rich_content":
            content = RichContent(
                content_type=item.data["content_type"],
                data=item.data["data"],
                fallback_text=item.data.get("fallback", ""),
            )
            await self._deliver_rich_content(content, response_channel, thread_id, user_id)
        elif item.type == "message":
            await response_channel.send_message(item.data["text"], thread_id)
        elif item.type == "file_upload":
            if not self._rich_content_service:
                logger.warning(
                    "⚠️ [ConversationHandler] file_upload item but no RichContentService configured"
                )
                return
            channel_id = getattr(response_channel, "channel_id", None)
            if not channel_id:
                logger.warning(
                    "⚠️ [ConversationHandler] file_upload: response_channel has no channel_id — skipping"
                )
                return
            try:
                file_bytes = base64.b64decode(item.data["file_bytes_b64"])
                await self._rich_content_service.upload_file_bytes(
                    file_bytes=file_bytes,
                    filename=item.data["filename"],
                    title=item.data["title"],
                    channel_id=channel_id,
                )
            except Exception as e:
                logger.error(
                    "⚠️ [ConversationHandler] file_upload failed: %s", e, exc_info=True
                )
        elif item.type == "document":
            if not self._doc_delivery_service:
                logger.warning("⚠️ [ConversationHandler] document item but no DocumentDeliveryService configured")
                return
            try:
                content = base64.b64decode(item.data["content_b64"])
                filename = item.data["filename"]
                label = item.data.get("label", filename)
                delivered = await self._doc_delivery_service.store(
                    content, filename, item.data["content_type"],
                    user_id=user_id,
                    storage_class=item.data.get("storage_class", "document"),
                )
                url = delivered.link
                if self._short_link_service:
                    url = await self._short_link_service.shorten(
                        delivered.link, ttl_seconds=delivered.ttl_seconds
                    )
                await response_channel.send_document_link(
                    url=url, label=label, thread_id=thread_id
                )
                if item.data.get("file_upload"):
                    await response_channel.send_file(
                        content=content,
                        filename=filename,
                        title=label,
                        thread_id=thread_id,
                    )
            except Exception as e:
                logger.error("⚠️ [ConversationHandler] document delivery failed: %s", e, exc_info=True)
        elif item.type == SKILL_PREVIEW_DELIVERY:
            await self._deliver_skill_preview(item, response_channel, thread_id, owner_platform_id)
        elif item.type == MEMORY_PREVIEW_DELIVERY:
            await self._deliver_memory_preview(item, response_channel, thread_id, owner_platform_id)
        elif item.type == DRIVE_NOTE_ERASE_DELIVERY:
            await self._deliver_drive_note_erase(item, response_channel, thread_id, owner_platform_id)
        elif item.type == DRIVE_NOTE_RECEIPT_DELIVERY:
            pass   # no receipt in the chat: the turn's answer says what was done (decisions/chat_carries_conversation_only.md)
        elif item.type == EXTERNAL_TASK_RECEIPT_DELIVERY:
            await self._deliver_external_task_receipt(item, response_channel, thread_id)
        elif item.type == PROJECT_DRAFT_DELIVERY:
            await self._deliver_project_draft(item, response_channel, thread_id, owner_platform_id)
        else:
            logger.warning("⚠️ [ConversationHandler] Unknown DeliveryItem type: %s — skipping", item.type)

    async def _deliver_skill_preview(
        self,
        item: DeliveryItem,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
        owner_platform_id: Optional[str] = None,
    ) -> None:
        """Deliver a `SKILL_PREVIEW_DELIVERY` item: the SKILL.md file first (text posts
        truncate and reformat), then each model-written file (Task 6's `files`), then a
        localized change-summary message (Task 6's `summary`, when non-empty), then the
        save command last — the easiest thing to copy and paste back; on Slack it carries the
        confirm button too (`post_confirm_command_to`).

        On the first failed post (any file, or the summary), send the existing
        `SKILL_PREVIEW_DELIVERY_FAILED` notice and return WITHOUT the command — the owner
        must never be able to save content they were not shown. Items from before this
        delivery existed carry no "files"/"summary" keys and behave exactly as before:
        SKILL.md then command.

        No MessageContext here, so the UI language comes from the response_channel itself
        (same attribute Slack/Telegram's own `_ui_string` reads it from).
        """
        language = getattr(response_channel, "language", None)
        name = item.data["name"]

        posts = [(
            item.data["skill_md"].encode("utf-8"),
            f"{name}.SKILL.md",
            self._ui_string_for_language(language, UIMessage.SKILL_PREVIEW_FILE_TITLE, name=name),
        )]
        for f in item.data.get("files", []):
            path = f["path"]
            posts.append((
                f["content"].encode("utf-8"),
                skill_file_name(name, path),
                self._ui_string_for_language(
                    language, UIMessage.SKILL_PREVIEW_REF_FILE_TITLE, name=name, path=path,
                ),
            ))

        async def send_failure_notice() -> None:
            try:
                await response_channel.send_message(
                    self._ui_string_for_language(language, UIMessage.SKILL_PREVIEW_DELIVERY_FAILED),
                    thread_id,
                )
            except Exception as notice_err:
                logger.error(
                    "⚠️ [ConversationHandler] skill_preview failure notice also failed: %s",
                    notice_err, exc_info=True,
                )

        for content, filename, title in posts:
            try:
                await response_channel.send_file(
                    content=content, filename=filename, title=title, thread_id=thread_id,
                )
            except Exception as e:
                logger.error("⚠️ [ConversationHandler] skill_preview send_file failed: %s", e, exc_info=True)
                # The owner must never be able to save content they were not shown —
                # if the preview didn't arrive, the save command must not be sent either.
                await send_failure_notice()
                return

        summary = item.data.get("summary")
        if summary:
            try:
                text = "\n".join(self._render_skill_change_line(language, line) for line in summary)
                await response_channel.send_message(text, thread_id)
            except Exception as e:
                logger.error("⚠️ [ConversationHandler] skill_preview summary send failed: %s", e, exc_info=True)
                await send_failure_notice()
                return

        try:
            await self._post_confirm_command(
                response_channel, f"`{item.data['command']}`", language, owner_platform_id, thread_id)
        except Exception as e:
            logger.error("⚠️ [ConversationHandler] skill_preview command send failed: %s", e, exc_info=True)

    async def _deliver_memory_preview(
        self,
        item: DeliveryItem,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
        owner_platform_id: Optional[str] = None,
    ) -> None:
        """Deliver a `MEMORY_PREVIEW_DELIVERY` item: a literal notice (the facts in `memory-facts.txt`, then the count
        line), then the save command alone, on Slack with its confirm button (`post_confirm_command_to`). If the file or
        the line fails, the command is not sent: the owner must never confirm facts they were not shown."""
        language = getattr(response_channel, "language", None)

        def strings(message: UIMessage) -> str:
            return self._ui_string_for_language(language, message)

        try:
            facts = [ProposedFact(**f) for f in item.data["facts"]]
            await self._send_literal_notice(
                render_preview_notice(MemoryFactDraft(facts=facts), strings), response_channel, thread_id)
        except Exception as e:
            logger.error("⚠️ [ConversationHandler] memory_preview delivery failed: %s", e, exc_info=True)
            try:
                await response_channel.send_message(
                    self._ui_string_for_language(language, UIMessage.MEMORY_PREVIEW_DELIVERY_FAILED),
                    thread_id,
                )
            except Exception as notice_err:
                logger.error("⚠️ [ConversationHandler] memory_preview failure notice also failed: %s",
                             notice_err, exc_info=True)
            return
        try:
            await self._post_confirm_command(
                response_channel, f"`{item.data['command']}`", language, owner_platform_id, thread_id)
        except Exception as e:
            logger.error("⚠️ [ConversationHandler] memory_preview command send failed: %s", e, exc_info=True)

    async def _deliver_drive_note_erase(
        self,
        item: DeliveryItem,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
        owner_platform_id: Optional[str] = None,
    ) -> None:
        """Deliver a drive-note erase request (DRIVE_FILE_NOTES_RFC §4.8) with the shared renderer the call path uses
        too: its line, then the command alone, on Slack with its confirm button (`post_confirm_command_to`) (the line
        is text the bot did not write: sent literally; the command is the bot's own); when the line fails the command
        is not sent (the owner never confirms what he was not shown). A failed post is logged and never fails the
        turn: the note is stored either way. A note receipt is not posted (the answer says what was done)."""
        language = getattr(response_channel, "language", None)

        def strings(message: UIMessage) -> str:
            return self._ui_string_for_language(language, message)

        try:
            line, command = render_drive_note_erase(item.data, strings)
            await response_channel.send_literal(line, thread_id)
            await self._post_confirm_command(response_channel, command, language, owner_platform_id, thread_id)
        except Exception as e:
            logger.error("⚠️ [ConversationHandler] %s delivery failed: %s", item.type, e, exc_info=True)

    async def _post_confirm_command(
        self, response_channel: ResponseChannel, command_text: str, language: Optional[str],
        owner_platform_id: Optional[str], thread_id: Optional[str],
    ) -> None:
        """The command of a command confirmed by code, with its confirm button where there is one
        (`post_confirm_command_to`), its label in the channel's language."""
        def strings(message: UIMessage) -> str:
            return self._ui_string_for_language(language, message)

        await post_confirm_command_to(response_channel, command_text, strings, self._confirm_buttons,
                                      owner_platform_id, thread_id)

    @staticmethod
    def _owner_platform_id(context: MessageContext) -> Optional[str]:
        """The owner's own user id on the turn's platform, for a confirm button only he may press: Slack's user id of
        the turn (`slack_user_id`); None elsewhere (no buttons there)."""
        value = context.metadata.get("slack_user_id")
        return value if isinstance(value, str) and value else None

    async def _deliver_external_task_receipt(
        self,
        item: DeliveryItem,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
    ) -> None:
        """Deliver an external task's receipt (EXTERNAL_TASK_QUEUE_RFC §5.3, "Every create is visible") through
        `post_task_receipt_to`, the one implementation the create's own post (a voice request) shares: the literal
        notice, then a held task's `$task send` command alone, which on Slack, with the Send button wired, carries the
        button too, in the receipt's thread when it has one. When the receipt fails the command is not sent: the owner
        never confirms text they were not shown. A failed post never fails the turn: the task is stored."""
        language = getattr(response_channel, "language", None)

        def strings(message: UIMessage) -> str:
            return self._ui_string_for_language(language, message)

        try:
            await post_task_receipt_to(response_channel, item.data, strings, self._task_send_buttons, thread_id)
        except Exception as e:
            logger.error("⚠️ [ConversationHandler] %s delivery failed: %s", item.type, e, exc_info=True)

    async def _deliver_project_draft(
        self,
        item: DeliveryItem,
        response_channel: ResponseChannel,
        thread_id: Optional[str],
        owner_platform_id: Optional[str] = None,
    ) -> None:
        """Deliver a project draft (decision `project_owner_texts_by_draft.md`) through `post_project_draft_to`, the one
        implementation the fold's post shares: the literal notice of its kind (an owner text: the exact text as its
        file), then the `$project save` command, with the Save button on Slack. When the notice fails the owner is told
        the draft could not be shown and no command is sent: the owner never saves text they were not shown. A failed
        post never fails the turn: the draft is stored and expires unused."""
        language = getattr(response_channel, "language", None)

        def strings(message: UIMessage) -> str:
            return self._ui_string_for_language(language, message)

        try:
            await post_project_draft_to(response_channel, item.data, strings, self._task_send_buttons, thread_id,
                                        owner_platform_id)
        except Exception as e:
            logger.error("⚠️ [ConversationHandler] %s delivery failed: %s", item.type, e, exc_info=True)
            try:
                await response_channel.send_message(strings(UIMessage.PROJECT_DRAFT_DELIVERY_FAILED), thread_id)
            except Exception as notice_err:
                logger.error("⚠️ [ConversationHandler] project draft failure notice also failed: %s", notice_err)

    @staticmethod
    async def _send_literal_notice(
        notice: LiteralNotice, response_channel: ResponseChannel, thread_id: Optional[str],
    ) -> None:
        """Post a literal notice (`domain.literal_notice`): the exact text as its file, then its message literally. A
        failure is raised: the caller then sends no command."""
        await response_channel.send_file(
            content=notice.content, filename=notice.filename, title=notice.title, thread_id=thread_id,
        )
        await response_channel.send_literal(notice.message, thread_id)

    def _render_skill_change_line(self, language: Optional[str], line: dict) -> str:
        """Localize one `FileChangeLine` dict (Task 6's `change_summary`) for the channel's
        language. `new`/`changed` lines with a non-None `source` use the *_UPLOAD variant —
        the file was copied from an upload or another skill's file, not written by the model."""
        kind = line["kind"]
        path = line.get("path", "")
        source = line.get("source")
        if kind == "new":
            if source:
                return self._ui_string_for_language(
                    language, UIMessage.SKILL_CHANGE_NEW_UPLOAD,
                    path=path, source=source, size=human_size(line.get("size", 0)),
                )
            return self._ui_string_for_language(
                language, UIMessage.SKILL_CHANGE_NEW, path=path, size=human_size(line.get("size", 0)),
            )
        if kind == "changed":
            if source:
                return self._ui_string_for_language(
                    language, UIMessage.SKILL_CHANGE_CHANGED_UPLOAD, path=path, source=source,
                )
            return self._ui_string_for_language(language, UIMessage.SKILL_CHANGE_CHANGED, path=path)
        if kind == "removed":
            return self._ui_string_for_language(language, UIMessage.SKILL_CHANGE_REMOVED, path=path)
        # "unchanged" — one collapsed line carrying the count, never one per untouched file.
        return self._ui_string_for_language(
            language, UIMessage.SKILL_CHANGE_UNCHANGED, count=line.get("count", 0),
        )

    async def _get_consolidation_config(self, user_id: str) -> ConsolidationSettings:
        """The consolidation settings `$consolidate` uses: threshold and batch size of the SYSTEM level over the global
        settings as the built-in (SYSTEM-only settings, the values the sliding window reads;
        `ConfigurationService.effective_for_system`, which never raises), the queue and retry bounds the global ones."""
        effective = await self.agent_factory.config_service.effective_for_system()
        return ConsolidationSettings(
            threshold=effective.consolidation_threshold,
            batch_size=effective.consolidation_batch_size,
            max_queue_messages=self.global_config.max_queue_messages,
            max_retry_attempts=self.global_config.max_retry_attempts,
        )

    async def _get_voice_languages(self, user_id: str) -> Optional[List[str]]:
        """Languages this user may speak in a voice message. None → provider auto-detects."""
        try:
            user_profile = await self.agent_factory.user_repo.get_user(user_id)
            if user_profile and user_profile.config:
                return user_profile.config.voice_languages or None
        except Exception as e:
            logger.warning(f"⚠️ Failed to load voice languages for {user_id}: {e}")
        return None

    def _ui_string(self, context: MessageContext, message: UIMessage, **fmt: Any) -> str:
        """Localized fixed UI string for the message's effective UI language."""
        return self._ui_string_for_language(context.language, message, **fmt)

    def _ui_string_for_language(self, language: Optional[str], message: UIMessage, **fmt: Any) -> str:
        """Localized fixed UI string for an explicit language value.

        Same resolution as `_ui_string`, for call sites with no `MessageContext` —
        `_deliver_item` runs after the turn with only the `response_channel` and the
        `DeliveryItem` in scope, so it reads the channel's own `language` attribute instead.
        """
        if self._localization:
            lang = LanguageCode.from_str(language, default=LanguageCode.UK)
            template = self._localization.get_ui_string(lang, message)
        else:
            from ..locales.uk import UI_STRINGS
            template = UI_STRINGS[message.value]
        return template.format(**fmt) if fmt else template

    async def _pick_next_status_phrase(
        self, response_channel, status_type: StatusType, current: str,
    ) -> str:
        """Pick a fresh status phrase of ``status_type`` for the animation loop.

        Rotates the "thinking" bubble so a long wait stays lively. Avoids an
        immediate repeat when the pool has more than one entry (best-effort within
        a few tries); with a single-phrase pool it simply returns that phrase.
        """
        phrase = current
        for _ in range(4):
            phrase = await response_channel.get_status_phrase(status_type)
            if phrase != current:
                break
        return phrase

    def _append_unanchored_sources(
        self, text: str, link_list: list, context: MessageContext
    ) -> str:
        """Rescue links the model returned but never anchored in the text.

        Link rendering (``_resolve_links_*`` in the response channels) replaces
        ``[N]`` anchors with platform links; a populated ``link_list`` with NO
        anchors in the text resolves to nothing and every link is silently
        dropped (2026-07-12: 11 links, zero anchors — all lost, the bot claimed
        it sent them). When that happens, append the links as bare ``[N]``
        anchors under a localized "Sources" heading so the existing per-platform
        resolvers render them. Reference-style ``[N]`` is platform-agnostic —
        both the Slack and Telegram channels resolve it — so this stays in the
        handler (once, pre-chunk) instead of in each adapter.
        """
        if not link_list:
            return text
        anchors = [str(item["anchor"]) for item in link_list if "anchor" in item]
        if not anchors:
            return text
        # A resolvable anchor already present (bare [N] or the [N] of [title][N])
        # means the model cited at least one link — leave the text untouched.
        if any(f"[{a}]" in text for a in anchors):
            return text
        heading = self._ui_string(context, UIMessage.SOURCES_HEADING)
        lines = "\n".join(f"[{a}]" for a in anchors)
        sep = "\n\n" if text.strip() else ""
        return f"{text}{sep}{heading}\n{lines}"

    def _resolve_session_mode(
        self, channel_id: Optional[str], binding: Optional[ChannelBinding], platform: str,
    ) -> SessionMode:
        """Resolve processing mode based on channel binding."""
        if binding and binding.is_project:   # before `if binding:`, which would take it for a bound agent
            slug = binding.project_slug or ""
            return SessionMode(
                history_source="session_store",
                route_intent=None,
                write_session=True,
                write_consolidation=False,
                update_notification_channel=False,
                use_threads=False,
                project_slug=slug,
                project_owner_id=binding.created_by,
                history_session_id=project_session_id(binding.created_by, slug),
                history_window=HISTORY_WINDOW_FULL,
            )
        if binding:
            return SessionMode(
                history_source="platform",
                route_intent=binding.intent,
                write_session=False,
                write_consolidation=False,
                update_notification_channel=False,
                use_threads=False,
            )
        return SessionMode()  # default: full orchestrator flow

    async def handle_message(
        self,
        context: MessageContext,
        response_channel: ResponseChannel
    ) -> None:
        with memory_scope(SCOPE_CHAT_TURN, "chat", user_id=context.user_id):
            await self._handle_message(context, response_channel)

    async def _handle_message(
        self,
        context: MessageContext,
        response_channel: ResponseChannel
    ) -> None:
        set_log_context(session_id=context.session_id, user_id=context.user_id)
        logger.info("🎬 START ConversationHandler.handle_message")
        if context.text:
            logger.info(f"📥 Received text ({len(context.text)} chars)")
        start_time = time.time()

        if context.metadata.get("event_type") == "app_mention" and await self._is_project_channel(
                context.metadata.get("mention_channel")):
            # A project channel depends on plain message events: the same text arrives as a message too, so the
            # mention is dropped here instead of becoming a second turn (PROJECT_CHANNELS_RFC §5.1).
            logger.info("[ProjectTurn] app_mention in a project channel dropped (delivered as a message)")
            return

        # --- Resolve session mode from channel binding ---
        channel_id = context.metadata.get("channel")
        binding = None
        if self._channel_binding and channel_id:
            binding = await self._binding_for_turn(channel_id)
        platform = getattr(response_channel, "platform", "slack")
        mode = self._resolve_session_mode(channel_id, binding, platform)

        if mode.is_project and context.user_id != mode.project_owner_id:
            await self._store_member_turn(context, mode)   # another member's message: context, never answered
            return

        # Long-running turns (RFC §5.3–5.7): only the orchestrator flow of a platform event
        # with an identity. Bound channels and companion bindings keep today's behaviour.
        turn_id = context.metadata.get("turn_id")
        long_turns = self._long_turns if (turn_id and not mode.is_bound and mode.write_session) else None
        if long_turns is not None:
            try:
                verdict = await long_turns.check_retry(
                    turn_id, live_in_process=turn_id in self._live_turns)
            except Exception as e:
                # The registry is an aid, not a gate: a short turn must not be dropped
                # because Firestore blinked.
                logger.warning("⚠️ [LongTurn] retry check for %s failed, treating as new: %s",
                               turn_id, e)
                verdict = RetryVerdict.NEW
            if verdict is RetryVerdict.STALE:
                origin = context.metadata.get("origin_message_id")
                line = self._ui_string(context, UIMessage.LONG_TURN_LOST)
                link = await self._origin_link(response_channel, origin)
                if mode.is_project and mode.history_session_id:
                    await self._save_unanswered_long_turn(mode, [context.text or ""], None, str(turn_id))
                else:
                    await self._close_long_turn_in_session(context, long_turns, link, line,
                                                           session_id=mode.history_session_id)
                await response_channel.send_late_answer(
                    line, self._ui_string(context, UIMessage.LATE_ANSWER_PREFIX), origin,
                    link=link,
                )
                return
            if verdict is not RetryVerdict.NEW:
                logger.info("⏭️ [LongTurn] %s already %s — retry ignored", turn_id, verdict.value)
                return

        if mode.is_bound:
            logger.info(
                "🔗 [BoundChannel] channel=%s → intent=%s",
                channel_id, mode.route_intent,
            )

        # Persist last active channel for background notifications (best-effort).
        # Always store the actual channel ID (D... for DMs, C... for channels).
        # chat.postMessage accepts both D... and C... IDs.
        if mode.update_notification_channel and self._notification_service and hasattr(response_channel, "platform"):
            notif_channel_id = channel_id or getattr(response_channel, "channel_id", None)
            task = asyncio.create_task(
                self._notification_service.save_channel(
                    user_id=context.user_id,
                    platform=response_channel.platform,
                    channel_id=notif_channel_id,
                )
            )
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

        # A reply to a memory-review question is taken here, before any LLM call (like a `$` command).
        if await self._post_review_reply_answer(context, response_channel, mode):
            return

        message_parts: List[MessagePart] = []
        temp_files = []

        # Fetch platform history BEFORE sending status message.
        # Status message goes to the channel and becomes raw[0] in Slack API response.
        # If fetched after, exclude_last drops status instead of current user message.
        # (Only applies to the platform source — a Firestore read has no such artifact,
        # so the session_store branch is fetched later, once session_store is available.)
        history_messages = []
        if mode.history_source == "platform" and self._channel_history:
            fetch_channel = channel_id or context.metadata.get("channel", "")
            if fetch_channel:
                history_messages = await self._channel_history.fetch(
                    channel_id=fetch_channel, limit=30,
                    sender_slack_id=context.metadata.get("slack_user_id"),
                )

        stop_event = asyncio.Event()
        current_status_phrase = ""
        current_status_type = StatusType.THINKING
        dots_count = 1
        thread_id_for_reply = context.thread_id if mode.use_threads else None
        status_message_id, current_status_phrase = await response_channel.send_status_with_phrase(
            StatusType.THINKING,
            thread_id=thread_id_for_reply
        )

        async def update_status_animation(message_id: str):
            nonlocal dots_count, current_status_phrase
            while not stop_event.is_set():
                # ✅ Throttled: 10 seconds (well within Telegram's 1 msg/sec/chat
                # limit; tuned up from 5s after UAT — 5s rotated too fast to read).
                # Each tick rotates to a FRESH phrase of the active status type so the
                # wait stays lively, avoiding an immediate repeat when the pool has >1.
                await asyncio.sleep(10)
                if stop_event.is_set():
                    break
                current_status_phrase = await self._pick_next_status_phrase(
                    response_channel, current_status_type, current_status_phrase
                )
                dots_count = (dots_count % 5) + 1
                try:
                    await response_channel.update_status_with_phrase_and_dots(
                        message_id,
                        current_status_phrase,
                        dots_count
                    )
                except Exception:
                    break

        ui_task = asyncio.create_task(update_status_animation(status_message_id))

        async def stop_status_updates():
            stop_event.set()
            if ui_task:
                ui_task.cancel()
                try:
                    await ui_task
                except asyncio.CancelledError:
                    logger.debug("Status update task cancelled")

        try:
            # Voice messages are speech, not documents. Transcribing here — before the file
            # path — makes the transcript the user's own turn: down the file path it becomes a
            # reference-only part that never reaches history, leaving consolidation nothing to
            # read. Without an audio service the attachment stays a file and the existing
            # "transcription unavailable" alert still fires.
            voice_alerts: List[str] = []
            alert_is_the_turn = False
            # A transcript is in the owner's message: it carries what they asked, not how they said it.
            spoken_turn = False
            if self.audio_service and any(a.is_voice_message for a in context.attachments):
                voice_languages = await self._get_voice_languages(context.user_id)
                spoken: List[str] = []
                for attachment in [a for a in context.attachments if a.is_voice_message]:
                    context.attachments.remove(attachment)
                    label = attachment.filename or "voice message"
                    local_path = await response_channel.download_file(
                        attachment.url, attachment.mime_type
                    ) if attachment.url else None
                    if not local_path:
                        logger.warning(f"⚠️ Failed to download voice message: {label}")
                        voice_alerts.append(download_alert(label))
                        continue
                    temp_files.append(local_path)
                    try:
                        transcript = (await self.audio_service.transcribe(
                            local_path, attachment.mime_type, languages=voice_languages
                        )).strip()
                    except Exception as e:
                        logger.error(
                            f"❌ Voice transcription failed for {label}: {type(e).__name__}: {e}",
                            exc_info=True,
                        )
                        voice_alerts.append(transcription_alert(label))
                        continue
                    if transcript:
                        spoken.append(transcript)
                        logger.info(f"🎙 Voice transcribed: {label} → {len(transcript)} chars")
                    else:
                        logger.warning(f"⚠️ Empty transcription for {label}")
                        voice_alerts.append(transcription_alert(label))
                if spoken:
                    spoken_turn = True
                    joined = "\n\n".join(spoken)
                    context.text = f"{context.text}\n\n{joined}" if context.text else joined
                elif voice_alerts and not context.text:
                    # Nothing audible survived, and the attachment has already left the file
                    # path — so without this the turn reaches the Router with no text at all
                    # and it returns CANNOT_HANDLE. The note has to BE the turn.
                    context.text = voice_alerts.pop(0)
                    alert_is_the_turn = True

            # The owner's own words, before code writes a file prompt or an alert in their place (a transcript is
            # his): a quote handed to a project's inbox is checked against these alone (PROJECT_INBOX_RFC §4.3).
            owner_text = "" if alert_is_the_turn else (context.text or "")
            # FALLBACK: If no text but has attachments → use localized file prompt
            if not context.text and context.attachments:
                first_attachment = context.attachments[0]
                mime_type = first_attachment.mime_type.lower()
                if self._localization:
                    from ..domain.language import LanguageCode
                    lang = LanguageCode.from_str(context.language, default=LanguageCode.UK)
                    context.text = self._localization.get_file_prompt(lang, mime_type)
                else:
                    from ..locales import uk
                    if mime_type.startswith("image/"):
                        context.text = uk.FILE_FALLBACK_IMAGE
                    elif mime_type.startswith("video/"):
                        context.text = uk.FILE_FALLBACK_VIDEO
                    elif mime_type == "application/pdf":
                        context.text = uk.FILE_FALLBACK_PDF
                    elif mime_type.startswith("application/") or mime_type.startswith("text/"):
                        context.text = uk.FILE_FALLBACK_DOCUMENT
                    else:
                        context.text = uk.FILE_FALLBACK_GENERIC
                logger.info(f"📎 File without text ({mime_type}) - using fallback: '{context.text}'")
            
            # A queued `$geo` turn: the mark is the context of the question, so it goes first (GEO_MARKS_RFC §4.2).
            if context.geo_mark_note:
                message_parts.append(MessagePart(text=context.geo_mark_note))
            if context.text:
                message_parts.append(MessagePart(text=context.text))

            # After the user's turn: an alert about a lost voice message reads as a note on
            # what was just said, not as a message of its own.
            message_parts.extend(MessagePart(text=alert) for alert in voice_alerts)

            if context.attachments:
                current_status_type = StatusType.PROCESSING_FILE
                new_phrase = await response_channel.get_status_phrase(StatusType.PROCESSING_FILE)
                current_status_phrase = new_phrase
                dots_count = 1
                await response_channel.update_status_with_phrase_and_dots(status_message_id, new_phrase, dots_count)

                for attachment in context.attachments:
                    if not attachment.url:
                        logger.warning(f"⚠️ Skipping attachment without URL: {attachment.filename}")
                        continue

                    local_path = await response_channel.download_file(
                        attachment.url,
                        attachment.mime_type
                    )
                    if local_path:
                        temp_files.append(local_path)
                        if self._file_conversion_service:
                            # New path: upload to GCS, return reference-only MessagePart
                            try:
                                file_part = await self._file_conversion_service.process_attachment(
                                    local_path,
                                    attachment.filename or "unknown",
                                    attachment.mime_type,
                                    user_id=context.user_id,
                                )
                            except Exception as exc:
                                # Storage down (e.g. a 5xx): this attachment's slot carries the note, the turn goes on.
                                logger.error("❌ Attachment upload failed (%s): the slot carries a storage note",
                                             type(exc).__name__, exc_info=True)
                                file_part = MessagePart(
                                    text=storage_unavailable_alert(attachment.filename or "unknown")
                                )
                        else:
                            # No file service: the upload path never parses in the handler. The slot carries
                            # a note and the failure is loud (ERROR line the Errors-dev alert picks up).
                            logger.error(
                                f"❌ No file service: attachment {attachment.filename} "
                                f"({attachment.mime_type}) cannot be stored or read"
                            )
                            file_part = MessagePart(
                                text=storage_unavailable_alert(attachment.filename or "unknown")
                            )
                        message_parts.append(file_part)
                        logger.info(f"📎 File prepared: {attachment.filename} ({attachment.mime_type})")
                    else:
                        # The attachment is lost, but the request is still answerable — so the
                        # slot carries a system note rather than nothing. Without it the agent
                        # cannot distinguish "no file was sent" from "the file did not arrive"
                        # and may answer from the text alone as if nothing were missing.
                        # NOT a Quick fallback: the primary agent has not failed, one input has.
                        logger.warning(f"⚠️ Failed to download file: {attachment.filename}")
                        # No history stub: the note is one line and belongs in history intact,
                        # so a later turn still shows that a file was attempted and lost.
                        message_parts.append(
                            MessagePart(text=download_alert(attachment.filename or "unknown"))
                        )

            # SESSION_27: Set Request Context for implicit multi-tenant operations
            # All search_facts() calls inside will automatically use account_id
            from ..domain.request_context import RequestContext

            async with RequestContext(
                user_id=context.user_id,
                account_id=context.account_id
            ):
                await self.agent_factory.ensure_agents_for_user(context.user_id)
                session_store = self.agent_factory.get_session_store()

                # Bound channels: strip binary path so adapters don't inline file content.
                # Agent accesses files via open_file delegation instead.
                if mode.is_bound:
                    for part in message_parts:
                        if part.file_data and "path" in part.file_data:
                            part.file_data = {k: v for k, v in part.file_data.items() if k != "path"}

                agent_context = {
                    "session_id": context.session_id,
                    "user_id": context.user_id,
                    "account_id": context.account_id,
                    "thread_id": context.thread_id,
                    "metadata": context.metadata,
                    # The user's UI language: only HelpAgent reads it (the guide page's `?lang=`); no prompt, log or
                    # stored record takes the whole context.
                    "ui_language": context.language,
                    "current_message_parts": message_parts,
                    # The owner's own words alone, without the code-written parts: a quote handed to a project's inbox
                    # is checked against this (PROJECT_INBOX_RFC §4.3).
                    OWNER_TEXT_KEY: owner_text,
                    # A Telegram turn has no `channel` key: its chat is the response channel's id (P13-D1).
                    "origin_channel_id": channel_id or getattr(response_channel, "channel_id", None),
                    "origin_platform": getattr(response_channel, "platform", "slack"),
                    "interactive_delivery": True,
                    # Fixed before Smart runs, the same on a failover re-run (drive notes' undo guard): the
                    # platform's turn id when there is one; never written back to metadata (it gates long turns).
                    TURN_ID_CONTEXT_KEY: context.metadata.get("turn_id") or f"chat:{uuid.uuid4().hex}",
                }
                if spoken_turn:
                    # Chat speech-to-text smooths grammar and words: a Learning project's run judges no answer from it.
                    agent_context[SPOKEN_TURN_KEY] = True
                owner_turn_started_at: Optional[datetime] = None
                owner_run_started_at: Optional[datetime] = None
                if mode.is_project:
                    # The project's history is read and written under its own id; `session_id` stays the channel's.
                    agent_context[HISTORY_SESSION_ID_KEY] = mode.history_session_id
                    agent_context[HISTORY_WINDOW_KEY] = mode.history_window
                    try:
                        project_record = await self._project_record(mode)
                        agent_context[PROJECT_EXECUTION_KEY] = (
                            None if project_record is None else project_record.execution.model_dump(mode="json"))
                        if project_record is not None:
                            agent_context[PROJECT_TYPE_KEY] = project_record.template
                            await self._hold_inbox(mode, agent_context)
                    except _ProjectRecordUnreadable:
                        agent_context[PROJECT_EXECUTION_KEY] = None
                        agent_context[_PROJECT_RECORD_UNREADABLE_KEY] = True
                    owner_turn_started_at = await self._mark_project_owner_turn(mode)
                    # The run's start mark for the turn note (which of two runs wrote the later note): the owner mark
                    # when it was written, else an instant taken here, before the run and never after it.
                    owner_run_started_at = owner_turn_started_at or datetime.now(timezone.utc)
                if history_messages:
                    agent_context["history"] = [m.model_dump() for m in history_messages]

                long_turn: Optional[_LongTurn] = None
                if mode.is_bound:
                    # Direct delegation — bypass Router
                    with start_span("conversation.bound_agent_response"):
                        response = await self.coordinator.handle_delegation(
                            intent=mode.route_intent,
                            query=context.text,
                            context=agent_context,
                            calling_agent_id="bound_channel",
                        )
                else:
                    # The main chat goes through Router triage. A project's owner turn goes straight to Smart, which
                    # runs it on the project's own setting and prompt: the triage's complexity would not change the
                    # pinned model, and its memory search and reminders list belong to the main chat, not to a
                    # project (owner decision 2026-12-04; PROJECT_CHANNELS_RFC §5.1).
                    recipient = (f"smart_response_agent_{context.user_id}" if mode.is_project
                                 else f"router_agent_{context.user_id}")
                    message = AgentMessage.create(
                        sender="conversation_handler",
                        recipient=recipient,
                        intent=AgentIntent.QUERY,
                        payload={
                            "text": context.text or "",
                            "attachments": [
                                {
                                    "filename": attachment.filename,
                                    "mime_type": attachment.mime_type,
                                    "size_bytes": attachment.size_bytes
                                }
                                for attachment in context.attachments
                            ]
                        },
                        context=agent_context,
                        # A long turn's hard stop: the budget plus a margin for the wrap-up.
                        timeout_ms=(
                            (LONG_TURN_BUDGET_S + HARD_STOP_MARGIN_S) * 1000
                            if long_turns is not None else None
                        ),
                    )

                    with start_span("conversation.agent_response",
                                    {"project.slug": mode.project_slug} if mode.is_project else None):
                        response, long_turn = await self._run_agent_turn(
                            message, context, message_parts, agent_context, long_turns,
                            response_channel, status_message_id, stop_status_updates,
                            turn_started_at=start_time, history_session_id=mode.history_session_id,
                        )

            if long_turn is not None:
                # The watcher already stopped the status animation at the mark (and absorbed
                # any error it died with), so the late path does not stop it again.
                await self._finish_long_turn(long_turn, response, context, response_channel,
                                             long_turns, mode=mode, user_parts=message_parts,
                                             owner_started_at=owner_turn_started_at,
                                             owner_run_started_at=owner_run_started_at)
                return

            await stop_status_updates()

            if response.status != AgentStatus.SUCCESS:
                await response_channel.send_status(StatusType.ERROR, thread_id=thread_id_for_reply)
                if mode.is_bound and response.error_code is AgentErrorCode.INTENT_UNAVAILABLE:
                    # The bound agent's intent is switched off for this user: without text the channel
                    # would only show the error mark. The binding stays; `$agent off` is the way out.
                    await response_channel.send_message(
                        self._ui_string(context, UIMessage.AGENT_BOUND_TURN_REFUSED),
                        thread_id=thread_id_for_reply,
                    )
                return

            response_payload = response.result
            structured_data = None

            # Unified Response Handling (RFC: HISTORY_OPTIMIZATION)
            if isinstance(response_payload, SmartResponse):
                response_text = response_payload.text
                structured_data = response_payload.structured_data
                response_link_list = response_payload.link_list or []
            else:
                # Legacy fallback
                response_text = str(response_payload) if response_payload is not None else ""
                structured_data = None
                response_link_list = []

            # Rescue links the model returned without any [N] anchor in the text —
            # otherwise link resolution drops them silently (see helper docstring).
            response_text = self._append_unanchored_sources(
                response_text, response_link_list, context
            )

            # History text starts as full response — will be replaced by summary after Slack delivery
            history_text = response_text

            # Edge case: Rich Content Only (no text)
            if structured_data and not response_text.strip():
                # Send rich content without text update
                await response_channel.update_message(
                    status_message_id,
                    self._ui_string(context, UIMessage.RESPONSE_READY),
                )
                await self._deliver_rich_content(
                    structured_data, response_channel, thread_id_for_reply, context.user_id
                )

                # History fallback for rich-only responses
                if not history_text.strip():
                    history_text = structured_data.fallback_text
            
            else:
                # Standard text response (with optional rich content)
                if not response_text.strip():
                    response_text = self._ui_string(context, UIMessage.EMPTY_MODEL_RESPONSE)

                if mode.use_threads:
                    # Standard: chunked with thread support
                    await response_channel.send_chunked_message(
                        response_text,
                        status_message_id,
                        thread_id=context.thread_id,
                        link_list=response_link_list or None,
                    )
                else:
                    # Bound channel: top-level flat response (stays in conversations.history)
                    await response_channel.send_flat_response(response_text, status_message_id)

                if structured_data:
                    await self._deliver_rich_content(
                        structured_data, response_channel, thread_id_for_reply, context.user_id
                    )

            history_text, response_text = await self._prepare_history_texts(
                response, response_text, history_text, structured_data, context,
                stored_activity=self._tool_activity(response) if mode.is_project else "",
            )

            # Clean up temporary file paths before saving to history
            clean_message_parts = self._clean_user_parts(message_parts)

            # Dispatch typed delivery items (e.g. grounding attribution widget from WebSearchAgent).
            for item in response.delivery_items:
                await self._deliver_item(
                    item, response_channel, thread_id_for_reply, user_id=context.user_id,
                    owner_platform_id=self._owner_platform_id(context),
                )

            # Save to History — skipped for a bound channel (the platform API is its session store).
            if mode.is_project:
                await self._save_project_owner_turn(
                    mode, context, response, clean_message_parts, response_text, owner_turn_started_at,
                    agent_context[TURN_ID_CONTEXT_KEY], run_started_at=owner_run_started_at)
            elif mode.write_session:
                try:
                    await self._save_history_with_retry(
                        session_store=session_store,
                        session_id=context.session_id,
                        user_parts=clean_message_parts,
                        history_text=history_text,
                        response_text=response_text,
                        owner_id=context.user_id,
                    )
                except Exception as e:
                    # The answer is already delivered: a lost history pair is logged, never an error reply.
                    logger.error(f"❌ [ConversationHandler] history save failed for {context.session_id[:16]}: {e}",
                                 exc_info=True)

            logger.info(f"🏁 END ConversationHandler.handle_message ({time.time() - start_time:.2f}s)")

        except Exception as e:
            await stop_status_updates()
            logger.error(f"❌ [ConversationHandler] Error: {e}", exc_info=True)
            try:
                await response_channel.send_status(StatusType.ERROR, thread_id=context.thread_id)
                await response_channel.send_message(
                    "Something went wrong on my end. Please try again.",
                    thread_id=context.thread_id,
                )
            except Exception:
                logger.warning("Failed to send error response to user", exc_info=True)

        finally:
            for path in temp_files:
                try:
                    os.remove(path)
                except Exception:
                    logger.debug("Failed to remove temp file %s", path)

    async def _binding_for_turn(self, channel_id: str) -> Optional[ChannelBinding]:
        """The channel's binding for a turn, read from the store, never from the five-minute cache (PROJECT_CHANNELS_RFC
        §5.1): a channel bound or unbound by another instance (a deploy overlap) must not run as an ordinary channel
        and lose its project turns into the channel session."""
        return await self._channel_binding.get_fresh(channel_id)   # type: ignore[union-attr]

    async def _is_project_channel(self, channel_id: Optional[str]) -> bool:
        """True when the channel is a project's workroom (fresh read); a missing id is False. A failed read fails
        CLOSED (True, logged): a store blip must neither let a mention through a project channel nor let `$agent`
        change its binding."""
        if self._channel_binding is None or not channel_id:
            return False
        try:
            binding = await self._binding_for_turn(channel_id)
        except Exception:
            logger.error("Channel binding lookup failed; treated as a project channel", exc_info=True)
            return True
        return binding is not None and bool(getattr(binding, "is_project", False))

    async def _project_history_id(self, context: MessageContext) -> Optional[tuple]:
        """`(history session id, slug)` when the owner's current channel is a project's workroom, else None (a lookup
        that fails counts as no project)."""
        channel_id = context.metadata.get("channel")
        if self._projects is None or self._channel_binding is None or not channel_id:
            return None
        try:
            binding = await self._binding_for_turn(channel_id)
        except Exception:
            logger.error("Channel binding lookup failed for a project history write", exc_info=True)
            return None
        if binding is None or not binding.is_project or binding.created_by != context.user_id:
            return None
        slug = binding.project_slug or ""
        return project_session_id(binding.created_by, slug), slug

    async def _project_record(self, mode: SessionMode) -> Optional[Project]:
        """The project record, whose execution setting the turn runs on; None when there is none. A failed read raises
        `_ProjectRecordUnreadable`: the owner may have pinned this project's execution, so the turn runs no model at
        all (`_unreadable_project_notice`), never an unpinned one."""
        if self._projects is None or mode.project_owner_id is None or mode.project_slug is None:
            return None
        try:
            return await self._projects.get_project(mode.project_owner_id, mode.project_slug)
        except Exception:
            logger.error("[ProjectTurn] project record not read for %s; the turn fails", mode.project_slug,
                         exc_info=True)
            raise _ProjectRecordUnreadable(mode.project_slug)

    async def _mark_project_owner_turn(self, mode: SessionMode) -> Optional[datetime]:
        """Record that an owner turn starts (the idle fold's activity mark); a failed mark is logged, the turn goes on."""
        if self._projects is None or mode.project_owner_id is None or mode.project_slug is None:
            return None
        try:
            return await self._projects.mark_owner_turn_start(mode.project_owner_id, mode.project_slug)
        except Exception:
            logger.error("[ProjectTurn] owner turn start not recorded for %s", mode.project_slug, exc_info=True)
            return None

    @staticmethod
    def _log_project_turn(kind: str, slug: Optional[str]) -> None:
        logger.info("[ProjectTurn] kind=%s slug=%s trace_id=%s", kind, slug, get_trace_ids().get("trace_id"))

    async def _store_member_turn(self, context: MessageContext, mode: SessionMode) -> None:
        """Another member's message in a project channel: stored as a member turn of the OWNER's project session,
        labelled with the author's display name, never answered (no Router, no Smart). Dropped when the project's
        owner is inactive or gone: the stored owner is read fresh, never the agent factory's cached profile."""
        owner_id, slug = mode.project_owner_id, mode.project_slug
        text = cap_member_text((context.text or "").strip())
        if self._projects is None or owner_id is None or slug is None or not text:
            return
        try:
            users = self.agent_factory.user_repo
            owner = await users.get_user(owner_id)
            if owner is None or not owner.is_active:
                logger.info("[ProjectTurn] member message dropped: the owner of %s is inactive", slug)
                return
            author = await users.get_user(context.user_id)
            name = _plain_label(getattr(author, "display_name", "") or "") or "Member"
            turn_id = (context.metadata.get("turn_id") or context.metadata.get("origin_message_id")
                       or f"member:{uuid.uuid4().hex}")
            await self._projects.append_member_turn(
                owner_id, slug, turn_id=str(turn_id), author_user_id=context.user_id, author_display_name=name,
                text=text, prompt_text=member_prompt_text(name, text, secrets.token_hex(8)))
            self._log_project_turn("member", slug)
        except Exception:
            logger.error("[ProjectTurn] member turn not stored for %s", slug, exc_info=True)

    async def _save_project_owner_turn(self, mode: SessionMode, context: MessageContext, response, user_parts: list,
                                       answer: str, started_at: Optional[datetime], turn_id: str,
                                       run_started_at: Optional[datetime] = None) -> None:
        """Store the owner's turn in the project session: the user's text, this turn's tool activity and the full
        answer, once per turn id. The answer is already delivered, so a failed write is logged, never an error reply."""
        if self._projects is None or mode.project_owner_id is None or mode.project_slug is None:
            return
        meta = response.metadata or {}
        # The own words as the live message sent them: its text parts, with their boundaries (PROJECT_CHANNELS_RFC §5.3).
        text, text_parts = owner_words([p.text for p in user_parts if p.text])
        if meta.get(FALLBACK_ANSWER_METADATA_KEY):
            await self._save_unanswered_owner_message(mode, text, text_parts, started_at, turn_id,
                                                      run_started_at=run_started_at)
            return
        tokens = meta.get(LAST_PROMPT_TOKENS_METADATA_KEY)
        # The stamp Smart put on the live user message: stored, so the next turn's history renders the same bytes.
        said = meta.get(USER_MESSAGE_AT_METADATA_KEY)
        message_at = message_instant(said) if isinstance(said, (int, float)) and not isinstance(said, bool) else None
        # The next seq Smart's history was read at: the history places this turn right after what its request sent,
        # before any turn stored while it ran (PROJECT_CHANNELS_RFC §5.3, `history_order`).
        mark = meta.get(HISTORY_MARK_METADATA_KEY)
        history_mark = mark if isinstance(mark, int) and not isinstance(mark, bool) and mark > 0 else None
        # The turn's native items, when its run kept them (NATIVE_TURN_HISTORY_RFC §4.2): stored next to the text.
        native = meta.get(NATIVE_ITEMS_METADATA_KEY)
        native = native if isinstance(native, NativeItems) else None
        note = meta.get(TURN_NOTE_METADATA_KEY)
        # The hints the turn's request carried, in a project whose type keeps them in the talk (`domain/turn_hints.py`).
        hints = meta.get(TURN_HINTS_METADATA_KEY)
        kept: dict = {"hints": hints} if isinstance(hints, str) and hints else {}
        # How the owner's words came, in a project whose type writes to its records at the fold (`ProjectTurnDraft.spoken`).
        # "Typed" is said only when the stored text is those words and nothing beside them (a file's text, a geo note).
        spoken = meta.get(TURN_SPOKEN_METADATA_KEY)
        if spoken is True or (spoken is False and text.strip() == (context.text or "").strip()):
            kept["spoken"] = spoken
        try:
            turn = await retry_store_write(
                lambda: self._projects.append_owner_turn(   # type: ignore[union-attr]
                    mode.project_owner_id, mode.project_slug, turn_id=turn_id,
                    started_at=started_at or datetime.now(timezone.utc), text=text,
                    tool_activity=self._tool_activity(response), answer=answer,
                    prompt_tokens=tokens if isinstance(tokens, int) else None, message_at=message_at, text_parts=text_parts, history_mark=history_mark,
                    native=native, note=note if isinstance(note, ReplyNote) else None,
                    run_started_at=run_started_at, **kept),
                label="Project turn save", max_attempts=3)
            self._log_project_turn("owner", mode.project_slug)
        except Exception as e:
            logger.error("❌ [ConversationHandler] project turn save failed for %s: %s", mode.project_slug, e,
                         exc_info=True)
            return
        frame = meta.get(REQUEST_FRAME_METADATA_KEY)
        stored: Optional[RequestFrame] = None
        if turn is not None and isinstance(frame, RequestFrame):
            stamped = frame.model_copy(update={"owner_seq": turn.seq, "saved_at": datetime.now(timezone.utc)})
            stored = stamped if await self._save_request_frame(mode, stamped) else None
        await self._schedule_folds(mode, turn, stored)
        await self._schedule_keepalive(mode, turn, stored)
        if turn is not None:
            await self._take_inbox(mode.project_owner_id, mode.project_slug, turn_id, shown_from_metadata(meta), turn)

    async def _hold_inbox(self, mode: SessionMode, agent_context: dict) -> None:
        """The owner's turn in a workroom holds the items waiting in the project's inbox and carries them to Smart
        under `PROJECT_INBOX_KEY` (PROJECT_INBOX_RFC §4.6; never a member turn, which runs no model). Holding by the
        turn's id keeps a concurrent owner turn from showing them again. A failed read is logged at ERROR and the turn
        goes on without them: they wait for the next message."""
        inbox = self._projects.inbox if self._projects is not None else None
        if inbox is None or mode.project_owner_id is None or mode.project_slug is None:
            return
        try:
            items = await inbox.hold_open(mode.project_owner_id, mode.project_slug,
                                          agent_context[TURN_ID_CONTEXT_KEY], datetime.now(timezone.utc))
        except Exception:
            logger.error("[ProjectTurn] inbox of %s not read; the turn goes on without it", mode.project_slug,
                         exc_info=True)
            return
        if items:
            agent_context[PROJECT_INBOX_KEY] = items_to_context(items)

    async def _take_inbox(self, owner_id: Optional[str], slug: Optional[str], turn_id: str,
                          shown: Optional[InboxShown], turn: ProjectTurn) -> None:
        """The inbox items Smart showed in a stored turn (`shown`) are taken by that turn's seq (an owner turn, or a
        long turn's late pair); the items this turn held and did not show are released for the next message. A
        failed take is logged: the items show once more, and the earlier turn's note lets the bot see they were
        raised already."""
        inbox = self._projects.inbox if self._projects is not None else None
        if inbox is None or shown is None or owner_id is None or slug is None:
            return
        try:
            await inbox.take(owner_id, slug, turn_id, shown.item_ids, turn.seq, shown.generation,
                             datetime.now(timezone.utc))
        except Exception:
            logger.error("[ProjectTurn] inbox items of %s not taken by turn %d", slug, turn.seq, exc_info=True)

    async def _schedule_folds(self, mode: SessionMode, turn: Optional[ProjectTurn],
                              frame: Optional[RequestFrame] = None) -> None:
        """The idle (and, past the ceiling, the ceiling) fold of a stored owner turn, after its frame is stored, inside
        this turn's request (PROJECT_CHANNELS_RFC §5.5). The stored frame (None when none was) sets the idle fold's
        delay by the provider's cache schedule, as it sets the keep-alive's chain. The scheduler never raises."""
        if self._project_folds is None or turn is None or mode.project_owner_id is None or mode.project_slug is None:
            return
        await self._project_folds.after_owner_turn(mode.project_owner_id, mode.project_slug, turn, frame)

    async def _schedule_keepalive(self, mode: SessionMode, turn: Optional[ProjectTurn],
                                  frame: Optional[RequestFrame]) -> None:
        """The first prompt-cache keep-alive ping of a stored owner turn whose frame was stored
        (decisions/project_cache_keepalive.md): the ping re-sends that frame. The scheduler never raises."""
        if (self._project_keepalive is None or turn is None or frame is None or mode.project_owner_id is None
                or mode.project_slug is None):
            return
        await self._project_keepalive.after_turn(mode.project_owner_id, mode.project_slug, turn, frame)

    async def _save_request_frame(self, mode: SessionMode, frame: RequestFrame) -> bool:
        """Keep the owner turn's request frame for the fold (PROJECT_CHANNELS_RFC §5.5) and the cache keep-alive. Only
        an owner turn's: member turns never reach Smart, and a background turn's is kept by
        `ProjectSessionTarget.keep_warm`. True when this frame is the stored one. A failed write is logged: the fold then resends the
        frame kept before, or answers `stale_frame` when that one is none or no longer fits; a frame of an earlier turn than the kept one is not stored. False either way, and
        no keep-alive is scheduled from it."""
        try:
            return bool(await self._projects.save_request_frame(   # type: ignore[union-attr]
                mode.project_owner_id, mode.project_slug, frame))
        except Exception:
            logger.error("[ProjectTurn] request frame not stored for %s", mode.project_slug, exc_info=True)
            return False

    async def _save_unanswered_long_turn(self, mode: Optional[SessionMode], parts: List[str],
                                         started_at: Optional[datetime], turn_id: str,
                                         run_started_at: Optional[datetime] = None) -> None:
        """A project owner's long turn that ended with no answer (failed, cancelled or lost): his words are stored as his
        own turn, unanswered (`UNANSWERED_LONG_TURN`), never quoted inside a system note, so the session, the fold and
        a decision's basis read them as the owner's. The failure line he was shown is the system's and is not stored."""
        if mode is None:
            return
        text, text_parts = owner_words(parts)
        await self._save_unanswered_owner_message(mode, text, text_parts, started_at, turn_id,
                                                  reason=UNANSWERED_LONG_TURN, run_started_at=run_started_at)

    async def _save_unanswered_owner_message(self, mode: SessionMode, text: str, text_parts: List[str],
                                             started_at: Optional[datetime], turn_id: str,
                                             reason: str = UNANSWERED_FALLBACK,
                                             run_started_at: Optional[datetime] = None) -> None:
        """The owner's message of a turn with no model answer (`reason`: the reply was the fallback's, or a long turn
        ended without one): an owner turn with no assistant part, so nothing the owner wrote is lost, no fallback or
        failure line becomes the assistant's answer, and the owner keeps the authority of his own message."""
        if not text.strip() or self._projects is None or mode.project_owner_id is None or mode.project_slug is None:
            return
        try:
            turn = await self._projects.append_unanswered_owner_turn(
                mode.project_owner_id, mode.project_slug, turn_id=turn_id,
                started_at=started_at or datetime.now(timezone.utc), text=text, reason=reason,
                text_parts=text_parts, run_started_at=run_started_at)
            self._log_project_turn("owner_unanswered", mode.project_slug)
        except Exception:
            logger.error("[ProjectTurn] unanswered owner message not stored for %s", mode.project_slug, exc_info=True)
            return
        await self._schedule_folds(mode, turn)

    async def _post_review_reply_answer(
        self, context: MessageContext, response_channel: ResponseChannel, mode: SessionMode,
    ) -> bool:
        """Offer a reply (a thread reply on Slack, a Telegram reply) to the memory review's `answer_reply` and, when it
        answers, post that text where the owner replied; True then, and the turn ends (no status, no LLM call, no session
        write here: the service appended the pair). The text goes out as a reply to the question's message. Only a
        text-only message of an unbound channel is offered. The handler decides nothing about questions: None from the
        service leaves the message to the ordinary flow."""
        replied_to = context.metadata.get("reply_to_message_id")
        if ((self._fact_answers is None and self._owner_inbox is None) or not replied_to or mode.is_bound
                or context.attachments or not context.text):
            return False
        channel_id = context.metadata.get("channel") or getattr(response_channel, "channel_id", None)
        platform = getattr(response_channel, "platform", None)
        if not channel_id or not platform:
            return False
        answer = None
        if self._fact_answers is not None:
            answer = await self._fact_answers.answer_reply(
                context.user_id, context.account_id, platform, str(channel_id), str(replied_to), context.text,
                datetime.now(timezone.utc),
            )
        if answer is None and self._owner_inbox is not None:
            # A reply to an owner inbox picker (VOICE_NOTES_RFC §9.7): taken here, before any agent turn, and
            # nothing is appended to the session. An error is logged and the reply is answered with nothing, never
            # passed to a model as an ordinary message.
            try:
                answer = await self._owner_inbox.answer_reply(
                    context.user_id, context.account_id, platform, str(channel_id), str(replied_to), context.text)
            except Exception as e:
                logger.error("❌ [ConversationHandler] inbox reply failed for user %s: %s", context.user_id[:8],
                             type(e).__name__, exc_info=True)
                answer = self._ui_string(context, UIMessage.OWNER_INBOX_UNAVAILABLE)
        if answer is None:
            return False
        try:
            await response_channel.send_reply(answer, str(replied_to))
        except Exception as e:
            # The reply is taken and stored; falling through to the LLM would answer it a second time.
            logger.error("❌ [ConversationHandler] Memory review acknowledgement not posted for user %s: %s",
                         context.user_id[:8], e, exc_info=True)
        return True

    async def _route_with_fallback(self, message, context, message_parts, origin_platform):
        """Route the turn; Quick fallback only before the 90 s mark (RFC §5.7, §5.9). A project owner turn whose record
        could not be read runs no model at all (`_unreadable_project_notice`)."""
        if message.context.get(_PROJECT_RECORD_UNREADABLE_KEY):
            return self._unreadable_project_notice(message, context)
        response = await self.coordinator.route_message(message)
        clock = CURRENT_TURN_CLOCK.get()
        if self._fallback_service is not None and not (clock is not None and clock.marked):
            routed = response
            response = await self._fallback_service.try_quick_fallback(
                response, context, message_parts, origin_platform=origin_platform, turn_context=message.context,
            )
            if routed.status != AgentStatus.SUCCESS:
                # The reply is the fallback's apology or Quick's answer, not the routed turn's: a project turn does
                # not store it as the assistant's answer.
                response.metadata = {**(response.metadata or {}), FALLBACK_ANSWER_METADATA_KEY: True}
        return response

    def _unreadable_project_notice(self, message: AgentMessage, context: MessageContext) -> AgentResponse:
        """The reply of a project owner turn whose record could not be read. The project may pin its execution, so no
        model runs: neither Smart on the ordinary resolution nor the Quick fallback (whose model is its own, never the
        project's). The owner gets a fixed localized notice through the answer's delivery; it is marked as a fallback
        answer, so the project session keeps only his message, unanswered. The notice goes to the owner's channel
        only, never into a model's context: it claims no system voice and needs no key."""
        return AgentResponse.success(
            task_id=message.task_id, agent_id="conversation_handler",
            result=SmartResponse(text=self._ui_string(context, UIMessage.PROJECT_SETTINGS_UNREADABLE)),
            metadata={FALLBACK_ANSWER_METADATA_KEY: True})

    async def _run_agent_turn(self, message, context, message_parts, agent_context, long_turns,
                              response_channel, status_message_id, stop_status_updates,
                              turn_started_at: Optional[float] = None,
                              history_session_id: Optional[str] = None):
        """Run the agent; with long turns enabled, as a child task beside the 90 s watcher.

        Returns (response, long_turn): long_turn is set only when the turn passed the mark,
        and then the answer must go out as a late answer. Cancel and the hard stop cancel
        the child only — the handler survives and the worker still returns 200 (RFC §5.4).
        """
        origin_platform = agent_context["origin_platform"]
        if long_turns is None:
            return await self._route_with_fallback(message, context, message_parts, origin_platform), None

        clock = long_turns.new_clock(history_session_id or context.session_id)
        token = CURRENT_TURN_CLOCK.set(clock)
        try:
            agent_task = asyncio.create_task(
                self._route_with_fallback(message, context, message_parts, origin_platform)
            )
        finally:
            CURRENT_TURN_CLOCK.reset(token)   # the task already holds its own copy
        lt = _LongTurn(turn_id=context.metadata["turn_id"], clock=clock, agent_task=agent_task,
                       history_session_id=history_session_id)
        if turn_started_at is not None:
            lt.started_at = turn_started_at
        # Live from here; a marked turn leaves the set when _finish_long_turn closes it.
        self._live_turns.add(lt.turn_id)
        try:
            response = await self._await_agent_turn(lt, long_turns, message, context,
                                                    response_channel, status_message_id,
                                                    stop_status_updates, message_parts)
        except BaseException:
            self._live_turns.discard(lt.turn_id)
            raise
        if not lt.marked:
            self._live_turns.discard(lt.turn_id)
        return response, (lt if lt.marked else None)

    async def _await_agent_turn(self, lt, long_turns, message, context, response_channel,
                                status_message_id, stop_status_updates, message_parts):
        """Await the agent beside its watcher; after the mark an error becomes a failure."""
        agent_task = lt.agent_task
        watcher = asyncio.create_task(self._watch_long_turn(
            lt, long_turns, context, response_channel, status_message_id,
            stop_status_updates, message_parts,
        ))
        watcher.add_done_callback(self._log_watcher_exit)
        error: Optional[Exception] = None
        try:
            try:
                response = await agent_task
            except asyncio.CancelledError:
                if not lt.cancelled:
                    raise
                response = AgentResponse.failure(
                    task_id=message.task_id, agent_id="conversation_handler",
                    error="cancelled_by_user",
                )
            except Exception as e:
                error = e
        finally:
            async with lt.lock:   # let an in-progress mark finish before deciding the path
                pass
            watcher.cancel()
        if error is not None:
            if not lt.marked:
                raise error
            # After the mark an application error is the failure line, not the generic
            # in-thread error (RFC §5.7).
            logger.error("❌ [LongTurn] %s agent raised after the mark: %s", lt.turn_id, error,
                         exc_info=error)
            response = AgentResponse.failure(
                task_id=message.task_id, agent_id="conversation_handler", error=str(error),
            )
        return response

    @staticmethod
    def _log_watcher_exit(task: "asyncio.Task") -> None:
        """Retrieve and log an exception the watcher died with (otherwise never retrieved)."""
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error("❌ [LongTurn] watcher failed: %s", exc, exc_info=exc)

    async def _watch_long_turn(self, lt, long_turns, context, response_channel,
                               status_message_id, stop_status_updates, message_parts):
        """The 90 s mark (RFC §5.3), then heartbeat + cancel poll every ~30 s (§5.4)."""
        await asyncio.sleep(long_turns.notice_after_s)
        async with lt.lock:
            if lt.agent_task.done():
                return
            lt.marked = lt.clock.marked = True
            try:
                await stop_status_updates()
            except Exception as e:
                # The animation task died with an error; it is stopped either way.
                logger.warning("⚠️ [LongTurn] status animation ended with an error: %s", e)
            notice = self._ui_string(context, UIMessage.LONG_TURN_NOTICE)
            try:
                await response_channel.update_message(status_message_id, notice)
            except Exception as e:
                logger.warning("⚠️ [LongTurn] notice update failed: %s", e)
            try:
                await long_turns.mark(
                    turn_id=lt.turn_id, user_id=context.user_id,
                    session_id=lt.history_session_id or context.session_id,
                    title=context.text or "",
                    user_parts=self._clean_user_parts(message_parts),
                    event_time=context.metadata.get("event_time") or time.time(),
                    notice_text=notice, clock=lt.clock, started_at=lt.started_at,
                )
            except Exception as e:
                # The notice is already shown, so the answer must still come as a late answer.
                logger.error("❌ [LongTurn] mark(%s) failed: %s", lt.turn_id, e, exc_info=True)
            try:
                await response_channel.on_long_turn()
            except Exception as e:
                logger.warning("⚠️ [LongTurn] on_long_turn hook failed: %s", e)
            logger.info("⏳ [LongTurn] %s passed the mark", lt.turn_id)
        while not lt.agent_task.done():
            await asyncio.sleep(long_turns.heartbeat_s)
            try:
                cancel = await long_turns.heartbeat(lt.turn_id, lt.clock.step)
            except Exception as e:
                logger.warning("⚠️ [LongTurn] heartbeat failed: %s", e)
                continue
            if cancel and not lt.agent_task.done():
                logger.info("🛑 [LongTurn] %s cancel requested — cancelling the agent", lt.turn_id)
                lt.cancelled = True
                lt.agent_task.cancel()
                return

    async def _finish_long_turn(self, lt, response, context, response_channel, long_turns, *,
                                mode: Optional[SessionMode] = None, user_parts: Optional[list] = None,
                                owner_started_at: Optional[datetime] = None,
                                owner_run_started_at: Optional[datetime] = None):
        """Deliver a marked turn's outcome as a late answer and close its record (RFC §5.6).

        Every outcome also closes the question in the session (a late-answer pair), and the
        pair is written before delivery, so a failed post never loses the answer from history.
        A project owner turn's answer is stored as the normal path stores it instead
        (`_save_project_owner_turn`: the owner's words with the instant Smart stamped them with, the
        request frame, the folds and the cache keep-alive), so the next request's prefix matches
        this turn's (PROJECT_CHANNELS_RFC §5.3); `mode`, `user_parts` and `owner_started_at` are that
        path's inputs. A project owner turn that ends with no answer (cancelled, failed) stores his words as his own
        unanswered turn (`_save_unanswered_long_turn`), never only quoted in a late system note.
        """
        status = LongTurnStatus.FAILED
        project_owner_turn = mode is not None and mode.is_project and bool(lt.history_session_id)
        try:
            prefix = self._ui_string(context, UIMessage.LATE_ANSWER_PREFIX)
            origin = context.metadata.get("origin_message_id")
            link = await self._origin_link(response_channel, origin)
            if lt.cancelled:
                line = self._ui_string(context, UIMessage.LONG_TURN_CANCELLED)
                if project_owner_turn:
                    await self._save_unanswered_long_turn(
                        mode, [p.text for p in self._clean_user_parts(user_parts or []) if p.text], owner_started_at,
                        lt.turn_id, run_started_at=owner_run_started_at)
                else:
                    await self._close_long_turn_in_session(context, long_turns, link, line,
                                                           session_id=lt.history_session_id)
                await response_channel.send_late_answer(line, prefix, origin, link=link)
                status = LongTurnStatus.CANCELLED
                return
            if response.status != AgentStatus.SUCCESS:
                logger.warning("⚠️ [LongTurn] %s ended %s: %s", lt.turn_id,
                               response.status.value, response.error)
                line = self._ui_string(context, UIMessage.LONG_TURN_FAILED)
                if project_owner_turn:
                    await self._save_unanswered_long_turn(
                        mode, [p.text for p in self._clean_user_parts(user_parts or []) if p.text], owner_started_at,
                        lt.turn_id, run_started_at=owner_run_started_at)
                else:
                    await self._close_long_turn_in_session(context, long_turns, link, line,
                                                           session_id=lt.history_session_id)
                await response_channel.send_late_answer(line, prefix, origin, link=link)
                return

            payload = response.result
            if isinstance(payload, SmartResponse):
                text, structured, link_list = payload.text, payload.structured_data, payload.link_list or []
            else:
                text, structured, link_list = (str(payload) if payload is not None else ""), None, []
            text = self._append_unanchored_sources(text, link_list, context)
            history_text = text or (structured.fallback_text if structured else "")
            shown = text if text.strip() else (
                "" if structured else self._ui_string(context, UIMessage.EMPTY_MODEL_RESPONSE))

            # full_text starts from the sanitised text, as on the normal path — the raw text
            # must not reach history, where it is re-injected into later prompts.
            history_text, full_text = await self._prepare_history_texts(
                response, shown, history_text, structured, context,
                stored_activity=self._tool_activity(response) if project_owner_turn else "")
            if mode is not None and mode.is_project and lt.history_session_id:
                # The owner turn, stored as the normal path stores it: the inbox note heads its tool activity (Smart put
                # it there) and the items it showed are taken by its seq (`_save_project_owner_turn`).
                await self._save_project_owner_turn(
                    mode, context, response, self._clean_user_parts(user_parts or []), full_text,
                    owner_started_at, lt.turn_id, run_started_at=owner_run_started_at)
            else:
                await self._close_long_turn_in_session(
                    context, long_turns, link, history_text,
                    full_text=full_text, session_id=lt.history_session_id,
                )
            try:
                await response_channel.send_late_answer(
                    shown, prefix, origin, link_list=link_list or None, link=link)
            except Exception as e:
                logger.error("❌ [LongTurn] %s late answer delivery failed: %s", lt.turn_id, e,
                             exc_info=True)
                try:
                    await response_channel.send_late_answer(
                        self._ui_string(context, UIMessage.LONG_TURN_FAILED), prefix, origin,
                        link=link)
                except Exception as line_err:
                    logger.error("❌ [LongTurn] %s failure line not delivered either: %s",
                                 lt.turn_id, line_err)
                return
            # The answer is posted: a failing rich block or delivery item is logged, never a
            # failed line under a visible answer, and the turn still ends DONE.
            try:
                if structured:
                    await self._deliver_rich_content(structured, response_channel, None, context.user_id)
            except Exception as e:
                logger.error("❌ [LongTurn] %s rich content delivery failed after the answer: %s",
                             lt.turn_id, e, exc_info=True)
            for item in response.delivery_items:
                try:
                    await self._deliver_item(item, response_channel, None, user_id=context.user_id,
                                             owner_platform_id=self._owner_platform_id(context))
                except Exception as e:
                    logger.error("❌ [LongTurn] %s delivery item %s failed after the answer: %s",
                                 lt.turn_id, item.type, e, exc_info=True)
            status = LongTurnStatus.DONE
            logger.info("🏁 [LongTurn] %s late answer delivered", lt.turn_id)
        finally:
            # Always close the record, even when delivery raised — a record left `running`
            # would read as live until its heartbeat goes stale.
            try:
                await long_turns.finish(lt.turn_id, status)
            finally:
                # Idempotent; runs on every exit (cancel, a raising prefix lookup, finish itself).
                self._live_turns.discard(lt.turn_id)

    @staticmethod
    async def _origin_link(response_channel, origin: Optional[str]) -> Optional[str]:
        """The origin message's link, fetched once per late path. None where there is none."""
        try:
            return await response_channel.message_link(origin)
        except Exception as e:
            logger.warning("⚠️ [LongTurn] origin link lookup failed: %s", e)
            return None

    async def _user_timezone(self, user_id: str) -> str:
        """The user's `config.timezone`; "UTC" when the profile or the lookup is unavailable."""
        try:
            user = await self.agent_factory.user_repo.get_user(user_id)
            if user and user.config and user.config.timezone:
                return user.config.timezone
        except Exception as e:
            logger.warning("⚠️ [LongTurn] timezone lookup failed for %s: %s", user_id[:8], e)
        return "UTC"

    async def _close_long_turn_in_session(self, context, long_turns, link: Optional[str],
                                          model_text: str, *, full_text: Optional[str] = None,
                                          session_id: Optional[str] = None) -> Optional[ProjectTurn]:
        """Append the late-answer pair that closes a long turn's question in the session.

        Used for every outcome — answer, failure, cancel, lost — so history never ends on an
        open question. Best effort: a failed write is logged, the user still gets the post.
        A project owner turn's answer never comes here (`_finish_long_turn` stores it as the owner turn, with its
        inbox note and take). Returns the stored project turn of the pair (None for a chat session or a failed write).
        """
        asked_at = _local_hhmm(
            context.metadata.get("event_time") or time.time(),
            await self._user_timezone(context.user_id))
        try:
            return await long_turns.save_late_answer(
                session_id=session_id or context.session_id, owner_id=context.user_id,
                **({"turn_id": context.metadata.get("turn_id")} if session_id else {}),
                note_text=render_late_answer_note(context.text or "", asked_at, link),
                history_text=model_text,
                full_text=full_text if full_text is not None else model_text,
            )
        except Exception as e:
            logger.error("❌ [LongTurn] closing the turn in session %s failed: %s",
                         context.session_id, e, exc_info=True)
            return None

    @staticmethod
    def _tool_activity(response) -> str:
        """The run's tool calls and results as text, which a project owner turn is stored with; "" when it has none."""
        return (response.metadata or {}).get(TOOL_ACTIVITY_METADATA_KEY) or ""

    async def _prepare_history_texts(
        self, response, response_text: str, history_text: str, structured_data, context, *, stored_activity: str = "",
    ) -> tuple[str, str]:
        """(history_text, full_text) for the session pair.

        Shared by the normal and the late-answer path, so both persist the same shape.
        `response_text` is the delivered text; the returned full_text extends it with the
        `*_context` blocks, skill bodies and the rich_content block. `stored_activity` is the tool activity the
        turn is stored with (a project owner turn; "" for a chat session, which keeps none): a skill body, a
        web report or an attachment label it holds is not added again, since the history sends the activity and the
        full_text together.
        """
        # Resolve history_summary after Slack delivery (task was running concurrently)
        # SESSION_2026-02-18: Async postprocessing — summary generates while Slack delivers
        if response.metadata:
            summary_task = response.metadata.get("response_summary_task")
            if summary_task:
                try:
                    summary = await asyncio.wait_for(asyncio.shield(summary_task), timeout=10.0)
                    if summary:
                        history_text = summary
                        logger.debug("💾 [History] Async summary ready (%d chars)", len(history_text))
                    else:
                        logger.warning("💾 [History] Summary empty, using full text")
                except asyncio.TimeoutError:
                    logger.warning("💾 [History] Summary task timed out, using full text")
                except Exception as e:
                    logger.warning("💾 [History] Summary task failed: %s, using full text", e)
            elif "response_summary" in response.metadata:
                history_text = response.metadata["response_summary"] or response_text
                logger.debug("💾 [History] Using pre-computed summary")

        # Append *_context blocks to full_text for tiered history loading.
        # Any metadata key ending in "_context" is persisted — orchestrators control what they expose.
        for ctx_key, ctx_value in (response.metadata or {}).items():
            if ctx_key == SKILL_CONTEXT_KEY:
                continue  # raw block + stub, below
            # The drive's key renders as one readable line per file, the others as JSON (history_context_block).
            # What the turn's stored tool activity already says word for word is left out (context_missing_from).
            context_block = history_context_block(ctx_key, context_missing_from(stored_activity, ctx_key, ctx_value))
            if context_block:
                response_text = response_text + "\n\n" + context_block
                logger.info("💾 [History] %s appended to full_text: %d chars", ctx_key, len(context_block))

        # Skill bodies: raw block in full_text (json.dumps would escape the markdown), one
        # neutral stub per skill in the summary. Runs after the async summary has resolved,
        # so the summary cannot overwrite the stub. A body the turn's stored tool activity already holds is left out.
        skill_contexts = skill_contexts_missing_from(
            stored_activity, (response.metadata or {}).get(SKILL_CONTEXT_KEY) or [])
        if skill_contexts:
            response_text, history_text = fold_skill_contexts(response_text, history_text, skill_contexts)

        # Append rich_content to full_text so LLM sees delivered structured data in history.
        # Only in full_text (not history_text/summary) — subject to HISTORY_FULL_TURNS tiering.
        if structured_data:
            rich_block = json.dumps(
                {"rich_content": {"type": structured_data.content_type, "data": structured_data.data}},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            response_text = response_text + "\n\n" + rich_block
            logger.info(
                "💾 [History] rich_content appended to full_text: type=%s, %d chars",
                structured_data.content_type, len(rich_block)
            )

        return history_text, response_text

    def _clean_user_parts(self, message_parts: List[MessagePart]) -> List[MessagePart]:
        """The user's parts as they are persisted: the temp path of a GCS-backed file is stripped.

        Every upload part carries a "ref" (FileConversionService.process_attachment); a native
        binary also carries a temporary "path", deleted in handle_message's finally block. The
        adapter already processed it during the request, so history keeps the reference only.
        """
        clean_message_parts = []
        for part in message_parts:
            if part.file_data and "path" in part.file_data:
                clean_file_data = {k: v for k, v in part.file_data.items() if k != "path"}
                clean_message_parts.append(MessagePart(text=part.text, file_data=clean_file_data))
            else:
                clean_message_parts.append(part)
        return clean_message_parts

    async def _save_history_with_retry(
        self,
        session_store,
        session_id: str,
        user_parts: list,
        history_text: str,
        response_text: str,
        owner_id: str,
        max_attempts: int = 3,
    ) -> None:
        """Append conversation turn to history with retry for transient gRPC errors."""
        messages = [
            Message(role="user", parts=user_parts),
            Message(role="model", parts=[MessagePart(text=history_text, full_text=response_text)]),
        ]
        await retry_store_write(
            lambda: session_store.append_messages_batch(session_id, messages, owner_id=owner_id, raise_on_error=True),
            label="History save", max_attempts=max_attempts,
        )

    @staticmethod
    def _consolidate_outcome(run: Optional[ConsolidationRun]) -> str:
        """What `$consolidate` honestly achieved. It runs the oldest pending batch, which after a backlog is not
        this command's, so it reports batches and never "this command's messages were processed"."""
        queued = "the command's messages were queued for memory"
        if run is None:
            return f"{queued}; consolidation runs in the background."
        if run.deferred:
            if run.unattended:
                return (f"{queued}; another memory run is in progress and no background queue is running here, "
                        "so send $consolidate again later.")
            return f"{queued}; queued behind another memory run in progress, it continues in the background."
        if run.processed:
            outcome = f"{queued}; {run.processed} batch(es) consolidated now."
        elif not run.failed:
            outcome = f"{queued}; no batch was consolidated in this request."
        else:
            outcome = f"{queued}."
        if run.failed:
            outcome += " A batch failed and stays queued; it will be retried later."
        if run.has_more:
            outcome += (" More batches are waiting and no background queue is running here, so send $consolidate "
                        "again to continue." if run.unattended else " The rest continues in the background.")
        return outcome

    async def handle_command(
        self,
        command: str,
        context: MessageContext,
        response_channel: ResponseChannel
    ) -> None:
        # SESSION 2026-02-08: Wrap all command handling in RequestContext for consistency
        from ..domain.request_context import RequestContext
        
        async with RequestContext(user_id=context.user_id, account_id=context.account_id):
            if is_code_command(command):
                # First: a code is never logged and never reaches the unknown-command reply, which echoes it.
                await self._handle_pin_code(command, context, response_channel)

            elif command == "admin_cache_reset":
                logger.info(f"🔥 ADMIN: Cache reset command received from user {context.user_id[:8]}")
                
                # ARCHITECTURE FIX: Use facade instead of reaching into factory internals.
                # Was: self.agent_factory.assembly_service.invalidate_cache() (Law of Demeter violation)
                try:
                    self.agent_factory.invalidate_prompt_cache()
                    self.agent_factory.invalidate_user_cache(context.user_id)
                    await response_channel.send_message(
                        "✅ **Cache reset complete**\n\n"
                        "• Prompt assembly cache cleared (all users in this process)\n"
                        "• User profile cache cleared (your UserBotConfig will reload from Firestore)\n\n"
                        "_Next request will re-read your config and rebuild prompts._",
                        thread_id=context.thread_id
                    )
                    logger.info(f"✅ ADMIN: Cache reset successful (user {context.user_id[:8]})")
                except Exception as e:
                    logger.error(f"❌ ADMIN: Cache reset failed: {e}")
                    await response_channel.send_message(
                        f"❌ **Cache reset failed:** `{str(e)}`",
                        thread_id=context.thread_id
                    )
                    
            elif command == "consolidate":
                logger.info(f"⚡ Manual consolidation trigger for user {context.user_id}")
                
                if not self.consolidation_queue:
                    await response_channel.send_message("❌ Consolidation queue is not initialized.", thread_id=context.thread_id)
                    return

                # Ensure agents are ready
                await self.agent_factory.ensure_agents_for_user(context.user_id)
                session_store = self.agent_factory.get_session_store()
                
                # Load current session
                session = await session_store.load_session(context.session_id)
                if not session or not session.messages:
                    await response_channel.send_message("ℹ️ No messages in current session to consolidate.", thread_id=context.thread_id)
                    return

                config = await self._get_consolidation_config(context.user_id)
                
                # For manual trigger, we extract messages manually since we want immediate consolidation
                old_messages = session.extract_oldest_messages(count=config.batch_size)
                if not old_messages:
                     await response_channel.send_message("ℹ️ Not enough messages to consolidate.", thread_id=context.thread_id)
                     return

                # Serialize for consolidation.
                # Model: summary (p.text), not full_text (verbose + web_search_context).
                # User: consolidation_text (explicit save) or user text.
                serialized = []
                for msg in old_messages:
                    if msg.role == "model":
                        parts = [{"text": p.text} for p in msg.parts if p.text]
                    else:
                        parts = [{"text": p.consolidation_text or p.text} for p in msg.parts if p.consolidation_text or p.text]
                    serialized.append({
                        "role": msg.role,
                        "parts": parts,
                        "created_at": msg.created_at,
                    })

                from src.domain.consolidation import ConsolidationBatch, handoff_key
                batch = ConsolidationBatch(
                    batch_id=f"batch_{handoff_key(session.session_id, old_messages)}",
                    user_id=session.user_id,
                    session_id=session.session_id,
                    messages=serialized
                )
                
                # Immediate ack — the consolidation runs synchronously below (awaited,
                # minutes on Cloud Run). Without this the user only sees the generic
                # THINKING status, indistinguishable from a normal request.
                await response_channel.send_message(
                    self._ui_string(context, UIMessage.CONSOLIDATION_STARTED),
                    thread_id=context.thread_id,
                )
                await response_channel.send_status(StatusType.THINKING, thread_id=context.thread_id)

                # Enqueue first, then cut exactly these messages from the stored session: a pair appended since the
                # load is kept (P15-S3), and a repeat after a failed cut replaces the same batch id.
                await self.consolidation_queue.enqueue_batch(batch)
                if not await session_store.remove_head(session.session_id, old_messages):
                    logger.warning(f"⚠️ [$consolidate] the batch was no longer at the head of {session.session_id[:16]}")
                
                # Process — await keeps HTTP request alive → full CPU on Cloud Run
                try:
                    run = await self._overflow_callback(user_id=context.user_id) if self._overflow_callback else None
                except Exception as exc:
                    logger.error(f"[Librarian] $consolidate failed for user {context.user_id[:8]}: {exc}", exc_info=True)
                    await response_channel.send_message(
                        "❌ Memory consolidation stopped with an error. The command's messages are queued; "
                        "a later run picks up whatever is left.",
                        thread_id=context.thread_id,
                    )
                    return
                outcome = self._consolidate_outcome(run)

                if self._notification_service:
                    # $consolidate is synchronous — deliver back to the channel it was
                    # initiated from (both override args required), NOT the background
                    # primary/last-active fallback that notify() uses by default.
                    await self._notification_service.notify(
                        kind=NotificationKind.INTERACTIVE,
                        user_id=context.user_id,
                        account_id=context.account_id,
                        system_alert=f"Consolidation of conversation history: {outcome}",
                        channel_id_override=context.metadata.get("channel"),
                        platform_override=context.metadata.get("platform"),
                    )
                else:
                    await response_channel.send_message(
                        f"✅ Consolidation: {outcome}",
                        thread_id=context.thread_id
                    )
            elif command.startswith("agent"):
                await self._handle_agent_command(command, context, response_channel)

            elif command.startswith("skill"):
                await self._handle_skill_command(command, context, response_channel)

            elif command.startswith("memory"):
                await self._handle_memory_command(command, context, response_channel)

            elif command.split()[:1] == ["drive-notes"]:
                await self._handle_drive_notes_command(command, context, response_channel)

            elif command == "primary":
                await self._handle_primary_command(context, response_channel)

            elif command.split()[:1] == ["task"]:
                await self._handle_task_command(command, context, response_channel)

            elif command.split()[:1] == ["geo"]:
                await self._handle_geo_command(context, response_channel)

            elif command.split()[:1] == ["devices"]:
                await self._handle_devices_command(command, context, response_channel)

            elif command.split()[:1] == ["pin"]:
                await self._handle_pin_command(command, context, response_channel)

            elif command.split()[:1] == ["project"]:
                await self._handle_project_command(command, context, response_channel)

            elif command.split()[:1] == ["inbox"]:
                await self._handle_inbox_command(command, context, response_channel)

            elif command in ("new", "reset") and await self._request_project_fold(context, response_channel):
                pass    # the owner's project channel: the session is folded instead (PROJECT_CHANNELS_RFC §5.5)

            elif command in ("new", "reset"):
                # Topic marker — acknowledged by bot. SlackChannelHistorySource
                # uses these as history boundaries (fetch stops at marker), but only
                # in a Slack channel bound to an agent.
                ack = (
                    UIMessage.NEW_TOPIC_ACK
                    if await self._new_topic_takes_effect(context)
                    else UIMessage.NEW_TOPIC_NO_EFFECT
                )
                await response_channel.send_message(
                    self._ui_string(context, ack),
                    thread_id=context.thread_id,
                )

            elif command == "help":
                # The reference is longer than a chat message survives (adapters truncate), so it goes as a file.
                help_text = self._ui_string(context, UIMessage.COMMANDS_HELP)
                try:
                    await response_channel.send_file(
                        content=help_text.encode("utf-8"),
                        filename="commands.md",
                        title=self._ui_string(context, UIMessage.COMMANDS_HELP_TITLE),
                        thread_id=context.thread_id,
                    )
                except Exception as e:
                    logger.error("⚠️ [ConversationHandler] $help send_file failed: %s", e, exc_info=True)
                    await response_channel.send_message(help_text, thread_id=context.thread_id)

            elif command == "guide":
                # The guide is far longer than a chat message survives, so it goes as a file; the last line links its page.
                guide = guide_for(context.language)
                guide_text = render_markdown(guide, page_url=self._guide_page_url(context))
                try:
                    await response_channel.send_file(
                        content=guide_text.encode("utf-8"),
                        filename="guide.md",
                        title=guide.title,
                        thread_id=context.thread_id,
                    )
                except Exception as e:
                    logger.error("⚠️ [ConversationHandler] $guide send_file failed: %s", e, exc_info=True)
                    await response_channel.send_message(guide_text, thread_id=context.thread_id)

            else:
                # A command that is mostly digits may be a mistyped PIN (`$1234.`, `$12 34`): never echoed.
                shown = command if sum(c.isdigit() for c in command) * 2 <= len(command) else "…"
                await response_channel.send_message(
                    self._ui_string(context, UIMessage.UNKNOWN_COMMAND, command=shown),
                    thread_id=context.thread_id
                )

    def _guide_page_url(self, context: MessageContext) -> Optional[str]:
        """The guide's web page in the user's language, or None when no page is wired."""
        if not self._guide_page_base:
            return None
        return f"{self._guide_page_base}?lang={context.language}"

    async def _handle_inbox_command(self, command: str, context: MessageContext,
                                    response_channel: ResponseChannel) -> None:
        """`$inbox` (VOICE_NOTES_RFC §9.7): the picker of the kinds with pending items; `$inbox status`: counts and the next
        run. Handled before any LLM call, and every line is written by code (it holds no outside text). Refused in a
        channel bound to an agent or a project: the picker only ever appears in the main chat, where the wake-up turn runs."""
        send = response_channel.send_message
        if self._owner_inbox is None:
            await send(self._ui_string(context, UIMessage.OWNER_INBOX_UNAVAILABLE), thread_id=context.thread_id)
            return
        channel_id = context.metadata.get("channel") or getattr(response_channel, "channel_id", None)
        if self._channel_binding and channel_id:
            try:
                bound = await self._binding_for_turn(channel_id) is not None
            except Exception:
                logger.error("❌ [ConversationHandler] channel binding lookup failed for $inbox; refused", exc_info=True)
                bound = True
            if bound:
                await send(self._ui_string(context, UIMessage.OWNER_INBOX_BOUND_CHANNEL), thread_id=context.thread_id)
                return
        words = command.split()[1:]
        try:
            if not words:
                line = await self._owner_inbox.picker(context.user_id, context.account_id,
                                                      getattr(response_channel, "platform", ""), str(channel_id))
            elif words == ["status"]:
                line = await self._owner_inbox.status(context.user_id, context.account_id)
            else:
                line = self._ui_string(context, UIMessage.OWNER_INBOX_USAGE)
        except Exception as e:
            logger.error("❌ [ConversationHandler] $inbox failed for user %s: %s", context.user_id[:8],
                         type(e).__name__, exc_info=True)
            line = self._ui_string(context, UIMessage.OWNER_INBOX_UNAVAILABLE)
        if line is not None:
            await send(line, thread_id=context.thread_id)

    async def _handle_project_command(self, command: str, context: MessageContext,
                                      response_channel: ResponseChannel) -> None:
        """`$project` (PROJECT_CHANNELS_RFC §5.6): parse, check the platform, hand the parsed command to the service,
        render its reply lines as one message. Every form but `list` and the reserved words needs a Slack channel;
        `help` answers in any chat, with no channel check at all."""
        reply = await self._project_reply(command, context)
        text = reply.render(lambda message, fields: self._ui_string(context, message, **fields))
        await response_channel.send_message(text, thread_id=context.thread_id)

    async def _project_reply(self, command: str, context: MessageContext) -> ProjectReply:
        if self._project_commands is None:
            return ProjectReply.of(UIMessage.PROJECT_UNAVAILABLE)
        try:
            parsed: Optional[ProjectCommand] = parse_project_command(command)
            refusal: Optional[ProjectCommandError] = None
        except ProjectCommandError as e:
            parsed, refusal = None, e
        if parsed is not None and parsed.kind is ProjectCommandKind.HELP:
            return self._project_help(context, self._project_commands.usage_fields())
        channel_id = context.metadata.get("channel")
        if not channel_id:
            return ProjectReply.of(UIMessage.PROJECT_CHECK_FAILED)
        if parsed is None:
            if refusal is not None and refusal.reason == "slug":
                return ProjectReply.of(UIMessage.PROJECT_SLUG_INVALID, slug=refusal.value)
            return ProjectReply.of(UIMessage.PROJECT_USAGE, **self._project_commands.usage_fields())
        if parsed.kind is ProjectCommandKind.SAVE:
            return await self._project_save(parsed.code or "", context)
        platform = context.metadata.get("platform", "")
        if parsed.kind not in (ProjectCommandKind.LIST, ProjectCommandKind.NOT_YET) and (
                platform != "slack" or self._channel_binding is None):
            return ProjectReply.of(UIMessage.PROJECT_SLACK_ONLY)
        try:
            return await self._project_commands.run(context.user_id, platform, channel_id,
                                                    context.metadata.get("channel_type", ""), parsed)
        except Exception:
            logger.error("[ProjectCommand] %s by %s failed", parsed.kind.value, context.user_id[:8], exc_info=True)
            return ProjectReply.of(UIMessage.PROJECT_FAILED)

    def _project_help(self, context: MessageContext, usage_fields: dict[str, str]) -> ProjectReply:
        """`$project help`: the command list, then the guide's projects section, linked on its page in the user's
        language when a page is wired (the page scrolls to the section's anchor), else named as part of `$guide`."""
        reply = ProjectReply.of(UIMessage.PROJECT_USAGE, **usage_fields)
        page = self._guide_page_url(context)
        if page:
            return reply.then(UIMessage.PROJECT_HELP_GUIDE, url=f"{page}#{PROJECTS_SECTION_ID}")
        return reply.then(UIMessage.PROJECT_HELP_GUIDE_FILE)

    async def _project_save(self, code: str, context: MessageContext) -> ProjectReply:
        """`$project save CODE`: the owner's save of a project draft of any kind, from any chat of the owner's (the
        code is the owner's own: another user's never matches). The answer is the Save button's own."""
        if self._project_drafts is None:
            return ProjectReply.of(UIMessage.PROJECT_UNAVAILABLE)
        try:
            result = await self._project_drafts.save(context.user_id, code)
        except ProjectDraftRefused as e:
            logger.info("[ProjectDraft] $project save by %s refused: %s", context.user_id[:8], e.reason.value)
            return refusal_answer(e)
        except Exception:
            logger.error("[ProjectDraft] $project save by %s failed", context.user_id[:8], exc_info=True)
            return refusal_reply(SaveRefusal.UNAVAILABLE, None)
        return saved_answer(result)

    async def _request_project_fold(self, context: MessageContext, response_channel: ResponseChannel) -> bool:
        """`$new`/`$reset` by the owner in a project's workroom: the fold is enqueued now (trigger `new`) and
        acknowledged; True. Any other channel or sender: False (the topic marker path)."""
        if self._project_folds is None:
            return False
        project = await self._project_history_id(context)
        if project is None:
            return False
        slug = project[1]
        await self._clear_turn_note(context.user_id, slug)     # only the owner's `$new` clears it, never a fold
        await self._project_folds.request(context.user_id, slug, FoldTrigger.NEW)
        await response_channel.send_message(
            self._ui_string(context, UIMessage.PROJECT_FOLD_REQUESTED, slug=slug), thread_id=context.thread_id)
        return True

    async def _clear_turn_note(self, user_id: str, slug: str) -> None:
        """The project's turn note goes with the owner's `$new`, before its fold is queued. A failed write is logged:
        the note stays and the fold goes on (the next reply's note replaces it)."""
        if self._projects is None:
            return
        try:
            await self._projects.clear_turn_note(user_id, slug)
        except Exception:
            logger.error("[ProjectTurn] turn note not cleared for %s", slug, exc_info=True)

    async def _new_topic_takes_effect(self, context: MessageContext) -> bool:
        """True only where a `$new`/`$reset` marker bounds history: a Slack channel bound to a non-companion agent."""
        if context.metadata.get("platform") != "slack" or not self._channel_binding:
            return False
        channel_id = context.metadata.get("channel")
        if not channel_id:
            return False
        try:
            binding = await self._binding_for_turn(channel_id)
        except Exception:
            logger.error("Channel binding lookup failed for $new", exc_info=True)
            return False
        return bool(binding) and not getattr(binding, "is_project", False)

    async def handle_geo_mark(
        self,
        fix: GeoFix,
        context: MessageContext,
        response_channel: ResponseChannel,
    ) -> None:
        """A platform-native share (a Telegram pin): locate and record the mark on the context's session and channel.
        No text, no turn; the owner's follow-up is an ordinary turn that sees the pair in history."""
        from ..domain.request_context import RequestContext

        async with RequestContext(user_id=context.user_id, account_id=context.account_id):
            geo_marks = await self._geo_marks_for(context, response_channel)
            if geo_marks is None:
                return
            mark = await geo_marks.locate(fix)
            try:
                await geo_marks.record(mark, user_id=context.user_id, session_id=context.session_id,
                                       channel=response_channel, language=context.language)
            except Exception as e:
                logger.error("❌ [ConversationHandler] geo mark not saved for user %s: %s",
                             context.user_id[:8], type(e).__name__)
                await response_channel.send_message(
                    self._ui_string(context, UIMessage.GEO_NOT_SAVED), thread_id=context.thread_id)

    # ------------------------------------------------------------------
    # Geo marks (GEO_MARKS_RFC §4.5)
    # ------------------------------------------------------------------

    async def _geo_marks_for(
        self, context: MessageContext, response_channel: ResponseChannel,
    ) -> Optional["GeoMarkService"]:
        """The service, when a mark may be taken here. Marks live in the default session only: without the service, or
        in a bound channel, a line says why and None is returned."""
        if self._geo_marks is None:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.GEO_UNAVAILABLE), thread_id=context.thread_id)
            return None
        channel_id = context.metadata.get("channel")
        if self._channel_binding and channel_id and await self._binding_for_turn(channel_id):
            await response_channel.send_message(
                self._ui_string(context, UIMessage.GEO_BOUND_CHANNEL), thread_id=context.thread_id)
            return None
        return self._geo_marks

    async def _handle_geo_command(self, context: MessageContext, response_channel: ResponseChannel) -> None:
        """`$geo [text]` on Slack: a one-time link to the location page; the text after `$geo` (original case) is the
        question the mark will carry. On Telegram the native location pin is the way."""
        geo_marks = await self._geo_marks_for(context, response_channel)
        if geo_marks is None:
            return
        if context.metadata.get("platform") == "telegram":
            await response_channel.send_message(
                self._ui_string(context, UIMessage.GEO_USE_TELEGRAM_PIN), thread_id=context.thread_id)
            return
        if context.metadata.get("channel_type") != "im":
            # A shared channel's member could post forged coordinates first and the owner's address would be public.
            await response_channel.send_message(
                self._ui_string(context, UIMessage.GEO_DM_ONLY), thread_id=context.thread_id)
            return
        body = unwrapped(context.text).lstrip("$").lstrip()
        owner_text = body[len("geo"):].strip()      # the command matched `geo` as its first word
        try:
            url = await geo_marks.issue_link(GeoLinkBinding(
                user_id=context.user_id, account_id=context.account_id, platform="slack",
                channel_id=context.metadata["channel"], session_id=context.session_id,
                platform_user_id=context.metadata["slack_user_id"], language=context.language, text=owner_text))
        except Exception as e:
            logger.error("❌ [ConversationHandler] geo link not issued for user %s: %s",
                         context.user_id[:8], type(e).__name__, exc_info=True)
            await response_channel.send_message(
                self._ui_string(context, UIMessage.GEO_UNAVAILABLE), thread_id=context.thread_id)
            return
        await response_channel.send_message(
            self._ui_string(context, UIMessage.GEO_LINK_LINE, minutes=LINK_TTL_S // 60), thread_id=context.thread_id)
        await response_channel.send_document_link(
            url, self._ui_string(context, UIMessage.GEO_LINK_LABEL), thread_id=context.thread_id)

    # ------------------------------------------------------------------
    # Device sessions (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6)
    # ------------------------------------------------------------------

    async def _handle_devices_command(
        self, command: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """`$devices` lists the Cabinet sessions of the owner; `$devices off` is the kill switch (`revoke_all`) and its
        reply carries the count and the lost-phone checklist. Handled before any LLM call. The list is `devices_list_text`:
        plain lines built from fixed vocabularies, never the stored label's text."""
        send = response_channel.send_message
        if self._device_sessions is None:
            await send(self._ui_string(context, UIMessage.DEVICES_UNAVAILABLE), thread_id=context.thread_id)
            return
        sub = command.split()[1:]
        try:
            if sub == []:
                sessions = await self._device_sessions.list_for_user(context.user_id)
                text = devices_list_text(sessions, datetime.now(timezone.utc),
                                         lambda message, **fmt: self._ui_string(context, message, **fmt))
            elif sub == ["off"]:
                count = await self._device_sessions.revoke_all(context.user_id, SessionRevokeReason.KILL_SWITCH)
                logger.warning("⛔ [ConversationHandler] $devices off for user %s: %d session(s) revoked",
                               context.user_id[:8], count)
                text = "\n\n".join([self._ui_string(context, UIMessage.DEVICES_OFF_DONE, count=count),
                                     self._ui_string(context, UIMessage.DEVICES_CHECKLIST)])
            else:
                text = self._ui_string(context, UIMessage.DEVICES_USAGE)
        except Exception as e:
            logger.error("❌ [ConversationHandler] devices command %r failed for user %s: %s",
                         command, context.user_id[:8], e, exc_info=True)
            text = self._ui_string(context, UIMessage.DEVICES_UNAVAILABLE)
        await send(text, thread_id=context.thread_id)

    # ------------------------------------------------------------------
    # The facts PIN in chat (CABINET_DEVICE_SESSIONS_RFC §7.9, §7.7)
    # ------------------------------------------------------------------

    async def _handle_pin_code(self, code: str, context: MessageContext, response_channel: ResponseChannel) -> None:
        """`$<digits>`: one attempt with `code` from chat (`FactsPinService.check`, surface chat). The duress code locks
        the account and the reply is the lock notice; the real PIN clears the counter and the reply says to change it;
        another code counts as wrong ("Wrong code (n left)"; the fifth in a row locks); a user without a PIN gets the
        fixed no-PIN line and nothing is counted (`facts_pin_chat.reply_for`). The code is never logged and never
        echoed: the log lines carry the outcome, or the error's type, only."""
        send = response_channel.send_message
        if self._facts_pin is None:
            await send(self._ui_string(context, UIMessage.FACTS_PIN_CHAT_UNAVAILABLE), thread_id=context.thread_id)
            return
        try:
            outcome = await self._facts_pin.check(context.user_id, context.account_id, code, PinSurface.CHAT)
        except Exception as e:
            logger.error("❌ [ConversationHandler] $<code> check failed for user %s: %s",
                         context.user_id[:8], type(e).__name__)
            await send(self._ui_string(context, UIMessage.FACTS_PIN_CHAT_UNAVAILABLE), thread_id=context.thread_id)
            return
        logger.info("🔢 [ConversationHandler] $<code> for user %s: %s", context.user_id[:8], outcome.verdict.value)
        message, fields = reply_for(outcome)
        await send(self._ui_string(context, message, **fields), thread_id=context.thread_id)

    async def _handle_pin_command(self, command: str, context: MessageContext,
                                  response_channel: ResponseChannel) -> None:
        """`$pin cancel` ends a pending facts PIN reset ("Not you?" in the reset notice); any other `$pin` gets the
        usage line."""
        send = response_channel.send_message
        if command.split()[1:] != ["cancel"]:
            await send(self._ui_string(context, UIMessage.FACTS_PIN_USAGE), thread_id=context.thread_id)
            return
        if self._facts_pin is None:
            await send(self._ui_string(context, UIMessage.FACTS_PIN_CHAT_UNAVAILABLE), thread_id=context.thread_id)
            return
        try:
            cancelled = await self._facts_pin.cancel_reset(context.user_id)
        except Exception as e:
            logger.error("❌ [ConversationHandler] $pin cancel failed for user %s: %s",
                         context.user_id[:8], type(e).__name__, exc_info=True)
            await send(self._ui_string(context, UIMessage.FACTS_PIN_CHAT_UNAVAILABLE), thread_id=context.thread_id)
            return
        logger.warning("⛔ [ConversationHandler] $pin cancel for user %s: %s", context.user_id[:8],
                       "reset cancelled" if cancelled else "no reset pending")
        message = UIMessage.FACTS_PIN_RESET_CANCELLED if cancelled else UIMessage.FACTS_PIN_NO_RESET_PENDING
        await send(self._ui_string(context, message), thread_id=context.thread_id)

    # ------------------------------------------------------------------
    # Channel Binding commands
    # ------------------------------------------------------------------

    async def _handle_agent_command(
        self, command: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """Handle $agent <type>, $agent off, $agent (status)."""
        if not self._channel_binding:
            await response_channel.send_message(
                "Channel binding is not configured.", thread_id=context.thread_id,
            )
            return

        channel_id = context.metadata.get("channel")
        if not channel_id:
            await response_channel.send_message(
                "Cannot determine channel ID.", thread_id=context.thread_id,
            )
            return

        parts = command.split(maxsplit=1)
        arg = parts[1].strip() if len(parts) > 1 else ""

        registry = self.coordinator._registry

        if arg != "list" and arg and await self._is_project_channel(channel_id):
            # A project channel's binding is changed only by the project command, by anyone, the owner included.
            await response_channel.send_message(
                self._ui_string(context, UIMessage.PROJECT_CHANNEL_BINDING_LOCKED), thread_id=context.thread_id)
            return

        if not arg:
            # $agent — show current binding status
            binding = await self._binding_for_turn(channel_id)
            if binding:
                await response_channel.send_message(
                    f"This channel is bound to `{binding.agent_type}` (intent: `{binding.intent}`).\n"
                    f"Use `$agent off` to unbind.",
                    thread_id=context.thread_id,
                )
            else:
                await response_channel.send_message(
                    "This channel is not bound.\n"
                    "Use `$agent list` to see available agents.",
                    thread_id=context.thread_id,
                )
            return

        if arg == "list":
            # $agent list — show all bindable agents (internal flag is LLM visibility, not binding)
            if registry is None:
                await response_channel.send_message(
                    "Agent registry not available.", thread_id=context.thread_id,
                )
                return
            available = sorted(
                d.agent_type for d in registry.list_agents()
                if d.capabilities
            )
            if available:
                lines = [f"  `{a}`" for a in available]
                await response_channel.send_message(
                    "Available agents:\n" + "\n".join(lines),
                    thread_id=context.thread_id,
                )
            else:
                await response_channel.send_message(
                    "No agents available for binding.",
                    thread_id=context.thread_id,
                )
            return

        if arg and arg != "list" and not await self._may_change_binding(channel_id, context, response_channel):
            return

        if arg == "off":
            if not await self._channel_binding.unbind_if(channel_id, kind=BINDING_KIND_AGENT):
                now = await self._channel_binding.get_fresh(channel_id)
                if now is not None and now.is_project:
                    await response_channel.send_message(
                        self._ui_string(context, UIMessage.PROJECT_CHANNEL_BINDING_LOCKED), thread_id=context.thread_id)
                    return
            await response_channel.send_message(
                "Channel unbound. Normal routing restored.", thread_id=context.thread_id,
            )
            return

        # $agent <agent_type> — bind channel
        agent_type = arg
        if registry is None:
            await response_channel.send_message(
                "Agent registry not available.", thread_id=context.thread_id,
            )
            return

        # Find descriptor by agent_type (any agent with capabilities is bindable)
        descriptor = None
        for desc in registry.list_agents():
            if desc.agent_type == agent_type and desc.capabilities:
                descriptor = desc
                break

        if descriptor is None:
            available = sorted(
                d.agent_type for d in registry.list_agents()
                if d.capabilities
            )
            await response_channel.send_message(
                f"Unknown or internal agent type: `{agent_type}`.\n"
                f"Available: {', '.join(f'`{a}`' for a in available)}",
                thread_id=context.thread_id,
            )
            return

        # Use the first capability intent as primary
        intent = next(iter(descriptor.capabilities), None)
        if intent is None:
            await response_channel.send_message(
                f"Agent `{agent_type}` has no capabilities.", thread_id=context.thread_id,
            )
            return

        if not await self.coordinator.is_intent_available(intent, context.user_id):
            # Nothing is saved: a channel keeps whatever binding (or none) it had.
            await response_channel.send_message(
                self._ui_string(context, UIMessage.AGENT_BIND_REFUSED), thread_id=context.thread_id,
            )
            return

        binding = ChannelBinding(
            channel_id=channel_id,
            agent_type=agent_type,
            intent=intent,
            created_by=context.user_id,
        )
        if not await self._channel_binding.bind_if_absent(binding, replaceable_kind=BINDING_KIND_AGENT):
            await response_channel.send_message(
                self._ui_string(context, UIMessage.PROJECT_CHANNEL_BINDING_LOCKED), thread_id=context.thread_id)
            return
        await response_channel.send_message(
            f"Channel bound to `{agent_type}` (intent: `{intent}`). "
            f"All messages will go directly to this agent.\n"
            f"Use `$agent off` to unbind.",
            thread_id=context.thread_id,
        )

    async def _may_change_binding(
        self, channel_id: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> bool:
        """Whether this sender may unbind or rebind the channel's agent; a refusal is sent here. Only the user who
        bound it may (`created_by`); a binding with no binder recorded may be changed by the account's owner. A free
        channel, or a project binding (refused by its own rule), passes. A failed read refuses: nothing changes."""
        try:
            binding = await self._binding_for_turn(channel_id)
            if binding is None or binding.is_project or (binding.created_by and binding.created_by == context.user_id):
                return True
            if binding.created_by:
                binder = await self.agent_factory.user_repo.get_user(binding.created_by)
                name = plain_label(getattr(binder, "display_name", "") or "", "")
                message = (UIMessage.AGENT_BINDING_BINDER_ONLY, {"name": name}) if name else (
                    UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED, {})
            elif await self._is_account_owner(context):
                return True
            else:
                message = (UIMessage.AGENT_BINDING_OWNER_ONLY, {})
        except Exception:
            logger.error("Channel binding permission check failed; the binding is left as it is", exc_info=True)
            message = (UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED, {})
        await response_channel.send_message(
            self._ui_string(context, message[0], **message[1]), thread_id=context.thread_id)
        return False

    async def _is_account_owner(self, context: MessageContext) -> bool:
        """True when the sender holds the owner role in the account's IAM policy; no account service, or no account,
        is False."""
        if self._accounts is None:
            return False
        account = await self._accounts.get_account(context.account_id)
        return account is not None and context.user_id in account.owner_user_ids()

    # ------------------------------------------------------------------
    # Skill commands
    # ------------------------------------------------------------------

    async def _handle_skill_command(
        self, command: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """Handle `$skill save CODE` / `$skill list` / `$skill delete NAME` / `$skill NAME` (any other single
        word reads that skill as files; bare `$skill` and a word followed by more words print usage).

        Every branch past the "no service" check runs under one broad try/except: the
        typed domain exceptions (`SkillDraftNotFound`, `SkillRejected`,
        `SkillNameReserved`, `SkillCapExceeded`) are caught close to their call site and
        turned into a specific reply, but `SkillService`/`SkillRepository` calls can also
        raise plain, untyped errors (e.g. a Firestore failure) — those must never escape
        this method, so the outer catch-all logs them and replies `SKILL_UNAVAILABLE`.
        """
        if not self._skill_service:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_UNAVAILABLE), thread_id=context.thread_id,
            )
            return

        parts = command.split()
        sub = parts[1] if len(parts) > 1 else None

        try:
            if sub is not None and sub not in ("save", "list", "delete"):
                if len(parts) != 2:
                    await response_channel.send_message(
                        self._ui_string(context, UIMessage.SKILL_USAGE), thread_id=context.thread_id,
                    )
                    return
                await self._handle_skill_read(sub.lower(), context, response_channel)
                return
            if sub is None:
                await response_channel.send_message(
                    self._ui_string(context, UIMessage.SKILL_USAGE), thread_id=context.thread_id,
                )
                return

            if sub == "save":
                if len(parts) != 3:
                    await response_channel.send_message(
                        self._ui_string(context, UIMessage.SKILL_USAGE), thread_id=context.thread_id,
                    )
                    return
                await self._confirm_command(SKILL_SAVE, parts[2], UIMessage.SKILL_UNAVAILABLE, context,
                                            response_channel)

            elif sub == "list":
                if len(parts) != 2:
                    await response_channel.send_message(
                        self._ui_string(context, UIMessage.SKILL_USAGE), thread_id=context.thread_id,
                    )
                    return
                await self._handle_skill_list(context, response_channel)

            else:  # delete
                if len(parts) != 3:
                    await response_channel.send_message(
                        self._ui_string(context, UIMessage.SKILL_USAGE), thread_id=context.thread_id,
                    )
                    return
                await self._handle_skill_delete(parts[2], context, response_channel)

        except Exception as e:
            logger.error(
                "❌ [ConversationHandler] Unexpected error handling skill command %r for user %s: %s",
                command, context.user_id[:8], e, exc_info=True,
            )
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_UNAVAILABLE), thread_id=context.thread_id,
            )

    # ------------------------------------------------------------------
    # Memory commands (MEMORY_FACT_CONFIRMATION_RFC)
    # ------------------------------------------------------------------

    async def _handle_memory_command(
        self, command: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """Handle `$memory save CODE`; anything else prints usage. The confirmation is the registry's
        (`MemorySaveConfirmation`), the one the Slack confirm button runs too."""
        if not self._memory_facts:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.MEMORY_UNAVAILABLE), thread_id=context.thread_id,
            )
            return

        parts = command.split()
        if len(parts) != 3 or parts[1] != "save":
            await response_channel.send_message(
                self._ui_string(context, UIMessage.MEMORY_USAGE), thread_id=context.thread_id,
            )
            return
        code = parts[2]
        if not _MEMORY_CODE.fullmatch(code):
            await response_channel.send_message(
                self._ui_string(context, UIMessage.MEMORY_DRAFT_NOT_FOUND, code=code),
                thread_id=context.thread_id,
            )
            return

        await self._confirm_command(MEMORY_SAVE, code, UIMessage.MEMORY_UNAVAILABLE, context, response_channel)

    # ------------------------------------------------------------------
    # External task commands (EXTERNAL_TASK_QUEUE_RFC §5.3)
    # ------------------------------------------------------------------

    async def _handle_task_command(
        self, command: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """Handle `$task send CODE`: the owner's confirmation of a held task, the only way a task shaped by outside
        content leaves the system. The service checks the flag and the lock again, so a stale cached profile gains
        nothing here. A wrong, expired or already used code gets one neutral line; anything else prints usage."""
        if not self._external_tasks:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.EXTERNAL_TASK_UNAVAILABLE), thread_id=context.thread_id,
            )
            return

        parts = command.split()
        if len(parts) != 3 or parts[1] != "send":
            await response_channel.send_message(
                self._ui_string(context, UIMessage.EXTERNAL_TASK_USAGE), thread_id=context.thread_id,
            )
            return

        try:
            sent = await self._external_tasks.confirm(context.user_id, parts[2])
        except ExternalTaskRefused as e:
            logger.info("ℹ️ [ConversationHandler] Task send refused for user %s: %s", context.user_id[:8],
                        e.reason.value)
            await response_channel.send_message(
                self._ui_string(context, send_refusal_reply(e.reason)), thread_id=context.thread_id,
            )
            return
        except Exception as e:
            logger.error("❌ [ConversationHandler] Task send failed for user %s: %s", context.user_id[:8], e,
                         exc_info=True)
            await response_channel.send_message(
                self._ui_string(context, UIMessage.EXTERNAL_TASK_UNAVAILABLE), thread_id=context.thread_id,
            )
            return

        await response_channel.send_literal(
            self._ui_string(context, UIMessage.EXTERNAL_TASK_SENT, title=sent.title, worker=sent.label),
            context.thread_id,
        )

    # ------------------------------------------------------------------
    # Drive-notes commands (DRIVE_FILE_NOTES_RFC §4.8, D13)
    # ------------------------------------------------------------------

    async def _handle_drive_notes_command(
        self, command: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """`$drive-notes erase-all` answers with the count of the owner's notes and, as its own message, the confirming
        command `$drive-notes erase-all <code>` (part A's `render_drive_note_erase`, as the tool's per-note request);
        nothing is erased. Pasting `$drive-notes erase <code>` (the per-note
        code the annotate tool gave) or `$drive-notes erase-all <code>` erases the notes of that request: every version
        deleted, a contentless stub left for the indexer. Handled before any LLM call; a code is the owner's own (it is
        stored under his user id), works once and expires after ERASE_CODE_TTL. Anything else prints usage."""
        if not self._drive_notes:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.DRIVE_NOTES_UNAVAILABLE), thread_id=context.thread_id,
            )
            return
        parts = command.split()
        sub = parts[1] if len(parts) > 1 else None
        try:
            if sub == "erase-all" and len(parts) == 2:
                await self._drive_notes_request_erase_all(self._drive_notes, context, response_channel)
            elif sub in ("erase", "erase-all") and len(parts) == 3:
                family = DRIVE_NOTES_ERASE if sub == "erase" else DRIVE_NOTES_ERASE_ALL
                await self._confirm_command(family, parts[2], UIMessage.DRIVE_NOTES_UNAVAILABLE, context,
                                            response_channel)
            else:
                await response_channel.send_message(
                    self._ui_string(context, UIMessage.DRIVE_NOTES_USAGE), thread_id=context.thread_id,
                )
        except Exception as e:
            logger.error("❌ [ConversationHandler] drive-notes command %r failed for user %s: %s",
                         sub, context.user_id[:8], e, exc_info=True)
            await response_channel.send_message(
                self._ui_string(context, UIMessage.DRIVE_NOTES_UNAVAILABLE), thread_id=context.thread_id,
            )

    async def _drive_notes_request_erase_all(
        self, notes: "DriveNoteService", context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        try:
            request = await notes.request_erase_all(context.user_id)
        except DriveNoteRefused as e:
            logger.info("ℹ️ [ConversationHandler] drive-notes erase-all refused for user %s: %s",
                        context.user_id[:8], e.reason.value)
            message = (UIMessage.DRIVE_NOTES_NONE if e.reason is NoteRefusal.NO_NOTE
                       else UIMessage.DRIVE_NOTES_UNAVAILABLE)
            await response_channel.send_message(self._ui_string(context, message), thread_id=context.thread_id)
            return
        line, command = render_drive_note_erase(request.delivery_data(), self._drive_note_strings(context))
        await response_channel.send_message(line, thread_id=context.thread_id)
        await self._post_confirm_command(response_channel, command, context.language,
                                         self._owner_platform_id(context), context.thread_id)

    async def _confirm_command(
        self, family: Family, code: str, unavailable: UIMessage, context: MessageContext,
        response_channel: ResponseChannel,
    ) -> None:
        """A typed command confirmed by code, past its usage checks: the registry's confirmation of `family` (the one
        the Slack confirm button runs too), answered in the turn's thread. Without one, the family's `unavailable`
        line."""
        confirmation = self._confirmations.get(family)
        if confirmation is None:
            result = ConfirmationResult(self._ui_string(context, unavailable))
        else:
            result = await confirmation.confirm(
                context.user_id, context.account_id, code, context.session_id, self._drive_note_strings(context),
                channel_id=context.metadata.get("channel"))
        if result.literal:
            await response_channel.send_literal(result.text, context.thread_id)
        else:
            await response_channel.send_message(result.text, thread_id=context.thread_id)

    def _drive_note_strings(self, context: MessageContext) -> Callable[[UIMessage], str]:
        """Raw UI strings in the turn's language, for the renderers and confirmations that fill the fields themselves
        (part A's drive-note renderers, `CommandConfirmationPort`)."""
        def strings(message: UIMessage) -> str:
            return self._ui_string(context, message)
        return strings

    async def _handle_skill_list(
        self, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        custom, system = await self._skill_service.list_owned(context.user_id)
        # A custom skill with the same name as a system one shadows it (SkillService.list_skills
        # merges them the same way) — already shown above under the owner's own skills, so it
        # must not also appear under Built-in.
        shadowed = {s.name for s in custom}

        lines = [self._ui_string(context, UIMessage.SKILL_LIST_HEADER)]
        if custom:
            lines.extend(
                f"- {s.name} — {short_description(s.description)}"
                + (
                    f" ({self._ui_string(context, UIMessage.SKILL_LIST_FILES, count=len(s.files))})"
                    if s.files else ""
                )
                for s in custom
            )
        else:
            lines.append(self._ui_string(context, UIMessage.SKILL_LIST_EMPTY))
        lines.append("")
        lines.append(self._ui_string(context, UIMessage.SKILL_SYSTEM_HEADER))
        lines.extend(f"- {s.name}" for s in system if s.name not in shadowed)

        await response_channel.send_long_text("\n".join(lines), thread_id=context.thread_id)

    async def _handle_skill_read(
        self, name: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """`$skill NAME`: the skill's SKILL.md, then each of its files, one `send_file` each. Any failure while
        reading or sending is logged and answered with one `SKILL_UNAVAILABLE`; no partial-content notice."""
        if self._skill_reader is None:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_UNAVAILABLE), thread_id=context.thread_id,
            )
            return
        found = None
        if is_valid_skill_name(name):
            try:
                found = await self._skill_reader.read_skill(context.user_id, name)
            except Exception as e:
                logger.error("❌ [ConversationHandler] Skill read %r failed for user %s: %s",
                             name, context.user_id[:8], e, exc_info=True)
                await response_channel.send_message(
                    self._ui_string(context, UIMessage.SKILL_UNAVAILABLE), thread_id=context.thread_id,
                )
                return
        if found is None:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_NOT_FOUND, name=name), thread_id=context.thread_id,
            )
            return
        skill, texts = found
        posts = [(render_skill_md(skill), f"{name}.SKILL.md", "SKILL.md")]
        posts.extend((texts[f.path], skill_file_name(name, f.path), f.path) for f in skill.files)
        try:
            for content, filename, path in posts:
                await response_channel.send_file(
                    content=content.encode("utf-8"), filename=filename,
                    title=self._ui_string(context, UIMessage.SKILL_FILE_TITLE, name=name, path=path),
                    thread_id=context.thread_id,
                )
        except Exception as e:
            logger.error("❌ [ConversationHandler] Skill %r delivery failed for user %s: %s",
                         name, context.user_id[:8], e, exc_info=True)
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_UNAVAILABLE), thread_id=context.thread_id,
            )

    async def _handle_skill_delete(
        self, name: str, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        try:
            deleted = await self._skill_service.delete(context.user_id, name)
        except SkillNameReserved as e:
            logger.info("ℹ️ [ConversationHandler] Skill delete %r blocked (built-in) for user %s: %s",
                        name, context.user_id[:8], e)
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_BUILT_IN, name=name),
                thread_id=context.thread_id,
            )
            return

        if deleted:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_DELETED, name=name),
                thread_id=context.thread_id,
            )
        else:
            await response_channel.send_message(
                self._ui_string(context, UIMessage.SKILL_NOT_FOUND, name=name),
                thread_id=context.thread_id,
            )

    async def _handle_primary_command(
        self, context: MessageContext, response_channel: ResponseChannel,
    ) -> None:
        """Handle $primary — set this channel as primary notification destination."""
        if not self._notification_service:
            await response_channel.send_message(
                "Notification service not configured.", thread_id=context.thread_id,
            )
            return

        channel_id = context.metadata.get("channel")
        if not channel_id:
            await response_channel.send_message(
                "Cannot determine channel ID.", thread_id=context.thread_id,
            )
            return

        # Bound channels cannot be primary
        if self._channel_binding:
            binding = await self._binding_for_turn(channel_id)
            if binding:
                await response_channel.send_message(
                    "Bound channels cannot be primary. "
                    "Run `$primary` in an unbound channel.",
                    thread_id=context.thread_id,
                )
                return

        platform = getattr(response_channel, "platform", "slack")
        await self._notification_service.save_primary(
            user_id=context.user_id,
            platform=platform,
            channel_id=channel_id,
        )
        await response_channel.send_message(
            "This channel is now the primary notification destination.\n"
            "Reminders, daily reviews, and system alerts will be delivered here.",
            thread_id=context.thread_id,
        )
