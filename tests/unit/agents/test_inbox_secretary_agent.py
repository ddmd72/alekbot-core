"""InboxSecretaryAgent (decisions/inbox_secretary.md): one letter in (the code's notes, the letter's marked text, its
native files by path), free Markdown out; the box's prompt profile with the owner's language as a block and no
biography, directives or user overrides; an answer at the output limit kept and marked cut; an empty answer asked once
more, then a refusal of the letter; a safety stop a refusal; provider failures sorted by the shared error split.

Invented cast: Alex Doe's letter from the hardware shop Ferretería El Tornillo Feliz, invoice FA-0137."""
import pytest

from src.agents.inbox_secretary_agent import AGENT_TYPE, InboxSecretaryAgent
from src.domain.agent import AgentConfig
from src.domain.drive_extraction import DriveModelUnavailable
from src.domain.exceptions import LLMClientError, LLMRateLimitError
from src.domain.inbox_secretary import LetterPart
from src.domain.language import LanguageCode
from src.domain.llm import FinishReason
from src.infrastructure.agent_config import INBOX_SECRETARY
from src.infrastructure.model_call_errors import DriveInputRefused, DriveOutputInvalid
from tests.unit.agents.drive_model_fakes import PROMPT, ScriptedLLM, context, prompt_builder, reply

PROFILE = "inbox_secretary_money_transaction"
NOTES = "## Letter 7c41e09a · received 2026-10-02 08:14\nFrom: test-client"
RECORD = "**1 · Receipt.** Ferretería El Tornillo Feliz, invoice FA-0137."
PARTS = (LetterPart(text="<external_content>invoice FA-0137</external_content>"),
         LetterPart(path="/tmp/receipt.jpg", mime="image/jpeg", name="IMG_0412.jpg"))


def _agent(script, builder=None, thinking=None):
    llm = ScriptedLLM(script)
    agent = InboxSecretaryAgent(AgentConfig(agent_id="inbox_secretary_usr-1", agent_type=AGENT_TYPE),
                                context(llm), builder or prompt_builder(), thinking=thinking)
    return agent, llm


async def _read(agent):
    return await agent.read(profile=PROFILE, parts=PARTS, notes=NOTES, language=LanguageCode.EN,
                            account_id="acc-1")


async def test_the_letter_goes_as_notes_parts_and_the_task_and_the_markdown_comes_back():
    agent, llm = _agent([reply(text=RECORD)])
    answer = await _read(agent)
    assert (answer.markdown, answer.cut) == (RECORD, False)
    req = llm.requests[0]
    notes, text, image, task = req.messages[0].parts
    assert notes.text == NOTES and text.text == PARTS[0].text
    assert image.file_data == {"path": "/tmp/receipt.jpg", "mime_type": "image/jpeg", "name": "IMG_0412.jpg"}
    assert task.text and task.file_data is None
    assert req.system_instruction == PROMPT and req.response_mime_type is None and req.tools is None
    assert req.max_tokens == INBOX_SECRETARY.max_tokens and req.timeout == INBOX_SECRETARY.call_timeout_s
    assert req.thinking == "low" and req.allow_provider_storage is False


async def test_the_prompt_is_the_boxs_profile_with_the_owners_language_and_nothing_of_the_user():
    builder = prompt_builder()
    agent, _ = _agent([reply(text=RECORD)], builder)
    await _read(agent)
    builder.build_for_agent.assert_awaited_once_with(
        agent_type=PROFILE, user_id=None, account_id=None, include_biographical=False, include_directives=False,
        extra_static_blocks=['owner_language {\n    iso_639_1: "en"\n}'])


async def test_a_user_thinking_setting_wins():
    agent, llm = _agent([reply(text=RECORD)], thinking="medium")
    await _read(agent)
    assert llm.requests[0].thinking == "medium"


async def test_an_answer_at_the_output_limit_is_kept_and_marked_cut():
    agent, _ = _agent([reply(text=RECORD, finish=FinishReason.MAX_TOKENS)])
    answer = await _read(agent)
    assert (answer.markdown, answer.cut) == (RECORD, True)


async def test_an_empty_answer_is_asked_once_more_then_refused():
    agent, llm = _agent([reply(text="  "), reply(text=RECORD)])
    assert (await _read(agent)).markdown == RECORD and len(llm.requests) == 2
    agent, llm = _agent([reply(text=""), reply(text="")])
    with pytest.raises(DriveOutputInvalid):
        await _read(agent)
    assert len(llm.requests) == INBOX_SECRETARY.max_empty_retries + 1


async def test_a_safety_stop_and_a_400_refuse_the_letter():
    agent, _ = _agent([reply(text="", finish=FinishReason.SAFETY)])
    with pytest.raises(DriveInputRefused):
        await _read(agent)
    agent, _ = _agent([LLMClientError("bad file", http_status=400)])
    with pytest.raises(DriveInputRefused):
        await _read(agent)


async def test_a_rate_limit_and_a_missing_prompt_are_outages():
    agent, _ = _agent([LLMRateLimitError("slow down")])
    with pytest.raises(DriveModelUnavailable):
        await _read(agent)
    agent, llm = _agent([reply(text=RECORD)], prompt_builder(prompt="class X extends Agent {}"))
    with pytest.raises(DriveModelUnavailable):
        await _read(agent)
    assert llm.requests == []
