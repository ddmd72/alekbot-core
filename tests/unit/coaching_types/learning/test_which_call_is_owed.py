"""Which lesson a call is of when more than one could be meant (`lesson_sheet.sheet_waiting`, `kept_calls.py`, `call_desk.py`;
COACHING_PLATFORM_RFC §5.6.2): a debt of an earlier evening, a call broken off and gone on with, and a sheet written while a
call was being read. Evenings, the real inbox store and reviews over the store kit. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import Outcome
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning.call_course import UNIT_TASK
from src.domain.coaching_types.learning.lesson_sheet import (CallStands, HeldCall, OpenedSheet, Waiting, parse_sheet, sheet_of,
                                                             sheet_text, sheet_waiting)
from src.domain.coaching_types.learning.strands import voice_tutor
from src.domain.coaching_types.learning.vocabulary import CALL_TASK
from src.domain.voice_resume import RESUME_TTL_S
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, ZONE
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import (ALL, RAW, SHEET, SMALL, evening,
                                                                               review, said, sheet_of_last, went)
from tests.unit.coaching_types.learning.test_call_plays_its_sheet import LINE, SPENT, _course, _key, _lesson
from tests.unit.coaching_types.learning.test_kept_calls import LINE as KEPT_LINE
from tests.unit.coaching_types.learning.test_kept_calls import ONE, Kept

OTHER = replace(LINE, line="u1:l2")
LATER = {**RAW, "call_gives": "Toy aim of the goodbye."}
STAYS = "it stays only because the call of the lesson of Mon 2027-03-08 is owed"


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


@pytest.fixture
async def kept(kit_db):
    held = Kept(kit_db)
    await held.course.begin()
    return held


def _waits(*lessons, calls=()):
    found = sheet_waiting(lessons, calls)
    return (found.opened.lesson, found.of_lesson, found.late)


# ----------------------------------------------------------------------------- a debt


def test_the_latest_lesson_comes_first_then_a_debt_then_the_last_situation_of_no_lesson():
    debt, last = _lesson(), _lesson(days=1, line=OTHER)
    assert _waits(debt, last) == (_key(1), True, False)
    paid = _lesson(days=1, line=OTHER, call="in")
    assert _waits(debt, paid) == (_key(), True, True)
    assert _waits(_lesson(call="in"), paid) == (_key(1), False, False)


@pytest.mark.parametrize("stands", [CallStands.SENT, CallStands.UNREAD])
def test_a_debt_is_played_while_the_latest_ones_call_is_read_and_one_being_read_itself_is_not(stands):
    lessons = _lesson(), _lesson(days=1, line=OTHER)
    assert _waits(*lessons, calls=[HeldCall(_key(1), stands, DAY)]) == (_key(), True, True)
    assert _waits(*lessons, calls=[HeldCall(k, stands, DAY) for k in (_key(), _key(1))]) == (_key(1), False, False)


def test_a_line_taken_up_again_owes_only_the_later_lessons_call():
    assert _waits(_lesson(), _lesson(days=1, call="in")) == (_key(1), False, False)
    bare = _lesson(days=1, sheet=None)
    assert _waits(_lesson(), bare) == (_key(), True, False)                                 # that one has nothing to play
    assert _waits(_lesson(), replace(bare, outcome=Outcome.DONE)) == (_key(), False, False)   # and did the line all the same


def test_the_end_of_the_unit_comes_before_a_debt_and_after_the_last_lessons_own():
    done = _course(_lesson(), _lesson(days=1, line=OTHER, call="in"), coming=None, spent=SPENT)
    assert done.sheet is None and done.task.text.startswith(UNIT_TASK)
    assert _course(_lesson(), _lesson(days=1, line=OTHER), coming=None, spent=SPENT).sheet.lesson == _key(1)


async def test_the_line_of_a_debt_says_what_it_waits_for_and_its_late_call_moves_the_course_once(world):
    first = await evening(world, *ALL)
    assert STAYS in (await world.turn("Toy hello")).note
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open", line="u1:l2", evidence=[verdict("G04"), verdict("G05")]))
    await world.wrote(turn.lesson("close", line_ran="yes", homework="Toy task"))
    await world.wrote((await review(world, sheet_of_last(world), name="call-b")).lesson("close", line_ran="yes"))
    note = (await world.turn("Toy hello")).note
    assert went(world) == [("partial", "owed"), ("done", "in")] and world.next_line() == "u1:l1" and STAYS in note
    assert "has its call, which is still owed" in note and "has its call, which is in" in note
    await world.wrote((await review(world, first)).lesson("close", line_ran="yes"))
    at = world.next_line()
    assert went(world) == [("done", "in")] * 2 and STAYS not in (await world.turn("Toy hello")).note
    await world.wrote((await review(world, first, name="call-c")).lesson("close", line_ran="yes"))
    assert went(world) == [("done", "in")] * 2 and world.next_line() == at


async def test_an_evening_that_lacks_an_answer_is_not_said_to_wait_for_its_call_alone(world):
    await evening(world, "G01")
    assert "it stays only because" not in (await world.turn("Toy hello")).note


async def test_after_a_week_without_a_trace_the_note_allows_for_a_call_that_was_dropped(world):
    await evening(world, *ALL)
    fresh, *_ = voice_tutor((await world.turn()).start.programme.facts)
    world.night(7)
    old, *_ = voice_tutor((await world.turn()).start.programme.facts)
    assert "nobody has rung for it yet" in fresh and "nobody has rung for it yet" in old
    assert "within its week is dropped" in old and "within its week is dropped" not in fresh


# ----------------------------------------------------------------------------- a call gone on with


@pytest.mark.parametrize("sent", [False, True])
@pytest.mark.parametrize("after, resumes", [(60, True), (RESUME_TTL_S - 360, True), (RESUME_TTL_S + 60, False)])
async def test_a_redial_in_time_opens_with_the_sheet_of_the_first_half(kept, sent, after, resumes):
    await kept.call(ONE, sent=sent)                                     # it took six minutes at most
    kept.course.clock.now = EVENING + timedelta(seconds=360 + after)
    calls = await kept.stand()
    opened = OpenedSheet(ONE, KEPT_LINE, SHEET)
    assert [c.again for c in calls] == [opened if resumes else None]
    held = replace(_lesson(days=0), record={"call": "owed", "call_sheet": sheet_text(SHEET)})
    found = sheet_waiting([held, _lesson(days=1, line=OTHER)], calls)            # a later lesson owes one too, and comes first otherwise
    assert found == Waiting(opened, True) if resumes else (found.opened.lesson, found.of_lesson) == (_key(1), True)


async def test_nothing_is_gone_on_with_once_the_call_brought_its_lesson_in(world):
    opened = await evening(world, *ALL)
    first = HeldCall(opened.lesson, CallStands.READ, DAY, again=opened)
    async def waits():
        return sheet_waiting((await world.turn()).start.programme.facts.recent_sittings, [first])
    assert (await waits()).of_lesson
    await world.wrote((await review(world, opened)).lesson("close", line_ran="yes"))
    assert not (await waits()).of_lesson


async def test_both_halves_are_judged_by_one_sheet_and_the_course_moves_once(world):
    opened = await evening(world, *ALL)
    halves = [await review(world, opened, name=name) for name in ("call-a", "call-b")]
    await world.wrote(halves[0].lesson("close", line_ran="cut_short", call_sheet=SMALL))
    assert went(world) == [("partial", "owed")] and world.next_line() == "u1:l1"
    await world.wrote(halves[1].lesson("close", line_ran="yes"))
    assert went(world) == [("done", "in")] and world.next_line() == "u1:l2"
    await world.wrote((await review(world, opened, name="call-c")).lesson("close", line_ran="cut_short", call_sheet=SMALL))
    assert went(world) == [("done", "in")] and world.next_line() == "u1:l2"


# ----------------------------------------------------------------------------- how a read call stands


@pytest.mark.parametrize("outcome, stands", [("done", CallStands.READ), ("partly", CallStands.NOT_UP)])
@pytest.mark.parametrize("marked", [False, True])
async def test_a_read_call_stands_as_its_review_said(kept, outcome, stands, marked):
    path = await kept.call(ONE, sent=True)
    assert await kept.record._written(USER, SLUG, ZONE, path, "Toy words", DAY, {
        "kind": CALL_TASK, "fields": {"outcome": outcome}, "about": [ONE], "why": "toy"})
    if marked:
        await kept.mark(path, outcome="read")
    assert await kept.stand() == (HeldCall(ONE, stands, DAY),)


# ----------------------------------------------------------------------------- a sheet written meanwhile


async def test_the_sheet_of_the_goodbye_stands_when_the_call_before_it_is_read(world):
    await world.wrote((await world.turn()).lesson("open", call_sheet=RAW, evidence=[verdict(i) for i in ALL]))
    opened = sheet_of_last(world)
    await world.wrote((await world.turn()).lesson("close", line_ran="yes", homework="Toy task", call_sheet=LATER))
    read = await world.wrote((await review(world, opened)).lesson("close", line_ran="cut_short", call_sheet=SMALL))
    assert sheet_of(world.lessons()[0]["record"]["call_sheet"]) == parse_sheet(LATER, ALL) and went(world) == [("partial", "owed")]
    assert call_texts.CALL_SHEET_LATER in read.result_str and "waits for the next one" in read.result_str


async def test_the_reviews_sheet_takes_the_place_of_the_one_the_call_opened_with(world):
    await world.wrote((await world.turn()).lesson("open", call_sheet=RAW, evidence=[verdict(i) for i in ALL]))
    read = await world.wrote((await review(world, sheet_of_last(world))).lesson("close", line_ran="cut_short", call_sheet=SMALL,
                                                                                evidence=[said("G02")]))
    assert sheet_of(world.lessons()[0]["record"]["call_sheet"]) == parse_sheet(SMALL, ALL)
    assert call_texts.CALL_SHEET_LATER not in read.result_str
