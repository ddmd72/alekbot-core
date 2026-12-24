"""The scene that waits with the voice partner (`domain/coaching_types/learning/call_scene.py`, COACHING_PLATFORM_RFC
§5.6.2): which one a call gets, whether it is a lesson or the learner's own practice, whether it was played before, and what
the coach is told of it when a lesson closes. From facts alone, then over a stored course. Every value is invented."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from functools import partial
from types import SimpleNamespace

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course
from src.domain.coaching.api import SittingLine
from src.domain.coaching.names import WEEKDAYS
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.call_course import INTAKE_TASK, WAITING_TALK, call_course
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.call_scene import LET_GO_AFTER
from src.domain.coaching_types.learning.kept_call import CallTask, task_of, with_task
from src.domain.coaching_types.learning.lesson_call import lesson_call_payload
from src.domain.coaching_types.learning.plan_scenes import scene_problems
from src.domain.coaching_types.learning.tutor_call_block import KNOWN_OF_THE_CALL, LessonLists, render_course_block
from src.domain.coaching_types.learning.tutor_call_review_texts import with_must_say
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.domain.coaching_types.learning.vocabulary import SENT_CALL_ORIGIN
from src.domain.voice_pace import VoicePace
from src.services.coaching.call_reader import CallReader
from src.services.coaching_types.learning.kept_call_scenes import KeptCallScenes
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.shipped_coaching_types import shipped_descriptors
from tests.support.learning_kit import DAY, facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning import lesson_world
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_call_desk import review, sample
from tests.unit.coaching_types.learning.test_call_scene import _at, _day, _ran, _unit
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY, TEXTS

EVERY_DAY = value("a1", "availability", {"value": list(WEEKDAYS)}, key="sittings")
PLAIN = {"what": "Toy line"}


def _practice(n):
    return {"what": f"Toy line {n}", "practice": f"Toy practice {n}", "talk": "Toy manner", "pace": "slow"}


def _call(n):
    return {"what": f"Toy line {n}", "call": f"Toy call {n}", "call_gives": "Toy reason", "talk": "Toy manner"}


def _course(unit, coming, *values, today=None, had_today=False, kept=(), last=None, spent=None, evidence=()):
    """A call's course: `coming` and `today` are numbers of lines; `last`: the sitting of the lesson held last."""
    if last is None and unit.ran:
        last = unit.ran[-1][1]
    if last is not None:
        unit = replace(unit, last=(next(line for line in unit.lines if line[0].line == last.line.line), last))
    line = {None: None, **{n: of for n, of in enumerate(unit.lines, 1)}}
    return call_course(facts(EVERY_DAY, *values, evidence=evidence) if evidence else facts(EVERY_DAY, *values), True,
                       line[today], line[coming], had_today or today is not None, spent=spent, unit=unit, kept=kept, running=True)


def _lesson(text, n):
    return CallTask(text, _at(n))


def _beside(text):
    return CallTask(text, None, practice=True)


# ----------------------------------------------------------------------------- which scene


def test_a_call_after_a_lesson_plays_that_lessons_practice_whoever_comes_next():
    unit = _unit(_practice(1), _practice(2), _call(3), ran=[_ran(1, days=-1)], on=_day(-1))
    course = _course(unit, 2)
    assert course.task == _beside("Toy practice 1") and (course.talk, course.pace) == ("Toy manner", VoicePace.SLOW)
    assert course.known["practice"] == "yes" and course.next_about == "Toy line 2"
    tonight = _course(replace(unit, ran=(_ran(1, days=0),)), 2, today=1)
    assert tonight.task == _beside("Toy practice 1")


def test_before_any_lesson_a_call_plays_the_coming_line():
    assert _course(_unit(_practice(1), _call(2)), 1).task == _beside("Toy practice 1")
    first = _course(_unit(_call(1), _practice(2)), 1)
    assert first.task == _lesson("Toy call 1", 1) and "practice" not in first.known and first.next_about == "Toy line 2"


@pytest.mark.parametrize("last, due", [(-1, True), (0, False)], ids=["its-day-came", "the-evening-of-the-last-lesson"])
def test_the_coming_lines_call_is_due_once_a_lesson_day_came(last, due):
    unit = _unit(_practice(1), _call(2), _practice(3), ran=[_ran(1, days=last)], on=_day(-3))
    task = _course(unit, 2, had_today=last == 0, today=1 if last == 0 else None).task
    assert task == (_lesson("Toy call 2", 2) if due else _beside("Toy practice 1"))


