"""The background works of a project ask its type's policy what to run on (decisions/project_type_policy.md): the reading of
a call and its review, each naming its work and whether this is the first try. The plan check's half is in
`tests/unit/coaching/test_plan_check_policy.py`; the last test walks the production graph with the shipped types."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.composition.coaching_checker_setup import build_call_bricks_reader, build_call_reader
from src.composition.coaching_setup import LEARNING_EXECUTION, LEARNING_MODEL, type_model
from src.domain.agent import AgentResponse, AgentStatus
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.exceptions import TalkReaderUnavailable
from src.domain.notify_result import NotifyResult
from src.domain.project import ProjectExecutionSetting
from src.domain.project_policy import BackgroundWork, ProjectPolicy
from src.domain.user import PerformanceTier
from src.services.coaching_types.learning.call_read_task import CALL_READ_TASK
from src.services.coaching_types.learning.tutor_call_review_task import TutorCallReviewTask
from tests.support.prod_graph import ACCOUNT_ID, USER_ID
from tests.unit.composition.test_application_graph_learning_course import SLUG, open_chats  # noqa: F401  (a fixture)
from tests.unit.composition.test_application_graph_learning_runs import _bodies, _Down, _reviews, _sent_call
from tests.unit.domain.test_project_policy import SHIPPED
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

OWN = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)
FIRST = ProjectExecutionSetting(provider="grok", tier=PerformanceTier.ECO, thinking_effort="medium")
PATH = "projects/toy-project/calls/call-2027-03-08-1800-0a1b2c3d.md"


def _policy(*works):
    """The lookup of a type named `toy` that tries `works` on `FIRST`; any other type has the default."""
    return lambda project_type: ProjectPolicy({w: FIRST for w in works} if project_type == "toy" else {})


def _project(own):
    return SimpleNamespace(user_id="u1", slug="toy-project", template="toy", execution=own, archived=None)


# ----------------------------------------------------------------------------- the reading

@pytest.mark.parametrize("build, args", [(build_call_reader, ("toy", "Spanish", 1)),
                                         (build_call_bricks_reader, ("toy", "Spanish"))])
@pytest.mark.parametrize("works, own, expected", [
    ((BackgroundWork.CALL_READING,), OWN, [FIRST, OWN]),
    ((BackgroundWork.CALL_READING,), FIRST, [FIRST, FIRST]),
    ((BackgroundWork.CALL_REVIEW, BackgroundWork.PLAN_CHECK), OWN, [OWN, OWN]),
])
async def test_the_first_reading_goes_on_the_policys_setting_and_a_later_one_on_the_projects(build, args, works, own, expected):
    sent = []

    class Agent:
        async def process(self, message):
            sent.append(message.payload["setting"])
            return AgentResponse.success(task_id=message.task_id, agent_id="toy", result=())

    class Factory:
        async def build_coaching_call_reader_agent(self, user_id, reading):
            return Agent()

    ask = build(Factory(), policy_of=_policy(*works))
    for in_a_hurry in (True, False):
        await ask("a1", _project(own), *args, in_a_hurry)
    assert sent == expected


# ----------------------------------------------------------------------------- the review

async def _review_runs(policy_of, own):
    """What the runs of a course's review were told to go on: its first try, that one delivered again, and the next try."""
    given, store = [], InMemoryWorkspaceStore()
    store.seed("u1", PATH, render_call_text_file("Toy call", datetime(2027, 3, 8, 18, tzinfo=timezone.utc), 60, "", [
        CallTextEntry("No gira", "¿La llave?")]), origin="tutor_call")

    async def answer(value=None):
        return value

    async def notify(**kwargs):
        given.append(kwargs)
        return NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="agent_failed", turn_started=True)
    profile = SimpleNamespace(user_id="u1", is_active=True, account_id="a1", config=SimpleNamespace(timezone="UTC"))
    task = TutorCallReviewTask(
        users=SimpleNamespace(get_user=lambda user_id: answer(profile)),
        projects=SimpleNamespace(get_project=lambda user_id, slug: answer(_project(own))), workspace=store,
        notification_service=SimpleNamespace(notify=notify), ensure_agents=lambda user_id: answer(),
        course_cutoff=lambda user_id, slug: answer(4),
        call_record=SimpleNamespace(on_record=lambda *args: answer(((), None))),
        again=lambda *args, **kwargs: answer(), **({} if policy_of is None else {"policy_of": policy_of}))
    for attempt, retry in ((1, 0), (1, 1), (2, 0)):
        body, _ = await task({"user_id": "u1", "slug": "toy-project", "path": PATH, "attempt": attempt},
                             {"X-Cloudtasks-Taskname": "toy", "X-Cloudtasks-Taskretrycount": str(retry)})
        assert body == {"status": "again_later"}
    return [run.get("run_execution") for run in given]


@pytest.mark.parametrize("policy_of, own, expected", [
    (_policy(BackgroundWork.CALL_REVIEW), OWN, [FIRST, None, None]),
    (_policy(BackgroundWork.CALL_REVIEW), FIRST, [None, None, None]),       # the project is there already
    (_policy(BackgroundWork.CALL_READING), OWN, [None, None, None]),
    (None, OWN, [None, None, None]),        # a task given no lookup: the default policy
])
async def test_the_first_run_of_a_review_alone_goes_on_the_policys_setting(policy_of, own, expected):
    assert await _review_runs(policy_of, own) == expected


# ----------------------------------------------------------------------------- the shipped types

@pytest.mark.parametrize("work", [BackgroundWork.CALL_REVIEW, BackgroundWork.CALL_READING])
def test_the_types_own_model_does_not_stand_in_for_the_policys_setting(work):
    setting = SHIPPED.policy("learning").execution(work, True, LEARNING_EXECUTION)
    assert setting != LEARNING_EXECUTION and type_model("learning", setting) is None


@pytest.mark.slow       # builds and starts the production graph
async def test_a_sent_call_is_read_and_reviewed_on_openai_first_and_then_on_the_courses_model(open_chats, monkeypatch):  # noqa: F811
    chats, asked = await open_chats(), []
    await _sent_call(chats, monkeypatch)

    def recorded(adapter):
        generate = adapter.generate_content

        async def ask(self, request):
            asked.append((adapter, request.model_name, request.thinking))
            return await generate(self, request)
        monkeypatch.setattr(adapter, "generate_content", ask)
    for adapter in (ClaudeAdapter, OpenAIAdapter):
        recorded(adapter)
    first = (OpenAIAdapter, OpenAIAdapter.MODEL_TIERS[PerformanceTier.PERFORMANCE], "high")
    own = (ClaudeAdapter, LEARNING_MODEL, "high")

    await _reviews(chats)
    assert asked and set(asked) == {first}
    chats.script = _Down()
    for expected in (first, own):
        asked.clear()
        assert await chats.work(_bodies("tutor_call_review")[-1]) == {"status": "again_later"}
        assert asked[0] == expected

    # This course has no pack, so its calls have no bricks to ask about: their reader is asked itself, as composed.
    bricks = chats.app.worker_handler._tasks[CALL_READ_TASK]._reads.bricks
    project = await chats.projects.get_project(USER_ID, SLUG)
    for in_a_hurry, expected in ((True, first), (False, own)):
        asked.clear()
        with pytest.raises(TalkReaderUnavailable):          # the scripted answer is none of a bricks reader's
            await bricks._ask(ACCOUNT_ID, project, "LEARNER 1: Line marker one", "Spanish", in_a_hurry)
        assert asked and set(asked) == {expected}
