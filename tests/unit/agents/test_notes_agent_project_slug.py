"""NotesAgent and a project's reminders (PROJECT_CHANNELS_RFC §5.8). The project is set by code, never by the LLM: on
create, from the delegate flag `about_this_project` in a project turn of this user (D1: never on an update); in a
project turn, a change to another project's reminder is refused with a `Tool note:`; a project's log is never a
reminder's workspace file (D3). The real NotesAgent behind a scripted model and the real coordinator, over the real note
adapter on the evaluating Firestore fake, receipts through the real notification service to a recording channel."""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.adapters.dateutil_recurrence_adapter import DateutilRecurrenceAdapter
from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.agents.notes_agent import ANSWER_NOTE_HEAD, ANSWER_RESULTS_HEAD, NotesAgent
from src.config.environment import EnvironmentConfig
from src.domain.agent import AgentConfig, AgentResponse, AgentStatus
from src.domain.agent_note import NoteCreate
from src.domain.project import HISTORY_SESSION_ID_KEY, project_session_id
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import NOTES, Intent
from src.infrastructure.agent_registry import AgentRegistry
from src.services.user_notification_service import UserNotificationService
from tests.support.fact_lifecycle_world import NOW
from tests.support.fact_review_world import FakeNotificationState, RecordingChannelFactory
from tests.support.firestore_eval import EvalDb
from tests.support.scripted_llm import ScriptedLLM, execution_context, text, tool_results, tools
from tests.support.tool_e2e import StubPromptBuilder

USER = "u1"
SLUG = "demo-project"
PROJECT_TURN = project_session_id(USER, SLUG)
FAR_DUE = datetime(2030, 7, 1, 9, 0, tzinfo=timezone.utc)
CREATE = {"text": "Topic alpha", "instruction": "Check whether the venue changed.", "due": "2030-03-13T07:00:00"}
CREATE_2 = {"text": "Topic beta", "instruction": "Check the agenda.", "due": "2030-03-14T07:00:00"}
T5 = "Tool note: every reminder created here belongs to project demo-project and fires in its workroom."


class Rig:
    def __init__(self, script: List[Any]) -> None:
        self.llm = ScriptedLLM(script)
        db = EvalDb()
        env = EnvironmentConfig()
        self.notes = FirestoreAgentNoteAdapter(db, env)
        self.state = FakeNotificationState(NOW)
        self.channels = RecordingChannelFactory()
        registry = AgentRegistry()
        registry.register(NOTES)
        self.coordinator = AgentCoordinator(registry=registry)
        self.coordinator.register_agent(NotesAgent(
            config=AgentConfig(agent_id=f"notes_agent_{USER}", agent_type="notes", timeout_ms=60_000,
                               capabilities=["note_management"]),
            execution_context=execution_context(self.llm, "notes"), notes_port=self.notes,
            recurrence=DateutilRecurrenceAdapter(), prompt_builder=StubPromptBuilder(), user_timezone="Europe/Berlin",
            notification_service=UserNotificationService(self.state, self.channels, coordinator=None,
                                                         notification_sla={}),
            workspace_enabled=True))
        self.docs: Dict[str, Dict[str, Any]] = db.collection(env.orchestrator_notes_collection).docs

    async def start(self) -> "Rig":
        await self.state.save_primary(USER, "slack", "C1")
        return self

    async def seed(self, project_slug: Optional[str] = None) -> str:
        return (await self.notes.create_note(NoteCreate(
            user_id=USER, text="Topic gamma", instruction="Check the list.", due=FAR_DUE,
            project_slug=project_slug))).note_id

    async def delegate(self, params: Optional[Dict[str, Any]] = None, history_id: Optional[str] = None) -> AgentResponse:
        context: Dict[str, Any] = {"user_id": USER, "account_id": "a1"}
        if params is not None:
            context["params"] = params
        if history_id is not None:
            context[HISTORY_SESSION_ID_KEY] = history_id
        return await self.coordinator.handle_delegation(
            intent=Intent.MANAGE_SELF_REMINDERS, query="manage the reminder", context=context)

    def finished(self) -> bool:
        return self.llm.unanswered == 0 and self.llm.pending() == 0

    @property
    def receipts(self) -> List[str]:
        return [t for _, _, t in self.channels.sent_literal]


