"""A lesson is done once its own call is in (`lesson_rule.py`, COACHING_PLATFORM_RFC §5.6.2): evenings through
`learner_record` over the real kernel and the store kit (`lesson_world.py`), and the call that comes later, added to the
very lesson it is of (`SittingInterface.amend`), as the call's review adds it. Every value is invented."""
import pytest

from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality
from src.domain.coaching.run import CoachingRun
from src.domain.coaching_types.learning.boxes import LESSON
from src.domain.coaching_types.learning.lesson_sheet import parse_sheet, sheet_of, sheet_text, sheet_waiting
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import ZONE
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict

ALL = ("G01", "G02", "G03")
IN = {"call": "in"}
SHEET = parse_sheet({"call_gives": "Toy aim.", "situation": "Toy scene.", "settled": "Toy end.",
                     "look_for": [{"id": "G01", "moment": "Toy moment."}]}, ALL)


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


async def _evening(world, *ids, ran="yes", **args):
    """A lesson in one turn, with an answer to each of `ids`."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in ids]))
    return (await world.wrote(turn.lesson("close", line_ran=ran, stopped_words="toy reason", homework="Toy task", **args))).result_str


def _run(world, turn="t-review"):
    return CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=world.clock.now, origin="toy",
                       modality=Modality.TYPED, turn=TurnRef(turn, 1, 0, 1), turn_text="", asked_text="")


async def _call_in(world, lesson, turn="t-review"):
    answer = await world.kernel.sittings.amend(_run(world, turn), LESSON, lesson, IN, "the call came in")
    assert not isinstance(answer, str), answer
    return answer.record


def _keys(world):
    return sorted(world.kit.raw("coaching_sittings"))


def _went(world):
    return [(held["outcome"], held["record"].get("call")) for held in world.lessons()]


async def test_a_lesson_with_everything_answered_is_held_until_its_call_is_in_and_then_moves_the_course(world):
    said = await _evening(world, *ALL)
    assert "is closed: partial" in said and _went(world) == [("partial", "owed")] and world.next_line() == "u1:l1"
    assert "yes_kept_partial" not in world.lessons()[0]["flags"]            # nothing of it lacks an answer
    world.night(3)
    [key] = _keys(world)
    done = await _call_in(world, key)
    assert done.outcome.value == "done" and _went(world) == [("done", "in")] and world.next_line() == "u1:l2"
    assert (done.performed_on.isoformat(), done.closed_by) == ("2027-03-08", "tutor")


async def test_the_lesson_that_ends_a_line_needs_its_own_call_whatever_an_earlier_one_brought(world):
    await _evening(world, "G01", ran="cut_short")
    first, *_ = _keys(world)
    await _call_in(world, first)
    world.night()
    await _evening(world, "G02", "G03")
    assert _went(world) == [("partial", "in"), ("partial", "owed")] and world.next_line() == "u1:l1"
    await _call_in(world, _keys(world)[1], "t-second")
    assert _went(world) == [("partial", "in"), ("done", "in")] and world.next_line() == "u1:l2"


async def test_of_two_lessons_of_one_line_on_one_day_the_call_counts_for_the_one_it_is_of(world):
    await _evening(world, "G01", "G02", ran="cut_short")
    await _evening(world, *ALL)
    second = _keys(world)[1]
    await _call_in(world, second)
    assert _went(world) == [("partial", "owed"), ("done", "in")]


async def test_a_call_that_comes_after_the_course_went_on_never_takes_it_back(world):
    await _evening(world, *ALL, next_line="u1:l2")
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G04")]))
    assert world.next_line() == "u1:l2"
    await _call_in(world, _keys(world)[0])
    assert world.next_line() == "u1:l2" and world.lessons()[0]["outcome"] == "done"


@pytest.mark.parametrize("opened_by", ["a phrase", "a report"])
async def test_a_lesson_that_nobody_opened_owes_its_call_too(world, opened_by):
    if opened_by == "a phrase":
        await world.wrote(world.phrase(await world.turn(), "Toy phrase one"))
        world.night()
        await world.turn()
    else:
        world.night()
        await world.wrote((await world.turn()).lesson("report", day="2027-03-08", line_ran="yes",
                                                      evidence=[verdict(i) for i in ALL]))
    assert world.lessons()[0]["record"]["call"] == "owed" and world.next_line() == "u1:l1"


async def test_the_trial_lesson_owes_none(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    await world.wrote((await world.turn()).lesson("open", line="trial"))
    assert "call" not in world.lessons()[0]["record"]


async def test_a_lesson_of_before_calls_were_owed_is_judged_as_it_was(world):
    await _evening(world, "G01", "G02")
    [key] = _keys(world)
    del world.kit.raw("coaching_sittings")[key]["record"]["call"]           # as a revision from before wrote it
    world.night()
    await world.wrote((await world.turn()).lesson("report", day="2027-03-08", line_ran="yes", evidence=[verdict("G03")]))
    assert _went(world) == [("done", None)] and world.next_line() == "u1:l2"


async def test_the_sheet_stands_on_the_lesson_from_its_opening_and_waits_until_the_call_is_in(world):
    held = await world.kernel.sittings.standing(_run(world), LESSON)
    opened = await world.kernel.sittings.open(_run(world), LESSON, "chat", held.next, held.today, record={
        "call_sheet": sheet_text(SHEET)}, plan={"why": "Toy reason", "parts": [{"name": "toy", "text": "Toy.", "turns": 5}]})
    assert not isinstance(opened, str), opened
    assert sheet_of(world.lessons()[0]["record"]["call_sheet"]) == SHEET
    standing = await world.kernel.sittings.standing(_run(world), LESSON)
    waits = sheet_waiting(standing.sittings, ())
    assert (waits.opened.lesson, waits.opened.line, waits.of_lesson) == (opened.record.envelope.id, held.next, True)
    fed = await world.kernel.sittings.feed(_run(world), LESSON, lambda record: IN)
    assert not isinstance(fed, str) and sheet_waiting([fed.record], ()).of_lesson is False


async def test_an_evening_with_nothing_in_it_stays_unknown_though_code_wrote_what_it_owes(world):
    await world.wrote((await world.turn()).lesson("open"))
    world.night()
    await world.turn()
    assert _went(world) == [("unknown", "owed")]
