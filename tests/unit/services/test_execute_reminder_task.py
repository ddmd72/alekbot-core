"""ExecuteReminderTask: one claimed reminder fire, over the real note adapter on the H1 fake (composition-root refactor S5b).

Every branch of `__call__`, asserting the answer, the stored note and what reached the notifier and the ops sink.
"""
import inspect
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pytest

from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.config.environment import EnvironmentConfig
from src.domain.agent import AgentStatus
from src.domain.agent_note import AgentNote, NoteCreate
from src.domain.coaching_hooks import GateAnswer
from src.domain import complexity_settings
from src.domain.complexity_settings import ComplexitySettings
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import TURN_CAP_ERROR, NotifyResult
from src.domain.reminder_alert import build_reminder_alert, build_reminder_alert_summary
from src.domain.task_complexity import TaskComplexity
from src.domain.ui_messages import UIMessage
from src.domain.user import PerformanceTier, UserBotConfig, UserProfile
from src.domain.worker_task import WorkerTask
from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX, ExecuteReminderTask
from src.adapters import firestore_agent_note_adapter
from tests.support.clock_instants import pin_datetime
from tests.support.firestore_eval import EvalDb
from tests.support.redelivery_world import ACCOUNT, T0, USER, AgentFactoryFake, UserDirectory
from tests.support.model_settings import resolving

DELIVERED = NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=True)
EMPTY = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="empty_answer")


@dataclass
class Notifier:
    """`notify` records its keywords and the order against `ensure_agents`, and answers the scripted result;
    `notify_ui_notice` records the notice it was asked to post and answers that it was sent."""
    result: NotifyResult
    order: List[str]
    calls: List[Dict[str, Any]] = field(default_factory=list)
    notices: List[tuple] = field(default_factory=list)

    async def notify(self, **kwargs: Any) -> NotifyResult:
        self.order.append("notify")
        self.calls.append(kwargs)
        return self.result

    async def notify_ui_notice(self, user_id: str, account_id: str, message: UIMessage, **fields: str) -> bool:
        self.order.append("notice")
        self.notices.append((user_id, account_id, message, fields))
        return True


class Sink:
    def __init__(self, fails: bool = False) -> None:
        self.posts: List[str] = []
        self._fails = fails

    async def post(self, text: str) -> None:
        if self._fails:
            raise RuntimeError("webhook down")
        self.posts.append(text)


class Rig:
    def __init__(self, result: NotifyResult = DELIVERED, sink: Optional[Sink] = None) -> None:
        self.db = EvalDb()
        self.env = EnvironmentConfig()
        self.notes = FirestoreAgentNoteAdapter(self.db, self.env)
        self.users = UserDirectory()
        self.order: List[str] = []
        self.factory = AgentFactoryFake()
        self.notifier = Notifier(result, self.order)
        self.sink = sink
        self.task = ExecuteReminderTask(
            notes_port=self.notes, user_repo=self.users, ensure_agents=self._ensure,
            notification_service=self.notifier, effective_config=resolving(self.users))

    async def _ensure(self, user_id: str) -> None:
        self.order.append("ensure")
        await self.factory.ensure_agents_for_user(user_id)

    async def seed(self, monkeypatch: Any, *, recurrence: Optional[str] = None,
                   complexity: Optional[TaskComplexity] = None, delivered: bool = False) -> str:
        pin_datetime(monkeypatch, firestore_agent_note_adapter, T0 - timedelta(days=1))
        note = await self.notes.create_note(NoteCreate(
            user_id=USER, text="water the plants", instruction="Remind the user to water the plants.",
            due=T0, recurrence=recurrence, complexity=complexity))
        if delivered:
            await self.notes.mark_fire_delivered(note_id=note.note_id, due_at=T0)
        return note.note_id

    def doc(self, note_id: str) -> Optional[dict]:
        docs = self.db.collection(self.env.orchestrator_notes_collection).docs
        return dict(docs[note_id]) if note_id in docs else None

    async def run(self, note_id: str, **overrides: Any):
        payload = {"task_type": "execute_reminder", "note_id": note_id, "user_id": USER, "due_at": T0.isoformat()}
        payload.update(overrides)
        return await self.task(payload, {})


def test_the_runner_is_called_as_a_worker_task():
    protocol = list(inspect.signature(WorkerTask.__call__).parameters)
    assert list(inspect.signature(ExecuteReminderTask.__call__).parameters) == protocol
    assert inspect.iscoroutinefunction(ExecuteReminderTask.__call__)


