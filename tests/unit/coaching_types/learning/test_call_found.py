"""What the last reviewed call leaves for the next lesson (COACHING_PLATFORM_RFC §5.6.2; `call_found.py`): a review writes
through its own run's tools, and the learner's next turns show it, over the real hooks, kernel, words ledger and store kit
(`lesson_world.py`). Every line of a call is a marker."""
import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import learning_lessons, learning_run_hooks
from src.domain.coaching_hooks import joined_run_hooks
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning.call_found import CALL_FOUND
from src.domain.coaching_types.learning.kept_call import SHEET_OPENED, TASK_FIELD, CallTask, opened_record
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from src.domain.coaching_types.learning.vocabulary import CALL_RESULT, CALL_TASK
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import sheet_of_last
from tests.unit.coaching_types.learning.test_call_desk import line, said, sample
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

SAID = "Line marker one\nLine marker number two\nLine marker one"
TITLE = "THE LAST CALL REVIEWED"
EVIDENCE = "client/evidence/2027-03.md"
PAUSE = {"start": DAY.isoformat(), "span_kind": "pause", "break_kind": "ordinary", "practice": "a_little", "contact": "unsaid",
         "resumes_on": (DAY + timedelta(days=5)).isoformat()}


@pytest.fixture
async def world(kit_db):
    """A course with three phrases, W1 to W3, added on its first day."""
    held = await LessonWorld(kit_db).begin()
    turn = await held.turn()
    for text in ("Toy phrase one", "Toy phrase two", "Toy phrase three"):
        await held.wrote(turn.tool(kind="word", op="add", word=text, block="B1"))
    return held


async def review(world, *, name=None, task="u1:l1", day=None, said_=SAID, opened=None):
    """The run that reviews one call of `day`; `name`: another call of it. `opened`: the sheet it opened with; without it the
    file is one from before there were sheets, with a line's `task`, or has none."""
    day = day or world.today()
    path = f"projects/{SLUG}/calls/{name or f'call-{day}-1930-0a1b2c3d'}.md"
    held = await TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock).held(
        USER, SLUG, path, day)
    about = ({SHEET_OPENED: opened_record(opened)} if opened else
             {TASK_FIELD: CallTask("Toy task", line(world, task)).to_record()} if task else {})
    about["recorded"] = [piece.to_record() for piece in held]
    return await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: f"call:{path}", RECORD_DAY_KEY: day.isoformat(),
        RUN_FILE_KEY: RunFile(path, said_, about, day).to_context()})


def error(item_id="G29", mistake="XL016", quote="marker number two"):
    return {"kind": "error", "quote": quote, "fields": {"item": item_id, "mistake": mistake, "skill": "speaking"}}


async def result(world, turn, word_id, how):
    await world.wrote(turn.tool(kind="word", op="update", id=word_id, result=how))


async def shown(world):
    """The section of the learner's next turn, or ""."""
    return next((block for block in (await world.turn()).note.split("\n") if block.startswith(TITLE)), "")


async def lesson(world, **close):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="cut_short", **close))


async def test_the_mistake_the_phrase_missed_and_the_task_reach_the_turns_before_the_next_lesson(world):
    """The day's lesson is closed before the call, as on an evening of both."""
    await lesson(world)
    run = await review(world)
    await result(world, run, "W1", "pass")
    await result(world, run, "W2", "fail")
    done = await run.lesson("close", line_ran="yes", evidence=[error(), said("G02"), sample()])
    assert not done.failed
    world.night(4)
    expected = (f'{TITLE}, Mon 2027-03-08, not taken up by a lesson yet · its task was held to its end · went wrong → {EVIDENCE}: '
                'G29 (XL016) "marker number two" · phrases missed that day, in the call or outside it, and not answered since: W2 "Toy phrase two"')
    first = await world.turn()
    assert first.note.count(TITLE) == 1 and expected in first.note
    await world.wrote(first.lesson("open"))                         # the turn that plans the lesson had it
    assert await shown(world) == ""
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short"))
    assert await shown(world) == ""


@pytest.mark.parametrize("sheet, ran, outcome, says", [
    (True, "yes", "done", "it was the call of the lesson of 2027-03-08: what it was for came up, and the lesson's call is in"),
    (True, "cut_short", "partly",
     "it was the call of the lesson of 2027-03-08: what it was for never came up, and the lesson still owes a call"),
    (False, "yes", "done", "its task was held to its end"), (False, "cut_short", "partly", "its task was broken off")])
