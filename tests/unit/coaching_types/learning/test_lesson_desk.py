"""The lesson as the tutor keeps it (COACHING_PLATFORM_RFC §5.6.2; `lesson_desk.py`): whole evenings through
`learner_record` over the real hooks, kernel and store kit (`lesson_world.py`), each asserting what is stored, where the
course goes next and what the tutor is told, and the desk's table of what a call does in each state."""
import json
import logging
from datetime import datetime, timezone

import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.lesson_sheet import parse_sheet, sheet_text
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LINES, WITH_CAN_DO, LessonWorld, verdict

SHEET = {"op": "send_sheet", "scope": "lesson"}
# What is said of a lesson that lacks nothing but its own call (`test_the_goodbye_gives_the_task.py`).
HELD = "partial. That is no failure: the line was run and everything it names has its answer."


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def outcome(lesson):
    return getattr(lesson["outcome"], "value", lesson["outcome"])


def attempt(help_, **extra):
    return {"kind": "can_do_attempt", "fields": {"can_do": "CD001", "skill": "writing", "help": help_, "prompt": "p1"},
            **extra}


async def _paused(world):
    turn = await world.turn()
    fields = {"start": str(world.today()), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}
    await world.wrote(turn.coaching("start", item("add", attribute="pauses", fields=fields)))


# ----------------------------------------------------------------------------- evenings


async def test_an_ordinary_evening_takes_one_call_a_turn_and_finishes_its_line(kit_db):
    world = await LessonWorld(kit_db).begin(WITH_CAN_DO)
    turn = await world.turn()
    first = await turn.tool(op="lesson", action="open", evidence=[verdict("G01")])
    assert "The lesson on u1:l1 is open." in first.result_str
    turn = await world.turn()
    assert "toward finishing this line: right today: G01 · still to come: G02, G03, CD001" in turn.note         # the summary's, not the answer's
    second = await turn.tool(records=[
        {"op": "lesson", "action": "record", "evidence": [verdict("G02", "wrong"), attempt("not_done")]},
        {"kind": "word", "op": "add", "word": "Toy phrase one", "meaning": "toy meaning", "block": "B1"}])
    assert not second.failed and "It counts for the lesson on u1:l1, which is open." in second.result_str
    turn = await world.turn()
    assert "still to come: G03 →" in turn.note
    last = await turn.tool(records=[
        {"op": "lesson", "action": "close", "line_ran": "yes", "homework": "Toy homework", "evidence": [verdict("G03")]},
        SHEET])
    assert not last.failed and f"is closed: {HELD}" in last.result_str and "The next line is still u1:l1." in last.result_str
    assert len(last.delivery_items) == 1
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["closed_by"], world.next_line()) == ("partial", "tutor", "u1:l1")
    kept = {"items": ["G01", "G02", "G03"], "can_dos": ["CD001"], "words": ["W1"], "ran": "yes",
            "phrases": "Toy phrase one (toy meaning)", "homework": "Toy homework",
            "call_sheet": sheet_text(parse_sheet(ANY_SHEET, ("G01",)))}
    assert lesson["record"] == {**kept, "call": "owed"}
    await world.call_in()
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["closed_by"], world.next_line()) == ("done", "tutor", "u1:l2")
    assert lesson["record"] == {**kept, "call": "in"}
    # The copy of the pack in force is the course's, never the tutor's to say; this course has begun with none.
    assert all("pack_version" not in e["fields"] for e in world.evidence())


async def test_a_short_evening_is_one_call_whose_sheet_closes_it(kit_db):
    world = await LessonWorld(kit_db).begin(WITH_CAN_DO)
    turn = await world.turn()
    answers = [verdict("G01"), verdict("G02", "wrong"), verdict("G03"), attempt("with_help")]
    done = await turn.tool(records=[{"op": "lesson", "action": "open", "evidence": answers},
                                    {"kind": "word", "op": "add", "word": "Toy phrase one", "block": "B1"}, SHEET])
    assert not done.failed and "no answer" not in done.result_str
    assert f"closed: {HELD}" in done.result_str
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["closed_by"], world.next_line()) == ("partial", "sheet", "u1:l1")
    await world.call_in()
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["closed_by"], lesson["record"]["ran"], world.next_line()) == ("done", "sheet", "yes", "u1:l2")


async def test_an_evening_broken_off_is_closed_by_its_day_and_picked_up_two_days_later(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02", "wrong")]))
    world.night(2)
    turn = await world.turn()
    [begun] = world.lessons()
    assert (outcome(begun), begun["closed_by"], "ran" in begun["record"]) == ("partial", "day_end", False)    # nobody said it
    assert "begun on 1 day: Mon 2027-03-08" in turn.note and "still to come: G03 →" in turn.note
    again = await world.wrote(turn.lesson("open"))
    assert "The lesson on u1:l1 is open." in again.result_str
    done = await turn.lesson("close", line_ran="yes", evidence=[verdict("G03")])
    assert f"closed: {HELD}" in done.result_str
    await world.call_in()
    assert outcome(world.lessons()[-1]) == "done" and world.next_line() == "u1:l2" and len(world.lessons()) == 2


async def test_a_pause_in_the_middle_keeps_the_evening_and_the_line_goes_on_after_it(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02")]))
    await _paused(world)
    [cut] = world.lessons()
    assert (outcome(cut), cut["closed_by"], cut["record"]["items"]) == ("partial", "pause", ["G01", "G02"])
    turn = await world.turn()
    refused = await turn.lesson("open")
    assert refused.failed and len(world.lessons()) == 1
    assert "set resumes_on of the entry of pauses" in refused.result_str and "step `pause`" in refused.result_str
    world.night()
    turn = await world.turn()
    alone = await world.phrase(turn, "Toy phrase one")
    assert not alone.failed and "on no lesson's record: the course is paused" in alone.result_str
    ended = item("set", attribute="pauses", key="brk-1", why="correction: they are back",
                 fields={"resumes_on": str(world.today())})
    await world.wrote(turn.coaching("start", ended))
    await world.wrote(turn.lesson("open"))
    done = await turn.lesson("close", line_ran="yes", evidence=[verdict("G03")])
    assert f"closed: {HELD}" in done.result_str
    await world.call_in()
    assert outcome(world.lessons()[-1]) == "done" and world.next_line() == "u1:l2"


async def test_a_lesson_told_of_the_next_morning_is_written_for_its_day(world):
    world.night()
    turn = await world.turn()
    unsaid = await turn.lesson("report", day="2027-03-08", evidence=[verdict("G01")])
    assert unsaid.failed and texts.REASON_SAY_LINE_RAN in unsaid.result_str and "do not ask the learner again" in unsaid.result_str
    told = await turn.lesson("report", day="2027-03-08", line_ran="cut_short", homework="Toy homework")
    assert not told.failed and "of 2027-03-08 is closed: partial" in told.result_str
    [lesson] = world.lessons()
    assert (str(lesson["performed_on"])[:10], lesson["record"]["homework"]) == ("2027-03-08", "Toy homework")
    more = await turn.lesson("report", day="2027-03-08", line_ran="yes", why="they went on alone",
                             evidence=[verdict("G02"), verdict("G03")])
    assert "judged again" in more.result_str and len(world.lessons()) == 1


async def test_half_the_tasks_failed_and_the_line_is_still_taught(kit_db):
    world = await LessonWorld(kit_db).begin(WITH_CAN_DO)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01", "wrong"), verdict("G02", "wrong"), verdict("G03"),
                                                    attempt("not_done")]))
    assert f"closed: {HELD}" in (await world.wrote(turn.lesson("close", line_ran="yes"))).result_str
    await world.call_in()
    assert world.next_line() == "u1:l2"
    assert [e["fields"].get("help") for e in world.evidence() if e["evidence_kind"] == "learning:can_do_attempt"] == [
        "not_done"]


