"""The fold's parts as composition builds them (`project_fold_setup.py`): a policy that names a pass the program does not have
stops the start, and the prompt log is flushed after each request of a pass, since the CPU is throttled once `/worker` answered."""
from types import SimpleNamespace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.project_fold_setup import build_project_fold, make_ask_pass
from src.domain.agent import AgentResponse
from src.domain.project_fold_pass import PassCall
from src.domain.project_spend import ProjectSpendKind
from src.domain.project_template import TemplateError
from src.services.coaching.talk_pass import TalkPass

SHIPPED = load_project_packages(PROJECT_PACKAGES_ROOT)
CALL = PassCall("toy", lambda answer: None, ProjectSpendKind.TALK_READ, 600.0)


def _build(*names):
    projects = SimpleNamespace(store=object(), packages=SHIPPED, sessions=SimpleNamespace(hints_stay=frozenset()))
    return build_project_fold(projects=projects, workspace=object(), workspace_store=object(), factory=object(),
                              passes=lambda archive: [SimpleNamespace(name=name) for name in names])


def test_the_shipped_types_name_only_passes_the_program_has():
    assert _build("other", TalkPass.name).side.passes is not None


@pytest.mark.parametrize("had, listed", [(("other",), "other"), ((), "none")])
def test_a_pass_the_program_does_not_have_stops_the_start_by_type_and_name(had, listed):
    with pytest.raises(TemplateError) as caught:
        _build(*had)
    assert str(caught.value) == f"types/learning: policy.gardener.passes: the fold has no pass 'lesson_marks'; it has: {listed}"


@pytest.mark.parametrize("broken", [False, True])
async def test_the_prompt_log_is_flushed_after_a_request_and_never_costs_its_answer(broken):
    order = []

    class Agent:
        def __init__(self, error):
            self.error = error

        async def process(self, message):
            order.append("asked")
            if self.error:
                return AgentResponse.failure(task_id=message.task_id, agent_id="toy", error=self.error)
            return AgentResponse.success(task_id=message.task_id, agent_id="toy", result={"said": "toy"})

    class Log:
        async def flush(self):
            order.append("flush")
            if broken:
                raise RuntimeError("the log's table is down")

    def ask(error=""):
        async def build(user_id, sessions):
            return Agent(error)
        return make_ask_pass(SimpleNamespace(build_project_fold_agent=build), SimpleNamespace(sessions=None), Log())
    assert await ask()("u1", "a1", "toy-project", (1,), CALL) == {"said": "toy"}
    with pytest.raises(RuntimeError, match="toy provider down"):
        await ask("toy provider down")("u1", "a1", "toy-project", (1,), CALL)
    assert order == ["asked", "flush"] * 2
