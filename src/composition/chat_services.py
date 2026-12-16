"""The services every chat platform's `ConversationHandler` gets, held once (`ChatServices`), and the one builder both
platform factories use. What differs per platform is explicit: the rich-content delivery of its kit, and Slack's channel
binding and history source (Telegram has neither: owner ruling P9-D9, and the Bot API has no history)."""
from dataclasses import dataclass
from typing import Any, Optional

from ..domain.settings import ConsolidationSettings
from ..handlers.command_services import CommandServices
from ..handlers.conversation_handler import ConversationHandler
from ..infrastructure.agent_coordinator import AgentCoordinator
from ..ports.interactive_message_port import InteractiveMessagePort
from ..services.channel_binding_service import ChannelBindingService
from ..services.command_confirmation.registry import Confirmations
from ..services.consolidation_service import ConsolidationService
from ..services.device_session_service import DeviceSessionService
from ..services.document_delivery_service import DocumentDeliveryService
from ..services.external_task_service import ExternalTaskService
from ..services.facts_pin_service import FactsPinService
from ..services.geo_mark_service import GeoMarkService
from ..services.localization_service import LocalizationService
from ..services.rich_content_service import RichContentService
from ..services.user_notification_service import UserNotificationService
from .user_agent_factory import UserAgentFactory


@dataclass(frozen=True)
class ChatServices:
    """The `ConversationHandler` dependencies both platforms share, built once by the application graph."""
    coordinator: AgentCoordinator
    agent_factory: UserAgentFactory
    consolidation_queue: Optional[Any] = None
    consolidation_config: Optional[ConsolidationSettings] = None
    consolidation_service: Optional[ConsolidationService] = None   # its consolidate_now serves `$consolidate`
    audio_service: Optional[Any] = None
    notification_service: Optional[UserNotificationService] = None
    localization: Optional[LocalizationService] = None
    file_conversion_service: Optional[Any] = None
    fallback_service: Optional[Any] = None
    short_link_service: Optional[Any] = None
    skill_service: Optional[Any] = None
    skill_reader: Optional[Any] = None   # the SkillFileResolver behind `$skill NAME`
    memory_fact_service: Optional[Any] = None
    fact_answers: Optional[Any] = None
    drive_note_service: Optional[Any] = None   # `$drive-notes` (DRIVE_FILE_NOTES_RFC §4.8)
    long_turn_service: Optional[Any] = None
    doc_delivery_service: Optional[DocumentDeliveryService] = None
    geo_mark_service: Optional[GeoMarkService] = None   # `$geo` and the Telegram pin (GEO_MARKS_RFC §4.5, §4.6)
    device_sessions: Optional[DeviceSessionService] = None   # `$devices` (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6)
    facts_pin: Optional[FactsPinService] = None   # `$<digits>` and `$pin cancel` (CABINET_DEVICE_SESSIONS_RFC §7.9)
    external_tasks: Optional[ExternalTaskService] = None   # `$task send` (EXTERNAL_TASK_QUEUE_RFC §5.3)
    guide_page_url: Optional[str] = None   # `$guide`'s link line (deploy_topology.cabinet_guide_url)
    projects: Optional[Any] = None   # the project session service: `ConversationHandler`'s project mode
    project_folds: Optional[Any] = None   # the fold's trigger scheduler (`$new`, idle and ceiling after an owner turn)
    project_keepalive: Optional[Any] = None   # the prompt-cache keep-alive's first ping after an owner turn
    project_commands: Optional[Any] = None   # `$project` (PROJECT_CHANNELS_RFC §5.6); None without working files
    owner_inbox: Optional[Any] = None   # `$inbox` and the replies to its picker (the owner inbox's chat service)
    project_drafts: Optional[Any] = None   # `$project save` of a project draft (project_owner_texts_by_draft.md)
    task_send_buttons: Optional[InteractiveMessagePort] = None   # the Slack Send button of a held task (Memory's)
    accounts: Optional[Any] = None   # the account repository: the owner check of `$agent` on a binding with no binder
    confirmations: Optional[Confirmations] = None   # the commands confirmed by code (Memory's, shared with their button)


def build_conversation_handler(chat: ChatServices, rich_content: RichContentService, *,
                               channel_binding: Optional[ChannelBindingService] = None,
                               channel_history: Optional[Any] = None) -> ConversationHandler:
    """One platform's chat handler. `rich_content` is the platform's own (shared with the notification path), not the
    whole kit: Telegram's kit is completed only after its adapter, which takes this handler."""
    return ConversationHandler(
        coordinator=chat.coordinator,
        agent_factory=chat.agent_factory,
        consolidation_queue=chat.consolidation_queue,
        global_config=chat.consolidation_config,
        audio_service=chat.audio_service,
        rich_content_service=rich_content,
        notification_service=chat.notification_service,
        overflow_callback=chat.consolidation_service.consolidate_now if chat.consolidation_service else None,
        localization=chat.localization,
        file_conversion_service=chat.file_conversion_service,
        channel_binding_service=channel_binding,
        channel_history_source=channel_history,
        fallback_service=chat.fallback_service,
        short_link_service=chat.short_link_service,
        fact_answers=chat.fact_answers,
        long_turn_service=chat.long_turn_service,
        doc_delivery_service=chat.doc_delivery_service,
        commands=CommandServices(skills=chat.skill_service, skill_reader=chat.skill_reader, memory_facts=chat.memory_fact_service,
                                 drive_notes=chat.drive_note_service, geo_marks=chat.geo_mark_service,
                                 device_sessions=chat.device_sessions, facts_pin=chat.facts_pin,
                                 external_tasks=chat.external_tasks, task_send_buttons=chat.task_send_buttons,
                                 guide_page_url=chat.guide_page_url, projects=chat.projects,
                                 project_folds=chat.project_folds, project_keepalive=chat.project_keepalive,
                                 project_commands=chat.project_commands,
                                 project_drafts=chat.project_drafts, owner_inbox=chat.owner_inbox,
                                 confirmations=chat.confirmations, accounts=chat.accounts),
    )
