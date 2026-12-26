"""The sheet a call plays and the one the coach's note names are one (`lesson_sheet.sheet_waiting`, COACHING_PLATFORM_RFC §5.6.2):
after a call that was read, after a goodbye with a new sheet, over the versions of a unit's plan and for a debt. The real hooks,
the call's own read and the real inbox store over the store kit. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.composition.coaching_setup import learning_call_course
from src.domain.coaching_types.learning.lesson_sheet import CallStands, HeldCall, sheet_of, sheet_waiting
from src.domain.coaching_types.learning.strands import voice_tutor
from src.domain.coaching_types.learning.vocabulary import CALL_TASK
from src.services.coaching import call_reader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, ZONE, item
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import (ALL, RAW, SHEET, SMALL, evening,
                                                                               review, sheet_of_last, went)
from tests.unit.coaching_types.learning.test_kept_calls import ONE, Kept
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

NAMED = ({"what": "Toy line one", "items": ["G01", "G02", "G03"]}, {"what": "Toy line two", "items": ["G04", "G05"]},
         {"what": "Toy line three"})


def _raw(name):
    return {**RAW, "call_gives": name, "situation": name}


@pytest.fixture
async def world(kit_db, monkeypatch):
    held = LessonWorld(kit_db)
    monkeypatch.setattr(call_reader, "_utc_now", held.clock)
    return await held.begin(NAMED)


async def _plays(world, *calls):
    """The lesson and the aim of the sheet a call now opens with, None when it is of no lesson."""
    async def held(user_id, slug):
        return calls
    course = await learning_call_course(REGISTRY, world.store, held)(USER, SLUG, ZONE)
    return (course.sheet.lesson, course.sheet.sheet.call_gives, course.repeat) if course.sheet is not None else None


async def _in(world, ids, sheet, **args):
    """A lesson held and closed whose call comes in; its key."""
    opened = await evening(world, *ids, call_sheet=_raw(sheet), **args)
    await world.wrote((await review(world, opened, name=f"call-{sheet[-3:]}")).lesson("close", line_ran="yes"))
    return opened.lesson


# ----------------------------------------------------------------------------- what a redial goes on with


@pytest.mark.parametrize("outcome", ["done", "partly"])
async def test_a_call_that_was_read_is_not_gone_on_with(kit_db, outcome):
    kept = Kept(kit_db)
    await kept.course.begin()
    path = await kept.call(ONE, sent=True)
    kept.course.clock.now = EVENING + timedelta(minutes=8)
    assert [c.again is None for c in await kept.stand()] == [False]
    assert await kept.record._written(USER, SLUG, ZONE, path, "Toy words", DAY, {
        "kind": CALL_TASK, "fields": {"outcome": outcome}, "about": [ONE], "why": "toy"})
    assert [c.again for c in await kept.stand()] == [None]


async def test_after_a_review_that_wrote_a_smaller_sheet_the_redial_plays_that_one(world):
    opened = await evening(world, *ALL)
    await world.wrote((await review(world, opened)).lesson("close", line_ran="cut_short", call_sheet=SMALL))
    still = HeldCall(opened.lesson, CallStands.SENT, DAY, again=opened)       # as read a moment before the review ended
    assert await _plays(world, HeldCall(opened.lesson, CallStands.NOT_UP, DAY)) == (opened.lesson, "Toy aim two.", False)
    assert sheet_waiting((await world.turn()).start.programme.facts.recent_sittings, [still]).of_lesson is False


async def test_a_redial_after_the_goodbye_plays_the_sheet_of_the_goodbye_and_no_repeat(world):
    await world.wrote((await world.turn()).lesson("open", call_sheet=RAW, evidence=[verdict(i) for i in ALL]))
    opened = sheet_of_last(world)
    call = HeldCall(opened.lesson, CallStands.UNSENT, DAY, DAY + timedelta(days=7), opened, opened.sheet)
    assert await _plays(world, call) == (opened.lesson, "Toy aim.", True)
    await world.wrote((await world.turn()).lesson("close", line_ran="yes", homework="Toy task", call_sheet=_raw("Toy goodbye")))
    assert await _plays(world, call) == (opened.lesson, "Toy goodbye", False)


async def test_the_inbox_tells_the_sheet_a_call_was_played_from(kit_db):
    kept = Kept(kit_db)
    await kept.course.begin()
    await kept.call(ONE)
    kept.course.night()
    assert [(c.again, c.played) for c in await kept.stand()] == [(None, SHEET)]


# ----------------------------------------------------------------------------- a debt over the plan's versions


async def _renumbered(world):
    """Lesson two owes its call, and the plan in force goes on without its first line."""
    await _in(world, ALL, "Toy one")
    debt = (await evening(world, "G04", "G05", call_sheet=_raw("Toy two"))).lesson
    world.night()
    await world.wrote((await world.turn()).coaching("unit_plan", item(
        "plan", kind="unit_plan", for_="u1", derived_from="plan-1", outline=[{"line": 2}, {"line": 3}], in_force=True,
        why="correction: toy")))
    return debt


async def test_a_debt_is_known_by_its_line_under_another_number_and_is_none_once_that_line_is_done(world):
    debt = await _renumbered(world)
    assert await _plays(world) == (debt, "Toy two", False)
    await _in(world, ("G04", "G05"), "Toy two again")
    assert world.next_line() == "u1:l2" and await _plays(world) is None
    note = (await world.turn("Toy hello")).note
    assert "a call still owed" not in note and "Toy two again" in note
    world.night(40)
    assert await _plays(world) is None


async def test_the_line_of_a_debt_is_still_known_when_the_course_is_in_another_unit(world):
    await _renumbered(world)
    await _in(world, ("G04", "G05"), "Toy two again")
    await world.plan(NAMED, "u2")
    assert world.next_line() == "u2:l1" and await _plays(world) is None


async def test_another_line_that_got_the_number_of_a_debt_does_not_settle_it(world):
    first = (await evening(world, *ALL, call_sheet=_raw("Toy one"), next_line="u1:l2")).lesson
    world.night()
    await world.wrote((await world.turn()).coaching("unit_plan", item(
        "plan", kind="unit_plan", for_="u1", derived_from="plan-1", outline=[{"line": 2}, {"line": 1}, {"line": 3}],
        in_force=True, why="correction: toy")))
    turn = await world.turn()
    await world.wrote(turn.lesson("open", line="u1:l1", evidence=[verdict("G04"), verdict("G05")]))
    await world.wrote(turn.lesson("close", line_ran="yes", homework="Toy task", call_sheet=_raw("Toy two")))
    await world.wrote((await review(world, sheet_of_last(world), name="call-two")).lesson("close", line_ran="yes"))
    assert went(world)[-1] == ("done", "in") and await _plays(world) == (first, "Toy one", False)


# ----------------------------------------------------------------------------- what the note names


async def _debt(world):
    """Lesson one owes its call, and the course went on past it; lesson two's is in."""
    first = (await evening(world, *ALL, call_sheet=_raw("Toy one"), next_line="u1:l2")).lesson
    world.night()
    return first, await _in(world, ("G04", "G05"), "Toy two")


