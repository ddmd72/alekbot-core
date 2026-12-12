"""`command_confirmations`: each present service's confirmation under every family it answers; an absent service leaves
its families out (its command answers unavailable, and no button is offered for it)."""
from src.domain.confirm_command import BUTTON_LABELS, DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL, MEMORY_SAVE, SKILL_SAVE
from src.services.command_confirmation.drive_note_erase import DriveNoteEraseConfirmation
from src.services.command_confirmation.memory_save import MemorySaveConfirmation
from src.services.command_confirmation.registry import command_confirmations
from src.services.command_confirmation.skill_save import SkillSaveConfirmation


def test_every_service_registers_every_family_it_answers_and_each_has_a_button_label():
    registry = command_confirmations(memory_facts=object(), skills=object(), drive_notes=object(),  # type: ignore[arg-type]
                                     sessions=lambda: None)  # type: ignore[arg-type, return-value]

    assert set(registry) == {MEMORY_SAVE, SKILL_SAVE, DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL} == set(BUTTON_LABELS)
    assert isinstance(registry[MEMORY_SAVE], MemorySaveConfirmation)
    assert isinstance(registry[SKILL_SAVE], SkillSaveConfirmation)
    assert registry[DRIVE_NOTES_ERASE] is registry[DRIVE_NOTES_ERASE_ALL]
    assert isinstance(registry[DRIVE_NOTES_ERASE], DriveNoteEraseConfirmation)


def test_an_absent_service_leaves_its_families_out():
    registry = command_confirmations(memory_facts=None, skills=object(), drive_notes=None,  # type: ignore[arg-type]
                                     sessions=lambda: None)  # type: ignore[arg-type, return-value]

    assert set(registry) == {SKILL_SAVE}
