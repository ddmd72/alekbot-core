"""InboxSecretaryRunner (decisions/inbox_secretary.md): the secretary's agent as a `LetterReaderPort`, built per call from
the user's resolved configuration; billed to the account; every outcome a `LetterReading`, never an exception (a refusal
of the letter is REFUSED, an outage, a missing user or the run's deadline is UNAVAILABLE); the prompt-content row
flushed before the read answers; the native formats are those of the user's model.

Invented cast: Alex Doe (`usr-1`, `acc-1`), invoice FA-0137 of the hardware shop Ferretería El Tornillo Feliz."""
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.composition.inbox_secretary_runner import InboxSecretaryRunner
from src.domain.exceptions import LLMAccountError, LLMClientError, LLMRateLimitError, LLMServerError
from src.domain.inbox_secretary import LetterPart, ReadingStatus
from src.domain.language import LanguageCode
from src.domain.llm import FinishReason, ProviderCapabilities
from src.domain.native_format import NativeFormat
from src.domain.user import PerformanceTier, UserBotConfig
from src.ports.letter_reader_port import LetterReaderPort
from src.ports.llm_port import AgentExecutionContext
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from tests.support.model_settings import resolving
from tests.unit.agents.drive_model_fakes import ScriptedLLM, prompt_builder, reply

PROFILE = "inbox_secretary_money_transaction"
RECORD = "**1 · Receipt.** Ferretería El Tornillo Feliz, invoice FA-0137."
PARTS = (LetterPart(text="<external_content>invoice FA-0137</external_content>"),)
PDF = NativeFormat("application/pdf", 1024, 10)


def _ctx(primary):
    return AgentExecutionContext(
        agent_type="inbox_secretary", provider=primary, model_name="gpt-6-luna", tier=PerformanceTier.ECO,
        capabilities=ProviderCapabilities(), provider_name="openai", resilience_port=InMemoryProviderResilience())


def _runner(script, user_missing=False, quota=None, store=None):
    llm = ScriptedLLM(script)
    llm.native_formats = lambda model: (PDF,) if model == "gpt-6-luna" else ()   # type: ignore[method-assign]
    users = AsyncMock()
    users.get_user.return_value = None if user_missing else SimpleNamespace(account_id=None, config=UserBotConfig())
    contexts = MagicMock()
    contexts.build.return_value = _ctx(llm)
    languages = AsyncMock()
    languages.resolve_ui_language.return_value = LanguageCode.EN
    runner = InboxSecretaryRunner(contexts, users, prompt_builder(), languages, quota_service=quota,
                                  prompt_content_store=store, effective_config=resolving(users))
    return runner, llm, contexts


async def _read(runner, deadline_in: float = 60.0):
    return await runner.read("usr-1", "acc-1", profile=PROFILE, parts=PARTS, notes="## Letter 7c41e09a",
                             deadline_at=time.time() + deadline_in)


def test_it_is_the_port():
    assert issubclass(InboxSecretaryRunner, LetterReaderPort)


async def test_a_read_letter_is_ok_billed_to_the_account_and_the_row_flushed():
    quota, store = AsyncMock(), AsyncMock()
    runner, llm, contexts = _runner([reply(text=RECORD)], quota=quota, store=store)
    reading = await _read(runner)
    assert (reading.status, reading.markdown, reading.cut) == (ReadingStatus.OK, RECORD, False)
    assert contexts.build.call_args.args[0] == "inbox_secretary"
    assert quota.record_usage.await_args.kwargs["account_id"] == "acc-1"
    store.flush.assert_awaited()


async def test_an_answer_at_the_output_limit_is_kept_and_marked_cut():
    runner, _, _ = _runner([reply(text=RECORD, finish=FinishReason.MAX_TOKENS)])
    reading = await _read(runner)
    assert reading.status is ReadingStatus.OK and reading.cut


@pytest.mark.parametrize("script, status", [
    ([LLMClientError("refused", http_status=400)], ReadingStatus.REFUSED),
    ([LLMClientError("too large", http_status=413)], ReadingStatus.REFUSED),
    ([reply(text="", finish=FinishReason.SAFETY)], ReadingStatus.REFUSED),
    ([reply(text=""), reply(text="")], ReadingStatus.REFUSED),
    ([LLMRateLimitError("429", http_status=429)], ReadingStatus.UNAVAILABLE),
    ([LLMAccountError("billing", http_status=400)], ReadingStatus.UNAVAILABLE),
    ([LLMServerError("500", http_status=500)], ReadingStatus.UNAVAILABLE),
])
async def test_outcomes(script, status):
    runner, _, _ = _runner(script)
    assert (await _read(runner)).status is status


async def test_a_missing_user_and_a_passed_deadline_are_unavailable_without_a_call():
    runner, llm, _ = _runner([reply(text=RECORD)], user_missing=True)
    assert (await _read(runner)).status is ReadingStatus.UNAVAILABLE and llm.requests == []
    runner, llm, _ = _runner([reply(text=RECORD)])
    assert (await _read(runner, deadline_in=-1)).status is ReadingStatus.UNAVAILABLE and llm.requests == []


async def test_the_native_formats_are_the_users_models():
    runner, _, _ = _runner([])
    assert await runner.native_formats("usr-1") == (PDF,)
