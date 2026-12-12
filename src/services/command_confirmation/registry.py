"""The registry of the commands confirmed by code (decision `confirm_command_button.md`): one place that lists them, read
by the typed commands (`ConversationHandler`) and by the confirm button's click handler (`ConfirmCommandChoice`).

A command family answered by a confirmation here gets the button on Slack once its label is in
`domain.confirm_command.BUTTON_LABELS`. A confirmation whose service is absent is not registered: its command then
answers that it is unavailable, and no button is offered for it."""
from typing import TYPE_CHECKING, Callable, Dict, Mapping, Optional

from ...domain.confirm_command import Family
from ...ports.command_confirmation_port import CommandConfirmationPort
from ...ports.session_store import SessionStore
from .drive_note_erase import DriveNoteEraseConfirmation
from .memory_save import MemorySaveConfirmation
from .skill_save import SkillSaveConfirmation

if TYPE_CHECKING:
    from ..drive_note_service import DriveNoteService
    from ..memory_fact_service import MemoryFactService
    from ..project_session_target import ProjectSessionTarget
    from ..skill_service import SkillService

Confirmations = Mapping[Family, CommandConfirmationPort]


def command_confirmations(*, memory_facts: Optional["MemoryFactService"], skills: Optional["SkillService"],
                          drive_notes: Optional["DriveNoteService"], sessions: Callable[[], SessionStore],
                          projects: Optional["ProjectSessionTarget"] = None) -> Confirmations:
    """Each present service's confirmation under every family it answers. `sessions` is the chat session store, read
    when the skill-saved pair is written; `projects` routes that pair to a project workroom's session."""
    found = []
    if memory_facts is not None:
        found.append(MemorySaveConfirmation(memory_facts))
    if skills is not None:
        found.append(SkillSaveConfirmation(skills, sessions, projects))
    if drive_notes is not None:
        found.append(DriveNoteEraseConfirmation(drive_notes))
    registry: Dict[Family, CommandConfirmationPort] = {}
    for confirmation in found:
        for family in confirmation.families:
            registry[family] = confirmation
    return registry
