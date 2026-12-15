"""A task a reminder's run hands over is NOT shown in the chat (owner's decision 2026-12-14, decisions/
chat_carries_conversation_only.md; it replaced the 2026-11-24 show-only receipt): the task is queued at once, the
reminder's answer is the only thing the channel gets, and the task is in the Cabinet's task list.

The real stack of `test_external_task_reminder_chain.py`: `ExecuteReminderTask` over the real note adapter, the real
`UserNotificationService` with the real localization, the real coordinator and registry, a real Smart and the lazily
built `ExternalTaskAgent` over the real `ExternalTaskService`; Smart and the specialist are scripted models. The channel
records every post in order. Alex Doe is `usr-1`.
"""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock


from src.adapters import firestore_agent_note_adapter
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.config.environment import EnvironmentConfig
from src.domain.agent_note import NoteCreate
from src.domain.external_task import ExternalTaskStatus
from src.domain.external_task_entry import TaskEntry
from src.domain.notification import NotificationChannel
from src.domain.user import UserBotConfig
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.execute_reminder_task import ExecuteReminderTask
from src.services.inactive_user_check import InactiveUserCheck
from src.services.localization_service import LocalizationService
from src.services.user_notification_service import UserNotificationService
from tests.support.clock_instants import pin_datetime
from tests.support.external_task_world import NOTE, ORIGIN, TEXT, USER_ID, ExternalTaskWorld
from tests.support.firestore_eval import EvalDb
from tests.support.redelivery_world import T0
from tests.support.scripted_llm import ScriptedLLM, text, tools
from tests.support.tool_e2e import smart_rig
from tests.unit.infrastructure.test_external_task_specialist_chain import CREATE, HAND_OFF, _chain, _sessions

ANSWER = "The irrigation comparison went to research."


class Channel:
    """Records every post in order: the answer text, files, literal messages and plain messages."""

    def __init__(self) -> None:
        self.posts = []

    async def send_long_text(self, text: str, link_list=None) -> None:
        self.posts.append(("text", text))

    async def send_file(self, content: bytes, filename: str, title: str, thread_id=None) -> None:
        self.posts.append(("file", filename, title, content))

    async def send_literal(self, text: str, thread_id=None) -> None:
        self.posts.append(("literal", text))

    async def send_message(self, text: str, thread_id=None) -> None:
        self.posts.append(("message", text))


class Sessions:
    def __init__(self) -> None:
        self.appended = []

    async def append_messages_batch(self, *, session_id: str, owner_id: str, messages: list) -> None:
        self.appended.append((session_id, messages))


class LateNotifications:
    """The notification service the specialist posts through, bound once built: the service needs the coordinator the
    chain builds, and the chain hands this object to the factory. Every call goes to the one real service."""

    service = None

    async def post_task_receipt(self, *args, **kwargs):
        return await self.service.post_task_receipt(*args, **kwargs)


async def _fire_reminder(monkeypatch, smart_script):
    """One reminder fire through the real stack, with the specialist's receipts posted through the same notification
    service as the run. Returns the world, the channel and the runner's answer."""
    world = await ExternalTaskWorld().seed()
    notes = FirestoreAgentNoteAdapter(EvalDb(), EnvironmentConfig())
    pin_datetime(monkeypatch, firestore_agent_note_adapter, T0)
    note = await notes.create_note(NoteCreate(
        user_id=USER_ID, text="irrigation comparison", instruction=f"Hand this to research: {TEXT}", due=T0))

    smart_llm = ScriptedLLM(smart_script)
    specialist_llm = ScriptedLLM([tools(CREATE), text("Queued.")])
    late = LateNotifications()
    coordinator = _chain(world, specialist_llm, notifications=late)
    smart = smart_rig(smart_llm, user_id=USER_ID, coordinator=coordinator, session_store=SimpleNamespace(
        load_session=_sessions([])), user_config=UserBotConfig(external_tasks_enabled=True))
    coordinator.register_agent(smart)
    state_repo = AsyncMock()
    state_repo.get_primary.return_value = NotificationChannel(
        user_id=USER_ID, platform=ORIGIN.platform, channel_id=ORIGIN.channel_id, updated_at=datetime.now(timezone.utc))
    channel, factory = Channel(), MagicMock()
    factory.create.return_value = channel
    late.service = UserNotificationService(
        state_repo=state_repo, channel_factory=factory, coordinator=coordinator, notification_sla=NOTIFICATION_SLA,
        session_store=Sessions(), localization=LocalizationService(FileLocalizationAdapter()),
        inactive_users=InactiveUserCheck(world.users))
    runner = ExecuteReminderTask(
        notes_port=notes, user_repo=world.users, ensure_agents=AsyncMock(), notification_service=late.service)
    answer = await runner({"task_type": "execute_reminder", "note_id": note.note_id, "user_id": USER_ID,
                           "due_at": T0.isoformat()}, {})
    assert specialist_llm.unanswered == 0 and specialist_llm.pending() == 0
    return world, channel, answer, smart_llm


async def test_a_reminders_task_is_queued_and_the_channel_gets_the_answer_only(monkeypatch):
    world, channel, answer, smart_llm = await _fire_reminder(monkeypatch, [tools(HAND_OFF), text(ANSWER)])

    assert answer[1] == 200 and smart_llm.unanswered == 0 and smart_llm.pending() == 0
    [task] = world.tasks.tasks.values()
    assert task.status is ExternalTaskStatus.QUEUED and (task.note, task.entry) == (NOTE, TaskEntry.REMINDER)
    assert channel.posts == [("text", ANSWER)]                                 # no receipt file, no handed-over line


async def test_a_reminders_task_stands_queued_and_nothing_is_posted_when_the_turn_fails_after_the_create(monkeypatch):
    world, channel, _, _ = await _fire_reminder(monkeypatch, [tools(HAND_OFF), RuntimeError("provider down")])

    [task] = world.tasks.tasks.values()
    assert task.status is ExternalTaskStatus.QUEUED                            # queued, and its worker may be woken
    assert [p for p in channel.posts if p[0] == "file"] == []                  # no receipt file
    assert [p[1] for p in channel.posts if p[0] == "literal"] == [                # only the kept failure notice
        '⚠️ Reminder "irrigation comparison" did not run and will not be retried.']
