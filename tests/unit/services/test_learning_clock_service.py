"""The learning clock (`services/learning_clock_service.py`): once per learner day, inside the profile's window, the
round and up to three leech signals reach the Learning project's own run. The project store is the real one over `EvalDb`,
the workspace the in-memory store; the run's start is a recording notifier. Words are written by the record tool's own
code (`write_learner_record`), so their clocks are real."""
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.agent import AgentStatus
from src.domain.learner_record_write import write_learner_record
from src.domain.learning_signal import LEARNING_CLOCK_ORIGIN, LEARNING_CLOCK_RUN_ORIGIN, SignalKind
from src.domain.notify_result import NotifyResult
from src.domain.project import Project, ProjectArchive, ProjectExecutionSetting
from src.domain.project_fold_inputs import project_file_path
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.user import PerformanceTier, UserProfile
from src.handlers.worker_handler import WorkerHandler
from src.services.learning_clock_service import LearningClockService
from tests.support.firestore_eval import EvalDb
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SLUG = "vokabeln"
USER = "u1"
TODAY = date(2026, 12, 10)
NOON = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose(SLUG, ProjectType.LEARNING, [])
WORDS, PROFILE = (TEMPLATE.ledgers_with_role(r)[0] for r in (RegistryRole.WORDS, RegistryRole.PROFILE))


class Users:
    def __init__(self, *profiles: UserProfile) -> None:
        self.by_id = {p.user_id: p for p in profiles}
        self.listed_stale: Optional[UserProfile] = None   # what `list_users` shows, while `get_user` holds the truth

    async def list_users(self) -> List[UserProfile]:
        return [self.listed_stale] if self.listed_stale is not None else list(self.by_id.values())

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.by_id.get(user_id)


class Notifier:
    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    async def notify(self, **kwargs: Any) -> NotifyResult:
        self.calls.append(kwargs)
        return NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, turn_started=True)

    @property
    def lines(self) -> List[str]:
        return [line for call in self.calls for line in call["turn_event"].lines]


class World:
    def __init__(self, timezone_name: str = "UTC") -> None:
        self.users = Users(UserProfile(user_id=USER, email="learner@example.com", account_id="a1"))
        self.users.by_id[USER].config.timezone = timezone_name
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.workspace = InMemoryWorkspaceStore()
        self.notifier = Notifier()
        self.ensured: List[str] = []

        async def template_of(user_id: str, slug: str):
            return TEMPLATE

        async def ensure(user_id: str) -> None:
            self.ensured.append(user_id)

        self.service = LearningClockService(users=self.users, projects=self.store, workspace=self.workspace,
                                            template_of=template_of, notifications=self.notifier,  # type: ignore[arg-type]
                                            ensure_agents=ensure)
        self.words = ""

    async def project(self, slug: str = SLUG, window: Optional[str] = "08:00") -> None:
        assert await self.store.create_project(Project(
            user_id=USER, slug=slug, template="learning", execution=SETTING, provenance_key="amber-falcon-river",
            created_at=NOON - timedelta(days=60)))
        if window is not None:
            text = write_learner_record(TEMPLATE, PROFILE, "", "", dict(op="add", language="de", minutes_per_day="10",
                                                                        window_start=window), today=TODAY).text
            self.workspace.seed(USER, project_file_path(slug, PROFILE.path), text)

    def word(self, word: str, day: date = date(2026, 11, 1)) -> str:
        out = write_learner_record(TEMPLATE, WORDS, self.words, "", dict(op="add", word=word), today=day)
        assert out.written, out.message
        self.words = out.text
        self.workspace.seed(USER, project_file_path(SLUG, WORDS.path), self.words)
        return out.record_id

    def result(self, record_id: str, result: str, day: date) -> None:
        out = write_learner_record(TEMPLATE, WORDS, self.words, "", dict(op="update", id=record_id, result=result),
                                   today=day)
        assert out.written, out.message
        self.words = out.text
        self.workspace.seed(USER, project_file_path(SLUG, WORDS.path), self.words)

    def leech(self, word: str, first_pass: date) -> str:
        """A word that passed after a pause and then failed three days running, the last fail the day before `NOON`."""
        record_id = self.word(word, first_pass - timedelta(days=1))
        self.result(record_id, "pass", first_pass)
        for offset in (1, 2, 3):
            self.result(record_id, "fail", first_pass + timedelta(days=offset))
        return record_id


