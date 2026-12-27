"""While lessons are read once more the tutor and the fold leave the labels of writing to that reading
(`COACHING_TALK_READ=lessons`; COACHING_PLATFORM_RFC §5.7). So whatever happens to a form somebody has to be left for it: the
reader is asked about it, or the fold is told of the gap. Every value is a marker."""
import json
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.api import TalkReading
from src.domain.coaching.sitting_plan import PlanPart, SittingPlan
from src.domain.coaching.sitting_state import PartState, SittingState
from src.domain.coaching.names import PartStands
from src.domain.coaching_types.learning.fold_gaps import Shelf
from src.domain.project_fold import parse_fold_output
from src.services.coaching_types.learning.fold_writes import LearningFold
from tests.support.coaching_store_kit import at
from tests.support.fold_talk_kit import evidence, talk
from tests.support.learning_kit import DAY, facts, lesson
from tests.unit.coaching_types.learning.lesson_world import verdict
from tests.unit.coaching_types.learning.test_lesson_read_list_and_dates import LANGUAGE, THINGS, _label, _level
from tests.unit.coaching_types.learning.test_lesson_read_whole_path import BAD, _in_a_unit, lessons  # noqa: F401
from tests.unit.services.test_project_fold_task import _success


def _half(*labels):
    async def shelf(programme):
        return Shelf(tuple(labels))

    async def nothing(*args):
        return ()
    return LearningFold(nothing, nothing, THINGS, shelf=shelf, lessons_read=True)


def _talk(held, answers=(), said_on=DAY):
    answers = tuple(replace(e, envelope=replace(e.envelope, on=said_on, at=at(said_on))) for e in answers)
    of = replace(talk(("toy uno", "Good."), ("toy dos", "Good.")), evidence=answers, on_record={1: answers})
    return replace(of, facts=replace(facts(LANGUAGE, _level("A2"), sittings=tuple(held)), standing=of.facts.standing))


async def _left_for(half, of, held):
    """The bricks somebody is asked to judge in writing once this talk is over."""
    read = tuple(s for s in held if half.reads_sitting(s))
    asked = {i for r in (await half.requests(of, TalkReading(read, frozenset({1, 2})))) for i in r.given["ids"]} if read else set()
    return asked | {gap.id.removesuffix(":writing").rpartition(":")[2] for gap in await half.gaps(of)}


async def test_a_known_form_whose_check_came_due_and_was_answered_is_judged_by_somebody():
    """The check's day goes only with its label: left alone, it is asked again at every lesson."""
    held = [lesson(DAY)]
    of = _talk(held, [evidence("ev-1", "verdict", "toy uno", item="G2", verdict="right", skill="writing")])
    assert "G2" in await _left_for(_half(_label("G2", "known_paper", next_check=DAY)), of, held)


async def test_a_known_form_missed_outside_every_lesson_is_judged_by_somebody():
    """Homework gone over in the chat: no sitting, so no reading."""
    of = _talk([], [evidence("ev-1", "verdict", "toy uno", item="G2", verdict="wrong", skill="writing")])
    assert "G2" in await _left_for(_half(_label("G2", "known_paper")), of, [])


async def test_a_form_the_lesson_worked_on_with_no_answer_on_record_is_judged_by_somebody():
    worked = replace(lesson(DAY), plan=SittingPlan(why="toy", at=at(DAY), parts=(PlanPart(id="1", name="toy", text="toy", ids=("G0",)),)),
                     state=SittingState(parts=(PartState("1", PartStands.FINISHED),)))
    assert "G0" in await _left_for(_half(), _talk([worked]), [worked])


@pytest.mark.parametrize("beside", [(), (lesson(DAY, "trial"),)])
async def test_what_was_missed_in_a_lesson_gets_its_day_though_a_meeting_was_folded_with_it(beside):
    half, held = _half(), (*beside, lesson(DAY))
    of = _talk(held, [evidence("ev-1", "verdict", "toy uno", item="G2", verdict="wrong", skill="writing")])
    reading = TalkReading(tuple(held), frozenset({1, 2}))
    requests = await half.requests(of, reading)
    said = {"bricks": [{"id": "G2", "mark": "wrong", "covers": "part", "missing": "toy", "quotes": [
        {"m": 1, "text": "toy uno", "shows": "wrong", "copied": False}]}]}
    answers = tuple(said if "G2" in r.given["ids"] else {"bricks": []} for r in requests)
    [label] = await half.labels(of, reading, requests, answers)
    assert label.fields.get("next_check") == (DAY + timedelta(days=4)).isoformat()


@pytest.mark.parametrize("why", ["no answer", "the word is taken back"])
async def test_what_the_tutor_noted_as_missed_is_asked_again_though_the_lesson_went_unread(kit_db, lessons, why):  # noqa: F811
    """The reading that failed leaves the miss to the next fold: it is told of it, and what it writes gives the form its day."""
    course = await _in_a_unit(kit_db)
    await course.says("Toy start.", action="open")
    await course.says(BAD, action="record", evidence=[verdict("G03", "wrong", BAD)])
    await course.says("Toy goodbye.", action="close", ran="yes")
    await course.fold()
    if why == "no answer":
        async def down(message):
            raise RuntimeError("toy model down")
        course.model.process = down
    else:
        course.on = False
    await course.deliver()
    assert await course.turns_kept() == [] and course.quotes() == [("G03", "wrong", BAD)] and await course.labels() == {}

    course.night(2)
    [miss], day, asked = course.evidence(), course.today() + timedelta(days=4), []

    async def fills(user_id, account_id, slug, seqs, blocks, live_state, check=None):
        asked.append(blocks["type_records"])
        output = {"sections": {"Focus": "Toy focus.", "Next step": "Toy step.", "Handoff": "Toy status."}, "items": [], "records": [],
                  "log": [], "keep": [], "off_topic": [], "type_writes": [{
                      "record": "G03:writing", "kind": "label", "value": "unknown", "cites": [miss["id"]],
                      "next_check": day.isoformat(), "why": "toy"}]}
        assert not check(parse_fold_output(json.dumps(output)))
        return _success(output)
    course.fold_task._run_fold = fills
    await course.says("Toy chat.")
    await course.fold()
    gaps = asked[0].partition("\nGAPS, ")[2].partition("ANSWERS ON RECORD")[0]
    assert "G03:writing" in gaps and miss["id"] in gaps
    assert await course.labels() == {"G03:writing": {"value": "unknown", "next_check": day}}