def test_a_call_left_behind_goes_on_waiting_and_is_let_go_after_three_lines():
    lines = [_call(1), *map(_practice, range(2, 7))]
    for held in range(1, LET_GO_AFTER + 1):
        ran = [_ran(1, days=-9), *(_ran(1 + n, days=n - 9) for n in range(1, held + 1))]
        task = _course(_unit(*lines, ran=ran, on=_day(-10)), held + 2).task
        assert task == (_lesson("Toy call 1", 1) if held < LET_GO_AFTER else _beside(f"Toy practice {held + 1}"))


def test_a_call_left_behind_gives_way_to_the_next_call_reached_and_does_not_come_back_after_it():
    unit = _unit(_call(1), _call(2), _practice(3), ran=[_ran(1, days=-2)], on=_day(-3))
    assert _course(unit, 2).task == _lesson("Toy call 2", 2)
    held = replace(unit, ran=(*unit.ran, _ran(2, days=-1, origin=SENT_CALL_ORIGIN)))
    assert _course(held, 3).task == _beside("Toy call 2")


def test_a_check_is_never_played_again_as_a_practice():
    check = {**_call(2), "check_tasks": ["toy-check-1"]}
    unit = _unit(_practice(1), check, _practice(3), ran=[_ran(1, days=-2), _ran(2, days=-1, origin=SENT_CALL_ORIGIN)],
                 on=_day(-3))
    assert _course(unit, 3).task == _beside("Toy practice 1")


def test_a_practice_beside_a_check_is_no_check_and_is_played():
    unit = _unit(_practice(1), {**_practice(2), "check_tasks": ["toy-check-1"]}, _practice(3),
                 ran=[_ran(1, days=-2), _ran(2, days=-1)], on=_day(-3))
    assert _course(unit, 3).task == _beside("Toy practice 2")


@pytest.mark.parametrize("today", [None, 1], ids=["the-day-after", "the-same-evening"])
def test_after_a_check_with_no_lesson_before_it_the_coming_lines_scene_waits(today):
    check = {**_call(1), "check_tasks": ["toy-check-1"]}
    ran = [_ran(1, days=0 if today else -1, origin=SENT_CALL_ORIGIN)]
    assert _course(_unit(check, _practice(2), ran=ran, on=_day(-1)), 2, today=today).task == _beside("Toy practice 2")
    assert _course(_unit(check, _call(2), ran=ran, on=_day(-1)), 2, today=today).task == _lesson("Toy call 2", 2)


def test_on_the_evening_of_the_trial_the_first_lines_scene_waits():
    assert _course(_unit(_practice(1), _call(2)), 1, had_today=True).task == _beside("Toy practice 1")
    assert _course(_unit(_call(1), _practice(2)), 1, had_today=True).task == _lesson("Toy call 1", 1)


@pytest.mark.parametrize("coming", [_practice(1), _call(1)], ids=["practice", "call"])
def test_a_call_line_done_in_writing_whose_unit_or_plan_is_gone_is_practised_until_the_next_lesson(coming):
    """The lesson held last is of the unit before, or of a line the plan's new version left out."""
    before = (SittingLine("plan-0", 1, "u0", 1, "u0:l7"), _call(7))
    unit = replace(_unit(coming, _practice(2), on=DAY), last=(before, replace(_ran(1, days=0)[1], line=before[0])))
    assert _course(unit, 1, had_today=True).task == _beside("Toy call 7")


def test_a_call_line_gone_back_to_in_writing_leaves_its_scene_to_practise():
    unit = _unit(_practice(1), _call(2), _call(3), _practice(4), on=_day(-4), ran=[
        _ran(1, days=-3), _ran(3, days=-2, origin=SENT_CALL_ORIGIN), _ran(2, days=-1)])
    assert _course(unit, 4).task == _beside("Toy call 2")


def test_a_plan_from_before_the_two_fields_gives_a_call_what_it_gave():
    old = _unit(PLAIN, {"what": "Toy line", "call": "Toy call 2"}, PLAIN, ran=[_ran(1, days=-1)], on=_day(-1))
    assert _course(old, 2).task == _lesson("Toy call 2", 2)
    assert _course(old, 1).task is None and _course(_unit(PLAIN, PLAIN), 1).task is None


def test_the_intake_and_the_final_task_go_before_any_practice():
    unit = _unit(_practice(1), ran=[_ran(1, days=-1)], on=_day(-1))
    intake = _course(unit, None, value("b1", "bound_for", {"value": "intake"}))
    assert intake.task == CallTask(INTAKE_TASK, None, Measure.INTAKE)
    assert _course(unit, None, spent=({"what": "Toy final"}, ({"practice": "Toy practice 1"},))).task.measure is Measure.UNIT