async def test_a_yes_with_an_item_missing_names_it_and_its_answer_finishes_the_line(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02")]))
    kept = await turn.lesson("close", line_ran="yes")
    assert not kept.failed and "partial" in kept.result_str and "no answer is on record for G03" in kept.result_str
    assert world.lessons()[0]["flags"] == ["yes_kept_partial"] and world.next_line() == "u1:l1"
    done = await turn.lesson("record", evidence=[verdict("G03")])
    assert f"judged again: {HELD}" in done.result_str and world.lessons()[0]["flags"] == []
    await world.call_in()
    assert outcome(world.lessons()[0]) == "done" and world.next_line() == "u1:l2" and len(world.lessons()) == 1


async def test_an_answer_written_with_the_coaching_tool_counts_after_a_report_in_the_same_reply(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    turn = await world.turn()
    await world.wrote(turn.coaching("sitting", {"op": "observe", "why": "answered late", **verdict("G03")}))
    assert f"judged again: {HELD}" in (await world.wrote(turn.lesson("report", line_ran="yes"))).result_str
    await world.call_in()
    assert world.next_line() == "u1:l2"


async def test_the_units_last_line_leaves_none_and_a_named_line_is_taken_next(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    named = await turn.lesson("close", line_ran="cut_short", next_line="u1:l3")
    assert "The next line is u1:l3." in named.result_str and world.next_line() == "u1:l3"
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))        # the line names no item
    await world.call_in()
    done = await turn.lesson("close", line_ran="yes")
    assert "the unit's end comes next" in done.result_str and world.next_line() is None
    none = await turn.lesson("open")
    assert none.failed and texts.REASON_NO_LINE in none.result_str
    assert not (await turn.lesson("open", line="u1:l1")).failed             # one to go over again is named


async def test_a_meeting_without_a_line_is_the_intakes(kit_db):
    world = await LessonWorld(kit_db).begin(lines=(), bound_for="intake")
    turn = await world.turn()
    opened = await turn.lesson("open", evidence=[{"kind": "sample", "fields": {"skill": "writing", "help": "alone"}}])
    assert "The meeting of the intake is open." in opened.result_str
    await world.wrote(turn.lesson("close", line_ran="yes"))
    [lesson] = world.lessons()
    assert (lesson["line"], lesson["origin"], outcome(lesson)) == ("trial", "intake", "done")


async def _finish(world, turn, *items):
    """A line taught to its end in one evening, its call sent and read before the goodbye."""
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in items]))
    await world.call_in()
    return await world.wrote(turn.lesson("close", line_ran="yes"))


async def test_a_day_with_no_lesson_told_of_later_gets_its_own_record_beside_its_neighbours(world):
    await _finish(world, await world.turn(), "G01", "G02", "G03")
    world.night(2)
    turn = await world.turn()
    told = await turn.lesson("report", day="2027-03-09", line_ran="yes", evidence=[verdict("G04"), verdict("G05")])
    assert f"The lesson on u1:l2 of 2027-03-09 is closed: {HELD}" in told.result_str
    await world.call_in()
    assert outcome(world.lessons()[-1]) == "done" and world.next_line() == "u1:l3"
    assert [(str(s["performed_on"])[:10], s["line"]["line"]) for s in world.lessons()] == [
        ("2027-03-08", "u1:l1"), ("2027-03-09", "u1:l2")]
    alone = await turn.lesson("record", evidence=[verdict("G01")])          # today has none, whatever stood before it
    assert texts.RECORDED_ALONE in alone.result_str and len(world.lessons()) == 2


async def test_a_lesson_past_midnight_is_one_evening_with_its_phrases_and_its_sheet(world):
    """The words' day changes at midnight, the course's at four: the sheet of either closes the lesson of the evening."""
    world.clock.now = datetime(2027, 3, 8, 22, 30, tzinfo=timezone.utc)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02")]))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    world.clock.now = datetime(2027, 3, 8, 23, 40, tzinfo=timezone.utc)
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase two"))
    await world.wrote(turn.lesson("record", evidence=[verdict("G03")]))
    sent = await turn.tool(**SHEET)
    assert "of 2027-03-08 is closed: partial" in sent.result_str
    said = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert f"of 2027-03-08 is judged again: {HELD}" in said.result_str
    await world.call_in()
    [lesson] = world.lessons()
    assert (lesson["closed_by"], lesson["record"]["words"], world.next_line()) == ("sheet", ["W1", "W2"], "u1:l2")


async def test_a_sheet_sent_after_midnight_for_phrases_added_before_it_closes_the_evening(world):
    world.clock.now = datetime(2027, 3, 8, 22, 30, tzinfo=timezone.utc)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    world.clock.now = datetime(2027, 3, 8, 23, 40, tzinfo=timezone.utc)
    turn = await world.turn()
    await world.wrote(turn.tool(**SHEET))
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["closed_by"], lesson["record"]["items"]) == ("partial", "sheet", ["G01", "G02", "G03"])
    assert str(lesson["performed_on"])[:10] == "2027-03-08" and lesson["record"]["words"] == ["W1"]


