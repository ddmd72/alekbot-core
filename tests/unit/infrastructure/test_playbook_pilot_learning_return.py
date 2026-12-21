"""A Learning learner's return (`owner_returns`) is measured by the same activity the silence ladder counts: the pilot
asks `LearningSilenceReader.quiet_days` at a Learning owner run's start, and `run_events` fires the return when the
learner writes after seven or more silent learner days, counted from their last owner turn or call. The reader is the
real one over the world below (the real project store over `EvalDb`, the in-memory workspace); the pilot is the
ranked one over the moment tree with the typed events installed."""
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.moment_index import MOMENT_EVENT_OVERRIDES
from src.domain.playbook import PlaybookEvent, PlaybookGeneration
from src.domain.project import Project, ProjectExecutionSetting, ProjectSessionState, ProjectTurnDraft, TurnKind
from src.domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path
from src.domain.user import PerformanceTier, UserProfile
from src.services.learning_silence_reader import LearningSilenceReader
from tests.support.firestore_eval import EvalDb
from tests.unit.infrastructure.test_playbook_pilot import _GenerationReader, _ranked
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SLUG = "vokabeln"
USER = "u1"
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")


class Users:
    def __init__(self, *profiles: UserProfile) -> None:
        self.by_id = {p.user_id: p for p in profiles}
        self.listed_stale: Optional[UserProfile] = None   # what `list_users` shows, while `get_user` holds the truth

    async def list_users(self) -> List[UserProfile]:
        return [self.listed_stale] if self.listed_stale is not None else list(self.by_id.values())

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.by_id.get(user_id)


class World:
    """The three parts of the deleted clock test's world this file uses: the real project store over `EvalDb`, the
    in-memory workspace and the users."""

    def __init__(self, timezone_name: str = "UTC") -> None:
        self.users = Users(UserProfile(user_id=USER, email="learner@example.com", account_id="a1"))
        self.users.by_id[USER].config.timezone = timezone_name
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.workspace = InMemoryWorkspaceStore()

BACK = "playbook/moments/back-after-pause_by_owner-message_for_learning.md"
LAST = date(2026, 12, 3)                     # the learner's last active day L


def _at(day: date, hour: int = 9) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


async def _world(owner_day: date) -> World:
    world = World()
    assert await world.store.create_project(Project(
        user_id=USER, slug=SLUG, template="learning", execution=SETTING, provenance_key="amber-falcon-river",
        created_at=_at(date(2026, 11, 1)),
        session=ProjectSessionState(last_finished_owner_turn_started_at=_at(owner_day))))
    return world


async def _begin(world: World, day: date, *, reader=True, owner=True):
    silence = LearningSilenceReader(projects=world.store, workspace=world.workspace, users=world.users)
    pilot = _ranked(clock=lambda: _at(day, 10), event_overrides=MOMENT_EVENT_OVERRIDES,
                    generation_reader=_GenerationReader(PlaybookGeneration(
                        turns=(), after_fold=False, owner_turn_stored=True,
                        last_owner_turn_at=(await world.store.get_project(USER, SLUG)).session
                        .last_finished_owner_turn_started_at)),
                    quiet_reader=silence.quiet_days if reader else None)
    return await pilot.begin(user_id=USER, slug=SLUG, project_type="learning", generation=2, run_origin="chat",
                             owner_turn=owner, title="Lessons", description="Words for the trip")


def _returns(trace) -> bool:
    return trace.events == [PlaybookEvent.OWNER_RETURNS.value] and trace.event_pointers == [BACK]


async def test_a_learner_who_called_every_day_but_did_not_write_for_a_week_gets_no_return_card():
    world = await _world(LAST - timedelta(days=1))
    for n in range(8):                       # a kept call each day, up to yesterday
        day = LAST + timedelta(days=n)
        world.workspace.seed(USER, call_file_path(SLUG, f"call-{day.isoformat()}-1830-0a1b2c3d.md"), "# Call",
                             origin=TUTOR_CALL_ORIGIN)
    trace = await _begin(world, LAST + timedelta(days=8))
    assert trace.events == [] and trace.event_pointers == []


async def test_an_unsent_bound_call_counts_like_a_kept_one():
    world = await _world(LAST - timedelta(days=1))
    assert await world.store.record_call_day(USER, SLUG, LAST + timedelta(days=6))
    assert (await _begin(world, LAST + timedelta(days=8))).events == []


async def test_a_learner_whose_last_activity_was_day_l_writing_on_l_plus_7_gets_it_once():
    world = await _world(LAST)
    assert not _returns(await _begin(world, LAST + timedelta(days=6)))
    assert _returns(await _begin(world, LAST + timedelta(days=7)))
    # That message is stored as the learner's last owner turn: the next message, the same day, is no return.
    draft = ProjectTurnDraft(kind=TurnKind.OWNER, created_at=_at(LAST + timedelta(days=7), 11),
                             started_at=_at(LAST + timedelta(days=7), 10), text="back again", answer="welcome back",
                             prompt_text="back again")
    assert await world.store.append_turn(USER, SLUG, draft, "turn-back") is not None
    assert (await _begin(world, LAST + timedelta(days=7))).events == []


async def test_a_learning_run_never_falls_back_to_the_owner_turns_time():
    # Without the silence reader, or when it fails, no Learning return is known: the stored owner turn's time
    # (here ten days back) is not read for a Learning run.
    world = await _world(LAST)
    assert (await _begin(world, LAST + timedelta(days=10), reader=False)).events == []

    async def down(user_id, slug, now):
        raise RuntimeError("store down")
    pilot = _ranked(clock=lambda: _at(LAST + timedelta(days=10)), event_overrides=MOMENT_EVENT_OVERRIDES,
                    generation_reader=_GenerationReader(PlaybookGeneration(
                        turns=(), after_fold=False, owner_turn_stored=True, last_owner_turn_at=_at(LAST))),
                    quiet_reader=down)
    trace = await pilot.begin(user_id=USER, slug=SLUG, project_type="learning", generation=2, run_origin="chat",
                              owner_turn=True)
    assert trace.events == []


async def test_a_clock_run_after_the_silence_is_no_return():
    world = await _world(LAST)
    assert (await _begin(world, LAST + timedelta(days=7), owner=False)).events == []


async def test_with_selector_keeps_the_silence_reader():
    world = await _world(LAST)
    silence = LearningSilenceReader(projects=world.store, workspace=world.workspace, users=world.users)
    pilot = _ranked(clock=lambda: _at(LAST + timedelta(days=7), 10), event_overrides=MOMENT_EVENT_OVERRIDES,
                    quiet_reader=silence.quiet_days).with_selector(None)
    trace = await pilot.begin(user_id=USER, slug=SLUG, project_type="learning", generation=2, run_origin="chat",
                              owner_turn=True)
    assert _returns(trace)