# ----------------------------------------------------------------------------- between the intake and the first unit's plan

PLANNING = value("b1", "bound_for", {"value": "plan"})
MEETING = value("s1", "situations", {"text": "Toy meeting", "date": "2027-04-01"}, key="situ-1")
UNNAMED = value("s2", "situations", {"text": "Toy silence", "outcome": "not named"}, key="situ-2")
LIKED = value("i1", "interests", {"text": "Toy trams"}, key="int-1")


def _waits(*values, active=True, kept=()):
    return call_course(facts(*values), active, None, None, False, kept=kept)


def test_after_the_intake_a_call_talks_of_their_situation_as_a_practice_until_a_unit_is_planned():
    course = _waits(PLANNING, MEETING, LIKED)
    assert course.task.practice and course.task.measure is None and course.task.line is None
    assert course.task.text == f"{WAITING_TALK}a role play of a situation of theirs. The situation: Toy meeting"
    assert course.known["practice"] == "yes" and "repeat" not in course.known
    assert _waits(PLANNING, MEETING, kept=[course.task.text]).known["repeat"] == "yes"
    planned = _unit(_practice(1), _call(2))
    assert call_course(facts(PLANNING, MEETING), True, None, planned.lines[0], False, unit=planned).task == _beside("Toy practice 1")


def test_where_they_would_name_no_situation_the_talk_is_of_what_they_like():
    text = _waits(PLANNING, UNNAMED, LIKED).task.text
    assert text.endswith("What they said they like: Toy trams") and "situation" not in text and "Toy silence" not in text
    bare = _waits(PLANNING, UNNAMED).task.text
    assert bare.endswith("they tell, you ask.") and "What they said" not in bare


def test_a_course_not_begun_or_paused_has_no_such_talk():
    assert _waits(MEETING).task is None and _waits(value("b1", "bound_for", {"value": "start"}), MEETING).task is None
    assert _waits(PLANNING, MEETING, active=False).task is None


def test_a_paused_course_has_no_scene():
    unit = _unit(_practice(1), _practice(2), ran=[_ran(1, days=-1)], on=_day(-1))
    assert call_course(facts(), False, None, unit.lines[1], False, unit=unit).task is None


# ----------------------------------------------------------------------------- played before


def test_a_scene_is_told_as_a_repeat_only_when_a_record_or_a_kept_call_holds_it():
    unit = _unit(_practice(1), _practice(2), ran=[_ran(1, days=-1)], on=_day(-1))
    assert "repeat" not in _course(unit, 2).known
    assert "repeat" not in _course(unit, 2, kept=["Toy other"]).known
    assert _course(unit, 2, kept=["Toy  practice 1"]).known["repeat"] == "yes"
    called = _unit(_call(1), _practice(2), ran=[_ran(1, days=-1, origin=SENT_CALL_ORIGIN)], on=_day(-1))
    assert _course(called, 2).known["repeat"] == "yes"


def test_a_call_not_sent_is_known_so_the_next_is_not_told_that_none_is_on_record():
    unit = _unit(_practice(1), ran=[_ran(1, days=-1)], on=_day(-1))
    assert "first_call" in _course(unit, 1).known and "first_call" not in _course(unit, 1, kept=["Toy practice 1"]).known


def test_the_block_tells_the_partner_of_a_practice_and_a_repeat_and_never_what_the_call_gives():
    course = _course(_unit(_call(1), _practice(2), ran=[_ran(1, days=-1, origin=SENT_CALL_ORIGIN)], on=_day(-1)), 2)
    block = render_course_block({}, "", LessonLists(), course.task.text, None, None, course.known)
    assert KNOWN_OF_THE_CALL["practice"] in block and KNOWN_OF_THE_CALL["repeat"] in block
    assert "Toy reason" not in block and "call_gives" not in block
    # The lesson's general text has a longer call and the scene run again; the value's own words go before it.
    assert "before your usual length and repeated runs" in KNOWN_OF_THE_CALL["practice"]


START = datetime(2027, 3, 8, 9, tzinfo=timezone.utc)


def _kept(slug, task, said="Toy words"):
    turns = [{"request_text": said, "response_text": "Toy answer"}]
    return SimpleNamespace(label="toy", payload=lesson_call_payload(turns, LessonOpening(slug, (), task), START, 60.0))


class _Inbox:
    def __init__(self, *items, fails=False):
        self.items, self.fails = items, fails

    async def list_items(self, user_id, states, type_id):
        if self.fails:
            raise RuntimeError("toy")
        return self.items


