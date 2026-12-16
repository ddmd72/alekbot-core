"""The services behind the owner's `$` commands, given to `ConversationHandler` as one frozen bundle.

Each is optional: a command whose service is absent answers that it is unavailable. Grouped so the handler's constructor
stays under the arity cap (`tests/unit/architecture/test_arch_constructor_arity_cap.py`); built in
`composition/chat_services.py`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Mapping, Optional

if TYPE_CHECKING:
    from ..domain.confirm_command import Family
    from ..ports.account_repository import AccountRepository
    from ..ports.command_confirmation_port import CommandConfirmationPort
    from ..ports.interactive_message_port import InteractiveMessagePort
    from ..services.device_session_service import DeviceSessionService
    from ..services.drive_note_service import DriveNoteService
    from ..services.external_task_service import ExternalTaskService
    from ..services.facts_pin_service import FactsPinService
    from ..services.geo_mark_service import GeoMarkService
    from ..services.memory_fact_service import MemoryFactService
    from ..services.owner_inbox_chat import OwnerInboxChat
    from ..services.project_command_service import ProjectCommandService
    from ..services.project_fold_scheduler import ProjectFoldScheduler
    from ..services.project_keepalive_scheduler import ProjectKeepaliveScheduler
    from ..services.project_session_service import ProjectSessionService
    from ..services.project_draft_service import ProjectDraftService
    from ..services.skill_file_resolver import SkillFileResolver
    from ..services.skill_service import SkillService


@dataclass(frozen=True)
class CommandServices:
    skills: Optional["SkillService"] = None              # `$skill`, and the skill preview delivery
    skill_reader: Optional["SkillFileResolver"] = None   # `$skill NAME`: the whole skill as files
    memory_facts: Optional["MemoryFactService"] = None   # `$memory save`
    drive_notes: Optional["DriveNoteService"] = None     # `$drive-notes` (DRIVE_FILE_NOTES_RFC §4.8); None with notes off
    geo_marks: Optional["GeoMarkService"] = None         # `$geo` and the Telegram pin (GEO_MARKS_RFC §4.5, §4.6)
    device_sessions: Optional["DeviceSessionService"] = None   # `$devices`, `$devices off` (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6)
    guide_page_url: Optional[str] = None   # `$guide`: the guide page's base address (Cabinet); None sends no link line
    facts_pin: Optional["FactsPinService"] = None   # `$<digits>` (the duress code / PIN), `$pin cancel` (§7.9, §7.7)
    external_tasks: Optional["ExternalTaskService"] = None   # `$task send` (EXTERNAL_TASK_QUEUE_RFC §5.3)
    # The Slack buttons on a command message: «Send» of a held task (`$task send`), «Save» of a project text draft
    # (`$project save`), the confirm button of a command confirmed by code (with `confirmations`); None: the command
    # alone.
    task_send_buttons: Optional["InteractiveMessagePort"] = None
    projects: Optional["ProjectSessionService"] = None   # project channels: the project session (PROJECT_CHANNELS_RFC §5.1)
    # The fold's triggers (§5.5): idle and ceiling after an owner turn, `$new` in the owner's project channel.
    project_folds: Optional["ProjectFoldScheduler"] = None
    # The prompt-cache keep-alive's first ping after an owner turn (decisions/project_cache_keepalive.md).
    project_keepalive: Optional["ProjectKeepaliveScheduler"] = None
    project_commands: Optional["ProjectCommandService"] = None   # `$project` (§5.6); None without working files
    # `$project save CODE`, the owner's save of a project draft of any kind (decision project_owner_texts_by_draft.md).
    project_drafts: Optional["ProjectDraftService"] = None
    # The commands confirmed by code (`$memory save`, `$skill save`, `$drive-notes erase[-all]`) by family, the same
    # registry the confirm button's click handler answers from (decision confirm_command_button.md); None: the handler
    # builds them from the services above.
    owner_inbox: Optional["OwnerInboxChat"] = None   # `$inbox`, `$inbox status` and the replies to a picker (VOICE_NOTES_RFC §9.7)
    confirmations: Optional[Mapping["Family", "CommandConfirmationPort"]] = None
    accounts: Optional["AccountRepository"] = None   # `$agent off` / rebind of a binding with no binder: the owner check
