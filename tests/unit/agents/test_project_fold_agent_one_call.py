"""The fold's heavy call runs once (PROJECT_CHANNELS_RFC §5.5): an answer that is no fold object fails the call with
`fold_invalid_output` after one request; it is never asked for again, since a second request would pay the whole
session's input again. The world is `test_project_fold_agent`'s."""
from src.agents.project_fold_agent import FOLD_INVALID_OUTPUT
from src.domain.agent import AgentStatus
from tests.support.scripted_llm import ScriptedLLM
from tests.unit.agents.test_project_fold_agent import FOLD, SLUG, envelope, run_fold, tools, world  # noqa: F401


async def test_an_answer_that_is_no_fold_object_fails_after_one_request(world):  # noqa: F811
    await world.owner_turn()
    llm = ScriptedLLM([envelope("{not json"), envelope(FOLD)])
    response, _ = await run_fold(world, llm)
    assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}:")
    assert len(llm.requests) == 1
    assert await world.store.get_pending_fold("u1", SLUG) is None


async def test_a_tool_call_instead_of_an_answer_fails_after_one_request(world):  # noqa: F811
    await world.owner_turn()
    llm = ScriptedLLM([tools(("workspace", {"op": "view", "path": f"projects/{SLUG}/state.md"})), envelope(FOLD)])
    response, _ = await run_fold(world, llm)
    assert response.status == AgentStatus.FAILED and FOLD_INVALID_OUTPUT in response.error
    assert len(llm.requests) == 1
