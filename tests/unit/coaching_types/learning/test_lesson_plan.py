"""A lesson by the kernel's rule, plan, state and open points (COACHING_PLATFORM_RFC §5.3.2-§5.3.4, §5.5.5, §5.6.2): whole
evenings of a course through `learner_record` and the hooks composition joins (`lesson_world.py`). What each of the four
does in every case is the kernel's tests'; here is that Learning has them, by its own tool and in its own words."""
import pytest

from src.domain.answer_field import AnswerOutcome, FieldAnswer
from src.domain.code_signal import signal_value
from src.domain.coaching import summary_texts
from src.domain.coaching_hooks import RunEnd
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.lesson_texts import LESSON_PARAMS
from src.domain.coaching_types.learning.strands import TASK_CAP
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import ANY_PLAN, ANY_SHEET, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import evening
from tests.unit.coaching_types.learning.test_call_desk import ALL as CALL_ANSWERS
from tests.unit.coaching_types.learning.test_call_desk import review
from tests.unit.coaching_types.learning.test_learning_descriptor import LEARNING
from tests.unit.coaching_types.learning.test_lesson_desk import HELD, attempt, outcome

ONE = {"what": "Toy line one", "items": ["G01"], "can_dos": ["CD001"]}
TWO = {"what": "Toy line two", "items": ["G02"], "check_tasks": ["CHK01"]}
CUT = {"line_ran": "cut_short"}
_PACKS = next(b.named.open_points.rests_on for b in LEARNING.boxes if b.makes_sittings).packs
_SPANISH = next(p for p in _PACKS if p.code == "es")


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin([ONE, TWO])


def part(name, *ids):
    return {"name": name, "text": f"Toy sentence of {name}.", "ids": list(ids), "turns": 5}


def plan(*parts, why="Toy reason", **more):
    return {"why": why, "parts": list(parts), **more}


def parts_of(lesson):
    return [(p["id"], p["name"], tuple(p["ids"])) for p in lesson["plan"]["parts"]]


async def stands(turn, value):
    """The tutor's answer with how the lesson's parts stand."""
    await turn.start.finish(RunEnd(answers={"sitting_state": FieldAnswer(AnswerOutcome.GIVEN, value)}))


async def test_an_open_part_shows_what_its_task_asks_for_in_the_packs_words_and_once(kit_db):
    world = await LessonWorld(kit_db).begin(({"items": ["G01"], "can_dos": ["CD001"], "check_tasks": ["CHK01"]},))
    asked = {**{r.id: r.text for r in _SPANISH.can_dos}, **{r.id: r.text for r in _SPANISH.checks}}
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    turn = await world.turn()
    assert "WHAT THE TASKS" not in turn.note                                            # no lesson is open
    await world.wrote(turn.lesson("open", lesson_plan=plan(
        part("toy first", "G01"), part("toy task", "CD001", "CHK01"), part("toy again", "CD001"))))
    note = (await world.turn()).note
    assert f'  CD001 (p2): "{asked["CD001"]}"\n  CHK01 (p2): "{asked["CHK01"]}"' in note
    assert note.count(asked["CD001"]) == 1 and "G01 (p1)" not in note
    # A part that is finished asks for nothing more; the one after it that names the same task does.
    await stands(await world.turn(), "p1 in work; p2 finished alone; p3 not reached")
    note = (await world.turn()).note
    assert f'CD001 (p3): "{asked["CD001"]}"' in note and asked["CHK01"] not in note
    await stands(await world.turn(), "p1 in work; p2 finished alone; p3 finished with_help")
    assert "WHAT THE TASKS" not in (await world.turn()).note


def test_the_longest_task_of_a_pack_is_shown_whole():
    assert _SPANISH.can_dos and _SPANISH.checks
    for task in (r for pack in _PACKS for r in (*pack.can_dos, *pack.checks)):
        assert signal_value(task.text, TASK_CAP) == signal_value(task.text, 10 * TASK_CAP)