@pytest.mark.parametrize("missing", ["note_id", "user_id", "due_at"])
async def test_a_missing_field_is_a_400_and_nothing_runs(missing):
    rig = Rig()
    payload = {"note_id": "n1", "user_id": USER, "due_at": T0.isoformat()}
    payload[missing] = ""

    assert await rig.task(payload, {}) == ({"error": "missing note_id, user_id, or due_at"}, 400)
    assert rig.order == []


async def test_a_bad_due_at_is_a_400(monkeypatch, caplog):
    rig = Rig()
    note_id = await rig.seed(monkeypatch)
    with caplog.at_level(logging.WARNING):
        answer = await rig.run(note_id, due_at="not-a-date")

    assert answer == ({"error": "bad due_at"}, 400)
    assert f"[Worker] execute_reminder: bad due_at 'not-a-date' for note={note_id}" in caplog.messages
    assert rig.order == [] and rig.doc(note_id).get("last_delivered_due") is None


async def test_a_note_that_is_gone_is_acked(caplog):
    rig = Rig()
    with caplog.at_level(logging.INFO):
        assert await rig.run("n-missing") == ({"status": "note_gone"}, 200)
    assert f"[Worker] execute_reminder: note_gone note=n-missing user={USER[:8]}" in caplog.messages
    assert rig.order == []


async def test_another_users_note_is_gone_for_this_user(monkeypatch):
    rig = Rig()
    note_id = await rig.seed(monkeypatch)

    assert await rig.run(note_id, user_id="u2") == ({"status": "note_gone"}, 200)
    assert rig.doc(note_id) is not None and rig.order == []


async def test_an_already_delivered_one_time_fire_is_cleaned_up_without_a_second_run(monkeypatch, caplog):
    rig = Rig()
    note_id = await rig.seed(monkeypatch, delivered=True)
    with caplog.at_level(logging.INFO):
        assert await rig.run(note_id) == ({"status": "already_delivered"}, 200)

    assert rig.doc(note_id) is None
    assert rig.order == []
    assert f"[Worker] execute_reminder: already_delivered note={note_id} due={T0.isoformat()}" in caplog.messages


async def test_an_already_delivered_recurring_fire_keeps_its_note(monkeypatch):
    rig = Rig()
    note_id = await rig.seed(monkeypatch, recurrence="FREQ=DAILY", delivered=True)

    assert await rig.run(note_id) == ({"status": "already_delivered"}, 200)
    assert rig.doc(note_id).get("last_delivered_due") == T0
    assert rig.order == []


async def test_a_fire_of_another_due_is_not_already_delivered(monkeypatch):
    rig = Rig()
    note_id = await rig.seed(monkeypatch, recurrence="FREQ=DAILY", delivered=True)
    later = T0 + timedelta(days=1)

    assert await rig.run(note_id, due_at=later.isoformat()) == ({"status": "ok"}, 200)
    assert rig.doc(note_id).get("last_delivered_due") == later


@pytest.mark.parametrize("profile", [None, UserProfile(user_id=USER, account_id="")], ids=["no-profile", "no-account"])
async def test_a_user_without_an_account_is_acked_without_a_run(monkeypatch, caplog, profile):
    rig = Rig()
    rig.users = UserDirectory()
    rig.users._profiles.pop(USER)
    if profile is not None:
        rig.users.put(profile)
    rig.task = ExecuteReminderTask(notes_port=rig.notes, user_repo=rig.users, ensure_agents=rig._ensure,
                                   notification_service=rig.notifier)
    note_id = await rig.seed(monkeypatch)
    with caplog.at_level(logging.WARNING):
        assert await rig.run(note_id) == ({"status": "no_user"}, 200)

    assert rig.order == [] and rig.doc(note_id).get("last_delivered_due") is None
    assert f"[Worker] execute_reminder: no_user user={USER[:8]} note={note_id}" in caplog.messages


async def test_a_delivered_one_time_fire_runs_the_users_agents_first_stamps_and_removes_the_note(monkeypatch, caplog):
    rig = Rig()
    note_id = await rig.seed(monkeypatch)
    note = await rig.notes.get_note(user_id=USER, note_id=note_id)
    with caplog.at_level(logging.INFO):
        assert await rig.run(note_id) == ({"status": "ok"}, 200)

    assert rig.order == ["ensure", "notify"] and rig.factory.ensured == [USER]
    assert rig.notifier.calls == [{
        "user_id": USER, "account_id": ACCOUNT,
        "system_alert": build_reminder_alert(note), "system_alert_summary": build_reminder_alert_summary(note),
        "kind": NotificationKind.REMINDER, "tier": None, "agent_id_override": f"smart_response_agent_{USER}",
        "task_complexity": "simple_analytics", "suppress_transient_retry": True,
        "origin_detail": "execute_reminder", "fire_key": f"reminder:{note_id}@{T0.isoformat()}",
        "framing_suffix": REMINDER_FRAMING_SUFFIX,
    }]
    assert rig.doc(note_id) is None
    assert f"[Worker] execute_reminder: ok note={note_id} user={USER[:8]} due={T0.isoformat()}" in caplog.messages


