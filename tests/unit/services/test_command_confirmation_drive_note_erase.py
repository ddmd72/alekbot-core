"""DriveNoteEraseConfirmation: `$drive-notes erase CODE`, `$drive-notes erase-all CODE` and their confirm button over the
real DriveNoteService on the in-memory note store (the `$drive-notes` command test's world). Erased: the count, the
button gone; a partial erase, a spent or unknown code: the button gone (the code is spent on redemption); the erase store
missing or an unexpected error: unavailable, the button kept."""
from unittest.mock import AsyncMock

import pytest

from src.domain.confirm_command import DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL, ConfirmationResult
from src.domain.drive_note import DriveNoteConflict, DriveNoteRefused, NoteRefusal
from src.domain.ui_messages import UIMessage
from src.locales import en
from src.services.command_confirmation.drive_note_erase import DriveNoteEraseConfirmation
from tests.unit.handlers.test_conversation_handler_drive_notes_command import U, Env


def strings(message: UIMessage) -> str:
    return en.UI_STRINGS[message.value]


@pytest.fixture
def env():
    return Env()


async def _confirm(env, code, user=U):
    return await DriveNoteEraseConfirmation(env.service).confirm(user, "acc", code, f"{user}:D1", strings)


async def test_it_answers_both_erase_families(env):
    assert DriveNoteEraseConfirmation(env.service).families == (DRIVE_NOTES_ERASE, DRIVE_NOTES_ERASE_ALL)


async def test_an_erase_all_code_erases_every_note_and_drops_the_button(env):
    ids = [env.put(1), env.put(2)]
    request = await env.service.request_erase_all(U)

    result = await _confirm(env, request.code)

    assert result == ConfirmationResult(strings(UIMessage.DRIVE_NOTE_ERASED).format(count=2))
    assert all(env.notes.notes[(U, nid)].erase_pending for nid in ids)


async def test_a_per_note_code_erases_only_that_note(env):
    keep, gone = env.put(1), env.put(2)
    request = await env.service.request_erase(U, f"drive_note:{gone}")

    result = await _confirm(env, request.code)

    assert result == ConfirmationResult(strings(UIMessage.DRIVE_NOTE_ERASED).format(count=1))
    assert env.notes.notes[(U, gone)].erase_pending and not env.notes.notes[(U, keep)].erase_pending


async def test_a_spent_code_is_no_such_request_and_drops_the_button(env):
    env.put(1)
    request = await env.service.request_erase_all(U)
    await _confirm(env, request.code)

    result = await _confirm(env, request.code)

    assert result == ConfirmationResult(strings(UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST))


async def test_another_users_code_erases_nothing(env):
    nid = env.put(1)
    request = await env.service.request_erase_all(U)

    result = await _confirm(env, request.code, user="user-2")

    assert result.text == strings(UIMessage.DRIVE_NOTES_NO_SUCH_REQUEST) and not result.keep_button
    assert not env.notes.notes[(U, nid)].erase_pending


async def test_a_partial_erase_says_how_many_are_left_and_drops_the_button(env):
    env.put(1)
    stuck = env.put(2)
    real = env.notes._erase_one

    async def flaky(user_id, note_id):
        if note_id == stuck:
            raise DriveNoteConflict("changed")
        return await real(user_id, note_id)

    env.notes._erase_one = flaky
    request = await env.service.request_erase_all(U)

    result = await _confirm(env, request.code)

    assert result == ConfirmationResult(strings(UIMessage.DRIVE_NOTE_ERASE_ALL_PARTIAL).format(erased=1, left=1))


@pytest.mark.parametrize("error", [
    DriveNoteRefused(NoteRefusal.ERASE_UNAVAILABLE, "no erase store"),
    RuntimeError("store down"),
])
async def test_unavailable_keeps_the_button(env, error):
    env.service.erase = AsyncMock(side_effect=error)

    result = await _confirm(env, "c0ffe0")

    assert result == ConfirmationResult(strings(UIMessage.DRIVE_NOTES_UNAVAILABLE), keep_button=True)