async def test_the_flag_outside_a_project_turn_stores_no_project_and_is_logged(caplog):
    rig = await Rig([tools(("create_self_reminder", CREATE)), text("Reminder set.")]).start()

    with caplog.at_level(logging.INFO):
        response = await rig.delegate({"about_this_project": True}, history_id=f"{USER}:C1")

    assert response.status == AgentStatus.SUCCESS
    [doc] = rig.docs.values()
    assert "project_slug" not in doc
    assert "fires in project" not in rig.receipts[0] and "Tool note" not in str(response.result)
    assert "[NotesAgent] about_this_project outside a project turn: ignored" in caplog.messages
    assert rig.finished()


async def test_the_flag_in_another_users_project_turn_stores_no_project():
    rig = await Rig([tools(("create_self_reminder", CREATE)), text("Reminder set.")]).start()

    await rig.delegate({"about_this_project": True}, history_id=project_session_id("u2", SLUG))

    [doc] = rig.docs.values()
    assert "project_slug" not in doc
    assert rig.finished()


async def test_no_flag_in_a_project_turn_stores_no_project():
    rig = await Rig([tools(("create_self_reminder", CREATE)), text("Reminder set.")]).start()

    response = await rig.delegate(history_id=PROJECT_TURN)

    [doc] = rig.docs.values()
    assert "project_slug" not in doc and T5 not in str(response.result)
    assert rig.finished()


async def test_every_create_of_the_request_gets_the_project():
    rig = await Rig([tools(("create_self_reminder", CREATE), ("create_self_reminder", CREATE_2)),
                     text("Both set.")]).start()

    response = await rig.delegate({"about_this_project": "true"}, history_id=PROJECT_TURN)

    assert response.status == AgentStatus.SUCCESS
    assert sorted(d["project_slug"] for d in rig.docs.values()) == [SLUG, SLUG]
    assert all(r.endswith(" · fires in project demo-project") for r in rig.receipts) and len(rig.receipts) == 2
    # The answer: code's line per create, the model's words, then after a blank line the project note, which names the
    # project once for every create of the run.
    ids = {d["text"]: note_id for note_id, d in rig.docs.items()}
    assert str(response.result) == (
        f"{ANSWER_RESULTS_HEAD}\n"
        f"- created \"Topic alpha\" (id {ids['Topic alpha']}): fires 13 Mar 2030 07:00 CET, one-time\n"
        f"- created \"Topic beta\" (id {ids['Topic beta']}): fires 14 Mar 2030 07:00 CET, one-time\n\n"
        f"{ANSWER_NOTE_HEAD}\nBoth set.\n\n" + T5
    )
    assert rig.finished()


async def test_an_update_never_moves_a_reminder_in_or_out_of_a_project():
    rig = await Rig([
        tools(("update_self_reminder", {"note_id": "<project>", "text": "Topic delta"})), text("Updated."),
        tools(("update_self_reminder", {"note_id": "<ordinary>", "text": "Topic epsilon"})), text("Updated."),
    ]).start()
    project_note, ordinary_note = await rig.seed(SLUG), await rig.seed()
    rig.llm.script[0] = tools(("update_self_reminder", {"note_id": project_note, "text": "Topic delta"}))
    rig.llm.script[2] = tools(("update_self_reminder", {"note_id": ordinary_note, "text": "Topic epsilon"}))

    first = await rig.delegate({"about_this_project": True}, history_id=PROJECT_TURN)
    second = await rig.delegate({"about_this_project": True}, history_id=PROJECT_TURN)

    assert first.status == second.status == AgentStatus.SUCCESS
    assert (rig.docs[project_note]["text"], rig.docs[project_note]["project_slug"]) == ("Topic delta", SLUG)
    assert rig.docs[ordinary_note]["text"] == "Topic epsilon" and "project_slug" not in rig.docs[ordinary_note]
    assert T5 not in str(first.result) and T5 not in str(second.result)
    assert rig.finished()