async def test_a_delivered_recurring_fire_is_stamped_and_kept(monkeypatch):
    rig = Rig()
    note_id = await rig.seed(monkeypatch, recurrence="FREQ=DAILY")

    assert await rig.run(note_id) == ({"status": "ok"}, 200)
    assert rig.doc(note_id).get("last_delivered_due") == T0


class SelfDeletingNotifier(Notifier):
    """The turn deletes its own reminder (the "until X" case) before it reports delivery."""
    notes: Any = None
    note_id: str = ""

    async def notify(self, **kwargs: Any) -> NotifyResult:
        await self.notes.delete_note(note_id=self.note_id, user_id=USER)
        return await super().notify(**kwargs)


@pytest.mark.parametrize("recurrence", [None, "FREQ=DAILY"])
async def test_a_turn_that_deletes_its_own_reminder_still_ends_ok(monkeypatch, caplog, recurrence):
    rig = Rig()
    note_id = await rig.seed(monkeypatch, recurrence=recurrence)
    rig.notifier = SelfDeletingNotifier(DELIVERED, rig.order)
    rig.notifier.notes, rig.notifier.note_id = rig.notes, note_id
    rig.task = ExecuteReminderTask(
        notes_port=rig.notes, user_repo=rig.users, ensure_agents=rig._ensure,
        notification_service=rig.notifier)

    with caplog.at_level(logging.INFO):
        assert await rig.run(note_id) == ({"status": "ok"}, 200)

    assert rig.doc(note_id) is None
    assert f"[AgentNote] mark_fire_delivered: note={note_id} gone before the stamp; nothing to stamp" in caplog.messages


async def test_the_sla_tier_follows_the_users_override_of_the_notes_complexity(monkeypatch):
    rig = Rig()
    rig.users.put(UserProfile(user_id=USER, account_id=ACCOUNT, config=UserBotConfig(complexity_settings_overrides={
        TaskComplexity.SIMPLE_ANALYTICS: ComplexitySettings(tier=PerformanceTier.PERFORMANCE)})))
    note_id = await rig.seed(monkeypatch, complexity=TaskComplexity.SIMPLE_ANALYTICS)

    await rig.run(note_id)

    assert (rig.notifier.calls[0]["tier"], rig.notifier.calls[0]["task_complexity"]) == (
        PerformanceTier.PERFORMANCE, "simple_analytics")


async def test_a_complexity_with_no_settings_leaves_the_tier_to_the_kind(monkeypatch):
    rig = Rig()
    note_id = await rig.seed(monkeypatch, complexity=TaskComplexity.DEEP_REASONING)
    # S4: the resolver gives no settings for a complexity the built-in table has no entry for
    monkeypatch.delitem(complexity_settings.DEFAULT_COMPLEXITY_SETTINGS, TaskComplexity.DEEP_REASONING)

    await rig.run(note_id)

    assert (rig.notifier.calls[0]["tier"], rig.notifier.calls[0]["task_complexity"]) == (None, "deep_reasoning")


@pytest.mark.parametrize("error,body_error", [("agent_timeout", "agent_timeout"), (None, "delivery_failed")])
async def test_a_failed_delivery_is_a_500_and_leaves_the_note_for_the_retry(monkeypatch, caplog, error, body_error):
    rig = Rig(NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=error), sink=Sink())
    note_id = await rig.seed(monkeypatch)
    with caplog.at_level(logging.WARNING):
        answer = await rig.run(note_id)

    assert answer == ({"error": body_error, "agent_status": AgentStatus.FAILED.value}, 500)
    assert rig.doc(note_id).get("last_delivered_due") is None and rig.sink.posts == []
    assert (f"[Worker] execute_reminder: delivery_failed note={note_id} user={USER[:8]} "
            f"(agent_status={AgentStatus.FAILED}, error={error})") in caplog.messages