@pytest.fixture
def world() -> World:
    return World()


async def test_the_round_and_a_leech_start_one_run_of_the_project_with_its_origin(world):
    await world.project()
    due = world.word("Haus")
    leech = world.leech("Tisch", date(2026, 12, 5))
    counts = await world.service.tick(NOON)
    assert counts["raised"] == 1 and len(world.notifier.calls) == 1
    call = world.notifier.calls[0]
    assert call["project_slug"] == SLUG and call["user_id"] == USER and call["account_id"] == "a1"
    assert f"background:{call['origin_detail']}" == LEARNING_CLOCK_RUN_ORIGIN and call["origin_detail"] == LEARNING_CLOCK_ORIGIN
    assert world.ensured == [USER]
    signal_lines = [line for line in world.notifier.lines if line.startswith("signal word-leech: ")]
    assert len(signal_lines) == 1 and leech in signal_lines[0]
    assert due and any("lang-word-review" in line for line in world.notifier.lines)
    clock = (await world.store.get_project(USER, SLUG)).clock
    assert clock.last_round_on == TODAY and clock.last_raise(SignalKind.WORD_LEECH.value, leech) == TODAY


@pytest.mark.parametrize("op", ["park", "drop"])
async def test_a_parked_or_dropped_word_raises_no_leech_signal(world, op):
    await world.project()
    world.word("Haus")
    leech = world.leech("Tisch", date(2026, 12, 5))
    args = dict(op=op, id=leech, measure="the learner chose it")
    if op == "park":
        args["until"] = (TODAY + timedelta(days=7)).isoformat()
    out = write_learner_record(TEMPLATE, WORDS, world.words, "", args, today=TODAY)
    assert out.written, out.message
    world.words = out.text
    world.workspace.seed(USER, project_file_path(SLUG, WORDS.path), world.words)
    await world.service.tick(NOON)
    assert not [line for line in world.notifier.lines if line.startswith("signal word-leech: ")]


async def test_the_day_is_raised_once_whatever_the_ticks(world):
    await world.project()
    world.word("Haus")
    await world.service.tick(NOON)
    await world.service.tick(NOON + timedelta(hours=1))
    await world.service.tick(NOON + timedelta(hours=5))
    assert len(world.notifier.calls) == 1
    await world.service.tick(NOON + timedelta(days=1))
    assert len(world.notifier.calls) == 2    # the word was not answered, so it is due again the next day


async def test_before_the_window_nothing_is_raised_and_the_day_is_not_taken(world):
    await world.project(window="14:00")
    world.word("Haus")
    await world.service.tick(NOON)
    assert world.notifier.calls == [] and (await world.store.get_project(USER, SLUG)).clock is None
    await world.service.tick(NOON + timedelta(hours=2))
    assert len(world.notifier.calls) == 1


async def test_the_learners_local_day_and_window_decide(world):
    tokyo = World("Asia/Tokyo")
    await tokyo.project(window="08:00")
    tokyo.word("Haus")
    await tokyo.service.tick(datetime(2026, 12, 9, 22, 30, tzinfo=timezone.utc))    # 07:30 on the 10th in Tokyo
    assert tokyo.notifier.calls == []
    await tokyo.service.tick(datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc))    # 08:30
    assert (await tokyo.store.get_project(USER, SLUG)).clock.last_round_on == TODAY


async def test_a_profile_without_a_window_is_skipped(world):
    await world.project(window=None)
    world.word("Haus")
    counts = await world.service.tick(NOON)
    assert world.notifier.calls == [] and counts["skipped"] == 1 and (await world.store.get_project(USER, SLUG)).clock is None


async def test_nothing_due_and_no_signal_starts_no_run(world):
    await world.project()
    record_id = world.word("Haus", date(2026, 12, 1))
    world.result(record_id, "pass", TODAY)    # answered today: not in today's round
    await world.service.tick(NOON)
    assert world.notifier.calls == []