async def test_the_note_shows_the_sheet_of_the_debt_that_is_played(world):
    first, _ = await _debt(world)
    note = (await world.turn("Toy hello")).note
    assert await _plays(world) == (first, "Toy one", False)
    assert "SHEET OF THE CALL OF the lesson of Mon 2027-03-08 · a call still owed" in note
    assert 'call_gives: "Toy one"' in note and "Toy two" not in note
    first_part, *_ = voice_tutor((await world.turn()).start.programme.facts)
    assert first_part.startswith("the call of the lesson of Mon 2027-03-08: nobody has rung for it yet")
    world.night(20)
    old, *_ = voice_tutor((await world.turn()).start.programme.facts)
    assert "nobody has rung" not in old and "nothing of the last two weeks shows a call of it" in old


async def test_a_debt_older_than_the_answers_read_is_not_said_to_have_none(world):
    await _debt(world)
    since, unread = "each thing it was to show has something on record since its day", "on record since its day: not computed"
    note = (await world.turn("Toy hello")).note
    assert since in note and unread not in note
    world.night(20)
    old = (await world.turn("Toy hello")).note
    assert unread in old and since not in old and "with nothing on record since its day" not in old


async def test_the_last_lesson_without_a_sheet_is_named_before_an_older_debt(world):
    await _debt(world)
    world.night()
    turn = await world.turn()
    await world.wrote(turn.tool(op="lesson", action="report", line="u1:l3", line_ran="cut_short", stopped="outside",
                                homework="Toy task", call_sheet=None, day=world.today().isoformat()))
    note = (await world.turn("Toy hello")).note
    assert "none on record, so Lelik knows nothing of this lesson" in note and "a call still owed" not in note


async def test_where_a_call_on_its_way_changes_what_is_played_the_line_on_the_tutor_says_so(world):
    first = (await evening(world, *ALL, call_sheet=_raw("Toy one"), next_line="u1:l2")).lesson
    world.night()
    second = (await evening(world, "G04", "G05", call_sheet=_raw("Toy two"))).lesson
    sent = HeldCall(second, CallStands.SENT, world.today())
    facts = (await world.turn()).start.programme.facts
    assert await _plays(world, sent) == (first, "Toy one", False)
    assert 'rung now, Lelik plays the sheet of the lesson of Mon 2027-03-08: "Toy one"' in " ".join(voice_tutor(facts, [sent]))
    assert "rung now" not in " ".join(voice_tutor(facts))


async def test_an_open_lesson_keeps_its_own_sheet_in_the_note(world):
    await _debt(world)
    await world.wrote((await world.turn()).lesson("open", call_sheet=_raw("Toy three")))
    note = (await world.turn("Toy hello")).note
    assert "SHEET OF THE CALL OF THE OPEN LESSON" in note and "Toy three" in note
    assert sheet_of(world.lessons()[-1]["record"]["call_sheet"]) == replace(SHEET, call_gives="Toy three", situation="Toy three")
