"""The learning clock's silence ladder (`services/learning_clock_service.py` over `domain/learning_silence.py`, method
P18): the round cut after two full silent days, the comeback line on the day the silence reaches a week and nothing
past it, activity read from the stored owner turn and the calls kept in the project, a paused project skipped. The
world is the clock test's own (`test_learning_clock_service.World`): the real project store over `EvalDb`, the
in-memory workspace, a recording notifier."""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from src.domain.learner_record_write import write_learner_record
from src.domain.learning_clock_texts import COMEBACK_SKILL, comeback_line, round_line
from src.domain.learning_silence import CUT_ROUND_CAP
from src.domain.project import Project, ProjectSessionState
from src.domain.project_fold_inputs import project_file_path
from src.domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path
from src.domain.word_schedule import ROUND_CAP
from tests.unit.services.test_learning_clock_service import NOON, PROFILE, SETTING, SLUG, TEMPLATE, TODAY, USER, World

LEARNING_SKELETON_PASSPORT = "## Passport\nWritten by code at the first fold."


async def _learning_project(world: World, *, owner_day: Optional[date], state: Optional[str] = None) -> None:
    """The clock test's project and profile (window 08:00), with the last stored owner turn at noon (UTC) of
    `owner_day` (None: no owner turn stored) and `state` as its state.md."""
    at = datetime(owner_day.year, owner_day.month, owner_day.day, 12, tzinfo=timezone.utc) if owner_day else None
    assert await world.store.create_project(Project(
        user_id=USER, slug=SLUG, template="learning", execution=SETTING, provenance_key="amber-falcon-river",
        created_at=NOON - timedelta(days=60), session=ProjectSessionState(last_finished_owner_turn_started_at=at)))
    profile = write_learner_record(TEMPLATE, PROFILE, "", "", dict(op="add", language="de", window_start="08:00"),
                                   today=TODAY).text
    world.workspace.seed(USER, project_file_path(SLUG, PROFILE.path), profile)
    if state is not None:
        world.workspace.seed(USER, project_file_path(SLUG, "state.md"), state)


async def _quiet_world(owner_day: Optional[date], words: int = 25, *, state: Optional[str] = None) -> World:
    world = World()
    await _learning_project(world, owner_day=owner_day, state=state)
    for i in range(words):
        world.word(f"W{i}")
    return world


def _lines_of(world: World):
    return [line for call in world.notifier.calls for line in call["turn_event"].lines]


async def test_one_silent_day_keeps_the_full_round_and_two_cut_it():
    one = await _quiet_world(TODAY - timedelta(days=2))         # one full day between: 20
    await one.service.tick(NOON)
    assert _lines_of(one) == [round_line(ROUND_CAP)]
    two = await _quiet_world(TODAY - timedelta(days=3))         # two full days between: 15
    await two.service.tick(NOON)
    assert _lines_of(two) == [round_line(CUT_ROUND_CAP)]


async def test_an_owner_turn_resets_the_count():
    world = await _quiet_world(TODAY - timedelta(days=1))
    await world.service.tick(NOON)
    assert _lines_of(world) == [round_line(ROUND_CAP)]


async def test_a_call_kept_in_the_project_resets_the_count_and_one_of_another_origin_does_not():
    world = await _quiet_world(TODAY - timedelta(days=6))
    world.workspace.seed(USER, call_file_path(SLUG, "call-2026-12-09-1830-0a1b2c3d.md"), "# Call", origin="chat")
    await world.service.tick(NOON)
    assert _lines_of(world) == [round_line(CUT_ROUND_CAP)]     # a model's file is no call
    called = await _quiet_world(TODAY - timedelta(days=6))
    called.workspace.seed(USER, call_file_path(SLUG, "call-2026-12-09-1830-0a1b2c3d.md"), "# Call",
                          origin=TUTOR_CALL_ORIGIN)
    await called.service.tick(NOON)
    assert _lines_of(called) == [round_line(ROUND_CAP)]


async def test_a_call_alone_is_activity_without_any_owner_turn():
    world = await _quiet_world(None)
    world.workspace.seed(USER, call_file_path(SLUG, "call-2026-12-03-1830-0a1b2c3d.md"), "# Call",
                         origin=TUTOR_CALL_ORIGIN)
    await world.service.tick(NOON)
    [line] = _lines_of(world)
    assert line == comeback_line(date(2026, 12, 3), 7)