async def test_how_the_task_went_is_kept_whatever_lesson_the_day_had(world, sheet, ran, outcome, says):
    """Without a sheet: a call from before there were any, which changes no lesson."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    before = world.lessons()
    answer = await (await review(world, opened=sheet_of_last(world) if sheet else None)).lesson("close", line_ran=ran)
    assert not answer.failed and (call_texts.CALL_RECORDED_ALONE in answer.result_str) is not sheet
    [task] = world.evidence()[3:]
    assert (task["evidence_kind"], task["fields"], task["answer_text"]) == (CALL_TASK, {"outcome": outcome}, "Line marker number two")
    assert f"not taken up by a lesson yet · {says}" in await shown(world)
    assert world.lessons()[-1]["record"]["call"] == ("in" if sheet and ran == "yes" else "owed")
    assert sheet or world.lessons() == before
    assert world.next_line() == ("u1:l2" if sheet and ran == "yes" else "u1:l1")


async def test_a_lesson_open_while_the_call_was_reviewed_has_not_taken_it_up_and_shows_it(world):
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G01")]))
    fed = await (await review(world, opened=sheet_of_last(world))).lesson("close", line_ran="yes", evidence=[error()])
    assert call_texts.CALL_LESSON_OPEN in fed.result_str
    assert "THIS SITTING" in (await world.turn()).note and "G29 (XL016)" in await shown(world)
    await world.wrote((await world.turn()).lesson("close", line_ran="yes"))
    world.night()
    assert "what it was for came up, and the lesson's call is in" in await shown(world) and "G29 (XL016)" in await shown(world)


async def test_what_is_no_lesson_after_the_call_does_not_take_it_up(world):
    """A lesson a call once left itself, one told of later that was held before it, and one code opened for a phrase."""
    world.night(2)
    run = await review(world)
    await world.wrote(run.lesson("close", line_ran="yes", evidence=[error()]))
    await world.wrote((await world.turn()).lesson("report", day=str(DAY + timedelta(days=1)), line="u1:l1", line_ran="cut_short",
                                                  evidence=[verdict("G01")]))
    assert "G29 (XL016)" in await shown(world)
    await lesson(world)
    assert await shown(world) == ""                                 # a lesson of the chat does take it up
    world.kit.raw("coaching_sittings")[world.lessons()[-1]["id"]]["origin"] = "learning:sent_call"      # and an old call's does not
    assert "G29 (XL016)" in await shown(world)
    world.night()
    await world.wrote(world.phrase(await world.turn(), "Toy phrase four"))
    assert [(found["performed_on"], found["origin"]) for found in world.lessons()] == [
        ("2027-03-08", "fallback"), ("2027-03-09", "chat"), ("2027-03-10", "learning:sent_call"), ("2027-03-11", "fallback")]
    assert "G29 (XL016)" in await shown(world)


async def test_the_next_call_takes_the_place_of_the_one_before(world):
    await world.wrote((await review(world)).lesson("close", line_ran="cut_short", evidence=[error()]))
    world.night()
    await world.wrote((await review(world, task=None)).lesson("record", evidence=[error("G30", "XL002"), sample()]))
    found = await shown(world)
    assert "Tue 2027-03-09" in found and "G30 (XL002)" in found and "G29" not in found and "task" not in found
    world.night()
    await world.wrote((await review(world, task=None)).lesson("record", evidence=[said("G01"), sample()]))
    assert await shown(world) == ""                                 # it left nothing to take up


async def test_a_phrase_answered_since_is_not_missed_any_more(world):
    run = await review(world)
    for word_id in ("W1", "W2"):
        await result(world, run, word_id, "fail")
    await result(world, run, "W3", "pass")
    world.clock.now += timedelta(minutes=1)
    await world.wrote(run.lesson("record", evidence=[sample()]))
    found = await shown(world)
    assert "W1 " in found and "W2 " in found and "W3" not in found
    world.night(2)
    await result(world, await world.turn(), "W1", "pass")
    assert re.search(r'since: W2 "Toy phrase two"$', await shown(world))


async def test_a_call_past_midnight_brings_its_words_of_the_calendar_day(world):
    """The course's day is the evening's, the words ledger's the one after midnight, which the file's name holds."""
    world.clock.now += timedelta(hours=7)
    after = DAY + timedelta(days=1)
    path = f"projects/{SLUG}/calls/call-{after}-0030-0a1b2c3d.md"
    run = await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: "call:late", RECORD_DAY_KEY: after.isoformat(),
        RUN_FILE_KEY: RunFile(path, SAID, {}, DAY).to_context()})
    await result(world, run, "W1", "fail")
    await world.wrote(run.lesson("record", evidence=[sample()]))
    found = await shown(world)
    assert found.startswith(f"{TITLE}, Mon 2027-03-08") and 'W1 "Toy phrase one"' in found


async def test_the_same_call_reviewed_again_says_the_task_once_and_the_first_word_stands(world):
    await world.wrote((await review(world)).lesson("close", line_ran="yes", evidence=[sample()]))
    await world.wrote((await review(world)).lesson("close", line_ran="cut_short", evidence=[said("G01")]))
    assert [e["fields"] for e in world.evidence() if e["evidence_kind"] == CALL_TASK] == [{"outcome": "done"}]
    assert [e["evidence_kind"] for e in world.evidence()].count(CALL_RESULT) == 1


async def test_a_close_mended_in_the_same_run_leaves_the_later_word(world):
    run = await review(world)
    await world.wrote(run.lesson("close", line_ran="cut_short", evidence=[said("G01")]))
    world.clock.now += timedelta(minutes=1)
    await world.wrote(run.lesson("close", line_ran="yes"))
    assert "held to its end" in await shown(world)


@pytest.mark.parametrize("given", [{"line": "u1:l2"}, {"day": "2027-03-07"}])
async def test_a_close_that_is_refused_says_nothing_of_the_task(world, given):
    await lesson(world)
    before = world.evidence()
    refused = await (await review(world, opened=sheet_of_last(world))).lesson("close", line_ran="yes", **given)
    assert refused.failed and world.evidence() == before and await shown(world) == ""


async def test_it_is_bounded_in_what_it_names_and_in_how_long_it_stands(world):
    long = "Маркер " * 40
    words = [f"Toy {long}{n}" for n in range(7)]
    turn = await world.turn()
    await world.wrote(turn.tool(kind="block", op="add", topic="Topic one", name="Block two"))
    for text in words:
        await world.wrote(turn.tool(kind="word", op="add", word=text, block="B2"))
    run = await review(world, said_=f"{SAID}\n{long}")
    for number in range(4, 11):
        await result(world, run, f"W{number}", "fail")
    await world.wrote(run.lesson("close", line_ran="yes", evidence=[
        *(error(f"G{n}", "XL016", long.strip()) for n in range(20, 26)), said("G26", "wrong", long.strip())]))
    found = await shown(world)
    assert found.count("(XL016)") == 4 and "3 more" in found and found.count('"Toy Маркер') == 4
    assert found.endswith("3 more") and len(found.encode()) <= CALL_FOUND.budget
    world.night(14)
    assert TITLE in (await world.turn()).note
    world.night(1)
    assert await shown(world) == ""


@pytest.mark.parametrize("failing, says", [("ledger", "phrases missed: not computed"), ("evidence", "what went wrong: not computed")])
async def test_what_was_not_read_is_said_and_the_rest_stands(world, monkeypatch, failing, says):
    run = await review(world)
    await result(world, run, "W1", "fail")
    await world.wrote(run.lesson("close", line_ran="yes", evidence=[error()]))

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(*((world.store, "evidence_since") if failing == "evidence" else (world.host.store, "read")), down)
    found = await shown(world)
    assert says in found and "held to its end" in found and ("G29" in found, "W1" in found) == (
        failing == "ledger", failing == "evidence")


async def test_a_mistake_of_no_item_goes_by_its_own_id_and_the_line_on_the_voice_partner_knows_the_call(world):
    """A sound belongs to no item, and a call may leave no sample of speech."""
    await lesson(world)
    await world.wrote((await review(world, task=None)).lesson("record", evidence=[
        {"kind": "error", "quote": "marker number two", "fields": {"mistake": "XL048", "skill": "speaking"}}]))
    assert (await shown(world)).endswith(f'went wrong → {EVIDENCE}: XL048 "marker number two"')

    async def get_user(user_id):
        return SimpleNamespace(tutor_project=SLUG)

    world.hooks = joined_run_hooks(world.kernel.hooks, learning_run_hooks(
        world.words, TutorBindingService(SimpleNamespace(get_user=get_user)),
        learning_lessons(REGISTRY, world.kernel.sittings)))
    note = (await world.turn()).note
    assert "last call reviewed Mon 2027-03-08" in note and "no call reviewed yet" not in note


async def test_it_stands_in_a_pause_and_after_it(world):
    await world.wrote((await review(world)).lesson("close", line_ran="yes", evidence=[error()]))
    await world.wrote((await world.turn()).coaching("pause", item("add", attribute="pauses", fields=PAUSE)))
    world.night()
    assert "G29 (XL016)" in await shown(world)


async def test_only_the_chat_shows_it(world):
    await world.wrote((await review(world)).lesson("close", line_ran="yes", evidence=[error()]))
    assert TITLE not in (await review(world)).note and TITLE in (await world.turn()).note
    assert date.fromisoformat(world.evidence()[0]["on"]) == DAY