async def test_a_second_attempt_at_the_unit_runs_its_own_lines_and_counts_none_of_the_first(world):
    await _finish(world, await world.turn(), "G01", "G02", "G03")
    turn = await world.turn()
    await world.wrote(turn.coaching("unit_end", item("set", attribute="unit_result", fields={
        "result": "not_met", "part": "toy part"}, why="the toy task was not managed")))
    await world.plan(LINES)
    assert world.kit.raw("coaching_current")["_pointer"]["attempt"] == 2
    turn = await world.turn()
    opened = await world.wrote(turn.lesson("open"))
    assert "The lesson on u1:l1 is open." in opened.result_str
    assert "answered outside this line's sittings, so not counted: G01, G02, G03 →" in (await world.turn()).note
    assert world.lessons()[-1]["line"]["attempt"] == 2


async def test_a_line_revised_in_the_evening_is_opened_by_the_new_version(world):
    await _finish(world, await world.turn(), "G01", "G02", "G03")
    await world.plan(({"items": ["G07"]},))
    turn = await world.turn()
    opened = await world.wrote(turn.lesson("open"))
    assert "The lesson on u1:l1 is open." in opened.result_str and "  toward finishing this line: still to come: G07 →" in (await world.turn()).note
    unknown = await turn.lesson("open", line="u1:l3")
    assert unknown.failed and world.lessons()[-1]["line"]["version"] == 2


# ----------------------------------------------------------------------------- the desk's table


async def test_a_trial_told_of_later_is_the_intakes_too(kit_db):
    world = await LessonWorld(kit_db).begin(lines=(), bound_for="intake")
    turn = await world.turn()
    sample = {"kind": "sample", "fields": {"skill": "writing", "help": "alone"}}
    await world.wrote(turn.lesson("report", line_ran="yes", evidence=[sample]))
    [lesson] = world.lessons()
    assert (lesson["line"], lesson["origin"], outcome(lesson)) == ("trial", "intake", "done")


async def test_a_close_sent_again_with_an_answer_alone_is_judged_with_it_and_keeps_what_was_said(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02")]))
    await world.wrote(turn.lesson("close", line_ran="yes", homework="Toy homework"))
    again = await turn.lesson("close", evidence=[verdict("G03")])
    assert f"judged again: {HELD}" in again.result_str and "no answer" not in again.result_str
    await world.call_in()
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["record"]["homework"], world.next_line()) == ("done", "Toy homework", "u1:l2")


async def test_homework_told_after_tonights_lesson_is_about_the_one_before(world):
    """Of lessons from before calls were owed; one with a call is answered by its call alone (`test_the_goodbye_gives_the_task.py`)."""
    await _finish(world, await world.turn(), "G01", "G02", "G03")
    world.of_before()
    world.night()
    await _finish(world, await world.turn(), "G04", "G05")
    world.of_before()
    turn = await world.turn()
    await world.wrote(turn.lesson("record", evidence=[{"kind": "homework_done", "fields": {"outcome": "done"}}]))
    assert world.evidence()[-1]["about"] == ["2027-03-08:learning:lesson:1"]


