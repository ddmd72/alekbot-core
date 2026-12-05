"""PlaybookSelectorAgent: one cheap structured call chooses the entries that apply now; any failure chooses nothing.
The model is scripted; the agent's own call, parsing, retry and schema run for real."""
import json
from typing import Any, List

import pytest

from src.agents.playbook_selector_agent import AGENT_TYPE, PlaybookSelectorAgent
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.project_prompt import own_text
from src.ports.prompt_builder_port import PromptBuilderPort
from tests.support.scripted_llm import ScriptedLLM, execution_context, text

CHOICES = ["common/asked.md", "goal/step.md"]
BLOCK = "Group folder: goal/\n\n- `step.md` — when a step is reported"


class _Builder(PromptBuilderPort):
    def __init__(self, error: Exception = None) -> None:
        self.error, self.calls = error, []

    async def preload_components(self): return None
    def invalidate_cache(self, *a, **k): return None
    def invalidate_biographical_cache(self, *a, **k): return None
    def get_cache_stats(self): return {}
    def merge_enriched_context_with_biographical(self, *a, **k): return None

    async def build_for_agent(self, agent_type, **kwargs):
        self.calls.append((agent_type, kwargs))
        if self.error:
            raise self.error
        return "SELECTOR PROMPT"


def _answer(*entries: str) -> str:
    return json.dumps({"entries": list(entries)})


def _agent(script: List[Any], builder=None):
    llm = ScriptedLLM([text(t) if isinstance(t, str) else t for t in script])
    builder = builder or _Builder()
    agent = PlaybookSelectorAgent(AgentConfig(agent_id="sel", agent_type=AGENT_TYPE),
                                  execution_context(llm, AGENT_TYPE), builder)
    return agent, llm, builder


async def _select(agent, choices=CHOICES, message="the roof is done", last="shall I order felt?"):
    return await agent.select(group_block=BLOCK, choices=choices, owner_message=message, last_reply=last,
                              user_id="usr-1", account_id="acc-1")


async def test_a_valid_answer_is_the_chosen_entries_in_order_without_repeats():
    agent, llm, _ = _agent([_answer("goal/step.md", "common/asked.md", "goal/step.md")])
    assert await _select(agent) == ["goal/step.md", "common/asked.md"]
    assert llm.pending() == 0


async def test_an_empty_choice_is_a_valid_answer():
    agent, _, _ = _agent([_answer()])
    assert await _select(agent) == []


async def test_the_request_carries_the_schema_the_inputs_and_the_prompt_build():
    agent, llm, builder = _agent([_answer("goal/step.md")])
    await _select(agent, message="I said '''quote", last="reply")
    [request] = llm.requests
    assert request.response_mime_type == "application/json" and request.tools == []
    assert request.response_schema["properties"]["entries"]["items"]["enum"] == CHOICES
    assert request.system_instruction == "SELECTOR PROMPT"
    sent = request.messages[0].parts[0].text
    assert own_text("I said '''quote") in sent and "last_reply: '''\nreply\n'''" in sent and "'''quote" not in sent
    [(agent_type, kwargs)] = builder.calls
    assert agent_type == AGENT_TYPE and kwargs["extra_static_blocks"] == [BLOCK]
    assert (kwargs["user_id"], kwargs["account_id"]) == ("usr-1", "acc-1")


async def test_no_choices_makes_no_call():
    agent, llm, builder = _agent([])
    assert await _select(agent, choices=[]) == [] and llm.requests == [] and builder.calls == []


async def test_a_prompt_that_cannot_be_built_chooses_nothing():
    agent, llm, _ = _agent([], _Builder(RuntimeError("no profile")))
    assert await _select(agent) == [] and llm.requests == []


async def test_a_failed_call_chooses_nothing():
    agent, llm, _ = _agent([RuntimeError("provider down")])
    assert await _select(agent) == [] and len(llm.requests) == 1


@pytest.mark.parametrize("bad", ["not json", "[]", json.dumps({"entries": "goal/step.md"}), json.dumps({"other": []}),
                                 _answer("area/unknown.md"), json.dumps({"entries": [3]})])
async def test_an_invalid_answer_is_retried_once_with_the_reason_then_chosen_from(bad):
    agent, llm, _ = _agent([bad, _answer("goal/step.md")])
    assert await _select(agent) == ["goal/step.md"]
    retry = llm.requests[1].messages
    assert [m.role for m in retry] == ["user", "model", "user"] and retry[1].parts[0].text == bad


async def test_an_answer_still_invalid_after_the_retry_chooses_nothing():
    agent, llm, _ = _agent(["nope", "still nope"])
    assert await _select(agent) == [] and len(llm.requests) == 2


async def test_a_failed_retry_chooses_nothing():
    agent, _, _ = _agent(["nope", RuntimeError("down")])
    assert await _select(agent) == []


async def test_a_reply_without_text_counts_as_invalid():
    agent, llm, _ = _agent([_answer("goal/step.md")])
    llm.script.insert(0, text(""))
    assert await _select(agent) == ["goal/step.md"]


class TestAsAnAgent:
    async def test_can_handle_needs_a_group_block(self):
        agent, _, _ = _agent([])
        def msg(payload):
            return AgentMessage.create(sender="x", recipient="sel", intent=AgentIntent.QUERY, payload=payload,
                                       context={})
        assert await agent.can_handle(msg({"group_block": BLOCK})) is True
        assert await agent.can_handle(msg({"text": "hi"})) is False

    async def test_execute_returns_the_entries(self):
        agent, _, _ = _agent([_answer("common/asked.md")])
        message = AgentMessage.create(
            sender="x", recipient="sel", intent=AgentIntent.QUERY, context={"user_id": "usr-1", "account_id": "acc-1"},
            payload={"group_block": BLOCK, "choices": CHOICES, "owner_message": "hi", "last_reply": "hello"})
        response = await agent.execute(message)
        assert response.status == AgentStatus.SUCCESS and response.result == {"entries": ["common/asked.md"]}


async def test_the_history_block_comes_before_the_owner_message_in_the_exact_format():
    from src.domain.playbook import PlaybookHistoryTurn
    agent, llm, _ = _agent([_answer()])
    history = [PlaybookHistoryTurn("first words", "first answer"), PlaybookHistoryTurn("", "event message")]
    await agent.select(group_block=BLOCK, choices=CHOICES, owner_message="now", last_reply="event message",
                       user_id="usr-1", account_id="acc-1", history=history)
    sent = llm.requests[0].messages[0].parts[0].text
    assert sent == ("history: '''\nowner: first words\nmain model: first answer\n\n"
                    "main model, on an event: event message\n'''\n\n"
                    "owner_message: '''\nnow\n'''\n\nlast_reply: '''\nevent message\n'''")


async def test_no_history_means_no_block():
    agent, llm, _ = _agent([_answer()])
    await _select(agent)
    assert not llm.requests[0].messages[0].parts[0].text.startswith("history")