async def test_at_most_three_signals_ride_one_run_and_only_those_are_recorded(world):
    await world.project()
    ids = [world.leech(w, date(2026, 12, 5)) for w in ("Tisch", "Stuhl", "Lampe", "Fenster", "Teppich")]
    await world.service.tick(NOON)
    taken = [line for line in world.notifier.lines if line.startswith("signal ")]
    assert len(taken) == 3
    clock = (await world.store.get_project(USER, SLUG)).clock
    raised = {s.subject for s in clock.signals}
    assert len(raised) == 3 and raised <= set(ids)
    await world.service.tick(NOON + timedelta(days=1))    # the two left over come on the next day
    assert {s.subject for s in (await world.store.get_project(USER, SLUG)).clock.signals} == set(ids)


async def test_a_leech_is_raised_again_only_after_two_new_fails(world):
    await world.project()
    record_id = world.leech("Tisch", date(2026, 12, 1))     # fails on the 2nd..4th
    await world.service.tick(datetime(2026, 12, 5, 12, tzinfo=timezone.utc))
    assert sum(line.startswith("signal ") for line in world.notifier.lines) == 1
    world.result(record_id, "fail", date(2026, 12, 6))
    await world.service.tick(datetime(2026, 12, 7, 12, tzinfo=timezone.utc))
    assert sum(line.startswith("signal ") for line in world.notifier.lines) == 1     # one new fail: not yet
    world.result(record_id, "fail", date(2026, 12, 8))
    await world.service.tick(datetime(2026, 12, 9, 12, tzinfo=timezone.utc))
    assert sum(line.startswith("signal ") for line in world.notifier.lines) == 2
    assert (await world.store.get_project(USER, SLUG)).clock.last_raise("word-leech", record_id) == date(2026, 12, 9)


async def test_a_closed_project_is_skipped(world):
    await world.project()
    world.word("Haus")
    await world.store.archive_project(USER, SLUG, ProjectArchive(outcome="stopped", archived_at=NOON))
    counts = await world.service.tick(NOON)
    assert world.notifier.calls == [] and counts["projects"] == 0


async def test_an_inactive_user_is_skipped_by_the_fresh_read_not_the_list(world):
    await world.project()
    world.word("Haus")
    listed = world.users.by_id[USER].model_copy()            # the list still shows the user active
    world.users.by_id[USER] = world.users.by_id[USER].model_copy(update={"is_active": False})
    world.users.listed_stale = listed
    await world.service.tick(NOON)
    assert world.notifier.calls == [] and (await world.store.get_project(USER, SLUG)).clock is None


async def test_another_type_of_project_is_left_alone(world):
    assert await world.store.create_project(Project(
        user_id=USER, slug="plan", template="goal", execution=SETTING, provenance_key="other-key-here",
        created_at=NOON - timedelta(days=3)))
    counts = await world.service.tick(NOON)
    assert counts["projects"] == 0 and world.notifier.calls == []


async def test_the_worker_dispatches_the_learning_clock_task_type(world):
    await world.project()
    world.word("Haus")
    handler = WorkerHandler(agent_worker_handler=MagicMock(), email_indexing_service=MagicMock(),
                            consolidation_service=MagicMock(), agent_factory=MagicMock(), user_repo=MagicMock(),
                            tasks={"learning_clock": world.service})
    assert "learning_clock" in handler.task_types()
    world.service._now = lambda: NOON
    body, status = await handler.handle({"task_type": "learning_clock"})
    assert status == 200 and body == {"projects": 1, "raised": 1, "skipped": 0, "errors": 0}
    assert len(world.notifier.calls) == 1


async def test_the_clock_writes_its_signals_to_the_events_code_only_field_and_the_round_to_its_lines(world):
    await world.project()
    world.word("Haus")
    leech = world.leech("Tisch", date(2026, 12, 5))
    await world.service.tick(NOON)
    event = world.notifier.calls[0]["turn_event"]
    assert [line.startswith(f"signal word-leech: word {leech} ") for line in event.signals] == [True]
    assert not any(line.startswith("signal ") for line in event.lines)
    assert any("lang-word-review" in line for line in event.lines)