async def test_a_second_line_is_refused_while_one_is_open_and_the_same_one_is_open_already(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    other = await turn.lesson("open", line="u1:l2", evidence=[verdict("G01")])
    assert other.failed and "today's lesson on u1:l1 is still open" in other.result_str
    assert len(world.evidence()) == 1 and "do not ask the learner again" in other.result_str
    for line in ({}, {"line": "u1:l1"}):
        same = await turn.lesson("open", **line)
        assert not same.failed and "is open already" in same.result_str
    assert len(world.lessons()) == 1


async def test_an_open_that_names_no_line_there_is_says_which_there_are(kit_db, world):
    turn = await world.turn()
    unknown, trial = await turn.lesson("open", line="u1:l9"), await turn.lesson("open", line="trial")
    assert unknown.failed and "its lines are u1:l1, u1:l2, u1:l3" in unknown.result_str
    assert trial.failed and texts.REASON_NO_TRIAL in trial.result_str and world.lessons() == []


async def test_a_course_without_a_unit_plan_is_told_what_comes_first(kit_db):
    world = await LessonWorld(kit_db).begin(lines=())
    turn = await world.turn()
    refused = await turn.lesson("open")
    assert refused.failed and texts.REASON_NO_PLAN in refused.result_str
    phrase = await world.phrase(turn, "Toy phrase one")
    assert not phrase.failed and "The phrase is kept" in phrase.result_str and world.lessons() == []


async def test_a_record_and_a_close_with_no_lesson_today(world):
    turn = await world.turn()
    alone = await turn.lesson("record", evidence=[verdict("G01")])
    assert not alone.failed and texts.RECORDED_ALONE in alone.result_str
    close = await turn.lesson("close", line_ran="yes")
    assert close.failed and "send report with line_ran" in close.result_str and "the last" not in close.result_str
    told = await turn.lesson("report", line_ran="yes")          # the turn's evidence is the lesson's
    assert not told.failed and world.lessons()[0]["record"]["items"] == ["G01"]
    world.night()
    turn = await world.turn()
    close = await turn.lesson("close", line_ran="yes")
    assert close.failed and "the lesson on u1:l1 of 2027-03-08" in close.result_str
    assert (await turn.lesson("record")).failed


async def test_a_close_that_does_not_say_how_the_line_went_asks_and_a_second_says_it(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.call_in()
    unsaid = await turn.lesson("close")
    assert "send close with line_ran yes" in unsaid.result_str and world.next_line() == "u1:l1"
    assert texts.NOTHING_TO_ADD in (await turn.lesson("close")).result_str
    assert "judged again: done" in (await turn.lesson("close", line_ran="yes")).result_str
    after = await turn.lesson("record", evidence=[verdict("G01")])
    assert "judged again: done" in after.result_str and "did not change" not in after.result_str


async def test_a_report_of_today_closes_the_lesson_that_is_open(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    told = await turn.lesson("report", line_ran="cut_short")
    assert "is closed: partial" in told.result_str and len(world.lessons()) == 1


async def test_a_refused_call_keeps_its_evidence_and_an_unreadable_answer_is_refused_alone(world):
    turn = await world.turn()
    wrong = await turn.lesson("begin", evidence=[verdict("G01"), "G02 right"])
    assert wrong.failed and texts.REASON_ACTION in wrong.result_str and len(world.evidence()) == 1
    nothing = await turn.lesson("record", evidence=["G02 right"])
    assert nothing.failed and world.lessons() == []


async def test_a_spoken_answer_is_refused_once_and_never_asked_for_again(world):
    turn = await world.turn(spoken=True)
    assert texts.SPOKEN_LESSON_NOTE.strip() in turn.note
    opened = await turn.lesson("open", evidence=[verdict("G01")])
    assert not opened.failed and "Do not ask for it again" in opened.result_str and len(world.lessons()) == 1
    again = await turn.lesson("record", evidence=[verdict("G01"), {"kind": "homework_done", "fields": {"outcome": "done"}}])
    assert not again.failed and [e["evidence_kind"] for e in world.evidence()] == ["learning:homework_done"]
    only = await turn.lesson("record", evidence=[verdict("G01")])
    unread = await turn.lesson("record", evidence=[{"kind": "homework_done", "fields": {"outcome": "toy"}}])
    assert unread.failed and "Do not ask for it again" not in unread.result_str      # this one is sent again, mended
    assert not only.failed and texts.SPOKEN_LESSON_NOTE.strip() not in (await world.turn()).note


async def test_homework_done_is_about_the_lesson_before(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    world.of_before()
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[{"kind": "homework_done", "fields": {"outcome": "partly"}}]))
    assert world.evidence()[-1]["about"] == ["2027-03-08:learning:lesson:1"]


async def test_a_turn_run_again_opens_no_second_lesson_and_writes_no_answer_twice(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    run_again = await world.turn(again=True)
    again = await run_again.lesson("open", evidence=[verdict("G01")])
    assert not again.failed and "open already" in again.result_str
    assert len(world.lessons()) == 1 and len(world.evidence()) == 1


async def test_the_answers_are_kept_when_the_lesson_cannot_be(world, monkeypatch, caplog):
    turn = await world.turn()

    async def broken(*args, **kwargs):
        raise RuntimeError("Toy failure")

    monkeypatch.setattr(world.kernel.sittings, "open", broken)
    failed = await turn.lesson("open", evidence=[verdict("G01")])
    assert failed.failed and texts.REASON_STORE in failed.result_str and len(world.evidence()) == 1
    monkeypatch.setattr(world.kernel.sittings, "standing", broken)
    failed = await turn.lesson("open", evidence=[verdict("G02")])
    assert failed.failed and len(world.evidence()) == 2
    with caplog.at_level(logging.ERROR):
        phrase = await world.phrase(turn, "Toy phrase one")
    assert not phrase.failed and texts.LESSON_NOT_KEPT in phrase.result_str and "Toy failure" in caplog.text


async def test_what_the_kernel_refuses_is_passed_on_with_the_answers_kept(world, monkeypatch):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))

    async def moved(*args, **kwargs):
        return "Toy reason"

    monkeypatch.setattr(world.kernel.sittings, "close", moved)
    refused = await turn.once(op="lesson", action="close", line_ran="cut_short", stopped="outside", homework="Toy task",
                              evidence=[verdict("G01")])                    # nothing of the end is left out, so it is no other refusal
    assert refused.failed and "was not changed: Toy reason." in refused.result_str
    assert "What was written above stays written" in refused.result_str and len(world.evidence()) == 1


async def test_a_run_the_learner_is_not_in_opens_nothing(world):
    away = await world.turn(learner=False)
    refused = await away.lesson("open", evidence=[verdict("G01")])
    assert refused.failed and texts.REASON_LEARNER_AWAY in refused.result_str
    phrase = await world.phrase(away, "Toy phrase one")
    assert not phrase.failed and "lesson" not in phrase.result_str.partition("now: ")[0] and world.lessons() == []


# ----------------------------------------------------------------------------- a phrase and a sheet beside it


async def test_a_phrase_with_no_lesson_open_opens_one_and_a_later_one_joins_it(world):
    turn = await world.turn()
    first = await world.phrase(turn, "Toy phrase one", meaning="toy meaning")
    assert "code opened one on u1:l1" in first.result_str
    second = await world.phrase(turn, "Toy phrase two")
    assert not second.failed and "code opened" not in second.result_str
    [lesson] = world.lessons()
    assert (lesson["origin"], lesson["flags"]) == ("fallback", ["fallback_open"])
    assert lesson["record"] == {"words": ["W1", "W2"], "phrases": "Toy phrase one (toy meaning); Toy phrase two", "call": "owed"}
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    late = await world.phrase(turn, "Toy phrase three")
    assert texts.PHRASE_LATE in late.result_str and len(world.lessons()) == 1
    assert world.lessons()[0]["record"]["words"] == ["W1", "W2", "W3"]


async def test_a_word_added_for_no_lesson_touches_none(world):
    turn = await world.turn()
    await world.wrote(turn.tool(kind="word", op="add", word="Toy word"))
    calls = await world.turn(origin=TUTOR_CALL_RUN_ORIGIN)
    await world.wrote(world.phrase(calls, "Toy phrase one"))
    assert world.lessons() == []


async def test_a_phrase_that_mends_a_mistake_is_the_lessons_like_the_others_though_it_carries_no_block(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01", "wrong")]))
    mended = await world.wrote(turn.tool(kind="word", op="add", word="Toy mended one", meaning="toy meaning", is_correction=True))
    assert "code opened" not in mended.result_str
    await world.wrote(world.phrase(turn, "Toy phrase two"))
    [lesson] = world.lessons()
    assert lesson["record"]["words"] == ["W1", "W2"]
    assert lesson["record"]["phrases"] == "Toy mended one (toy meaning); Toy phrase two"
    assert 'added in this lesson: W1 "Toy mended one", W2 "Toy phrase two"' in (await world.turn()).note
    sent = await world.wrote(turn.tool(**SHEET))
    [file] = sent.delivery_items
    assert "2 phrases" in sent.result_str and "Toy mended one\ntoy meaning" in file.data["data"]["content"]
    assert world.lessons()[0]["record"]["words"] == ["W1", "W2"]
    # A word given after the close, or for a talk outside a lesson, is no lesson's; nor does it stand on a named block's sheet.
    await world.wrote(turn.tool(kind="word", op="add", word="Toy word three", is_correction=True))
    assert world.lessons()[0]["record"]["words"] == ["W1", "W2"]
    named = await turn.tool(op="send_sheet", scope="lesson", block="B1")
    assert "1 phrases" in named.result_str


async def test_an_evening_that_only_mended_phrases_has_its_own_sheet_and_not_the_last_lessons(world):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.tool(kind="word", op="add", word="Toy mended two", is_correction=True))
    sent = await world.wrote(turn.tool(**SHEET))
    [file] = sent.delivery_items
    assert "Toy mended two" in file.data["data"]["content"] and "Toy phrase one" not in file.data["data"]["content"]
    assert file.data["data"]["title"].startswith("Phrases · ") and world.lessons()[-1]["closed_by"] == "sheet"


async def test_a_sheet_goes_out_with_its_blocks_phrases_when_the_lesson_does_not_read(world, monkeypatch):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))

    async def broken(*args, **kwargs):
        raise RuntimeError("Toy failure")

    monkeypatch.setattr(world.kernel.sittings, "standing", broken)
    sent = await turn.tool(**SHEET)
    assert not sent.failed and "1 phrases" in sent.result_str and texts.LESSON_NOT_KEPT in sent.result_str


