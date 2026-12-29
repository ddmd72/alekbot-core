"""The plan check asks its type's policy what to run on (decisions/project_type_policy.md): the project's own setting unless the
type names another for the first delivery. The task, the checker agent and the store are the real ones
(`test_coaching_plan_check_task.CheckWorld`)."""
import pytest

from src.domain.exceptions import LLMServerError
from src.domain.project_policy import BackgroundWork, ProjectPolicy
from tests.unit.agents.test_coaching_plan_checker_agent import CLAUDE, GROK, answer
from tests.unit.coaching.test_coaching_plan_check_task import CheckWorld, toy
from tests.unit.coaching.write_world import programme_item


@pytest.mark.parametrize("works, on_the_other, on_its_own", [
    ((), 0, 2),
    ((BackgroundWork.CALL_REVIEW, BackgroundWork.CALL_READING), 0, 2),      # what the Learning type names
    ((BackgroundWork.PLAN_CHECK,), 1, 1),
])
async def test_a_check_runs_on_the_projects_own_setting_unless_the_type_names_one_for_its_first_delivery(
        kit_db, works, on_the_other, on_its_own):
    world, down = CheckWorld(kit_db), LLMServerError("toy provider down")
    await world.programme(setting=CLAUDE)
    world.task._policy_of = lambda project_type: ProjectPolicy({w: GROK for w in works} if project_type == toy.PACKAGE else {})
    await world.write("plan", programme_item())
    world.script(*[down, answer()][-on_its_own:])
    world.script(down, provider="grok")
    assert (await world.deliver(retries=0))[1] == 503
    assert (await world.deliver(retries=1))[1] == 200
    assert (len(world.requests("grok")), len(world.requests())) == (on_the_other, on_its_own)
