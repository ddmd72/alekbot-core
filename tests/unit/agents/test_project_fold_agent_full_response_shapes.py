"""What the fold agent makes of a reply whose `full_response` is not the fold as JSON text
(decisions/project_fold_cached_retry.md): a JSON value there is a shape fault of the answer, never an error of the
call (an error would answer 503 and a redelivery would pay the whole session again); a reply with no fold text in
`full_response` is told so, since the model cannot see what it sent. The world is `test_project_fold_agent`'s."""
import json

from src.domain.agent import AgentStatus
from src.domain.project_fold_request import FOLD_INVALID_OUTPUT
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.unit.agents.test_project_fold_agent import FOLD, SLUG, envelope, world  # noqa: F401 — `world` is a fixture
from tests.unit.agents.test_project_fold_agent_cached_retry import answered, run_fold, said

WRAPPER = "<external_content "


def object_in_full_response():
    """Claude's `deliver_response` whose envelope carries the fold as a JSON object, not as JSON text."""
    return tools(("deliver_response", {"response": json.dumps(
        {"full_response": FOLD, "response_summary": "Session folded.", "rich_content": None, "link_list": []})}))


def bare_fold_object():
    """Claude's `deliver_response` whose `response` is the fold object itself, with no envelope: no full_response."""
    return tools(("deliver_response", {"response": FOLD}))


async def test_an_object_in_full_response_is_a_shape_fault_of_the_answer_not_an_error(world):  # noqa: F811
    await world.owner_turn()
    llm = ScriptedLLM([answered(object_in_full_response(), None)])
    response = await run_fold(world, llm)
    assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}:")
    assert "not_text" in response.error and "no retry (no_usage)" in response.error
    assert len(llm.requests) == 1


async def test_an_object_in_full_response_is_shown_back_as_read_and_asked_for_as_text(world):  # noqa: F811
    await world.owner_turn()
    llm = ScriptedLLM([answered(object_in_full_response()), answered(envelope(FOLD))])
    response = await run_fold(world, llm)
    assert response.status == AgentStatus.SUCCESS and response.result.calls == 2
    first, retry = llm.requests
    answer, correction = retry.messages[len(first.messages):]
    assert answer.role == "model" and json.loads(said(answer)) == FOLD
    body = said(correction)
    assert "what code took out of your latest reply's full_response" in body
    assert "full_response held a JSON object, not text" in body


async def test_no_fold_text_in_full_response_says_where_code_looked_and_shows_no_data_block(world):  # noqa: F811
    await world.owner_turn()
    llm = ScriptedLLM([answered(bare_fold_object()), answered(envelope(FOLD))])
    response = await run_fold(world, llm)
    assert response.status == AgentStatus.SUCCESS
    first, retry = llm.requests
    [correction] = retry.messages[len(first.messages):]
    body = said(correction)
    assert "Code found no fold text in your latest reply" in body and "full_response" in body
    assert WRAPPER not in body and "empty" not in body
    assert "no_fold_text" not in body
    assert llm.unanswered == 0 and SLUG
