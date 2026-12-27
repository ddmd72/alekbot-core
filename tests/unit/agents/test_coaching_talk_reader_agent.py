"""CoachingTalkReaderAgent: the request carries the language, the brick lines and the talk on the project's own setting;
the answer is read whole or not at all, asked for again when malformed and then failed.

The rig is the plan checker's: the real context builder over scripted providers. Every value is a toy marker."""
import json
from typing import Any, Dict

import pytest

from src.agents.agent_runtime import AgentRuntime
from src.agents.coaching_talk_reader_agent import (AGENT_TYPE, RESPONSE_SCHEMA, TALK_INVALID_OUTPUT,
                                                   TALK_PROMPT_UNAVAILABLE, create_coaching_talk_reader_agent,
                                                   read_talk_answer, talk_message)
from src.domain.agent import AgentStatus
from src.domain.exceptions import LLMServerError
from src.domain.llm import UsageMetadata
from src.domain.project_spend import ProjectBillingTag, ProjectSpendKind
from src.infrastructure.agent_config import COACHING_TALK_READER
from src.infrastructure.task_execution_resolver import TaskExecutionResolver
from tests.support.prod_graph import USER_ID, prod_graph  # noqa: F401  (the fixture)
from tests.support.scripted_llm import text
from tests.unit.agents.test_coaching_plan_checker_agent import CLAUDE, SLUG, CheckerPrompt, CheckerRig, SpendLog

QUOTE = {"m": 2, "text": "toy learner words", "shows": "right", "copied": False}
ENTRY = {"id": "G1", "mark": "right", "covers": "part", "missing": "toy corner", "quotes": [QUOTE]}
TALK = "M1 tutor: toy ask\n\nM2 learner: toy"


def answer(*entries: Dict[str, Any]) -> Any:
    return text(json.dumps({"bricks": list(entries)}))


class Reader(CheckerRig):
    def agent(self, user_id: str = "u1") -> Any:  # type: ignore[override]
        return create_coaching_talk_reader_agent(
            user_id=user_id, execution_context=self.context_builder.build("smart", self.config),
            prompt_builder=self.prompt, resolver=TaskExecutionResolver(self.context_builder), user_config=self.config)

    async def read(self, agent: Any = None) -> Any:
        return await (agent or self.agent()).process(talk_message(
            "u1", "a1", SLUG, CLAUDE, "Toyish", ["G1 toy form", "F1 toy block"], TALK))


async def test_one_message_of_language_bricks_and_talk_on_the_projects_setting():
    rig = Reader()
    rig.llms["claude"].script = [answer(ENTRY)]
    response = await rig.read()
    assert response.status is AgentStatus.SUCCESS and response.result == {"bricks": [ENTRY]}
    [request] = rig.llms["claude"].requests
    [message] = request.messages
    assert message.parts[0].text == (
        f"The language: Toyish\n\n# The bricks\nG1 toy form\nF1 toy block\n\n# The talk\n{TALK}")
    assert (request.model_name, request.thinking) == ("claude-performance", "high")
    assert request.response_schema == RESPONSE_SCHEMA and request.response_mime_type == "application/json"
    assert request.no_model_fallback and not request.tools and message.request_local
    assert request.max_tokens == COACHING_TALK_READER.max_tokens
    [asked] = rig.prompt.calls
    assert asked["agent_type"] == AGENT_TYPE and asked["user_id"] is None


async def test_a_talk_that_shows_nothing_is_an_empty_list():
    rig = Reader()
    rig.llms["claude"].script = [answer()]
    assert (await rig.read()).result == {"bricks": []}


def _entry(**changed: Any) -> Dict[str, Any]:
    return {**ENTRY, **changed}


def _quoting(**changed: Any) -> Dict[str, Any]:
    return _entry(quotes=[{**QUOTE, **changed}])


