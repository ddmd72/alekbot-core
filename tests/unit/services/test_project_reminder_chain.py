"""One project reminder end to end (PROJECT_CHANNELS_RFC §5.8): created by the real NotesAgent in a project turn, stored
by the real note adapter, fired by the real `ExecuteReminderTask` through the real `UserNotificationService` and
`ProjectSessionTarget` over the real project store, all on the evaluating Firestore fake. While the project is bound the
fire posts in its workroom and is stored in its session; once unbound, the next fire posts in the primary."""
from datetime import datetime, timezone

from src.adapters.dateutil_recurrence_adapter import DateutilRecurrenceAdapter
from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_session_store import FirestoreSessionStore
from src.agents.notes_agent import NotesAgent
from src.config.environment import EnvironmentConfig
from src.domain.agent import AgentConfig, AgentStatus
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.project import HISTORY_SESSION_ID_KEY, ProjectExecutionSetting, TurnKind, project_session_id
from src.domain.user import PerformanceTier
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import NOTES, Intent
from src.infrastructure.agent_registry import AgentRegistry
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.execute_reminder_task import ExecuteReminderTask
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget
from src.services.user_notification_service import UserNotificationService
from tests.support.fact_review_world import FakeChannelBindings, FakeNotificationState, RecordingChannelFactory
from tests.support.firestore_eval import EvalDb
from tests.support.redelivery_world import ACCOUNT, USER, UserDirectory
from tests.support.scripted_llm import ScriptedLLM, execution_context, text, tools
from tests.support.tool_e2e import StubPromptBuilder
from tests.unit.services.test_user_notification_service import _LinkChannels, _Turn

SLUG = "demo-project"
CREATE = {"text": "Topic alpha", "instruction": "Check whether the venue changed.", "due": "2030-03-13T07:00:00",
          "recurrence": "FREQ=DAILY"}


async def test_a_project_reminder_fires_in_its_workroom_then_in_the_primary_once_unbound():
    db = EvalDb()
    env = EnvironmentConfig()
    notes = FirestoreAgentNoteAdapter(db, env)
    state = FakeNotificationState(datetime(2026, 11, 2, tzinfo=timezone.utc))
    await state.save_primary(USER, "slack", "D0PRIMARY")
    store = FirestoreProjectStore(db, "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "k-1")
    await sessions.create_project(USER, SLUG, "demo-template",
                                  ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))
    await store.set_bound_channel(USER, SLUG, "C0PROJ1")
    bindings = FakeChannelBindings()
    bindings.bindings["C0PROJ1"] = ChannelBinding(channel_id="C0PROJ1", agent_type="project", intent="project",
                                                  created_by=USER, kind=BINDING_KIND_PROJECT, project_slug=SLUG)

    # Create, in a project turn: the real NotesAgent behind the real coordinator.
    llm = ScriptedLLM([tools(("create_self_reminder", CREATE)), text("Reminder set.")])
    registry = AgentRegistry()
    registry.register(NOTES)
    coordinator = AgentCoordinator(registry=registry)
    coordinator.register_agent(NotesAgent(
        config=AgentConfig(agent_id=f"notes_agent_{USER}", agent_type="notes", timeout_ms=60_000,
                           capabilities=["note_management"]),
        execution_context=execution_context(llm, "notes"), notes_port=notes, recurrence=DateutilRecurrenceAdapter(),
        prompt_builder=StubPromptBuilder(), user_timezone="Europe/Berlin",
        notification_service=UserNotificationService(state, RecordingChannelFactory(), coordinator=None,
                                                     notification_sla={})))
    created = await coordinator.handle_delegation(
        intent=Intent.MANAGE_SELF_REMINDERS, query="remind me in the workroom",
        context={"user_id": USER, "account_id": ACCOUNT, "params": {"about_this_project": True},
                 HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG)})
    assert created.status == AgentStatus.SUCCESS and llm.unanswered == 0 and llm.pending() == 0
    [note] = await notes.list_active_notes(USER, as_of=datetime(2026, 11, 2, tzinfo=timezone.utc))
    assert note.project_slug == SLUG

    # Fire: the real task and notification service.
    channels = _LinkChannels()
    turn = _Turn()
    history = FirestoreSessionStore(EvalDb(), collection_prefix="eval_")

    async def ensure(_user_id: str) -> None:
        return None

    task = ExecuteReminderTask(
        notes_port=notes, user_repo=UserDirectory(), ensure_agents=ensure,
        notification_service=UserNotificationService(
            state_repo=state, channel_factory=channels, coordinator=turn, notification_sla=NOTIFICATION_SLA,
            session_store=history, project_target=ProjectSessionTarget(bindings, sessions)))

    first = await task({"note_id": note.note_id, "user_id": USER, "due_at": "2030-03-13T06:00:00+00:00"}, {})

    assert first == ({"status": "ok"}, 200)
    assert channels.sent == [("slack", "C0PROJ1", "Topic alpha: the venue changed.")]
    [stored] = (await sessions.load_session(USER, SLUG)).turns
    assert stored.kind is TurnKind.BACKGROUND and "belongs to project demo-project" in stored.text

    # Unbind (the record and the binding), then the next fire: the primary, an ordinary session pair.
    await store.set_bound_channel(USER, SLUG, None)
    del bindings.bindings["C0PROJ1"]
    second = await task({"note_id": note.note_id, "user_id": USER, "due_at": "2030-03-14T06:00:00+00:00"}, {})

    assert second == ({"status": "ok"}, 200)
    assert channels.sent[1:] == [("slack", "D0PRIMARY", "Topic alpha: the venue changed.")]
    assert len((await sessions.load_session(USER, SLUG)).turns) == 1
    assert len((await history.load_session(f"{USER}:D0PRIMARY")).history) == 2