async def test_the_comeback_line_rides_alone_on_exactly_the_seventh_day():
    world = await _quiet_world(TODAY - timedelta(days=7))
    counts = await world.service.tick(NOON)
    assert counts["raised"] == 1
    [line] = _lines_of(world)
    assert line == comeback_line(TODAY - timedelta(days=7), 7)
    assert line.startswith("Quiet:") and "7 days" in line and f"Load the {COMEBACK_SKILL} skill" in line
    assert not any(text.startswith("Round") for text in _lines_of(world))


async def test_the_comeback_line_starts_a_run_with_nothing_due():
    world = World()
    await _learning_project(world, owner_day=TODAY - timedelta(days=7))
    counts = await world.service.tick(NOON)
    assert counts["raised"] == 1 and _lines_of(world) == [comeback_line(TODAY - timedelta(days=7), 7)]


async def test_nothing_at_all_on_the_eighth_day_and_after():
    for quiet in (8, 15):
        world = await _quiet_world(TODAY - timedelta(days=quiet))
        counts = await world.service.tick(NOON)
        assert world.notifier.calls == [] and counts["raised"] == 0


async def test_the_sixth_day_gets_the_cut_round_and_nothing_else():
    world = await _quiet_world(TODAY - timedelta(days=6))
    await world.service.tick(NOON)
    assert _lines_of(world) == [round_line(CUT_ROUND_CAP)]


async def test_the_next_days_of_one_stretch_send_nothing_after_the_comeback_line():
    world = await _quiet_world(TODAY - timedelta(days=7))
    for offset in range(4):
        await world.service.tick(NOON + timedelta(days=offset))
    assert len(world.notifier.calls) == 1 and _lines_of(world)[0].startswith("Quiet:")


async def test_a_paused_project_gets_nothing_and_its_day_is_not_taken():
    paused = LEARNING_SKELETON_PASSPORT.replace(
        "Written by code at the first fold.", "name: vokabeln\ntype: learning\nstatus: paused\nlast fold: 2026-12-01")
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    skeleton = load_project_packages(PROJECT_PACKAGES_ROOT).types["learning"].skeleton["state.md"]
    assert LEARNING_SKELETON_PASSPORT in skeleton
    for quiet in (1, 7):
        world = await _quiet_world(TODAY - timedelta(days=quiet),
                                   state=skeleton.replace(LEARNING_SKELETON_PASSPORT, paused))
        counts = await world.service.tick(NOON)
        assert world.notifier.calls == [] and counts["raised"] == 0
        assert (await world.store.get_project(USER, SLUG)).clock is None
    active = await _quiet_world(TODAY - timedelta(days=1), state=skeleton.replace(
        LEARNING_SKELETON_PASSPORT, paused.replace("status: paused", "status: active")))
    await active.service.tick(NOON)
    assert _lines_of(active) == [round_line(ROUND_CAP)]


async def test_a_bound_call_never_sent_to_the_project_resets_the_count():
    # The learner called the tutor bound to this project yesterday and never sent the call, so calls/ holds no file;
    # the call's end recorded its day on the project's clock (TutorCallHandoff -> TutorCallService.record_call_day).
    from src.services.tutor_call_handoff_service import TutorCallHandoff
    from src.services.tutor_call_service import CallDelivery, TutorCallService
    from src.domain.tutor_call_block import MustSayWord
    from src.domain.tutor_lesson_opening import OPENING_FIELD, LessonOpening
    from tests.support.voice_tickets import DIGEST_KEY
    from tests.unit.web.test_voice_web_call_app import MemoryStore

    async def nothing(*_):
        return None
    world = await _quiet_world(TODAY - timedelta(days=6))
    tutor = TutorCallService(nothing, world.store, nothing, world.workspace, world.users,  # type: ignore[arg-type]
                             delivery=CallDelivery(None, None, None, 0))  # type: ignore[arg-type]
    handoff = TutorCallHandoff(MemoryStore(), None, digest_key=DIGEST_KEY,  # type: ignore[arg-type]
                               call_day=tutor.record_call_day)
    started = datetime(2026, 12, 9, 18, 30, tzinfo=timezone.utc)
    turns = [{"request_text": "", "response_text": "Hello", "started_at": started.isoformat(),
              "ended_at": (started + timedelta(minutes=9)).isoformat(), "finish_reason": "completed"}]
    kind = {"call_kind": "web", "mode": "tutor",
            OPENING_FIELD: LessonOpening(SLUG, (MustSayWord("W1", "W1"),)).to_record()}

    await handoff.call_ended(USER, "a1", "t1", kind, turns, send_requested=False)

    assert await world.workspace.list(USER, call_file_path(SLUG, "")) == []      # nothing was sent: no call file
    await world.service.tick(NOON)
    assert _lines_of(world) == [round_line(ROUND_CAP)]                     # one silent day: the full round