async def test_the_kept_calls_of_the_project_in_which_the_learner_spoke_name_their_scenes():
    items = [_kept("toy", _beside("Toy practice 1")), _kept("toy", _lesson("Toy call 2", 2)), _kept("toy", None),
             _kept("other", _beside("Toy other")), _kept("toy", _beside("Toy silent"), said=""),
             SimpleNamespace(label="broken", payload={"turns": "toy"})]
    assert await KeptCallScenes(_Inbox(*items)).of(USER, "toy") == ("Toy practice 1", "Toy call 2")
    assert await KeptCallScenes(_Inbox(fails=True)).of(USER, "toy") == ()


# ----------------------------------------------------------------------------- the practice on its way to the review


def test_a_practice_is_read_back_from_its_record_its_opening_and_its_file():
    task = _beside('Toy "practice"')
    assert CallTask.from_record(task.to_record()) == task
    opening = LessonOpening("toy", (), task)
    assert LessonOpening.from_record(opening.to_record()) == opening
    assert task_of(with_must_say(with_task("# Toy\n", task), ())) == task


def test_an_older_revision_reads_a_practice_as_a_call_without_a_task():
    """It knows the opening's `task` alone, and leaves out a field it does not know."""
    record = LessonOpening("toy", (), _beside("Toy practice")).to_record()
    assert "task" not in record
    assert LessonOpening.from_record({k: v for k, v in record.items() if k != "practice"}) == LessonOpening("toy", ())


@pytest.mark.parametrize("change", [{"practice": "yes"}, {"measure": "check", "checks": []},
                                    {"line": "u1:l1", "plan": "plan-1", "version": 1, "attempt": 1}])
def test_a_practice_of_a_line_or_with_a_measure_is_no_task(change):
    assert CallTask.from_record({**_beside("Toy").to_record(), **change}) is None


# ----------------------------------------------------------------------------- over a stored course

STORED = (_practice(1), _call(2), _practice(3), _practice(4))


@pytest.fixture(autouse=True)
def _whole_type(monkeypatch):
    """These courses are of the type as it ships, the rule of a unit's lines with it."""
    [shipped] = [d for d in shipped_descriptors() if d.package == "learning"]
    assert shipped.unit_plan_rule is scene_problems
    whole = CoachingRegistry.build([TypeRegistration(shipped, TypeAssets(TEXTS, TEXTS))])
    monkeypatch.setattr(lesson_world, "REGISTRY", whole)


@pytest.fixture
async def world(kit_db, monkeypatch):
    made = await LessonWorld(kit_db).begin(STORED)
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=made.clock))
    return made


async def _now(world):
    return await learning_call_course(REGISTRY, world.store)(USER, SLUG, ZONE)


async def _taught(world, **close):
    """A lesson of the chat on the next line, or on the one named: the close's answer."""
    line = close.pop("line", None)
    await world.wrote((await world.turn()).lesson("open", **({"line": line} if line else {})))
    return (await world.wrote((await world.turn()).lesson("close", **{"line_ran": "yes", **close}, evidence=[
        {"kind": "sample", "fields": {"skill": "writing", "help": "alone"}}]))).result_str


async def test_a_plan_refused_for_its_scenes_is_mended_by_what_the_refusal_says_and_the_course_goes_on(kit_db, monkeypatch):
    world = await LessonWorld(kit_db).begin(())
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    bare = [{"what": f"Toy line {n}"} for n in range(1, 5)]
    plan = partial(item, "plan", kind="unit_plan", for_="u1", in_force=True, why="correction: the plan of the unit")
    refused = await (await world.turn()).coaching("unit_plan", plan(outline=bare))
    assert "lines 1, 2, 3 and 4: no scene for Lelik" in refused.result_str and "lines 1 to 4: no call" in refused.result_str
    assert "_pointer" not in world.kit.raw("coaching_current")
    await world.wrote((await world.turn()).coaching("unit_plan", plan(outline=list(STORED))))
    assert world.next_line() == "u1:l1" and (await _now(world)).task == _beside("Toy practice 1")


async def test_the_close_hands_over_the_scene_that_waits_once(world):
    first = await _taught(world)
    assert texts.scene_waits("u1:l1", "Toy practice 1", True) in first
    assert (await _now(world)).task == _beside("Toy practice 1")
    world.night()
    assert (await _now(world)).task == _lesson("Toy call 2", 2)
    missed = await _taught(world, line_ran="cut_short", next_line="u1:l3")
    assert texts.scene_waits("u1:l2", "Toy call 2", False) in missed
    world.night()
    after = await _taught(world)
    assert texts.scene_waits_still("u1:l2") in after and "Toy call 2" not in after
    assert (await _now(world)).task == _lesson("Toy call 2", 2)


