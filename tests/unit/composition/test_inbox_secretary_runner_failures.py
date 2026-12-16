"""InboxSecretaryRunner's failure paths (decisions/inbox_secretary.md): `read` never raises. A call that runs past the
run's deadline, an unexpected error around the call and a secretary that cannot be built for the user are UNAVAILABLE
(the letter stays pending); a prompt-content flush that fails is logged and does not cost the reading. And the intake
registry refuses a box whose intake spec names another type.

Invented cast: Alex Doe (`usr-1`, `acc-1`), invoice FA-0137 of the hardware shop Ferretería El Tornillo Feliz."""
import asyncio
import logging
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.composition.inbox_secretary_runner import InboxSecretaryRunner
from src.composition.owner_inbox_types import InboxTypeRegistration, intake_specs
from src.domain.inbox_secretary import LetterPart, ReadingStatus
from src.domain.language import LanguageCode
from src.domain.llm import ProviderCapabilities
from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_POLICY
from src.domain.user import PerformanceTier, UserBotConfig
from src.ports.llm_port import AgentExecutionContext
from tests.support.model_settings import resolving
from tests.unit.agents.drive_model_fakes import RoutedLLM, ScriptedLLM, prompt_builder, reply

PROFILE = "inbox_secretary_money_transaction"
RECORD = "**1 · Receipt.** Ferretería El Tornillo Feliz, invoice FA-0137."
PARTS = (LetterPart(text="<external_content>invoice FA-0137</external_content>"),)


def _ctx(primary):
    return AgentExecutionContext(
        agent_type="inbox_secretary", provider=primary, model_name="gpt-6-luna", tier=PerformanceTier.ECO,
        capabilities=ProviderCapabilities(), provider_name="openai", resilience_port=InMemoryProviderResilience())


def _runner(llm, *, languages=None, store=None, build_error=None):
    users = AsyncMock()
    users.get_user.return_value = SimpleNamespace(account_id=None, config=UserBotConfig())
    contexts = MagicMock()
    contexts.build.side_effect = build_error
    contexts.build.return_value = _ctx(llm)
    if languages is None:
        languages = AsyncMock()
        languages.resolve_ui_language.return_value = LanguageCode.EN
    return InboxSecretaryRunner(contexts, users, prompt_builder(), languages, prompt_content_store=store,
                                effective_config=resolving(users))


async def _read(runner, deadline_in: float = 60.0):
    return await runner.read("usr-1", "acc-1", profile=PROFILE, parts=PARTS, notes="## Letter 7c41e09a",
                             deadline_at=time.time() + deadline_in)


async def test_a_call_that_runs_past_the_runs_deadline_is_unavailable():
    async def slow(request):
        await asyncio.sleep(5)
        return reply(text=RECORD)

    llm = RoutedLLM(slow)
    reading = await _read(_runner(llm), deadline_in=0.2)
    assert reading.status is ReadingStatus.UNAVAILABLE and reading.reason == "the call ran past the run's deadline"
    assert len(llm.requests) == 1                       # the call started, and was cut at the deadline


async def test_an_unexpected_error_around_the_call_is_unavailable_and_logged(caplog):
    languages = AsyncMock()
    languages.resolve_ui_language.side_effect = RuntimeError("language store down")
    llm = ScriptedLLM([reply(text=RECORD)])
    with caplog.at_level(logging.ERROR):
        reading = await _read(_runner(llm, languages=languages))
    assert (reading.status, reading.reason) == (ReadingStatus.UNAVAILABLE, "RuntimeError")
    assert llm.requests == []
    assert any("[InboxSecretary] user=usr-1 the reading failed unexpectedly: RuntimeError" in r.getMessage()
               for r in caplog.records if r.levelno == logging.ERROR)


async def test_a_secretary_that_cannot_be_built_for_the_user_is_unavailable_without_a_call(caplog):
    llm = ScriptedLLM([reply(text=RECORD)])
    with caplog.at_level(logging.ERROR):
        reading = await _read(_runner(llm, build_error=KeyError("no provider registered")))
    assert (reading.status, reading.reason) == (ReadingStatus.UNAVAILABLE, "secretary provider unavailable")
    assert llm.requests == []
    assert any("cannot build the secretary for user usr-1: KeyError" in r.getMessage() for r in caplog.records)


async def test_a_failed_prompt_content_flush_is_logged_and_the_reading_kept(caplog):
    store = AsyncMock()
    store.flush.side_effect = ConnectionError("bigquery down")
    with caplog.at_level(logging.WARNING):
        reading = await _read(_runner(ScriptedLLM([reply(text=RECORD)]), store=store))
    assert (reading.status, reading.markdown) == (ReadingStatus.OK, RECORD)
    assert any("prompt content flush failed" in r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)


def test_a_box_whose_intake_names_another_type_is_refused():
    misnamed = InboxTypeRegistration(type_id="parcel", policy=MONEY_TRANSACTION_POLICY, build=lambda deps: None,
                                     intake=MONEY_TRANSACTION_INTAKE)
    with pytest.raises(ValueError, match="the intake of 'parcel' names the box 'money_transaction'"):
        intake_specs((misnamed,))