@pytest.mark.parametrize("data", [
    [], {}, {"bricks": {}}, {"bricks": [], "note": "toy"},
    {"bricks": ["G1"]},
    {"bricks": [{k: v for k, v in ENTRY.items() if k != "missing"}]},
    {"bricks": [_entry(extra="toy")]},
    {"bricks": [_entry(id=" ")]},
    {"bricks": [_entry(mark="fine")]},
    {"bricks": [_entry(covers="most")]},
    {"bricks": [_entry(missing=None)]},
    {"bricks": [_entry(quotes=None)]},
    {"bricks": [_entry(quotes=["toy"])]},
    {"bricks": [_entry(quotes=[{k: v for k, v in QUOTE.items() if k != "copied"}])]},
    {"bricks": [_quoting(m="M2")]},
    {"bricks": [_quoting(m=True)]},
    {"bricks": [_quoting(text="")]},
    {"bricks": [_quoting(shows="doubtful")]},
    {"bricks": [_quoting(copied="false")]},
    {"bricks": [ENTRY, _entry(mark="fine")]},      # one bad entry refuses the whole answer
])
def test_an_answer_that_is_not_the_shape_is_refused_whole(data):
    with pytest.raises(ValueError):
        read_talk_answer(data)


def test_the_quote_is_kept_letter_for_letter_and_the_refusal_repeats_no_word_of_it():
    spaced = _quoting(text=" toy  words ")
    assert read_talk_answer({"bricks": [spaced]})["bricks"][0]["quotes"][0]["text"] == " toy  words "
    with pytest.raises(ValueError) as refused:
        read_talk_answer({"bricks": [_quoting(shows="toy-secret")]})
    assert "toy-secret" not in str(refused.value) and "entry 1, quote 1" in str(refused.value)


async def test_a_malformed_answer_is_asked_again_with_what_was_wrong():
    rig = Reader()
    rig.llms["claude"].script = [answer(_entry(mark="fine")), answer(ENTRY)]
    response = await rig.read()
    assert response.result == {"bricks": [ENTRY]}
    again = rig.llms["claude"].requests[1]
    assert [m.role for m in again.messages] == ["user", "model", "user"]
    assert "entry 1: mark" in again.messages[2].parts[0].text


async def test_answers_that_stay_malformed_fail_and_nothing_of_them_comes_back():
    rig = Reader()
    rig.llms["claude"].script = [answer(ENTRY, _entry(mark="fine"))] * 5
    response = await rig.read()
    assert response.status is not AgentStatus.SUCCESS and response.error.startswith(TALK_INVALID_OUTPUT)
    assert response.result is None and len(rig.calls()) == COACHING_TALK_READER.max_parse_retries + 1


@pytest.mark.parametrize("prompt, dropped", [
    (CheckerPrompt("cognitive_process {}"), [AGENT_TYPE]),     # a token is missing
    (CheckerPrompt(fail=True), []),                            # the assembly fails
])
async def test_a_prompt_that_cannot_be_assembled_whole_makes_no_call(prompt, dropped):
    rig = Reader(prompt)
    response = await rig.read()
    assert response.error.startswith(TALK_PROMPT_UNAVAILABLE) and rig.calls() == []
    assert rig.prompt.invalidated == dropped


async def test_an_unavailable_model_fails_the_reading_on_the_projects_provider_alone():
    rig = Reader()
    rig.llms["claude"].script = [LLMServerError("toy provider down")] * 5
    response = await rig.read()
    assert response.status is not AgentStatus.SUCCESS and rig.calls() == ["claude"]


async def test_a_reading_is_recorded_as_its_projects_talk_read_spend():
    rig, spend = Reader(), SpendLog()
    done = answer()
    done.usage_metadata = UsageMetadata(prompt_tokens=10, completion_tokens=30, total_tokens=40)
    rig.llms["claude"].script = [done]
    agent = rig.agent()
    agent.bind_runtime(AgentRuntime(project_spend=spend))
    assert (await rig.read(agent)).status is AgentStatus.SUCCESS
    assert spend.records == [ProjectBillingTag("u1", SLUG, ProjectSpendKind.TALK_READ)]


@pytest.mark.slow
async def test_the_factory_builds_a_bound_unrouted_reader(prod_graph):  # noqa: F811
    app = prod_graph.app
    agent = await app.agent_factory.build_coaching_talk_reader_agent(USER_ID)
    assert (agent.agent_id, agent.agent_type) == (f"{AGENT_TYPE}_agent_{USER_ID}", AGENT_TYPE)
    assert agent.config.timeout_ms == COACHING_TALK_READER.timeout_ms
    assert agent._quota_service is not None and agent._prompt_content_store is app.agent_factory.prompt_content_store
    assert app.coordinator.get_agent(agent.agent_id) is None             # never routed
