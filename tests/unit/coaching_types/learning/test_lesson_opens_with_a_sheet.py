"""A lesson of the unit's plan opens with the sheet of its call beside its plan (`lesson_desk.py`, `lesson_sheet.py`,
COACHING_PLATFORM_RFC §5.6.2): what is refused and why, what a lesson without one takes later, and what the trial makes of
one. Through `learner_record` over the real kernel and the store kit (`lesson_world.py`). Every value is invented."""
import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.lesson_sheet import parse_sheet, sheet_of
from tests.unit.coaching_types.learning.lesson_world import ANY_PLAN, ANY_SHEET, LessonWorld, verdict

OTHER = {**ANY_SHEET, "situation": "Toy other scene.", "look_for": [{"id": "g02", "moment": "Toy moment two."}]}


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def _sheet(world, n=-1):
    return sheet_of(world.lessons()[n]["record"].get("call_sheet"))


async def test_a_lesson_opens_with_the_sheet_on_its_record_from_the_first_write(world):
    opened = await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G01")]))
    assert "Its parts: p1." in opened.result_str and "call_sheet" not in opened.result_str
    assert _sheet(world) == parse_sheet(ANY_SHEET, ("G01",)) and world.lessons()[0]["record"]["call"] == "owed"
    assert "amendments" not in world.lessons()[0] or not world.lessons()[0]["amendments"]


@pytest.mark.parametrize("sent, said, unsaid", [
    ({"lesson_plan": None}, ("lesson_plan is missing",), "call_sheet is missing"),
    ({"call_sheet": None}, ("call_sheet is missing",), "lesson_plan is missing"),
    ({"lesson_plan": None, "call_sheet": None}, ("lesson_plan is missing", "call_sheet is missing"), "does not hold"),
    ({"call_sheet": {**ANY_SHEET, "settled": "", "look_for": [{"id": "Z99", "moment": "Toy."}]}},
     ("does not hold", "it has no settled", "'Z99', which is no id"), "is missing")])
async def test_an_opening_that_lacks_one_of_the_two_is_refused_with_what_it_lacks_and_its_answer_is_kept(world, sent, said, unsaid):
    refused = await (await world.turn()).lesson("open", evidence=[verdict("G01")], **sent)
    assert refused.failed and not world.lessons() and len(world.evidence()) == 1
    assert unsaid not in refused.result_str
    if "call_sheet" in sent:                    # a plan alone missing is refused in the kernel's words
        assert all(part in refused.result_str for part in said)


async def test_a_lesson_a_phrase_opened_takes_its_sheet_with_the_next_call_whatever_it_is(world):
    phrase = await world.wrote(world.phrase(await world.turn(), "Toy phrase one"))
    assert texts.NO_SHEET_YET.strip() in phrase.result_str and _sheet(world) is None
    again = await world.wrote((await world.turn()).lesson("open", lesson_plan=ANY_PLAN))
    assert texts.NO_SHEET_YET.strip() in again.result_str
    alone = await world.wrote((await world.turn()).lesson("record", call_sheet=ANY_SHEET))
    assert texts.SHEET_KEPT.strip() in alone.result_str and _sheet(world).ids == ("G01",)
    await world.wrote((await world.turn()).lesson("open", call_sheet=OTHER))
    assert _sheet(world).ids == ("G02",) and len(world.lessons()) == 1 and not world.lessons()[0].get("amendments")


async def test_a_sheet_that_does_not_hold_is_refused_by_itself_and_the_answers_beside_it_are_kept(world):
    await world.wrote((await world.turn()).lesson("open"))
    bad = await (await world.turn()).lesson("record", evidence=[verdict("G02", quote="Línea dos")], call_sheet={**OTHER, "settled": ""})
    assert "The call_sheet was not kept: it has no settled." in bad.result_str and len(world.evidence()) == 1
    assert _sheet(world).ids == ("G01",)
    alone = await (await world.turn()).lesson("record", call_sheet={**OTHER, "settled": ""})
    assert alone.failed and "it has no settled" in alone.result_str


async def test_a_sheet_with_no_lesson_today_is_said_not_to_be_kept(world):
    alone = await (await world.turn()).lesson("record", call_sheet=ANY_SHEET)
    assert alone.failed and texts.SHEET_NEEDS_LESSON.strip() in alone.result_str and not world.lessons()


async def test_a_sheet_may_look_for_a_phrase_added_in_the_same_reply(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    [word] = world.lessons()[0]["record"]["words"]
    await world.wrote(turn.lesson("record", call_sheet={**ANY_SHEET, "look_for": [{"id": word, "moment": "Toy."}]}))
    assert _sheet(world).words == (word,)


async def test_the_trial_has_no_call_and_says_so_of_a_sheet(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    opened = await world.wrote((await world.turn()).lesson("open", line="trial", call_sheet=ANY_SHEET))
    assert texts.SHEET_NOT_OWED.strip() in opened.result_str and "call_sheet" not in world.lessons()[0]["record"]
    turn, end = await world.turn(), {"op": "lesson", "action": "close", "line_ran": "cut_short", "stopped": "outside"}
    asked = await turn.once(**end)              # once, for the task of the intake's call, and never for a sheet
    assert asked.failed and "send call_steps" in asked.result_str and "call_sheet" not in asked.result_str
    closed = await world.wrote(turn.once(**end))
    assert "is closed" in closed.result_str and "Lelik" not in closed.result_str


async def test_the_store_that_fails_costs_the_sheet_alone(world, monkeypatch, caplog):
    await world.wrote((await world.turn()).lesson("open"))
    turn = await world.turn()

    async def broken(*args, **kwargs):
        raise RuntimeError("toy failure")
    monkeypatch.setattr(world.kernel.sittings, "feed", broken)
    said = await turn.lesson("record", evidence=[verdict("G02", quote="Línea dos")], call_sheet=OTHER)
    assert texts.REASON_SHEET_UNWRITTEN in said.result_str and len(world.evidence()) == 1 and _sheet(world).ids == ("G01",)


async def test_a_plan_sent_without_parts_is_not_called_missing(world):
    refused = await (await world.turn()).lesson("open", lesson_plan={"why": "toy"}, call_sheet=None)
    assert refused.failed and not world.lessons()
    assert "lesson_plan has no parts, and call_sheet is missing" in refused.result_str