async def test_tonights_sheet_closes_the_lesson_with_its_phrases_and_changes_a_closed_one_in_nothing(world):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    sent = await turn.tool(**SHEET)
    assert len(sent.delivery_items) == 1 and "is closed: partial" in sent.result_str
    [closed] = world.lessons()
    assert closed["closed_by"] == "sheet" and closed["record"]["words"] == ["W1"]
    again = await turn.tool(**SHEET)
    assert texts.SHEET_CLOSED_ALREADY in again.result_str and world.lessons() == [closed]


async def test_a_line_the_sheet_finished_and_the_tutor_cuts_short_is_taken_up_by_its_name(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await world.call_in()
    assert "is closed: done" in (await world.wrote(turn.tool(**SHEET))).result_str and world.next_line() == "u1:l2"
    cut = await turn.lesson("close", line_ran="cut_short", evidence=[verdict("G01", "wrong")])
    assert "judged again: partial" in cut.result_str and "to take u1:l1 next, open that lesson with its line" in cut.result_str
    assert world.next_line() == "u1:l2" and world.lessons()[0]["record"]["items"] == ["G01", "G02", "G03"]
    named = await turn.lesson("close", next_line="u1:l3")
    assert "still u1:l2" in named.result_str and "to take u1:l3 next" in named.result_str
    assert not (await turn.lesson("open", line="u1:l1")).failed


async def test_two_lessons_of_a_day_share_no_phrase_though_its_sheet_holds_both(world):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    await world.wrote(turn.lesson("open"))
    await world.wrote(world.phrase(turn, "Toy phrase two"))
    sent = await turn.tool(**SHEET)
    assert "2 phrases" in sent.result_str
    assert [lesson["record"]["words"] for lesson in world.lessons()] == [["W1"], ["W2"]]


async def test_a_sheet_of_an_earlier_lesson_closes_none(world):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    sent = await turn.tool(**SHEET)
    assert texts.SHEET_OF_ANOTHER_DAY in sent.result_str and world.lessons()[-1]["status"] == "open"
    block = await turn.tool(op="send_sheet", scope="block", block="B1")
    assert "lesson" not in block.result_str and world.lessons()[-1]["status"] == "open"


async def test_a_sheet_that_was_not_made_or_whose_lesson_was_not_kept_closes_nothing(world, monkeypatch):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    empty = await turn.tool(**SHEET)
    assert "no phrase matches" in empty.result_str and not empty.delivery_items and world.lessons()[0]["status"] == "open"
    await world.wrote(world.phrase(turn, "Toy phrase one"))

    async def broken(*args, **kwargs):
        raise RuntimeError("Toy failure")

    monkeypatch.setattr(world.kernel.sittings, "close", broken)
    sent = await turn.tool(**SHEET)
    assert not sent.failed and len(sent.delivery_items) == 1 and texts.LESSON_NOT_KEPT in sent.result_str
    assert world.lessons()[0]["status"] == "open"


async def test_a_sheet_with_no_lesson_on_record_opens_and_closes_one_or_says_why_not(kit_db):
    world = await LessonWorld(kit_db).begin(lines=())
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))         # no unit plan yet: the phrase is on no lesson
    sent = await turn.tool(**SHEET)
    assert len(sent.delivery_items) == 1 and "The sheet closed no lesson" in sent.result_str
    await world.plan(LINES)
    turn = await world.turn()
    await world.wrote(turn.tool(**SHEET))
    [lesson] = world.lessons()
    assert (lesson["origin"], lesson["closed_by"], lesson["record"]["words"]) == ("fallback", "sheet", ["W1"])


# ----------------------------------------------------------------------------- what a line rests on, whoever says it