# ----------------------------------------------------------------------------- the close


async def test_a_line_cut_short_and_taken_again_next_is_left_once_its_missing_answer_comes_with_a_yes(world):
    """The tutor names the line itself as the next one, then the learner sends the answer that was missing: the line is
    done, and the next evening goes on from it."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    cut = await world.wrote(turn.lesson("close", next_line="u1:l1", **CUT))
    assert "closed: partial. Of its line, no answer yet: CD001. Its own call with Lelik is still to come" in cut.result_str
    assert "The next line is still u1:l1." in cut.result_str and world.next_line() == "u1:l1"
    await world.call_in()
    assert (outcome(world.lessons()[0]), world.next_line()) == ("partial", "u1:l1")
    turn = await world.turn()
    done = await world.wrote(turn.lesson("close", line_ran="yes", evidence=[attempt("with_help")]))
    [lesson] = world.lessons()
    assert "judged again: done" in done.result_str and outcome(lesson) == "done" and lesson["record"]["ran"] == "yes"
    assert world.next_line() == "u1:l2"
    world.night()
    turn = await world.turn()
    assert "next line of the unit plan in force: u1:l2" in turn.note
    await world.wrote(turn.lesson("open"))
    assert [s["line"]["line"] for s in world.lessons()] == ["u1:l1", "u1:l2"]


async def test_a_can_do_and_a_check_task_hold_their_line_as_an_item_does(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    lacks = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert "partial. The line was run, but no answer is on record for CD001." in lacks.result_str
    await world.wrote(turn.lesson("record", evidence=[attempt("not_done")]))        # tried and not managed answers it
    await world.call_in()
    assert (outcome(world.lessons()[0]), world.next_line()) == ("done", "u1:l2")
    await world.wrote(turn.lesson("open", evidence=[verdict("G02", quote="Línea dos")]))
    lacks = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert "no answer is on record for CHK01." in lacks.result_str and world.next_line() == "u1:l2"
    task = {"kind": "check_task", "fields": {"task": "CHK01", "skill": "reading", "score": 1}}
    await world.wrote(turn.lesson("record", evidence=[task]))
    await world.call_in()
    assert [outcome(s) for s in world.lessons()] == ["done", "done"]
    assert world.lessons()[1]["record"]["check_tasks"] == ["CHK01"]


async def test_a_line_with_a_thing_nobody_reached_is_left_by_naming_the_line_that_follows(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    left = await world.wrote(turn.lesson("close", line_ran="yes", next_line="u1:l2"))
    assert "partial" in left.result_str and "no answer is on record for CD001" in left.result_str
    assert world.next_line() == "u1:l2" and "The next line is u1:l2." in left.result_str


async def test_a_check_task_written_by_the_checks_own_step_that_day_answers_its_line(world):
    task = item("observe", kind="learning:check_task", about=["CHK01"], why="Toy reason",
                fields={"task": "CHK01", "skill": "reading", "score": 1})
    await world.wrote((await world.turn()).coaching("learning:skill_check", task))
    turn = await world.turn()
    await world.wrote(turn.lesson("open", line="u1:l2", evidence=[verdict("G02")]))
    done = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert f"closed: {HELD}" in done.result_str and world.lessons()[0]["record"]["check_tasks"] == ["CHK01"]
    await world.call_in()
    assert outcome(world.lessons()[0]) == "done"


async def test_an_evening_counts_for_its_line_after_the_plan_is_revised(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[attempt("alone")]))
    await world.wrote(turn.lesson("close", **CUT))
    world.night()
    await world.plan([ONE, {"what": "Toy line three", "items": ["G05"]}])
    turn = await world.turn()
    assert "still to come: G01" in turn.note and "begun on 1 day: Mon 2027-03-08" in turn.note
    done = await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    done = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert f"closed: {HELD}" in done.result_str
    await world.call_in()
    assert outcome(world.lessons()[1]) == "done" and world.next_line() == "u1:l2"
    assert world.lessons()[1]["record"]["items"] == ["G01"] and world.lessons()[1]["record"]["can_dos"] == []


async def test_answers_of_two_refused_openings_are_shown_and_count_whenever_the_lesson_is_written(world):
    """The first evening on the line: both openings are refused for their plan, and nobody opens the lesson."""
    turn = await world.turn()
    assert (await turn.lesson("open", lesson_plan=None, evidence=[verdict("G01")])).failed
    assert (await turn.lesson("open", lesson_plan={}, evidence=[attempt("alone")])).failed
    assert world.lessons() == [] and len(world.evidence()) == 2
    note = (await world.turn()).note
    assert f"{summary_texts.ANSWERED_LOOSE}: G01, CD001" in note and "in no sitting" not in note
    world.night()
    turn = await world.turn()
    assert f"{summary_texts.ANSWERED_ELSEWHERE}: G01, CD001" in turn.note
    assert "\n  " + summary_texts.answered_left_behind(["G01, CD001 on Mon 2027-03-08"]) in turn.note
    told = await world.wrote(turn.lesson("report", day="2027-03-08", line="u1:l1", line_ran="yes", why="Toy reason"))
    assert f"of 2027-03-08 is closed: {HELD}" in told.result_str
    await world.call_in()
    assert outcome(world.lessons()[0]) == "done" and world.next_line() == "u1:l2"
    assert "in no sitting" not in (await world.turn()).note


async def test_a_check_task_answered_on_another_day_outside_a_lesson_is_shown_and_not_lost(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", next_line="u1:l2", **CUT))
    task = item("observe", kind="learning:check_task", about=["CHK01"], why="Toy reason",
                fields={"task": "CHK01", "skill": "reading", "score": 1})
    await world.wrote((await world.turn()).coaching("learning:skill_check", task))
    world.night()
    note = (await world.turn()).note
    assert f"{summary_texts.ANSWERED_ELSEWHERE}: CHK01 · still to come: G02" in note
    assert summary_texts.answered_left_behind(["CHK01 on Mon 2027-03-08"]) in note


async def test_a_line_closed_with_an_answer_missing_says_the_way_on_without_it(world):
    says = LESSON_PARAMS["next_line"]
    assert "also, with the line that follows, to go on although this line still lacks an answer" in says
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    stays = await world.wrote(turn.lesson("close", line_ran="yes"))
    assert "until it has its answer or a close names another line in next_line" in stays.result_str
    assert world.next_line() == "u1:l1"
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", **CUT, next_line="u1:l2"))
    assert (outcome(world.lessons()[1]), world.next_line()) == ("partial", "u1:l2")


@pytest.mark.parametrize("given, kept, shown", [
    ({"stopped": "stuck", "stopped_words": "toy form"}, ("stuck", "toy form"), "stopped stuck"),
    ({"stopped_words": "toy guests"}, (None, "toy guests"), "toy guests"),
])
async def test_a_lesson_that_ended_short_keeps_why(world, given, kept, shown):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", **CUT, **given))
    record = world.lessons()[0]["record"]
    assert (record.get("stopped"), record.get("stopped_words")) == kept
    world.night()
    turn = await world.turn()
    assert shown in turn.note
    await world.wrote(turn.lesson("open", evidence=[attempt("alone")]))
    await world.wrote(turn.lesson("close", line_ran="yes", **given))                # a line that is done did not end short
    assert not world.lessons()[1]["record"].get("stopped") and not world.lessons()[1]["record"].get("stopped_words")


# ----------------------------------------------------------------------------- the plan


async def test_a_lesson_opens_with_its_plan_and_every_later_turn_shows_it(world):
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one", origin=None))
    await world.wrote(turn.lesson("close", **CUT))
    world.night()
    turn = await world.turn()
    # beside what the plan's lines name: the learner's word, and items that only the pack knows
    opened = await world.wrote(turn.lesson("open", lesson_plan=plan(
        part("toy warm up", "w1"), part("toy form", "G01", "g05"), part("toy task", "CD001"), leave_out_first="p2")))
    assert opened.result_str == "Tool note: The lesson on u1:l1 is open. Its parts: p1, p2, p3."
    lesson = world.lessons()[1]
    assert parts_of(lesson) == [("p1", "toy warm up", ("W1",)), ("p2", "toy form", ("G01", "G05")), ("p3", "toy task", ("CD001",))]
    note = (await world.turn()).note
    assert "THE PLAN OF THIS LESSON, u1:l1," in note and "p2 toy form: \"Toy sentence of toy form.\" · G01, G05" in note
    assert "`sitting_state` in your answer: p1 to p3" in note
    assert 'WORDS → client/words.md · in its plan: W1 "Toy phrase one", no answer today' in note
    assert "still to come: G01, CD001, G05" in note and "W1" not in note.split("still to come: ")[1].split("\n")[0]


@pytest.mark.parametrize("sent, says", [
    ({"lesson_plan": None}, "the lesson has no plan yet"), ({"lesson_plan": {}}, "the lesson has no plan yet"),
    ({"lesson_plan": {"why": "Toy reason", "parts": []}}, "the lesson has no plan yet"),
    ({"lesson_plan": "Toy plan"}, "the lesson has no plan yet"),
])
async def test_no_lesson_opens_without_a_plan_and_the_refusal_names_the_parameter_and_keeps_the_answers(world, sent, says):
    turn = await world.turn()
    refused = await turn.lesson("open", evidence=[verdict("G01")], **sent)
    assert refused.failed and world.lessons() == [] and len(world.evidence()) == 1
    assert says in refused.result_str and "lesson_plan" in refused.result_str
    assert "do not ask the learner again" in refused.result_str


async def test_an_opening_refused_for_its_plan_costs_neither_the_answer_nor_a_phrase_of_the_same_reply(world):
    """The phrase opens the lesson the refused call did not, and that lesson has the answer sent with it."""
    turn = await world.turn()
    both = await turn.tool(records=[
        {"op": "lesson", "action": "open", "lesson_plan": None, "evidence": [verdict("G01")]},
        {"kind": "word", "op": "add", "word": "Toy phrase one", "block": "B1"}])
    assert both.failed and "1 written, 1 refused" in both.result_str
    said = await world.wrote((await world.turn()).lesson("close", line_ran="yes", evidence=[attempt("not_done")]))
    assert f"closed: {HELD}" in said.result_str
    await world.call_in()
    [lesson] = world.lessons()
    assert (lesson["origin"], outcome(lesson), lesson["record"]["words"]) == ("fallback", "done", ["W1"])
    assert (lesson["record"]["items"], lesson["record"]["can_dos"]) == (["G01"], ["CD001"])


async def test_an_id_nothing_knows_is_refused_with_the_closest_ones(world):
    refused = await (await world.turn()).lesson("open", lesson_plan=plan(part("toy form", "G0X", "W7")))
    assert refused.failed and "no record knows G0X (part 1), W7 (part 1)" in refused.result_str and "G01" in refused.result_str


async def test_a_plan_is_changed_by_a_later_call_with_an_answer_or_alone_and_an_opening_changes_none(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy form", "G01"), part("toy task", "CD001"))))
    again = await world.wrote((await world.turn()).lesson("open", lesson_plan=plan(part("toy other"))))
    assert again.result_str == "Tool note: The lesson on u1:l1 is open already." + texts.PLAN_STAYS
    turn = await world.turn()
    both = await world.wrote(turn.lesson("record", evidence=[verdict("G01")],
                                         lesson_plan={"why": "Toy change", "leave_out": ["p2"], "parts": [part("toy game")]}))
    assert "It counts for the lesson on u1:l1, which is open. The lesson's plan is changed; its parts: p1, p3." in both.result_str
    [change] = world.lessons()[0]["plan"]["changes"]
    assert (change["why"], change["left_out"], [p["name"] for p in change["added"]]) == ("Toy change", ["p2"], ["toy game"])
    turn = await world.turn()
    alone = await world.wrote(turn.lesson("record", lesson_plan={"why": "Toy again", "leave_out": ["p3"]}))
    assert alone.result_str == "Tool note: The lesson's plan is changed; its parts: p1."
    wrong = await turn.lesson("record", evidence=[attempt("alone")], lesson_plan={"why": "Toy", "leave_out": ["p9"]})
    assert wrong.failed and "The lesson's plan was not changed" in wrong.result_str and len(world.evidence()) == 2


async def test_a_change_may_add_the_learners_word_and_what_only_the_pack_knows_and_an_answer_to_it_is_not_beside_the_line(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    unplanned = await world.wrote(turn.lesson("record", evidence=[verdict("G07")]))
    assert "Not on this line: G07" in unplanned.result_str
    await world.wrote(turn.lesson("record", lesson_plan={"why": "Toy change", "parts": [part("toy form", "G05", "W1")]}))
    [change] = world.lessons()[0]["plan"]["changes"]
    assert [p["ids"] for p in change["added"]] == [["G05", "W1"]]
    planned = await world.wrote((await world.turn()).lesson("record", evidence=[verdict("G05", quote="Línea dos")]))
    assert "Not on this line" not in planned.result_str


async def test_a_close_takes_a_change_of_the_plan_first_and_closes_whatever_became_of_it(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy form", "G01"), part("toy task", "CD001"))))
    done = await world.wrote(turn.lesson("close", lesson_plan={"why": "Toy", "leave_out": ["p9"]}, **CUT))
    assert "is closed:" in done.result_str and "The lesson's plan was not changed" in done.result_str
    late = await turn.lesson("record", lesson_plan=ANY_PLAN)
    assert late.failed and texts.PLAN_NEEDS_OPEN.strip() in late.result_str


async def test_a_close_refused_after_its_change_of_the_plan_says_both(world, monkeypatch):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy form", "G01"), part("toy task", "CD001"))))
    less = {"why": "Toy change", "leave_out": ["p2"]}
    refused = await turn.lesson("close", evidence=[verdict("G01")], lesson_plan=less, line_ran="yes", next_line="u1:l9")
    assert refused.failed and outcome(world.lessons()[0]) is None and world.lessons()[0]["plan"]["changes"]
    assert "The lesson's plan is changed; its parts: p1. The rest of the call was not done: " in refused.result_str
    assert "next_line names a line of the unit plan: u1:l1, u1:l2" in refused.result_str and "send the rest without lesson_plan" in refused.result_str
    assert "was not changed" not in refused.result_str and "do not ask the learner again" in refused.result_str

    async def broken(*args, **kwargs):
        raise RuntimeError("toy store")

    monkeypatch.setattr(world.kernel.sittings, "close", broken)
    failed = await turn.lesson("close", lesson_plan={"why": "Toy more", "parts": [part("toy game")]}, line_ran="yes")
    assert "its parts: p1, p3. The rest of the call was not done: " + texts.REASON_STORE in failed.result_str
    neither = await turn.lesson("close", lesson_plan={"why": "Toy", "leave_out": ["p9"]}, line_ran="yes")
    assert "The lesson's plan was not changed: " in neither.result_str
    assert "The lesson's record was not changed: " in neither.result_str


async def test_a_close_refused_with_its_change_of_the_plan_refused_too_says_nothing_was_kept(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    refused = await turn.lesson("close", lesson_plan={"why": "Toy", "leave_out": ["p9"]}, line_ran="yes", next_line="u1:l9")
    assert "The lesson's plan was not changed: " in refused.result_str
    assert "The lesson's record was not changed: next_line names a line" in refused.result_str
    assert "is kept" not in refused.result_str and outcome(world.lessons()[0]) is None


async def test_what_only_the_plan_works_on_is_not_offered_by_a_report_of_the_lessons_line(world):
    await (await world.turn()).lesson("open", lesson_plan={}, evidence=[verdict("G01"), verdict("G02")])
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy form", "G01", "G02"))))
    note = (await world.turn()).note
    assert summary_texts.answered_left_behind(["G01 on Mon 2027-03-08"]) in note        # G02 is another line's


async def test_a_plan_may_name_a_spelling_rule_of_the_pack(world):
    await world.wrote((await world.turn()).lesson("open", lesson_plan=plan(part("toy form", "or17"))))
    assert parts_of(world.lessons()[0]) == [("p1", "toy form", ("OR17",))]


async def test_an_error_may_name_the_typical_mistake_it_is_a_case_of_and_no_other(world):
    def slip(**fields):
        return {"kind": "error", "quote": "Línea uno", "fields": {"item": "G01", "skill": "writing", **fields}}

    turn = await world.turn()
    kept = await turn.lesson("open", evidence=[slip(mistake="XL001"), slip(mistake="XL0011")])
    assert "takes one of XL001, " in kept.result_str and "got XL0011" in kept.result_str
    [error] = world.evidence()
    assert error["fields"] == {"item": "G01", "skill": "writing", "mistake": "XL001"}


async def test_a_typical_mistake_named_without_its_item_leaves_the_items_answer_and_with_it_counts_as_a_miss(world):
    turn = await world.turn()
    slip = {"kind": "error", "quote": "Línea uno"}
    await turn.lesson("open", lesson_plan=plan(part("toy form", "G01")), evidence=[verdict("G01")])
    await turn.lesson("record", evidence=[{**slip, "fields": {"skill": "writing", "mistake": "XL001"}}])
    assert "right today: G01" in (await world.turn()).note
    turn = await world.turn()
    await turn.lesson("record", evidence=[{**slip, "fields": {"skill": "writing", "mistake": "XL001", "item": "G01"}}])
    assert "right today: G01" not in (await world.turn()).note


async def test_a_lesson_code_opened_says_under_every_message_that_it_has_no_plan_until_it_has_one(world):
    await world.wrote(world.phrase(await world.turn(), "Toy phrase one"))
    says = summary_texts.sitting_unplanned("lesson", "u1:l1")
    assert says in (await world.turn()).note and says in (await world.turn()).note
    await world.wrote((await world.turn()).lesson("record", lesson_plan=ANY_PLAN))
    assert "HAS NO PLAN" not in (await world.turn()).note


async def test_a_lesson_code_opened_has_no_plan_until_the_tutor_gives_it_one(world):
    turn = await world.turn()
    phrase = await world.wrote(world.phrase(turn, "Toy phrase one"))
    [lesson] = world.lessons()
    assert "code opened one on u1:l1" in phrase.result_str and texts.NO_PLAN_YET in phrase.result_str
    assert (lesson["origin"], lesson.get("plan")) == ("fallback", None)
    asked = await world.wrote((await world.turn()).lesson("open", lesson_plan=None))
    assert "is open already." + texts.NO_PLAN_YET in asked.result_str
    given = await world.wrote((await world.turn()).lesson("open", lesson_plan=plan(part("toy form", "G01", "W1"))))
    assert given.result_str == ("Tool note: The lesson on u1:l1 is open already. The lesson has its plan now; its parts: p1."
                                + texts.NO_SHEET_YET)
    assert parts_of(world.lessons()[0]) == [("p1", "toy form", ("G01", "W1"))] and len(world.lessons()) == 1


async def test_a_call_changes_no_plan_and_a_lesson_told_of_later_has_none_and_both_say_a_plan_sent_was_not_kept(world):
    turn = await review(world, opened=await evening(world))
    held = parts_of(world.lessons()[0])
    said = await turn.lesson("close", line_ran="yes", evidence=CALL_ANSWERS[:1], lesson_plan=plan(part("toy other", "G01")))
    assert not said.failed and call_texts.CALL_KEEPS_NO_PLAN.strip() in said.result_str
    world.night(2)
    told = await world.wrote((await world.turn()).lesson("report", day="2027-03-09", line="u1:l1", lesson_plan=ANY_PLAN, **CUT))
    assert texts.PLAN_NEEDS_OPEN.strip() in told.result_str
    called, late = world.lessons()
    assert (called["record"]["call"], parts_of(called)) == ("in", held) and (late["origin"], late.get("plan")) == ("chat", None)


# ----------------------------------------------------------------------------- how it stands, and what it left


async def test_the_parts_marks_and_the_answers_help_are_two_things(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy form", "G01"), part("toy task", "CD001")),
                                  evidence=[attempt("with_help")]))
    await stands(turn, "p1 in work; p2 finished alone")
    note = (await world.turn()).note
    assert "WHERE THIS LESSON STANDS" in note and "in work: p1 toy form" in note
    assert "finished: p2 toy task, alone" in note
    [answer] = world.evidence()
    assert answer["fields"]["help"] == "with_help"                                  # the evidence keeps its own value


async def test_what_a_lesson_left_is_an_open_point_and_the_next_line_that_needs_it_comes_first(kit_db):
    """CD001 rests on G28 by the pack; a revision takes G28 out of the lines, and CD001 is still ahead."""
    world = await LessonWorld(kit_db).begin([{"what": "Toy forms", "items": ["G28", "G05"]}, {"what": "Toy task", "can_dos": ["CD001"]}])
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy form", "G28"), part("toy other", "G05")),
                                  evidence=[verdict("G28", "wrong")]))
    await stands(turn, "p1 in work; p2 not reached")
    await world.wrote((await world.turn()).lesson("close", **CUT))
    world.night()
    await world.plan([{"what": "Toy task", "can_dos": ["CD001"]}])
    note = (await world.turn()).note
    strand = note[note.index("OPEN POINTS"):].split("\n")
    assert "this unit 2" in strand[0]
    assert "G28: tried without success" in strand[1] and "needed by u1:l1" in strand[1]
    assert "G05: never taught" in strand[2] and "needed" not in strand[2]
    await world.wrote((await world.turn()).coaching("unit_plan", item(
        "add", attribute="let_go", value="G05", why="Toy reason")))
    assert "G05: " not in (await world.turn()).note


async def test_what_a_can_do_ahead_uses_by_the_pack_is_not_let_go(kit_db):
    """Only the pack says that CD001 rests on G28: no line ahead names G28."""
    world = await LessonWorld(kit_db).begin([{"what": "Toy forms", "items": ["G28", "G05"]}, {"what": "Toy task", "can_dos": ["CD001"]}])
    turn = await world.turn()
    await world.wrote(turn.coaching("start", item("set", attribute="learning:language", fields={"value": "es"})))
    await world.wrote(turn.lesson("open"))
    await world.wrote(turn.lesson("close", next_line="u1:l2", **CUT))
    needed, free = [await (await world.turn()).coaching("unit_plan", item(
        "add", attribute="let_go", value=thing, why="Toy reason")) for thing in ("G28", "G05")]
    assert needed.failed and "G28 is still needed: what line u1:l2" in needed.result_str and not free.failed


async def test_a_form_with_a_check_day_ahead_is_no_open_point(kit_db):
    world = await LessonWorld(kit_db).begin([{"what": "Toy forms", "items": ["G01", "G02"]}, {"what": "Toy other", "items": ["G05"]}])
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01", "wrong"), verdict("G02", "wrong", quote="Línea dos")]))
    await world.wrote(turn.coaching("sitting", item("set", attribute="learning:item_label", key="G01:writing", fields={
        "value": "shaky", "next_check": "2027-03-20"})))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    await world.call_in()
    note = (await world.turn()).note
    assert "G02: tried without success" in note and "G01: " not in note.split("OPEN POINTS")[1].split("WORDS")[0]


# ----------------------------------------------------------------------------- how much a lesson holds


async def test_a_course_adds_as_many_phrases_in_a_day_as_its_lesson_plans(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    for n in range(1, 6):
        await world.wrote(world.phrase(turn, f"Toy phrase {n}"))
    assert world.lessons()[0]["record"]["words"] == [f"W{n}" for n in range(1, 6)]


async def test_the_learners_words_are_read_for_a_plan_and_a_sheet_and_only_when_one_was_sent(world, monkeypatch):
    read = []
    kept = world.words.word_ids

    async def counted(*args):
        read.append(args)
        return await kept(*args)

    monkeypatch.setattr(world.words, "word_ids", counted)
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    assert len(read) == 1                       # both came with it
    await world.wrote((await world.turn()).lesson("record", evidence=[verdict("G01")]))
    assert len(read) == 1
    await world.wrote((await world.turn()).lesson("record", call_sheet=ANY_SHEET))
    assert len(read) == 2
    await world.wrote((await world.turn()).once(op="lesson", action="close", stopped="outside", homework="Toy task", **CUT))
    assert len(read) == 4                       # what the parts worked on, and the sheet written anew


# ----------------------------------------------------------------------------- the turns


TURNED = plan({**part("toy first", "G01"), "turns": 2}, {**part("toy task", "CD001"), "turns": 3})


async def test_each_message_after_the_opening_is_a_turn_of_the_part_in_work_or_of_the_next_open_one(world):
    await world.wrote((await world.turn()).lesson("open", lesson_plan=TURNED))
    turn = await world.turn()
    assert "p1 2/0 · p2 3/0 · the whole lesson 5 planned, this is message 1 · turns left with this one: 5;" in turn.note
    await stands(turn, "p1 in work; p2 not reached")
    await world.turn()
    note = (await world.turn()).note
    assert "p1 2/2 · p2 3/0 · the whole lesson 5 planned, this is message 3" in note and note.count("TURNS ·") == 1
    assert world.lessons()[0]["message_parts"] == ["p1", "p1", "p1"]            # the first before any state was said
    await stands(await world.turn(), "p1 finished alone; p2 not reached")
    assert "p1 2/4 · p2 3/0 · the whole lesson 5 planned, this is message 5" in (await world.turn()).note
    assert world.lessons()[0]["message_parts"][-1] == "p2"


async def test_a_lesson_opened_before_turns_were_counted_goes_on_and_is_closed(world):
    await world.wrote((await world.turn()).lesson("open", lesson_plan=TURNED))
    [(key, stored)] = world.kit.raw("coaching_sittings").items()
    del stored["message_parts"]                                 # as the version before wrote it
    stored["plan"] = {**stored["plan"], "parts": [{k: v for k, v in p.items() if k != "turns"} for p in stored["plan"]["parts"]]}
    turn = await world.turn()
    assert "THE PLAN OF THIS LESSON" in turn.note and "TURNS ·" not in turn.note
    await stands(turn, "p1 in work; p2 not reached")
    turn = await world.turn()
    await world.wrote(turn.lesson("record", lesson_plan=plan({"name": "toy more", "text": "Toy sentence."})))     # a change owes no number
    assert "TURNS ·" not in (await world.turn()).note
    await world.wrote((await world.turn()).lesson("close", evidence=[verdict("G01")], **CUT, stopped="outside",
                                                  homework_message="Toy task."))
    assert world.lessons()[0]["status"] == "closed" and world.lessons()[0]["messages"] == 5