class FailingNoticeNotifier(Notifier):
    async def notify_ui_notice(self, user_id: str, account_id: str, message: UIMessage, **fields: str) -> bool:
        raise RuntimeError("channel down")


TURN_CAP = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=TURN_CAP_ERROR, turn_started=True)


async def test_a_failing_not_run_notice_still_removes_the_one_time_note_and_acks(monkeypatch, caplog):
    rig = Rig(TURN_CAP)
    note_id = await rig.seed(monkeypatch)
    rig.notifier = FailingNoticeNotifier(TURN_CAP, rig.order)
    rig.task = ExecuteReminderTask(
        notes_port=rig.notes, user_repo=rig.users, ensure_agents=rig._ensure,
        notification_service=rig.notifier)

    with caplog.at_level(logging.ERROR):
        assert await rig.run(note_id) == ({"status": "turn_cap_final"}, 200)
    assert rig.doc(note_id) is None
    assert (f"[Worker] execute_reminder: turn_cap_final note={note_id} user={USER[:8]} notice failed: channel down; "
            "not retried") in caplog.messages


async def test_a_failing_delete_after_the_stamp_still_acks_the_fire(monkeypatch, caplog):
    rig = Rig()
    note_id = await rig.seed(monkeypatch)

    async def refuse(**_: Any) -> None:
        raise RuntimeError("delete refused")

    monkeypatch.setattr(rig.notes, "delete_note", refuse)
    with caplog.at_level(logging.INFO):
        assert await rig.run(note_id) == ({"status": "ok"}, 200)

    assert rig.doc(note_id).get("last_delivered_due") == T0
    assert f"[Worker] execute_reminder: ok note={note_id} user={USER[:8]} due={T0.isoformat()}" in caplog.messages


# ------------------------------------------------------------------ project reminders (PROJECT_CHANNELS_RFC §5.8)

async def _seed_project_note(rig: Rig, monkeypatch: Any) -> str:
    pin_datetime(monkeypatch, firestore_agent_note_adapter, T0 - timedelta(days=1))
    note = await rig.notes.create_note(NoteCreate(
        user_id=USER, text="Topic alpha", instruction="Check whether the venue changed.", due=T0,
        project_slug="demo-project"))
    return note.note_id


async def test_a_project_reminder_hands_notify_its_project(monkeypatch, caplog):
    rig = Rig()
    note_id = await _seed_project_note(rig, monkeypatch)
    note = await rig.notes.get_note(user_id=USER, note_id=note_id)

    with caplog.at_level(logging.INFO):
        assert await rig.run(note_id) == ({"status": "ok"}, 200)

    [call] = rig.notifier.calls
    assert call["project_slug"] == "demo-project"
    assert call["system_alert"] == build_reminder_alert(note)
    assert "belongs to project demo-project" in call["system_alert"]
    assert (f"[Worker] execute_reminder: ok note={note_id} user={USER[:8]} due={T0.isoformat()} project=demo-project"
            in caplog.messages)


async def test_an_ordinary_reminder_passes_no_project_key(monkeypatch):
    rig = Rig()
    note_id = await rig.seed(monkeypatch)

    assert await rig.run(note_id) == ({"status": "ok"}, 200)
    assert "project_slug" not in rig.notifier.calls[0]


async def test_a_failed_project_read_is_a_500_and_the_note_is_not_stamped(monkeypatch):
    rig = Rig(NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="project_read_failed"))
    note_id = await _seed_project_note(rig, monkeypatch)

    answer = await rig.run(note_id)

    assert answer == ({"error": "project_read_failed", "agent_status": AgentStatus.SUCCESS.value}, 500)
    assert rig.doc(note_id) is not None and rig.doc(note_id).get("last_delivered_due") is None
    assert rig.notifier.notices == []


# ------------------------------------------------------------------ the reminders gate (COACHING_PLATFORM_RFC §5.4.7)

class Gate:
    """A reminders gate (hook 4) that records what it was asked and answers `answer`, or raises."""

    def __init__(self, answer: Optional[GateAnswer] = GateAnswer.RUN) -> None:
        self.answer = answer
        self.asked: List[tuple] = []

    async def __call__(self, note: AgentNote, now: datetime) -> GateAnswer:
        self.asked.append((note.note_id, note.project_slug, now))
        if self.answer is None:
            raise RuntimeError("store down")
        return self.answer


def _gated(rig: Rig, gate: Gate) -> Rig:
    rig.task = ExecuteReminderTask(
        notes_port=rig.notes, user_repo=rig.users, ensure_agents=rig._ensure,
        notification_service=rig.notifier, effective_config=resolving(rig.users), reminder_fire=gate)
    return rig


