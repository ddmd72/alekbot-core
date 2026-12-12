"""ConfirmCommandChoice: a press of the Slack confirm button on a command confirmed by code ends in the command's own
confirmation and shows its answer in place of the button (decision confirm_command_button.md).

The registry is the production builder's (`command_confirmations`) over the real MemoryFactService on the in-memory
draft and session stores, the real file localization and the review world's language fake. The choice is the one the
Slack route builds from a press of the posted message. Alex Doe is `usr-1` (Slack `U1`); `U2` is another member of the
channel. Assertions are on the stored draft and session and on the outcome the message is told to show."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.confirm_command import (
    CONFIRM_COMMAND_KIND, MEMORY_SAVE, SKILL_SAVE, ConfirmCommand, binding_id, confirm_button_message,
)
from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.language import LanguageCode
from src.domain.memory_fact import MemoryFactDraft, ProposedFact
from src.domain.messaging import MessageRef
from src.domain.prompt_v3.security import RiskLevel, ValidationResult
from src.domain.ui_messages import UIMessage
from src.locales import en
from src.ports.security_port import SecurityPort
from src.services.command_confirmation.registry import command_confirmations
from src.services.confirm_command_choice import ConfirmCommandChoice
from src.services.memory_fact_service import MemoryFactService
from tests.support.fact_review_world import FakeLanguageService
from tests.unit.services.memory_fact_fakes import InMemoryMemoryFactDraftRepository, InMemorySessionStore

USER, ACCOUNT, OWNER_SLACK = "usr-1", "acc-1", "U1"
REF = MessageRef("slack", "D1", "1761295900.000200")
PRESSED_AT = datetime(2026, 11, 23, 9, 1, tzinfo=timezone.utc)
SAVE = ConfirmCommand(family=MEMORY_SAVE, code="ab12")
DRAFT = MemoryFactDraft(facts=[ProposedFact(text="Clara Moreira's birthday gift is a cookbook.", source="chat")])


def _en(message: UIMessage, **fmt) -> str:
    template = en.UI_STRINGS[message.value]
    return template.format(**fmt) if fmt else template


def _choice(binding: str, clicker: str = OWNER_SLACK) -> InteractiveChoice:
    return InteractiveChoice(binding=InteractiveBinding(kind=CONFIRM_COMMAND_KIND, id=binding), option_id="confirm",
                             platform="slack", platform_user_id=clicker, message_ref=REF, at=PRESSED_AT)


def _passes(text, context, zone=None):
    return ValidationResult(sanitized_text=text, risk_level=RiskLevel.SAFE, risk_score=0.0, patterns_detected=[],
                            action_taken="passed", metadata={})


class World:
    def __init__(self) -> None:
        self.drafts = InMemoryMemoryFactDraftRepository()
        self.sessions = InMemorySessionStore()
        security = AsyncMock(spec=SecurityPort)
        security.validate.side_effect = _passes
        confirmations = command_confirmations(
            memory_facts=MemoryFactService(self.drafts, security, self.sessions), skills=None, drive_notes=None,
            sessions=lambda: self.sessions)  # type: ignore[arg-type, return-value]
        self.language = FakeLanguageService()
        self.language.preferences[USER] = (LanguageCode.EN, False)
        self.handler = ConfirmCommandChoice(confirmations, self.language, FileLocalizationAdapter())

    async def press(self, binding: str = binding_id(OWNER_SLACK, SAVE), clicker: str = OWNER_SLACK):
        return await self.handler.handle(_choice(binding, clicker), USER, ACCOUNT)


@pytest.fixture
async def world():
    w = World()
    await w.drafts.create_draft(USER, "ab12", DRAFT)
    return w


def test_the_handler_answers_the_confirm_buttons_binding_kind():
    assert World().handler.kind == CONFIRM_COMMAND_KIND == "confirm_command"


async def test_the_owners_press_saves_as_the_command_and_shows_its_answer_without_the_button(world):
    outcome = await world.press()

    assert outcome is not None
    assert outcome.note == _en(UIMessage.MEMORY_SAVED, count=1)
    assert outcome.keep_options is False and outcome.chosen_option_id is None
    assert outcome.message == confirm_button_message(OWNER_SLACK, SAVE, _en(UIMessage.CONFIRM_SAVE_FACTS_BUTTON))
    assert await world.drafts.get_draft(USER, "ab12") is None
    assert len(world.sessions.sessions[f"{USER}:{REF.channel_id}"]) == 2   # the chat session of the button's channel


async def test_another_members_press_does_nothing_and_shows_nothing(world):
    assert await world.press(clicker="U2") is None

    assert await world.drafts.get_draft(USER, "ab12") is not None
    assert world.sessions.sessions == {}


async def test_a_second_press_answers_not_found_and_drops_the_button(world):
    await world.press()

    outcome = await world.press()

    assert outcome is not None and outcome.note == _en(UIMessage.MEMORY_DRAFT_NOT_FOUND, code="ab12")
    assert outcome.keep_options is False


async def test_a_confirmation_that_keeps_its_button_keeps_the_options(world):
    world.sessions.fail = True

    outcome = await world.press()

    assert outcome is not None and outcome.note == _en(UIMessage.MEMORY_UNAVAILABLE)
    assert outcome.keep_options is True
    assert await world.drafts.get_draft(USER, "ab12") is not None


async def test_a_family_no_confirmation_answers_is_ignored(world):
    outcome = await world.press(binding_id(OWNER_SLACK, ConfirmCommand(family=SKILL_SAVE, code="7f3a")))

    assert outcome is None


async def test_an_unparsable_binding_is_ignored(world):
    assert await world.press("U1:memory") is None
    assert await world.drafts.get_draft(USER, "ab12") is not None


async def test_a_failed_language_read_raises_before_anything_is_written(world):
    world.language.resolve_ui_language = AsyncMock(side_effect=RuntimeError("profile down"))  # type: ignore[method-assign]

    with pytest.raises(RuntimeError):
        await world.press()

    assert await world.drafts.get_draft(USER, "ab12") is not None
