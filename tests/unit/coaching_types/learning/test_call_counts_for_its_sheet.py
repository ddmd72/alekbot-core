"""A sent call counts for the very lesson whose sheet it opened with (`call_desk.py`, COACHING_PLATFORM_RFC §5.6.2): evenings
and reviews over the real hooks, kernel and store kit (`lesson_world.py`). Every value is invented."""
from datetime import timedelta

import pytest

from src.composition import coaching_setup
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning.boxes import LESSON
from src.domain.coaching_types.learning.call_evidence import held_pieces
from src.domain.coaching_types.learning.kept_call import SHEET_OPENED, TASK_FIELD, CallTask, opened_from, opened_record
from src.domain.coaching_types.learning.lesson_sheet import OpenedSheet, parse_sheet, sheet_of, sheet_text
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from src.domain.coaching_types.learning.vocabulary import CALL_TASK
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile, run_file_of
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching_types.learning.call_desk import CallDesk
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict
from tests.unit.coaching_types.learning.test_lesson_owes_its_call import _run as typed_run

SAID = "Line marker one\nLine marker number two\nLine marker one"
QUOTE = "marker number two"
ALL = ("G01", "G02", "G03")
RAW = {"call_gives": "Toy aim.", "situation": "Toy scene.", "settled": "Toy end.",
       "look_for": [{"id": "G01", "moment": "Toy moment."}]}
SMALL = {**RAW, "call_gives": "Toy aim two.", "look_for": [{"id": "G02", "moment": "Toy moment two."}]}
SHEET = parse_sheet(RAW, ALL)
PAUSE = {"start": (DAY + timedelta(days=1)).isoformat(), "span_kind": "pause", "break_kind": "ordinary", "practice": "a_little",
         "contact": "unsaid", "resumes_on": (DAY + timedelta(days=5)).isoformat()}


def desk_by_the_file(monkeypatch):
    """The desk of a call's review is built from the run's file, with what the file says the call opened with."""
    chat = coaching_setup._lesson_desk

    def desk(lessons, words, programme, slug, run):
        if run.run_origin != TUTOR_CALL_RUN_ORIGIN:
            return chat(lessons, words, programme, slug, run)

        async def known():
            return (*lessons.course_ids, *await words.word_ids(run.user_id, slug))

        file = run_file_of(run.context.get(RUN_FILE_KEY))
        return CallDesk(lessons.sittings, programme, file.text, opened=opened_from(file.about.get(SHEET_OPENED)),
                        task=CallTask.from_record(file.about.get(TASK_FIELD)),
                        held=held_pieces(file.about.get("recorded")), known=known)

    monkeypatch.setattr(coaching_setup, "_lesson_desk", desk)


@pytest.fixture
async def world(kit_db, monkeypatch):
    desk_by_the_file(monkeypatch)
    return await LessonWorld(kit_db).begin()


def keys(world):
    return sorted(world.kit.raw("coaching_sittings"))


def went(world):
    return [(lesson["outcome"], lesson["record"].get("call")) for lesson in world.lessons()]


def said(item_id, mark="right", quote=QUOTE):
    found = verdict(item_id, mark, quote)
    return {**found, "fields": {**found["fields"], "skill": "speaking"}}