async def test_a_project_log_as_workspace_file_is_refused_before_any_model_call():
    rig = await Rig([]).start()

    response = await rig.delegate({"workspace_file": "projects/demo-project/log.md", "about_this_project": True},
                                  history_id=PROJECT_TURN)

    assert response.status == AgentStatus.FAILED
    assert (response.error or "").startswith("workspace_file: projects/demo-project/log.md is refused: under projects/, a folder's log.md is a "
                                           "project's log")
    assert rig.docs == {} and rig.receipts == [] and rig.llm.requests == []
    assert rig.finished()


OTHER_NOTE = ("Tool note: reminder {id} belongs to project other-project, and this conversation is the workroom of "
              "project demo-project. A reminder's runs continue its own project's conversation, so it is changed only "
              "from project other-project's workroom or from a channel that is no project's workroom; it was left as "
              "it was.")


async def test_a_project_turn_leaves_another_projects_reminder_as_it_was():
    rig = await Rig([
        tools(("update_self_reminder", {"note_id": "<other>", "text": "Topic delta"}),
              ("delete_self_reminder", {"note_id": "<other>"})), text("Could not change it."),
    ]).start()
    other = await rig.seed("other-project")
    rig.llm.script[0] = tools(("update_self_reminder", {"note_id": other, "text": "Topic delta"}),
                              ("delete_self_reminder", {"note_id": other}))

    response = await rig.delegate(history_id=PROJECT_TURN)

    assert response.status == AgentStatus.SUCCESS
    assert rig.docs[other]["text"] == "Topic gamma" and rig.docs[other]["project_slug"] == "other-project"
    note = OTHER_NOTE.format(id=other)
    # Nothing was written, so no line of writes: the model's words, then after a blank line the refusal note per
    # refused change.
    assert str(response.result) == f"{ANSWER_NOTE_HEAD}\nCould not change it.\n\n{note}\n{note}"
    results = [str(r) for _, r in tool_results(rig.llm)]
    assert len(results) == 2 and all("'status': 'refused'" in r for r in results)
    assert rig.receipts == [] and rig.channels.sent == []
    assert rig.finished()


async def test_a_project_turn_changes_its_own_and_ordinary_reminders():
    rig = await Rig([
        tools(("delete_self_reminder", {"note_id": "<own>"}), ("delete_self_reminder", {"note_id": "<ordinary>"})),
        text("Deleted."),
    ]).start()
    own, ordinary = await rig.seed(SLUG), await rig.seed()
    rig.llm.script[0] = tools(("delete_self_reminder", {"note_id": own}), ("delete_self_reminder", {"note_id": ordinary}))

    response = await rig.delegate(history_id=PROJECT_TURN)

    assert response.status == AgentStatus.SUCCESS and rig.docs == {}
    assert "Tool note" not in str(response.result)
    assert rig.finished()


async def test_outside_a_project_turn_a_projects_reminder_can_be_changed():
    rig = await Rig([tools(("delete_self_reminder", {"note_id": "<other>"})), text("Deleted.")]).start()
    other = await rig.seed("other-project")
    rig.llm.script[0] = tools(("delete_self_reminder", {"note_id": other}))

    response = await rig.delegate(history_id=f"{USER}:C1")

    assert response.status == AgentStatus.SUCCESS and rig.docs == {}
    assert rig.finished()


# A project turn's notices go to its workroom (the turn's origin channel), never to the primary chat. The primary is C1
# and the origin differs from it, so a dropped override lands the notice in C1 and the test sees it.
WORKROOM = "C9"