async def test_a_lesson_judged_again_names_no_scene_a_second_time(world):
    assert texts.scene_waits("u1:l1", "Toy practice 1", True) in await _taught(world, line_ran="cut_short")
    again = await world.wrote((await world.turn()).lesson("report", line_ran="yes"))
    assert "judged again" in again.result_str and "Toy practice 1" not in again.result_str


async def test_a_calls_review_tells_the_coach_of_no_scene(world):
    done = await (await review(world, "u1:l2")).lesson("close", line_ran="yes", evidence=[sample()])
    assert not done.failed and "waits with Lelik" not in done.result_str


async def _marked(world, **how):
    """Code's mark of a call held for u1:l2 that no review read."""
    at = SittingLine(world.kit.raw("coaching_current")["_pointer"]["plan"],
                     world.kit.raw("coaching_current")["_pointer"]["version"], "u1", 1, "u1:l2")
    record = TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock)
    assert await record.mark(USER, SLUG, ZONE, "projects/toy/calls/call-a.md", "Toy marker of the learner", world.today(), at, **how)


async def test_a_call_sent_and_still_to_be_read_is_not_asked_for_again_and_once_given_up_it_is_as_a_repeat(world):
    await _taught(world)
    world.night()
    assert (await _now(world)).task == _lesson("Toy call 2", 2)
    await _marked(world, until=world.today() + timedelta(days=1))
    meanwhile = await _now(world)
    assert meanwhile.task == _beside("Toy practice 1") and "first_call" not in meanwhile.known
    assert "its call of 2027-03-09 is not read, so not judged yet" in (await world.turn()).note
    world.clock.now += timedelta(minutes=5)
    await _marked(world, outcome="given_up")
    given_up = await _now(world)
    assert given_up.task == _lesson("Toy call 2", 2) and given_up.known["repeat"] == "yes"


async def test_the_close_never_says_of_a_call_sent_and_not_read_that_it_was_not_held(world):
    await _taught(world)
    world.night()
    await _marked(world, until=world.today() + timedelta(days=1))
    after = await _taught(world, line="u1:l3", line_ran="cut_short", next_line="u1:l3")
    assert texts.scene_waits("u1:l3", "Toy practice 3", True) in after and "Toy call 2" not in after
    world.night(2)                                                     # the last late try's day is over, and no mark says more
    late = await _taught(world)
    assert "Toy call 2" in late and "was never read" in late and "not held yet" not in late


async def test_after_the_last_line_the_final_task_waits(kit_db):
    world = await LessonWorld(kit_db).begin((_practice(1),))
    assert texts.FINAL_TASK_WAITS in await _taught(world)


async def test_a_plan_from_before_leaves_the_close_as_it_was(kit_db, monkeypatch):
    """The plan was saved before a unit's lines were judged."""
    before = TypeRegistration(replace(LEARNING, unit_plan_rule=None), TypeAssets(TEXTS, TEXTS))
    monkeypatch.setattr(lesson_world, "REGISTRY", CoachingRegistry.build([before]))
    world = await LessonWorld(kit_db).begin((PLAIN, PLAIN))
    assert "Lelik" not in await _taught(world)


async def test_a_unit_without_a_lesson_yet_is_practised_with_the_last_lesson_of_the_unit_before(world):
    await _taught(world)
    world.night()
    turn = await world.turn()
    await world.wrote(turn.coaching("unit_end", item("set", attribute="unit_result", fields={"result": "met"})))
    await world.plan((_practice(7), _call(8)), unit="u2")
    assert world.next_line() == "u2:l1"
    assert (await _now(world)).task == _beside("Toy practice 1")


async def test_a_line_done_under_the_plans_older_version_is_passed_by_its_words(world):
    done = await (await review(world, "u1:l2")).lesson("close", line_ran="yes", evidence=[sample()])
    assert not done.failed and world.next_line() == "u1:l1"
    world.night()
    await world.plan((*STORED[:2], _practice(5), _practice(6)))
    await _taught(world)
    assert world.next_line() == "u1:l3"


async def test_the_days_lines_show_the_scene_of_a_line_until_its_lesson_was_held(world):
    before = (await world.turn()).note
    assert "Toy practice 1" in before and "Toy call 2" not in before
    await _taught(world)
    after = (await world.turn()).note
    assert "Toy line 2" in after and "Toy call 2" not in after and "Toy practice 3" not in after


def test_a_scene_handed_over_before_is_not_claimed_to_have_been_told():
    said = texts.scene_waits_still("u1:l2")
    assert "whether you told the learner of it is on no record" in said and "if not, tell them now" in said