async def evening(world, *ids, ran="yes", **args):
    """A lesson held and closed in one turn; what a call would open with after it."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in ids]))
    await world.wrote(turn.lesson("close", line_ran=ran, stopped_words="toy reason", homework="Toy task", **args))
    return sheet_of_last(world)


def sheet_of_last(world):
    key = keys(world)[-1]
    held = world.kit.raw("coaching_sittings")[key]["line"]
    return OpenedSheet(key, SittingLine(held["plan"], held["version"], held["unit"], held["attempt"], held["line"]), SHEET)


async def review(world, opened, *, name="call-a", day=None, task=None):
    """The run that reviews one call (the same name: the same call again)."""
    day = day or world.today()
    path = f"projects/{SLUG}/calls/{name}.md"
    held = await TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock).held(USER, SLUG, path, day)
    about = {"recorded": [piece.to_record() for piece in held], **({TASK_FIELD: task.to_record()} if task else {}),
             **({SHEET_OPENED: opened_record(opened)} if opened else {})}
    return await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: f"call:{name}", RECORD_DAY_KEY: day.isoformat(),
        RUN_FILE_KEY: RunFile(path, SAID, about, day).to_context()})


async def test_a_call_reviewed_days_later_counts_for_its_lesson_and_the_course_goes_on(world):
    opened = await evening(world, "G01", "G02")
    assert went(world) == [("partial", "owed")] and world.next_line() == "u1:l1"
    world.night(3)
    done = await world.wrote((await review(world, opened)).lesson("close", line_ran="yes", evidence=[said("G03", "wrong")]))
    assert went(world) == [("done", "in")] and world.next_line() == "u1:l2"
    assert done.result_str.endswith(call_texts.call_came_up("u1:l1", "2027-03-08") + call_texts.lesson_done("u1:l2"))
    [mark] = [e for e in world.evidence() if e["evidence_kind"] == CALL_TASK]
    assert (mark["about"], mark["fields"], mark["on"]) == ([opened.lesson], {"outcome": "done"}, "2027-03-11")


async def test_the_answer_names_what_the_line_still_lacks(world):
    opened = await evening(world, "G01")
    said_ = await world.wrote((await review(world, opened)).lesson("close", line_ran="yes"))
    assert call_texts.lesson_lacks(("G02", "G03")) in said_.result_str and went(world) == [("partial", "in")]


async def test_a_line_cut_short_in_the_evening_is_not_made_whole_by_its_call(world):
    opened = await evening(world, *ALL, ran="cut_short")
    said_ = await world.wrote((await review(world, opened)).lesson("close", line_ran="yes"))
    assert call_texts.LESSON_SHORT in said_.result_str and went(world) == [("partial", "in")] and world.next_line() == "u1:l1"


async def test_a_lesson_still_open_in_the_chat_gets_its_call_and_is_closed_there(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in ALL]))
    fed = await world.wrote((await review(world, sheet_of_last(world))).lesson("close", line_ran="yes"))
    assert call_texts.CALL_LESSON_OPEN in fed.result_str and world.lessons()[0]["status"] == "open"
    await world.wrote((await world.turn()).lesson("close", line_ran="yes", homework="Toy task"))
    assert went(world) == [("done", "in")] and world.next_line() == "u1:l2"


async def test_of_two_lessons_of_a_day_the_call_is_of_the_one_it_opened_with(world):
    first = await evening(world, "G01", ran="cut_short")
    await evening(world, *ALL)
    await world.wrote((await review(world, first)).lesson("close", line_ran="yes"))
    assert went(world) == [("partial", "in"), ("partial", "owed")] and world.next_line() == "u1:l1"


async def test_evidence_sent_before_the_close_is_judged_with_it_and_alone_changes_no_lesson(world):
    opened = await evening(world, "G01", "G02")
    before = world.lessons()
    run = await review(world, opened, day=world.today())
    recorded = await world.wrote(run.lesson("record", evidence=[said("G03")]))
    assert call_texts.call_recorded("u1:l1") in recorded.result_str and world.lessons() == before
    await world.wrote(run.lesson("close", line_ran="yes"))
    assert went(world) == [("done", "in")]


async def test_a_call_sent_in_a_pause_counts(world):
    opened = await evening(world, *ALL)
    world.night()
    await world.wrote((await world.turn()).coaching("pause", item("add", attribute="pauses", fields=PAUSE)))
    await world.wrote((await review(world, opened)).lesson("close", line_ran="yes"))
    assert went(world) == [("done", "in")] and world.next_line() == "u1:l2"


async def test_a_call_broken_off_counts_with_the_short_one_that_makes_it_up(world):
    opened = await evening(world, "G01")
    world.night()
    broken = await world.wrote((await review(world, opened)).lesson("close", line_ran="cut_short", call_sheet=SMALL,
                                                                    evidence=[said("G02")]))
    [lesson] = world.lessons()
    assert went(world) == [("partial", "owed")] and sheet_of(lesson["record"]["call_sheet"]) == parse_sheet(SMALL, ALL)
    assert call_texts.call_did_not("u1:l1", "2027-03-08", True) + call_texts.lesson_lacks(("G03",)) in broken.result_str
    world.night()
    short = OpenedSheet(opened.lesson, opened.line, parse_sheet(SMALL, ALL))
    await world.wrote((await review(world, short, name="call-b")).lesson("close", line_ran="yes", evidence=[said("G03")]))
    assert went(world) == [("done", "in")] and world.next_line() == "u1:l2"      # G02 is the first call's answer


async def test_without_a_new_sheet_the_same_one_waits_and_one_that_is_not_taken_changes_nothing(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in ALL]))
    await world.kernel.sittings.feed(typed_run(world), LESSON, lambda held: {"call_sheet": sheet_text(SHEET)})
    await world.wrote((await world.turn()).lesson("close", line_ran="yes", homework="Toy task"))
    opened, run = sheet_of_last(world), await review(world, sheet_of_last(world))
    before = world.lessons()
    refused = await run.lesson("close", line_ran="cut_short", call_sheet={**SMALL, "settled": ""})
    assert refused.failed and "it has no settled" in refused.result_str and world.lessons() == before
    waits = await world.wrote(run.lesson("close", line_ran="cut_short"))
    assert call_texts.call_did_not("u1:l1", "2027-03-08", False) in waits.result_str
    assert sheet_of(world.lessons()[0]["record"]["call_sheet"]) == opened.sheet and went(world) == [("partial", "owed")]


async def test_the_same_call_reviewed_again_changes_nothing(world):
    opened = await evening(world, *ALL)
    args = dict(line_ran="yes", evidence=[said("G02"), {"kind": "sample", "fields": {"skill": "speaking", "help": "alone"},
                                                       "quote": QUOTE}])
    await world.wrote((await review(world, opened)).lesson("close", **args))
    before, evidence = world.lessons(), world.evidence()
    again = await world.wrote((await review(world, opened)).lesson("close", **{**args, "line_ran": "cut_short"}))
    assert call_texts.call_in_already("u1:l1", "2027-03-08") in again.result_str
    assert (world.lessons(), world.evidence()) == (before, evidence)


async def test_what_an_earlier_review_wrote_before_it_failed_is_taken_by_the_lesson(world):
    opened = await evening(world, "G01", "G02")
    await world.wrote((await review(world, opened, name="call-b")).lesson("close", line_ran="yes"))
    world.night()
    await world.wrote((await review(world, opened)).lesson("record", evidence=[said("G03")]))       # and then it failed
    await world.wrote((await review(world, opened)).lesson("close", line_ran="yes", evidence=[said("G03")]))
    assert went(world) == [("done", "in")]


async def test_a_call_never_takes_its_lesson_or_the_course_back(world):
    opened = await evening(world, *ALL, next_line="u1:l2")
    world.night()
    await evening(world, "G04", "G05")
    for name, ran in (("call-a", "yes"), ("call-b", "cut_short")):
        await world.wrote((await review(world, opened, name=name)).lesson("close", line_ran=ran, call_sheet=SMALL,
                                                                          evidence=[said("G01", "wrong")]))
    assert went(world) == [("done", "in"), ("partial", "owed")] and world.next_line() == "u1:l2"
    assert "call_sheet" not in world.lessons()[0]["record"]


async def test_what_is_the_evenings_own_is_said_not_to_be_kept(world):
    opened = await evening(world, *ALL)
    said_ = await world.wrote((await review(world, opened)).lesson("close", line_ran="yes", homework="Toy task two",
                                                                   next_line="u1:l3"))
    held = world.lessons()[0]["record"]
    assert call_texts.CALL_LEAVES_THE_EVENING in said_.result_str and held["homework"] == "Toy task"
    assert world.next_line() == "u1:l2" and held["ran"] == "yes"


@pytest.mark.parametrize("given, says", [
    ({"line_ran": "yes", "line": "u1:l2"}, call_texts.call_other_line("u1:l1", "u1:l2")),
    ({"line_ran": "yes", "day": "2027-03-07"}, "day"), ({}, call_texts.CALL_SAY_IT_CAME_UP)])
async def test_a_close_that_is_refused_changes_no_lesson_and_says_nothing_of_the_call(world, given, says):
    opened = await evening(world, *ALL)
    before, evidence = world.lessons(), world.evidence()
    refused = await (await review(world, opened)).lesson("close", **given)
    assert refused.failed and says in refused.result_str and (world.lessons(), world.evidence()) == (before, evidence)


async def test_it_opens_no_lesson(world):
    opened = await evening(world, *ALL)
    refused = await (await review(world, opened)).lesson("open")
    assert refused.failed and call_texts.CALL_OPENS_NONE in refused.result_str and len(world.lessons()) == 1


@pytest.mark.parametrize("of_line", [True, False])
@pytest.mark.parametrize("action", ["close", "record"])
async def test_a_call_with_no_sheet_leaves_evidence_and_no_lesson(world, action, of_line):
    line = (await evening(world, "G01")).line if of_line else None
    before = world.lessons()
    kept = await world.wrote((await review(world, None, task=CallTask("Toy task one", line))).lesson(
        action, **({"line_ran": "yes"} if action == "close" else {}), evidence=[said("G02")]))
    assert call_texts.CALL_RECORDED_ALONE in kept.result_str and world.lessons() == before
    marks = [e for e in world.evidence() if e["evidence_kind"] == CALL_TASK]
    assert [m["about"] for m in marks] == ([[]] if of_line and action == "close" else [])


async def test_a_lesson_that_is_not_on_record_is_said_and_the_evidence_stays(world):
    opened = await evening(world, "G01")
    gone = OpenedSheet("2027-03-01:lesson:7", opened.line, SHEET)
    said_ = await world.wrote((await review(world, gone)).lesson("close", line_ran="yes", evidence=[said("G02")]))
    assert call_texts.call_lesson_gone("u1:l1") in said_.result_str and went(world) == [("partial", "owed")]
    assert "learning:verdict" in [e["evidence_kind"] for e in world.evidence()][1:]