async def _delegate_from(rig: Rig, history_id: str, origin: str) -> AgentResponse:
    return await rig.coordinator.handle_delegation(
        intent=Intent.MANAGE_SELF_REMINDERS, query="manage the reminder",
        context={"user_id": USER, "account_id": "a1", HISTORY_SESSION_ID_KEY: history_id,
                 "origin_channel_id": origin, "origin_platform": "slack"})


async def test_a_project_turns_set_and_deleted_notices_go_to_the_workroom():
    rig = await Rig([tools(("delete_self_reminder", {"note_id": "<own>"})), text("Deleted."),
                     tools(("create_self_reminder", CREATE)), text("Set.")]).start()
    note_id = await rig.seed(SLUG)
    rig.llm.script[0] = tools(("delete_self_reminder", {"note_id": note_id}))

    await _delegate_from(rig, PROJECT_TURN, WORKROOM)
    await _delegate_from(rig, PROJECT_TURN, WORKROOM)

    assert [(p, c) for p, c, _ in rig.channels.sent_literal] == [("slack", WORKROOM)]
    assert [(p, c) for p, c, *_ in rig.channels.sent_files] == [("slack", WORKROOM)]
    assert [(p, c) for p, c, _ in rig.channels.sent] == [("slack", WORKROOM)] * 2
    assert rig.channels.sent[0][2] == f"🗑️ Reminder deleted: ID {note_id}"
    assert rig.finished()


async def test_a_project_turns_updated_notice_goes_to_the_workroom():
    rig = await Rig([tools(("update_self_reminder", {"note_id": "<own>", "text": "Topic delta"})),
                     text("Updated.")]).start()
    own = await rig.seed(SLUG)
    rig.llm.script[0] = tools(("update_self_reminder", {"note_id": own, "text": "Topic delta"}))

    await _delegate_from(rig, PROJECT_TURN, WORKROOM)

    assert [(p, c) for p, c, _ in rig.channels.sent_literal] == [("slack", WORKROOM)]
    assert rig.finished()


async def test_a_main_chat_turns_notice_keeps_the_services_own_channel():
    rig = await Rig([tools(("create_self_reminder", CREATE)), text("Set.")]).start()

    await _delegate_from(rig, f"{USER}:C7", "C7")

    assert [(p, c) for p, c, _ in rig.channels.sent_literal] == [("slack", "C1")]
    assert rig.finished()


async def test_another_users_project_history_is_no_project_turn_for_the_notice():
    rig = await Rig([tools(("create_self_reminder", CREATE)), text("Set.")]).start()

    await _delegate_from(rig, project_session_id("u2", SLUG), WORKROOM)

    assert [(p, c) for p, c, _ in rig.channels.sent_literal] == [("slack", "C1")]
    assert rig.finished()


async def test_an_update_line_keeps_its_project_and_a_created_line_leaves_it_to_the_project_note():
    """The project note after the composition speaks for every create of the run, not for an update: the updated
    reminder's own line names its project."""
    rig = await Rig([tools(("create_self_reminder", CREATE)), text("Both done.")]).start()
    own = await rig.seed(SLUG)
    rig.llm.script[0] = tools(("create_self_reminder", CREATE_2),
                              ("update_self_reminder", {"note_id": own, "text": "Topic delta"}))

    response = await rig.delegate({"about_this_project": True}, history_id=PROJECT_TURN)

    assert response.status == AgentStatus.SUCCESS
    lines = str(response.result).split("\n")
    [created] = [line for line in lines if line.startswith("- created ")]
    [updated] = [line for line in lines if line.startswith("- updated ")]
    assert "fires in project" not in created
    assert updated.startswith(f"- updated \"Topic delta\" (id {own}): ")
    assert updated.split("; changed: ")[0].endswith(f" · fires in project {SLUG}")
    assert T5 in lines
    assert rig.finished()
