"""ProjectHistoryReader (PROJECT_CHANNELS_RFC §5.2): a `project:` id is read from the project session, every other id
from the session store, both over the evaluating Firestore fake."""
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_session_store import FirestoreSessionStore
from src.composition.project_history_reader import ProjectHistoryReader
from src.domain.llm import Message, MessagePart
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.services.project_session_service import ProjectSessionService
from tests.support.firestore_eval import EvalDb

SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)


class _BrokenProjects(ProjectSessionService):
    async def load_history(self, session_id):
        raise RuntimeError("backend down")


async def _reader():
    db = EvalDb()
    sessions = FirestoreSessionStore(db, collection_prefix="eval_")
    projects = ProjectSessionService(FirestoreProjectStore(db, "eval_projects"), draw_key=lambda: "amber-falcon-river")
    await projects.create_project("u1", "demo-project", "demo-template", SETTING)
    started = await projects.mark_owner_turn_start("u1", "demo-project")
    await projects.append_owner_turn("u1", "demo-project", turn_id="C0PROJ1:1730000001.1", started_at=started,
                                     text="plan the week", tool_activity="",
                                     answer="Monday: topic alpha", prompt_tokens=None)
    await sessions.append_messages_batch("u1:C0MAIN", [Message(role="user", parts=[MessagePart(text="hello")])],
                                         owner_id="u1", raise_on_error=True)
    return ProjectHistoryReader(sessions, projects), sessions


async def test_project_ids_read_the_project_session_and_others_the_session_store():
    reader, sessions = await _reader()
    project = await reader.load_session("project:u1:demo-project")
    assert project.session_id == "project:u1:demo-project" and project.owner_id == "u1"
    assert [(m.role, m.parts[0].text) for m in project.history] == [("user", "plan the week"),
                                                                    ("model", "Monday: topic alpha")]
    channel = await reader.load_session("u1:C0MAIN")
    assert [m.parts[0].text for m in channel.history] == ["hello"]
    assert (await reader.load_session("project:u1:missing")).history == []


import pytest  # noqa: E402
from tests.support.prod_graph import USER_ID  # noqa: E402
from tests.unit.composition.test_user_agent_factory_values import user_graph  # noqa: E402,F401


@pytest.mark.slow
@pytest.mark.parametrize("agent_id", ["router_agent", "quick_response_agent", "smart_response_agent"])
async def test_the_chat_agents_read_history_through_the_project_reader(user_graph, agent_id):  # noqa: F811
    agent = user_graph.app.coordinator.get_agent(f"{agent_id}_{USER_ID}")

    assert agent.session_store is user_graph.app.projects.history_reader


async def test_an_unreadable_project_history_raises_and_logs(caplog):
    _, sessions = await _reader()
    reader = ProjectHistoryReader(sessions, _BrokenProjects(FirestoreProjectStore(EvalDb(), "p"), lambda: "k"))
    with pytest.raises(RuntimeError, match="backend down"):
        await reader.load_session("project:u1:demo-project")
    assert "reading project:u1:demo-project failed" in caplog.text


async def test_an_unanswered_owner_turn_reads_as_the_owners_message_with_no_reply():
    reader, _ = await _reader()
    projects = reader._projects
    started = await projects.mark_owner_turn_start("u1", "demo-project")
    await projects.append_unanswered_owner_turn("u1", "demo-project", turn_id="t2", started_at=started,
                                                text="and the second week", reason="fallback")
    history = (await reader.load_session("project:u1:demo-project")).history
    assert [(m.role, m.parts[0].text) for m in history][-1] == ("user", "and the second week")
    assert [m.role for m in history] == ["user", "model", "user"]


async def test_an_ordinary_id_ignores_a_broken_project_session():
    _, sessions = await _reader()
    reader = ProjectHistoryReader(sessions, _BrokenProjects(FirestoreProjectStore(EvalDb(), "p"), lambda: "k"))
    assert [m.parts[0].text for m in (await reader.load_session("u1:C0MAIN")).history] == ["hello"]
