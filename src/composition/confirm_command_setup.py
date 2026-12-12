"""The registry of the commands confirmed by code (decision `confirm_command_button.md`), built once: the chat handlers'
typed commands (through `ChatServices`) and the confirm button's click handler (`build_memory`) answer from the same
confirmations."""
from typing import Any, Optional

from ..services.command_confirmation.registry import Confirmations, command_confirmations
from ..services.project_session_target import ProjectSessionTarget
from .drive_note_setup import command_drive_note_service


def build_command_confirmations(container: Any, project_target: Optional[ProjectSessionTarget]) -> Confirmations:
    """Over the container's services: the memory facts, the skills and the drive notes (only while their switch is on,
    as the `$drive-notes` command gets them). The skill-saved pair goes to the container's session store, or through
    `project_target` to a project workroom's session."""
    return command_confirmations(
        memory_facts=container.memory_fact_service, skills=container.skill_service,
        drive_notes=command_drive_note_service(container.drive_note_service, container.drive_notes_enabled),
        sessions=lambda: container.session_store, projects=project_target)
