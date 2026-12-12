"""MemorySaveConfirmation: `$memory save CODE` and its confirm button over the real MemoryFactService on the in-memory
draft store and session store. Saved: the count, the pair in the session, the draft gone, the button gone; no draft:
not found, button gone; a failed append: unavailable, the draft kept for a retry, the button kept."""
from unittest.mock import AsyncMock

import pytest

from src.domain.confirm_command import MEMORY_SAVE, ConfirmationResult
from src.domain.memory_fact import MemoryFactDraft, ProposedFact
from src.domain.prompt_v3.security import RiskLevel, ValidationResult
from src.domain.ui_messages import UIMessage
from src.locales import en
from src.ports.security_port import SecurityPort
from src.services.command_confirmation.memory_save import MemorySaveConfirmation
from src.services.memory_fact_service import MemoryFactService
from tests.unit.services.memory_fact_fakes import InMemoryMemoryFactDraftRepository, InMemorySessionStore

USER, SESSION = "usr-1", "usr-1:D1"
DRAFT = MemoryFactDraft(facts=[ProposedFact(text="Clara Moreira's birthday gift is a cookbook.", source="chat")])


def strings(message: UIMessage) -> str:
    return en.UI_STRINGS[message.value]


def _passes(text, context, zone=None):
    return ValidationResult(sanitized_text=text, risk_level=RiskLevel.SAFE, risk_score=0.0, patterns_detected=[],
                            action_taken="passed", metadata={})


class World:
    def __init__(self) -> None:
        self.drafts = InMemoryMemoryFactDraftRepository()
        self.sessions = InMemorySessionStore()
        security = AsyncMock(spec=SecurityPort)
        security.validate.side_effect = _passes
        self.confirmation = MemorySaveConfirmation(MemoryFactService(self.drafts, security, self.sessions))


@pytest.fixture
def world():
    return World()


async def test_it_answers_the_memory_save_family(world):
    assert world.confirmation.families == (MEMORY_SAVE,)


async def test_a_saved_draft_answers_the_count_and_drops_the_button(world):
    await world.drafts.create_draft(USER, "ab12", DRAFT)

    result = await world.confirmation.confirm(USER, "acc-1", "ab12", SESSION, strings)

    assert result == ConfirmationResult(strings(UIMessage.MEMORY_SAVED).format(count=1))
    assert len(world.sessions.sessions[SESSION]) == 2          # the owner's pair, in the session it came from
    assert await world.drafts.get_draft(USER, "ab12") is None


async def test_no_such_draft_is_not_found_and_drops_the_button(world):
    result = await world.confirmation.confirm(USER, "acc-1", "ab12", SESSION, strings)

    assert result == ConfirmationResult(strings(UIMessage.MEMORY_DRAFT_NOT_FOUND).format(code="ab12"))
    assert world.sessions.sessions == {}


async def test_another_users_code_is_not_found(world):
    await world.drafts.create_draft("usr-2", "ab12", DRAFT)

    result = await world.confirmation.confirm(USER, "acc-1", "ab12", SESSION, strings)

    assert result.text == strings(UIMessage.MEMORY_DRAFT_NOT_FOUND).format(code="ab12")
    assert await world.drafts.get_draft("usr-2", "ab12") is not None


async def test_a_failed_append_is_unavailable_keeps_the_draft_and_the_button(world):
    await world.drafts.create_draft(USER, "ab12", DRAFT)
    world.sessions.fail = True

    result = await world.confirmation.confirm(USER, "acc-1", "ab12", SESSION, strings)

    assert result == ConfirmationResult(strings(UIMessage.MEMORY_UNAVAILABLE), keep_button=True)
    assert await world.drafts.get_draft(USER, "ab12") is not None