async def test_a_sheet_says_nothing_of_the_line_and_a_yes_with_items_unanswered_keeps_it_until_they_are(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.call_in()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    sent = await world.wrote(turn.tool(**SHEET))
    assert "is closed: partial. Whether the line was run to its end was not said" in sent.result_str
    [lesson] = world.lessons()
    assert (lesson["record"].get("ran"), lesson["record"]["items"], world.next_line()) == (None, ["G01"], "u1:l1")
    assert "yes_kept_partial" not in lesson["flags"]
    said = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert "is judged again: partial. The line was run, but no answer is on record for G02, G03." in said.result_str
    [lesson] = world.lessons()
    assert (lesson["record"]["ran"], lesson["record"]["items"], world.next_line()) == ("yes", ["G01"], "u1:l1")
    assert "yes_kept_partial" in lesson["flags"]
    late = await world.wrote(turn.lesson("record", evidence=[verdict("G02"), verdict("G03", "wrong")]))
    assert "judged again: done. The next line is u1:l2." in late.result_str and world.next_line() == "u1:l2"


async def test_a_line_that_names_no_item_is_done_on_a_phrase_by_its_calls_review_or_the_tutors_yes_and_never_by_the_sheet(kit_db):
    world = await LessonWorld(kit_db).begin(lines=({"what": "Toy line one"}, {"what": "Toy line two"}))
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    assert "closed: partial. Whether the line was run to its end was not said" in (await world.wrote(turn.tool(**SHEET))).result_str
    assert world.lessons()[0]["record"].get("ran") is None and world.next_line() == "u1:l1"
    await world.call_in()
    assert outcome(world.lessons()[0]) == "done" and world.next_line() == "u1:l2"
    world.night()
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase two"))
    await world.call_in()
    assert "closed: done" in (await world.wrote(turn.lesson("close", line_ran="yes"))).result_str
    assert world.next_line() is None


@pytest.mark.parametrize("by", ["observe", "record"])
@pytest.mark.parametrize("then", ["open", "report"])
async def test_answers_written_before_the_lesson_is_opened_or_reported_are_its_own(world, by, then):
    turn = await world.turn()
    if by == "record":
        early = await turn.lesson("record", evidence=[verdict("G01"), verdict("G02")])
        assert texts.RECORDED_ALONE in early.result_str
    else:
        await world.wrote(turn.coaching("sitting", *(
            item("observe", kind="learning:verdict", quote="Línea uno", about=[i], why="answered",
                 fields={"item": i, "skill": "writing", "verdict": "right"}) for i in ("G01", "G02"))))
    turn = await world.turn()
    if then == "open":
        await world.wrote(turn.lesson("open"))
        turn = await world.turn()
        assert "still to come: G03 →" in turn.note
    done = await world.wrote(turn.lesson("close" if then == "open" else "report", line_ran="yes", evidence=[verdict("G03")]))
    assert f"closed: {HELD}" in done.result_str
    await world.call_in()
    assert outcome(world.lessons()[0]) == "done" and world.next_line() == "u1:l2"
    assert world.lessons()[0]["record"]["items"] == ["G01", "G02", "G03"]


async def test_answers_after_a_lessons_close_are_the_next_ones_of_that_day_and_not_the_first_ones(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    await world.call_in()
    turn = await world.turn()
    await world.wrote(turn.lesson("record", evidence=[verdict("G04")]))
    turn = await world.turn()
    opened = await world.wrote(turn.lesson("open"))
    assert "The lesson on u1:l2 is open." in opened.result_str and "still to come: G05 →" in (await world.turn()).note


async def test_the_trials_answers_before_it_is_opened_count_and_those_of_a_trial_before_it_do_not(kit_db):
    world = await LessonWorld(kit_db).begin(lines=(), bound_for="intake")
    turn = await world.turn()
    sample = {"kind": "sample", "fields": {"skill": "writing", "help": "alone"}}
    await world.wrote(turn.lesson("record", evidence=[sample]))
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    assert "closed: done" in (await world.wrote(turn.lesson("close", line_ran="yes"))).result_str
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    assert "closed: partial" in (await world.wrote(turn.lesson("close", line_ran="yes"))).result_str


# ----------------------------------------------------------------------------- the line a call names


async def test_a_report_of_another_line_is_that_lines_own_and_closes_nothing_that_is_open(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    turn = await world.turn()
    told = await world.wrote(turn.lesson("report", line="u1:l2", line_ran="yes", evidence=[verdict("G04"), verdict("G05")]))
    assert f"The lesson on u1:l2 of 2027-03-08 is closed: {HELD}" in told.result_str
    assert "Today's lesson on u1:l1 is still open" in told.result_str
    assert [(s["line"]["line"], s["status"]) for s in world.lessons()] == [("u1:l1", "open"), ("u1:l2", "closed")]
    await world.call_in(1)
    assert outcome(world.lessons()[1]) == "done" and world.next_line() == "u1:l1"
    await world.call_in(0)
    shut = await world.wrote(turn.lesson("close", line="u1:l1", line_ran="yes"))
    assert "is closed: done. The next line is u1:l3." in shut.result_str
    assert (await turn.lesson("report", line="u1:l2", call_sheet=None)).result_str.endswith(texts.NOTHING_TO_ADD)


async def test_a_next_line_named_by_the_coach_is_said_to_have_been_taught_already(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    turn = await world.turn()
    await world.wrote(turn.lesson("report", line="u1:l2", line_ran="yes", evidence=[verdict("G04"), verdict("G05")]))
    await world.call_in(1)
    await world.call_in(0)
    shut = await world.wrote(turn.lesson("close", line="u1:l1", line_ran="yes", next_line="u1:l2"))
    assert "The next line is u1:l2. u1:l2 was taught to its end on 2027-03-08 already" in shut.result_str


@pytest.mark.parametrize("action", ["record", "close"])
async def test_a_record_or_a_close_of_another_line_is_refused_with_its_answer_kept_and_sent_again_adds_nothing(world, action):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    wrong = await turn.lesson(action, line="u1:l2", line_ran="yes", evidence=[verdict("G04")])
    assert wrong.failed and "What was written above stays written" in wrong.result_str
    kept = world.evidence()
    assert [e["fields"]["item"] for e in kept] == ["G04"] and world.lessons()[0]["status"] == "open"
    await world.wrote(turn.lesson("close", line="u1:l1", line_ran="cut_short"))
    await world.wrote(turn.lesson("open", line="u1:l2"))
    assert not (await turn.lesson(action, line="u1:l2", line_ran="yes", evidence=[verdict("G04")])).failed
    if action == "record":
        await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert world.evidence() == kept
    assert [(s["line"]["line"], s["record"].get("items")) for s in world.lessons()] == [("u1:l1", []), ("u1:l2", ["G04"])]


async def test_a_close_of_a_line_no_lesson_ran_today_names_it(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    gone = await turn.lesson("close", line="u1:l2", line_ran="yes")
    assert gone.failed and "no lesson on u1:l2 was opened today" in gone.result_str and len(world.lessons()) == 1


async def test_a_report_of_a_day_names_its_line_beside_what_that_day_had(world):
    await _finish(world, await world.turn(), "G01", "G02", "G03")
    world.night()
    turn = await world.turn()
    told = await world.wrote(turn.lesson("report", day="2027-03-08", line="u1:l2", line_ran="yes",
                                         evidence=[verdict("G04"), verdict("G05")]))
    assert f"The lesson on u1:l2 of 2027-03-08 is closed: {HELD}" in told.result_str and world.next_line() == "u1:l2"
    await world.call_in()
    assert outcome(world.lessons()[-1]) == "done" and world.next_line() == "u1:l3"
    assert [s["line"]["line"] for s in world.lessons()] == ["u1:l1", "u1:l2"]
    again = await world.wrote(turn.lesson("report", day="2027-03-08", line="u1:l1", evidence=[verdict("G01")]))
    assert "The lesson on u1:l1 of 2027-03-08 is judged again: done" in again.result_str and len(world.lessons()) == 2


async def test_a_past_day_asks_for_its_line_once_a_later_lesson_or_a_new_plan_may_have_moved_the_course(world):
    world.night(2)
    await _finish(world, await world.turn(), "G01", "G02", "G03")
    turn = await world.turn()
    asked = await turn.lesson("report", day="2027-03-09", line_ran="yes", evidence=[verdict("G04")])
    assert asked.failed and "name in line the line that lesson ran" in asked.result_str
    assert "u1:l1, u1:l2, u1:l3" in asked.result_str and "stays written" in asked.result_str
    named = await world.wrote(turn.lesson("report", day="2027-03-09", line="u1:l2", line_ran="yes"))
    assert "of 2027-03-09 is closed: partial" in named.result_str and "for G05" in named.result_str
    world.night()
    await world.plan(LINES, "u2")
    turn = await world.turn()
    replanned = await turn.lesson("report", day="2027-03-08", line_ran="yes")
    assert replanned.failed and "name in line the line that lesson ran" in replanned.result_str


# ----------------------------------------------------------------------------- an answer beside the line


async def test_an_answer_that_is_not_on_the_line_says_where_it_belongs_or_that_nothing_names_it(kit_db):
    world = await LessonWorld(kit_db).begin(WITH_CAN_DO)
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    kept = await world.wrote(turn.lesson("record", evidence=[verdict("G04"), verdict("Z99")]))
    assert "Not on this line: G04, Z99; the answer is kept" in kept.result_str
    assert "G04 is on u1:l2" in kept.result_str and "No line of the plan names Z99:" in kept.result_str
    assert "Not on this line" not in (await turn.lesson("record", evidence=[verdict("G01"), attempt("alone")])).result_str
    shut = await world.wrote(turn.once(op="lesson", action="close", line_ran="cut_short", stopped="outside", homework="Toy task",
                                       evidence=[verdict("Z98")]))
    assert "Not on this line: Z98" in shut.result_str
    opened = await turn.lesson("open", line="u1:l2", evidence=[verdict("G02")])
    assert "Not on this line: G02" in opened.result_str
    assert "still to come: G05 →" in (await world.turn()).note      # G04, written in this turn, counts here as was said


async def test_an_id_in_another_case_is_the_plans_own(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("g01"), verdict(" G02 "), verdict("G03")]))
    await world.call_in()
    done = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert "closed: done" in done.result_str
    assert [(e["fields"]["item"], e["about"]) for e in world.evidence()] == [(i, [i]) for i in ("G01", "G02", "G03")]


async def test_a_spoken_evening_is_never_asked_to_record_what_it_was_told_is_not_stored(world):
    turn = await world.turn(spoken=True)
    shut = await turn.tool(records=[{"op": "lesson", "action": "open", "evidence": [verdict("G01")]},
                                    {"op": "lesson", "action": "close", "line_ran": "yes"}])
    assert "Do not ask for it again" in shut.result_str and "closed: partial" in shut.result_str
    assert "record it" not in shut.result_str and "there is nothing to send again" in shut.result_str


async def test_a_line_done_and_then_said_to_be_cut_short_is_taken_up_by_its_name(world):
    turn = await world.turn()
    await _finish(world, turn, "G01", "G02", "G03")
    cut = await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert "judged again: partial" in cut.result_str
    assert "to take u1:l1 next, open that lesson with its line" in cut.result_str and world.next_line() == "u1:l2"
    named = await world.wrote(turn.lesson("close", next_line="u1:l3"))
    assert "still u1:l2" in named.result_str and "to take u1:l3 next" in named.result_str
    assert not (await turn.lesson("open", line="u1:l1")).failed


# ----------------------------------------------------------------------------- an answer goes to the line that names it


async def _answered(world, *ids):
    """The answers of one turn, written with the coaching tool."""
    turn = await world.turn()
    await world.wrote(turn.coaching("sitting", *(
        item("observe", kind="learning:verdict", quote="Línea uno", about=[i], why="answered",
             fields={"item": i, "skill": "writing", "verdict": "right"}) for i in ids)))


def _taught(world):
    return [(s["line"]["line"], outcome(s), s["record"].get("items")) for s in world.lessons()]


BOTH_TAUGHT = [("u1:l1", "done", ["G01", "G02", "G03"]), ("u1:l2", "done", ["G04", "G05"])]


@pytest.mark.parametrize("opened", [True, False])
@pytest.mark.parametrize("later", [True, False])
async def test_an_evening_that_went_on_to_a_second_line_keeps_the_answers_of_both(world, opened, later):
    """The first line opened or not, the second only told of: at the end of the evening, or the next day."""
    if opened:
        await world.wrote((await world.turn()).lesson("open"))
    await _answered(world, "G01", "G02", "G03")
    await _answered(world, "G04", "G05")
    day = {"day": "2027-03-08"} if later else {}
    if later:
        world.night()
    for line in ("u1:l1", "u1:l2"):
        said = await world.wrote((await world.turn()).lesson("report", line=line, line_ran="yes", **day))
        ended = "judged again" if later and opened and line == "u1:l1" else "closed"       # its day had closed that one
        assert f"The lesson on {line} of 2027-03-08 is {ended}: {HELD}" in said.result_str
    await world.call_in(0)
    await world.call_in(1)
    assert _taught(world) == BOTH_TAUGHT and world.next_line() == "u1:l3"


async def test_a_sheet_that_closes_the_first_line_leaves_the_second_its_answers(world):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await _answered(world, "G01", "G02", "G03")
    await _answered(world, "G04", "G05")
    await world.wrote((await world.turn()).tool(**SHEET))
    assert _taught(world) == [("u1:l1", "partial", ["G01", "G02", "G03"])]
    for line in ("u1:l1", "u1:l2"):
        await world.wrote((await world.turn()).lesson("report", line=line, line_ran="yes"))
    await world.call_in(0)
    await world.call_in(1)
    assert _taught(world) == BOTH_TAUGHT


async def test_a_line_without_items_leaves_an_answer_to_the_line_that_names_it_and_keeps_the_rest(world):
    free = {"kind": "sample", "fields": {"skill": "writing", "help": "alone"}}
    await world.wrote((await world.turn()).lesson("open", line="u1:l3", evidence=[verdict("G04"), verdict("G05"), free]))
    await world.wrote((await world.turn()).lesson("close", line_ran="yes"))
    await world.wrote((await world.turn()).lesson("report", line="u1:l2", line_ran="yes"))
    await world.call_in(0)
    await world.call_in(1)
    assert _taught(world) == [("u1:l3", "done", None), ("u1:l2", "done", ["G04", "G05"])]
    await world.plan(({"what": "Toy line one"}, {"what": "Toy line two"}), "u2")
    for line in ("u2:l1", "u2:l2"):
        turn = await world.turn()
        await world.wrote(turn.lesson("open", line=line, evidence=[free] if line == "u2:l1" else []))
        await world.wrote((await world.turn()).lesson("close", line_ran="yes"))
        await world.call_in()
    assert [o for _, o, _ in _taught(world)[2:]] == ["done", "partial"]         # a sample is the first one's alone


@pytest.mark.parametrize("action", ["record", "close"])
async def test_a_call_that_names_another_line_keeps_its_answer_for_that_line(world, action):
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G01")]))
    wrong = await (await world.turn()).lesson(action, line="u1:l2", line_ran="yes", evidence=[verdict("G04"), verdict("G05")])
    assert wrong.failed and "the call names u1:l2, and the lesson open today is on u1:l1" in wrong.result_str
    assert "What was written above stays written" in wrong.result_str
    assert len(world.evidence()) == 3 and [s["status"] for s in world.lessons()] == ["open"]
    await world.wrote((await world.turn()).lesson("close", line="u1:l1", line_ran="cut_short"))
    opened = await world.wrote((await world.turn()).lesson("open", line="u1:l2"))
    assert opened.result_str.endswith("The lesson on u1:l2 is open. Its parts: p1.")           # nothing is left to ask


async def test_a_record_says_it_counts_only_when_something_of_it_is_on_the_line(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    beside = await world.wrote(turn.lesson("record", evidence=[verdict("G04")]))
    assert "It counts for" not in beside.result_str and "The lesson on u1:l1 is open." in beside.result_str
    assert "G04 is on u1:l2: it counts there once" in beside.result_str
    both = await world.wrote(turn.lesson("record", evidence=[verdict("G05"), verdict("G01")]))
    assert "It counts for the lesson on u1:l1, which is open." in both.result_str
    homework = {"kind": "homework_done", "fields": {"outcome": "done"}}
    assert "It counts for" not in (await world.wrote(turn.lesson("record", evidence=[homework]))).result_str


async def test_a_courses_spoken_note_never_asks_for_the_answer_again_and_says_the_words_come_back(world):
    from src.domain.coaching_types.learning import learner_record_texts as record_texts
    note = (await world.turn(spoken=True)).note
    assert record_texts.SPOKEN_TURN_FACTS + texts.SPOKEN_LESSON_NOTE in note
    assert "ask the learner to type" not in note and "Words answered aloud stay due and come back by themselves." in note


async def test_homework_said_after_the_sheet_closed_the_lesson_joins_its_record(world):
    """Of a lesson from before calls were owed; one with a call: `test_the_goodbye_gives_the_task.py`."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    world.of_before()
    sent = await world.wrote(turn.tool(**SHEET))
    assert sent.result_str.endswith("The next line is u1:l2. If homework was set, send close with homework.")
    added = await world.wrote(turn.lesson("close", line_ran="yes", homework="Toy homework"))
    [lesson] = world.lessons()
    assert "judged again: done" in added.result_str and texts.SHEET_HOMEWORK not in added.result_str
    assert (lesson["closed_by"], outcome(lesson), lesson["record"]["homework"]) == ("sheet", "done", "Toy homework")
    assert (lesson["record"]["ran"], world.next_line()) == ("yes", "u1:l2")


async def test_a_plan_revised_in_the_evening_keeps_the_answers_for_the_line_that_names_them_now(world):
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G01")]))
    await _answered(world, "G04", "G05")
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short"))
    await world.plan(({"items": ["G04", "G05"]},))
    await world.wrote((await world.turn()).lesson("report", line="u1:l1", line_ran="cut_short"))     # the first plan's
    opened = await world.wrote((await world.turn()).lesson("open"))
    assert opened.result_str.endswith("The lesson on u1:l1 is open. Its parts: p1.") and world.lessons()[-1]["line"]["version"] == 2


async def test_the_close_says_what_the_next_line_is_about_whole_and_quoted(world):
    about = 'Toy  "line" two,\nand a long part of it ' + "word " * 40
    await world.plan(({"items": ["G01"], "what": "Toy line one"}, {"items": ["G04"], "what": about}, {"items": ["G05"]}))
    quoted = json.dumps(" ".join(about.split()), ensure_ascii=False)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.call_in()
    cut = await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert cut.result_str.endswith('The next line is still u1:l1. Its `what`: "Toy line one".')
    done = await world.wrote(turn.lesson("report", line_ran="yes", call_sheet=None))
    assert done.result_str.endswith(f"The next line is u1:l2. Its `what`: {quoted}.")
    await world.wrote(turn.lesson("open", evidence=[verdict("G04")]))
    await world.call_in()
    last = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert last.result_str.endswith("The next line is u1:l3.")          # a line without a `what`


async def test_a_meeting_of_the_intake_is_called_that_in_the_texts_and_trial_where_it_is_stored(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    turn = await world.turn()
    opened = await turn.lesson("open")
    assert "The meeting of the intake is open." in opened.result_str and world.lessons()[0]["line"] == "trial"
    recorded = await turn.lesson("record", evidence=[verdict("G01")])
    assert "the meeting of the intake" in recorded.result_str.casefold()
    assert "trial lesson" not in opened.result_str + recorded.result_str + turn.note


async def test_in_the_intake_a_phrase_or_its_sheet_opens_no_meeting_and_the_tutors_open_does(kit_db):
    world = await LessonWorld(kit_db).begin(lines=(), bound_for="intake")
    turn = await world.turn()
    kept = await world.phrase(turn, "Toy phrase one")
    assert not kept.failed and texts.phrase_alone(texts.REASON_IN_INTAKE) in kept.result_str
    sent = await turn.tool(**SHEET)
    assert len(sent.delivery_items) == 1 and texts.sheet_alone(texts.REASON_IN_INTAKE) in sent.result_str
    assert world.lessons() == []
    await world.wrote(turn.lesson("open"))
    during = await world.phrase(turn, "Toy phrase two")
    [meeting] = world.lessons()
    assert not during.failed and texts.REASON_IN_INTAKE not in during.result_str
    assert (meeting["line"], meeting["origin"], meeting["status"]) == ("trial", "intake", "open")
    assert meeting["record"]["words"] == ["W2"]
