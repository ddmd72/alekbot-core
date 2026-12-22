"""`learner_record`'s `bind_tutor` in a Smart run of a Learning project (owner decision R3): the owner's own turn binds
the voice tutor to the run's project and says which project lost it; a failed binding is refused; a background run
never binds."""

from src.domain.agent import AgentStatus
from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL, REASON_TUTOR_UNAVAILABLE
from src.domain.coaching_types.learning.tutor_binding import TutorBinding
from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
from tests.support.scripted_llm import ScriptedLLM, tool_results, tools
from tests.support.tool_e2e import smart_rig
from tests.unit.agents.core.test_smart_project_catalogue import _World
from tests.unit.agents.core.test_smart_project_cache_prefix import (
    OWN, SETTING, SLUG, USER, ZONE, _owner_message, _system_message,
)
from tests.unit.agents.core.turn_key_world import KEY, ProjectPromptBuilder

BIND = {"op": "bind_tutor"}


class _Users:
    """The one user-store call the binding makes; `outcome` is what the store answers."""

    def __init__(self, outcome: TutorBinding) -> None:
        self.outcome, self.calls = outcome, []

    async def bind_tutor_project(self, user_id: str, slug: str) -> TutorBinding:
        self.calls.append((user_id, slug))
        return self.outcome


async def _run(users, message, binding="service"):
    world = _World()
    await world.sessions.create_project(USER, SLUG, "learning", SETTING)
    llm = ScriptedLLM([tools((LEARNER_RECORD_TOOL, BIND)), tools(("deliver_response", {"response": "Bound."}))])
    service = TutorBindingService(users) if binding == "service" else None
    agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                      user_timezone=ZONE, project_prompts=world.prompts, workspace_service=world.service,
                      turn_key_source=lambda: KEY, tutor_binding=service)
    response = await agent.execute(message)
    assert response.status == AgentStatus.SUCCESS
    return dict(tool_results(llm))[LEARNER_RECORD_TOOL]


async def test_the_owners_turn_binds_the_tutor_to_the_runs_project_and_names_the_one_that_lost_it():
    users = _Users(TutorBinding(bound=True, previous="palavras-old"))
    result = await _run(users, _owner_message(OWN[0]))
    assert users.calls == [(USER, SLUG)]
    assert SLUG in result and "palavras-old" in result


async def test_a_binding_the_store_does_not_make_is_refused_as_unavailable():
    users = _Users(TutorBinding(bound=False))
    result = await _run(users, _owner_message(OWN[0]))
    assert users.calls == [(USER, SLUG)]
    assert REASON_TUTOR_UNAVAILABLE in result


async def test_a_background_run_never_binds():
    users = _Users(TutorBinding(bound=True))
    result = await _run(users, _system_message())
    assert users.calls == [] and "only the learner binds" in result


async def test_a_run_without_the_binding_service_never_binds():
    result = await _run(None, _owner_message(OWN[0]), binding=None)
    assert "only the learner binds" in result


async def test_a_bind_made_without_a_service_is_refused():
    bind = smart_rig(ScriptedLLM([]), user_id=USER)._tutor_bind(USER, SLUG)
    assert REASON_TUTOR_UNAVAILABLE in await bind()
