"""CoachingCallReaderAgent: the request carries the talk and the instruction it was given, on the project's own setting; the
answer is read whole or not at all; the first reading is short. `CoachingOneCall` takes one source of an instruction. The rig
is the plan checker's: the real context builder over scripted providers. The talk is invented."""
import json
from functools import partial

import pytest

from src.agents.coaching_call_reader_agent import (AGENT_TYPE, CALL_READER_INVALID_OUTPUT, CallReading, call_message,
                                                   create_coaching_call_reader_agent)
from src.domain.agent import AgentStatus
from src.domain.coaching_types.learning.call_marks import Mark, read_marks
from src.domain.coaching_types.learning.call_reading_texts import RESPONSE_SCHEMA, call_reading_instruction
from src.domain.project_spend import ProjectBillingTag, ProjectSpendKind
from src.infrastructure.agent_config import COACHING_CALL_READER
from src.infrastructure.coaching_one_call import CoachingOneCall
from src.infrastructure.task_execution_resolver import TaskExecutionResolver
from tests.support.scripted_llm import text
from tests.unit.agents.test_coaching_plan_checker_agent import CLAUDE, SLUG, CheckerRig

TALK = "TUTOR: ¿La llave no gira?\nLEARNER 1: No entiendo"
ENTRY = {"n": 1, "followed": "no", "helped": "simpler", "said": "nothing", "mistakes": []}


class Reader(CheckerRig):
    def agent(self, in_a_hurry=True):  # type: ignore[override]
        return create_coaching_call_reader_agent(
            user_id="u1", execution_context=self.context_builder.build("smart", self.config),
            resolver=TaskExecutionResolver(self.context_builder), user_config=self.config,
            reading=CallReading(call_reading_instruction("Spanish"), partial(read_marks, count=1), RESPONSE_SCHEMA, in_a_hurry))

    async def read(self, **kwargs):
        return await self.agent(**kwargs).process(call_message("u1", "a1", SLUG, CLAUDE, TALK, "learning"))


def answer(*entries):
    return text(json.dumps({"answers": list(entries)}))


async def test_the_talk_goes_with_the_given_instruction_on_the_projects_setting_and_no_stored_prompt_is_asked_for():
    rig = Reader()
    rig.llms["claude"].script = [answer(ENTRY)]
    response = await rig.read()
    assert response.status is AgentStatus.SUCCESS and response.result == (Mark(1, "no", "nothing", (), "simpler"),)
    [request] = rig.llms["claude"].requests
    [message] = request.messages
    assert message.parts[0].text == TALK and message.request_local
    assert request.system_instruction == call_reading_instruction("Spanish") and rig.prompt.calls == []
    assert (request.model_name, request.thinking) == ("claude-performance", "high")
    assert request.response_schema == RESPONSE_SCHEMA and request.no_model_fallback and not request.tools


@pytest.mark.parametrize("in_a_hurry, call_s, run_ms", [
    (True, COACHING_CALL_READER.first_call_timeout_s, COACHING_CALL_READER.first_timeout_ms),
    (False, COACHING_CALL_READER.call_timeout_s, COACHING_CALL_READER.timeout_ms)])
async def test_the_reading_the_review_waits_for_is_the_short_one(in_a_hurry, call_s, run_ms):
    rig = Reader()
    rig.llms["claude"].script = [answer(ENTRY)]
    await rig.read(in_a_hurry=in_a_hurry)
    [request] = rig.llms["claude"].requests
    assert request.timeout == call_s and rig.agent(in_a_hurry).config.timeout_ms == run_ms
    assert COACHING_CALL_READER.first_timeout_ms * 2 < COACHING_CALL_READER.timeout_ms


async def test_an_answer_that_does_not_read_is_asked_for_again_and_then_fails():
    rig = Reader()
    rig.llms["claude"].script = [answer({**ENTRY, "n": 2}), answer(ENTRY)]
    assert (await rig.read()).status is AgentStatus.SUCCESS
    assert "n is the number of an answer, 1 to 1" in rig.llms["claude"].requests[1].messages[-1].parts[0].text
    rig = Reader()
    rig.llms["claude"].script = [answer()] * 3
    response = await rig.read()
    assert response.status is AgentStatus.FAILED and str(response.error).startswith(CALL_READER_INVALID_OUTPUT)


def test_the_reading_is_the_projects_own_cost():
    agent = Reader().agent()
    message = call_message("u1", "a1", SLUG, CLAUDE, TALK)
    assert agent._project_billing_tag(message) == ProjectBillingTag(user_id="u1", slug=SLUG, kind=ProjectSpendKind.TALK_READ)
    assert agent.agent_id == f"{AGENT_TYPE}_agent_u1" and message.context["suppress_transient_retry"]


@pytest.mark.parametrize("source", [{}, {"instruction": "  "}, {"prompt_builder": object()},
                                    {"prompt_builder": object(), "prompt_agent_type": "toy", "instruction": "Toy text"}])
def test_a_call_with_no_source_of_its_instruction_or_with_two_is_refused(source):
    with pytest.raises(ValueError, match="one of them"):
        CoachingOneCall(resolver=None, user_config=None, log_name="Toy", prompt_unavailable="TOY_A", invalid_output="TOY_B",
                        max_tokens=1, call_timeout_s=1, max_parse_retries=0, read_answer=dict, response_schema={}, **source)