async def test_without_a_gate_every_project_reminder_fires(monkeypatch):
    rig = Rig()
    note_id = await _seed_project_note(rig, monkeypatch)
    assert await rig.run(note_id) == ({"status": "ok"}, 200)
    assert rig.order == ["ensure", "notify"]


async def test_a_gate_that_runs_the_fire_changes_nothing(monkeypatch):
    rig = _gated(Rig(), Gate(GateAnswer.RUN))
    note_id = await _seed_project_note(rig, monkeypatch)
    assert await rig.run(note_id) == ({"status": "ok"}, 200)
    assert rig.order == ["ensure", "notify"] and rig.doc(note_id) is None


@pytest.mark.parametrize("recurrence", [None, "FREQ=DAILY"])
async def test_a_held_fire_is_stamped_and_ends_silent_before_any_agent_runs(monkeypatch, caplog, recurrence):
    gate = Gate(GateAnswer.HOLD)
    rig = _gated(Rig(), gate)
    pin_datetime(monkeypatch, firestore_agent_note_adapter, T0 - timedelta(days=1))
    note = await rig.notes.create_note(NoteCreate(
        user_id=USER, text="Topic alpha", instruction="Check whether the venue changed.", due=T0,
        recurrence=recurrence, project_slug="demo-project"))

    with caplog.at_level(logging.INFO):
        assert await rig.run(note.note_id) == ({"status": "held"}, 200)

    assert rig.order == [] and rig.notifier.notices == []
    assert [(n, p) for n, p, _ in gate.asked] == [(note.note_id, "demo-project")]
    assert (f"[Worker] execute_reminder: held note={note.note_id} user={USER[:8]} due={T0.isoformat()} "
            "project=demo-project") in caplog.messages
    if recurrence is None:
        assert rig.doc(note.note_id) is None
        assert await rig.run(note.note_id) == ({"status": "note_gone"}, 200)
    else:
        assert rig.doc(note.note_id)["last_delivered_due"] == T0
        assert await rig.run(note.note_id) == ({"status": "already_delivered"}, 200)    # a retry repeats nothing
    assert len(gate.asked) == 1


async def test_the_gate_is_asked_at_the_current_instant(monkeypatch):
    gate = Gate()
    rig = _gated(Rig(), gate)
    note_id = await _seed_project_note(rig, monkeypatch)
    before = datetime.now(timezone.utc)
    await rig.run(note_id)
    [(_, _, now)] = gate.asked
    assert before <= now <= datetime.now(timezone.utc)


async def test_an_ordinary_reminder_never_asks_the_gate(monkeypatch):
    gate = Gate(GateAnswer.HOLD)
    rig = _gated(Rig(), gate)
    note_id = await rig.seed(monkeypatch)
    assert await rig.run(note_id) == ({"status": "ok"}, 200)
    assert gate.asked == []


async def test_a_gate_that_fails_lets_the_fire_run_and_is_logged(monkeypatch, caplog):
    rig = _gated(Rig(), Gate(None))
    note_id = await _seed_project_note(rig, monkeypatch)
    assert await rig.run(note_id) == ({"status": "ok"}, 200)
    assert rig.order == ["ensure", "notify"]
    assert any(r.levelname == "ERROR" and "reminders gate failed" in r.getMessage() for r in caplog.records)


async def test_the_gate_is_asked_only_after_the_idempotency_and_user_checks(monkeypatch):
    gate = Gate(GateAnswer.HOLD)
    rig = _gated(Rig(), gate)
    note_id = await _seed_project_note(rig, monkeypatch)
    await rig.notes.mark_fire_delivered(note_id=note_id, due_at=T0)
    assert await rig.run(note_id) == ({"status": "already_delivered"}, 200)
    assert gate.asked == []


async def test_a_held_fire_whose_delete_fails_is_still_stamped_and_acked(monkeypatch, caplog):
    rig = _gated(Rig(), Gate(GateAnswer.HOLD))
    note_id = await _seed_project_note(rig, monkeypatch)

    async def refuse(**_: Any) -> None:
        raise RuntimeError("delete refused")

    monkeypatch.setattr(rig.notes, "delete_note", refuse)
    assert await rig.run(note_id) == ({"status": "held"}, 200)
    assert rig.doc(note_id).get("last_delivered_due") == T0
    assert any(r.levelname == "ERROR" and "delete after the stamp failed" in r.getMessage() for r in caplog.records)
