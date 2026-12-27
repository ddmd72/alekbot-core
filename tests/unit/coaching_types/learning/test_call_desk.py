"""The review of a sent call (COACHING_PLATFORM_RFC §5.6.2; `call_desk.py`): what the run stores in the course, over the
real hooks, kernel and store kit (`lesson_world.py`), from the file the review task gives it. Every line is a marker."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import learning_call_course, learning_lessons, learning_run_hooks
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.kept_call import SHEET_OPENED, TASK_FIELD, CallTask, opened_record
from src.domain.coaching_types.learning.learner_record_texts import tutor_binding_line
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from src.domain.coaching_hooks import joined_run_hooks
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching_types.learning.tutor_binding_service import TutorBindingService
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, ZONE, item
from tests.unit.coaching_types.learning.lesson_world import WITH_CAN_DO, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import evening, sheet_of_last
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

SAID = "Line marker one\nLine marker number two\nLine marker one"
TASK = "Toy task one"


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def line(world, named="u1:l1"):
    pointer = world.kit.raw("coaching_current")["_pointer"]
    return SittingLine(pointer["plan"], pointer["version"], "u1", 1, named)


async def review(world, task="u1:l1", *, name="call-a", said=SAID, day=None, opened=None):
    """The run that reviews one call (the same name: the same call again). `opened`: the sheet it opened with and its lesson;
    without it the file is one from before there were sheets, with a line's `task`, or has none."""
    day = day or world.today()
    about = ({SHEET_OPENED: opened_record(opened)} if opened else
             {TASK_FIELD: CallTask(TASK, line(world, task)).to_record()} if task else {})
    file = RunFile(f"projects/toy/calls/{name}.md", said, about, day)
    return await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: f"call:{name}", RECORD_DAY_KEY: day.isoformat(), RUN_FILE_KEY: file.to_context()})


def said(item_id, mark="right", quote="marker number two", **extra):
    found = verdict(item_id, mark, quote, **extra)
    return {**found, "fields": {**found["fields"], "skill": "speaking"}}


def sample(quote="marker number two", help_="alone", skill="speaking"):
    return {"kind": "sample", "fields": {"skill": skill, "help": help_}, "quote": quote}


ALL = [said("G01"), said("G02", "wrong"), said("G03")]


def outcome(lesson):
    return getattr(lesson["outcome"], "value", lesson["outcome"])


def kinds(world):
    return [e["evidence_kind"].split(":")[1] for e in world.evidence()]


def calls(world):
    """How the call of each lesson stands on its record."""
    return [lesson["record"].get("call") for lesson in world.lessons()]


# ----------------------------------------------------------------------------- the call and its lesson


async def test_a_call_whose_answers_are_all_its_lesson_has_makes_it_done_and_the_course_goes_on(kit_db):
    world = await LessonWorld(kit_db).begin(WITH_CAN_DO)
    opened = await evening(world)
    spoken = {"kind": "can_do_attempt", "quote": "marker number two", "fields": {
        "can_do": "CD001", "skill": "speaking", "help": "with_help", "prompt": "p1"}}
    done = await (await review(world, opened=opened)).lesson("close", line_ran="yes", evidence=[*ALL, spoken])
    assert not done.failed and call_texts.lesson_done("u1:l2") in done.result_str
    [lesson] = world.lessons()
    assert (lesson["origin"], lesson["closed_by"], outcome(lesson), lesson["record"]["items"], lesson["performed_on"]) == (
        "chat", "tutor", "done", ["G01", "G02", "G03"], DAY.isoformat())
    assert lesson["record"]["can_dos"] == ["CD001"]
    assert world.next_line() == "u1:l2"
    assert [(e["source"]["kind"], e["answer_text"]) for e in world.evidence()] == [
        *[("file_quote", "marker number two")] * 4, ("file_quote", "Line marker number two")]
    assert kinds(world)[4:] == ["call_task"]


async def test_a_call_broken_off_leaves_the_line_to_go_on_from_there(world):
    opened = await evening(world)
    cut = await (await review(world, opened=opened)).lesson("close", line_ran="cut_short", evidence=[said("G01")])
    assert call_texts.lesson_lacks(("G02", "G03")) in cut.result_str and world.next_line() == "u1:l1"
    assert (outcome(world.lessons()[0]), calls(world)) == ("partial", ["owed"])
    world.night()
    turn = await world.turn()
    note = turn.note
    assert "begun on 1 day: Mon 2027-03-08" in note and "no answer yet: G02, G03 →" in note
    assert "The lesson on u1:l1 is open." in (await turn.lesson("open")).result_str


async def test_a_call_without_a_task_is_evidence_and_no_lesson(world):
    turn = await review(world, task=None)
    kept = await turn.lesson("record", evidence=[said("G01")])
    assert not kept.failed and call_texts.CALL_RECORDED_ALONE in kept.result_str
    closed = await turn.lesson("close", line_ran="yes")
    assert not closed.failed and call_texts.CALL_RECORDED_ALONE in closed.result_str
    assert world.lessons() == [] and kinds(world) == ["verdict"] and world.next_line() == "u1:l1"


async def test_a_record_before_the_close_rests_the_calls_lesson_on_its_evidence(world):
    turn = await review(world, opened=await evening(world))
    before = world.lessons()
    first = await turn.lesson("record", evidence=ALL)
    assert not first.failed and "send close with line_ran" in first.result_str and world.lessons() == before
    done = await turn.lesson("close", line_ran="yes")
    assert call_texts.lesson_done("u1:l2") in done.result_str and world.next_line() == "u1:l2"


@pytest.mark.parametrize("action, given, reason", [
    ("open", {}, call_texts.CALL_OPENS_NONE),
    ("close", {"line": "u1:l2", "line_ran": "yes"}, call_texts.call_other_line("u1:l1", "u1:l2")),
    ("close", {}, call_texts.CALL_SAY_IT_CAME_UP), ("report", {}, call_texts.CALL_SAY_IT_CAME_UP),
    ("report", {"day": "2027-03-07", "line_ran": "yes"}, "the call of 2027-03-08 alone"),
    ("close", {"day": "2027-03-07", "line_ran": "yes"}, texts.REASON_DAY),
    ("toy", {}, texts.REASON_ACTION)])
async def test_what_a_review_may_not_say_of_a_lesson_is_refused_and_its_evidence_stays(world, action, given, reason):
    run = await review(world, opened=await evening(world))
    before = world.lessons()
    refused = await run.lesson(action, evidence=[said("G01")], **given)
    assert refused.failed and reason in refused.result_str
    assert world.lessons() == before and kinds(world) == ["verdict"]


async def test_a_record_with_no_evidence_is_refused(world):
    refused = await (await review(world)).lesson("record")
    assert refused.failed and texts.REASON_NO_EVIDENCE in refused.result_str


# ----------------------------------------------------------------------------- the call beside the day's lessons


async def test_a_lesson_open_in_the_chat_takes_the_calls_evidence_and_is_closed_there(world):
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G01")]))
    run = await review(world, opened=sheet_of_last(world))
    fed = await run.lesson("close", line_ran="yes", evidence=[said("G02"), said("G03")])
    assert not fed.failed and call_texts.CALL_LESSON_OPEN in fed.result_str
    [held] = world.lessons()
    assert held["outcome"] is None and world.next_line() == "u1:l1"
    done = await (await world.turn()).lesson("close", line_ran="yes")
    assert "is closed: done" in done.result_str and len(world.lessons()) == 1 and world.next_line() == "u1:l2"


async def test_a_lesson_closed_before_the_call_is_judged_again_with_what_the_call_adds(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02")]))
    await world.wrote(turn.lesson("close", line_ran="yes", homework="Toy homework"))
    assert outcome(world.lessons()[0]) == "partial"
    run = await review(world, opened=sheet_of_last(world))
    done = await run.lesson("close", line_ran="yes", homework="Toy other", next_line="u1:l3", evidence=[said("G03")])
    assert call_texts.lesson_done("u1:l2") in done.result_str and world.next_line() == "u1:l2"
    [lesson] = world.lessons()
    assert (lesson["record"]["ran"], lesson["record"]["homework"], lesson["origin"]) == ("yes", "Toy homework", "chat")


async def test_a_call_takes_nothing_from_a_lesson_that_was_done(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01"), verdict("G02"), verdict("G03")]))
    await world.wrote(turn.lesson("close", line_ran="yes"))
    opened = sheet_of_last(world)
    await world.wrote((await review(world, opened=opened, name="call-b")).lesson("close", line_ran="yes"))
    assert outcome(world.lessons()[0]) == "done"
    run = await review(world, opened=opened)
    none = await run.lesson("close", line_ran="cut_short")
    assert not none.failed and call_texts.call_in_already("u1:l1", DAY.isoformat()) in none.result_str
    await world.wrote(run.lesson("close", line_ran="cut_short", evidence=[said("G01", "wrong")]))
    [lesson] = world.lessons()
    assert (outcome(lesson), lesson["record"]["ran"], world.next_line()) == ("done", "yes", "u1:l2")


async def test_a_lesson_open_on_another_line_stays_open_beside_the_calls(world):
    opened = await evening(world)
    await world.wrote((await world.turn()).lesson("open", line="u1:l2", evidence=[verdict("G04")]))
    done = await (await review(world, opened=opened)).lesson("close", line_ran="yes", evidence=ALL)
    assert call_texts.lesson_done("u1:l2") in done.result_str
    assert call_texts.CALL_LESSON_OPEN not in done.result_str and texts.still_open("u1:l2") not in done.result_str
    found = {lesson["line"]["line"]: lesson["outcome"] and outcome(lesson) for lesson in world.lessons()}
    assert found == {"u1:l1": "done", "u1:l2": None}


async def test_the_calls_answers_count_for_the_line_that_names_them_whatever_lesson_is_open(kit_db):
    world = await LessonWorld(kit_db).begin(({"items": ["G01", "G02"]}, {"what": "Toy line two"}))
    opened = await evening(world)
    await world.wrote((await world.turn()).lesson("open", line="u1:l2"))
    done = await (await review(world, opened=opened)).lesson("close", line_ran="yes", evidence=[said("G01"), said("G02")])
    assert call_texts.lesson_done("u1:l2") in done.result_str
    call, beside = world.lessons()
    assert (call["line"]["line"], outcome(call), call["record"]["items"]) == ("u1:l1", "done", ["G01", "G02"])
    assert (beside["line"]["line"], outcome(beside), calls(world)) == ("u1:l2", None, ["in", "owed"])


async def test_a_call_on_a_line_begun_the_evening_before_ends_the_second_evenings_lesson_and_not_the_firsts(world):
    await evening(world, "G01", "G02", ran="cut_short")
    world.night()
    opened = await evening(world)
    done = await (await review(world, opened=opened)).lesson("close", line_ran="yes", evidence=[said("G03")])
    assert call_texts.lesson_done("u1:l2") in done.result_str and world.next_line() == "u1:l2"
    assert [(lesson["performed_on"], lesson["origin"], outcome(lesson)) for lesson in world.lessons()] == [
        ("2027-03-08", "chat", "partial"), ("2027-03-09", "chat", "done")] and calls(world) == ["owed", "in"]


async def test_a_call_counts_for_the_plan_version_it_was_given_and_not_for_the_same_line_of_a_newer_one(world):
    run = await review(world, opened=await evening(world))          # the call had the first version's line
    await world.plan(({"items": ["G04", "G05"]},))
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G04")]))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short"))
    await world.wrote(run.lesson("close", line_ran="yes", evidence=ALL))
    call, chat = world.lessons()
    assert (chat["line"]["version"], outcome(chat), chat["record"]["items"]) == (2, "partial", ["G04"])
    assert (call["line"]["version"], outcome(call), call["record"]["items"]) == (1, "done", ["G01", "G02", "G03"])
    assert world.next_line() == "u1:l1"                             # the newer plan's course did not move


async def test_two_calls_of_a_day_on_one_line_make_one_lesson(world):
    opened = await evening(world)
    await world.wrote((await review(world, opened=opened)).lesson("close", line_ran="cut_short", evidence=[said("G01")]))
    assert (outcome(world.lessons()[0]), calls(world), world.next_line()) == ("partial", ["owed"], "u1:l1")
    second = await (await review(world, opened=opened, name="call-b")).lesson("close", line_ran="yes",
                                                                              evidence=[said("G02"), said("G03")])
    assert call_texts.lesson_done("u1:l2") in second.result_str and len(world.lessons()) == 1 and world.next_line() == "u1:l2"


async def test_the_same_call_reviewed_again_writes_nothing_twice(world):
    evidence = [*ALL, sample()]
    await world.wrote((await review(world)).lesson("close", line_ran="yes", evidence=evidence))
    lessons, before = world.lessons(), world.evidence()
    again = await (await review(world)).lesson("close", line_ran="yes", evidence=evidence)
    assert not again.failed and world.lessons() == lessons and world.evidence() == before


async def test_a_call_held_in_a_pause_counts_for_its_lesson(world):
    opened = await evening(world)
    fields = {"start": str(world.today()), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}
    await world.wrote((await world.turn()).coaching("start", item("add", attribute="pauses", fields=fields)))
    done = await (await review(world, opened=opened)).lesson("close", line_ran="yes", evidence=ALL)
    assert call_texts.lesson_done("u1:l2") in done.result_str
    assert (outcome(world.lessons()[0]), len(world.lessons())) == ("done", 1)


async def test_a_call_reviewed_the_next_day_is_dated_by_the_day_it_was_held(world):
    opened = await evening(world)
    world.night()
    await world.wrote((await review(world, day=DAY, opened=opened)).lesson("close", line_ran="yes", evidence=ALL))
    assert [(lesson["performed_on"], outcome(lesson)) for lesson in world.lessons()] == [("2027-03-08", "done")]
    assert {e["on"] for e in world.evidence()} == {"2027-03-08"}


async def test_the_file_dates_the_course_and_a_chat_lesson_that_runs_past_midnight_stays_open(world):
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G01")]))
    world.clock.now += timedelta(hours=7)                                    # 01:00, still the same evening of the course
    file = RunFile("projects/toy/calls/call-a.md", SAID, {SHEET_OPENED: opened_record(sheet_of_last(world))}, DAY)
    turn = await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        RECORD_DAY_KEY: (DAY + timedelta(days=1)).isoformat(), RUN_FILE_KEY: file.to_context()})
    fed = await turn.lesson("close", line_ran="yes", evidence=[said("G02")])
    [held] = world.lessons()
    assert "open in the chat" in fed.result_str and held["outcome"] is None and calls(world) == ["in"]


# ----------------------------------------------------------------------------- whose words they are


async def test_words_that_are_not_the_learners_are_refused_and_the_call_stands_on_the_rest(world):
    turn = await review(world, opened=await evening(world))
    refused = await turn.lesson("close", line_ran="yes", evidence=[said("G01", quote="Partner marker")])
    assert refused.failed is False and kinds(world) == ["call_task"]    # the lesson is told, with no answer in it
    [lesson] = world.lessons()
    assert outcome(lesson) == "partial" and world.next_line() == "u1:l1" and calls(world) == ["in"]


async def test_a_refused_piece_alone_changes_no_lesson(world):
    refused = await (await review(world)).lesson("record", evidence=[said("G01", quote="Partner marker")])
    assert refused.failed and world.evidence() == [] and world.lessons() == []


async def test_a_call_in_which_the_learner_said_nothing_gives_no_evidence(world):
    turn = await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={RECORD_DAY_KEY: DAY.isoformat()})
    refused = await turn.lesson("record", evidence=[said("G01")])
    assert refused.failed and world.evidence() == [] and world.lessons() == []


# ----------------------------------------------------------------------------- the call's own result


async def test_the_first_sample_of_speech_brings_the_calls_result_once(world):
    turn = await review(world)
    await world.wrote(turn.lesson("record", evidence=[said("G01")]))
    assert kinds(world) == ["verdict"]
    await world.wrote(turn.lesson("record", evidence=[sample()]))
    await world.wrote(turn.lesson("record", evidence=[sample("Line marker number")]))
    assert kinds(world) == ["verdict", "sample", "call_result", "sample"]
    [result] = [e for e in world.evidence() if e["evidence_kind"] == "learning:call_result"]
    assert result["fields"] == {"task": TASK} and result["answer_text"] == "Line marker number two"


async def test_a_call_without_a_task_has_a_result_that_names_none(world):
    await world.wrote((await review(world, task=None)).lesson("record", evidence=[sample()]))
    assert world.evidence()[-1]["fields"] == {} and kinds(world) == ["sample", "call_result"]


@pytest.mark.parametrize("evidence, stored", [
    ([said("G01"), sample("Partner marker")], ["verdict"]),                              # the only sample is refused
    ([said("G01", quote="Partner marker"), sample()], ["sample", "call_result"]),        # another piece is
    (["no object", sample(skill="writing"), said("G01")], ["verdict"])])                 # no sample of speech
async def test_only_a_sample_that_was_written_brings_the_result(world, evidence, stored):
    await (await review(world)).lesson("record", evidence=evidence)
    assert kinds(world) == stored


# ----------------------------------------------------------------------------- a store that fails


async def test_the_evidence_stands_when_the_lessons_cannot_be_read(world, monkeypatch):
    async def down(*args, **kwargs):
        raise RuntimeError("down")

    turn = await review(world)
    monkeypatch.setattr(type(world.kernel.sittings), "standing", down)
    failed = await turn.lesson("close", line_ran="yes", evidence=[said("G01")])
    assert failed.failed and texts.REASON_STORE in failed.result_str and kinds(world) == ["verdict"]


async def test_the_evidence_stands_when_the_lesson_cannot_be_written(world, monkeypatch):
    async def down(*args, **kwargs):
        raise RuntimeError("down")

    turn = await review(world, opened=await evening(world))
    before = world.lessons()
    monkeypatch.setattr(type(world.kernel.sittings), "amend", down)
    failed = await turn.lesson("close", line_ran="yes", evidence=[said("G01")])
    assert failed.failed and texts.REASON_STORE in failed.result_str and kinds(world) == ["verdict", "call_task"]
    assert world.lessons() == before and date.fromisoformat(world.evidence()[0]["on"]) == DAY


async def test_a_wish_said_in_a_call_is_shown_in_the_chat_and_given_to_the_next_call(world):
    """How the client wants to be spoken to is the one thing that sets a manner in the course, so what the review of one
    call writes reaches the chat and the voice partner's next call."""
    run = await review(world)
    await world.wrote(run.coaching("client_message", item("add", attribute="how_coached", value="Toy  wish one"),
                                   item("add", attribute="requests", value="Toy request")))
    assert "Toy wish one" in (await world.turn()).note
    course = learning_call_course(REGISTRY, world.store)
    assert (await course(USER, SLUG, ZONE)).how_to_talk == "Toy wish one"
    await world.wrote((await world.turn()).coaching("client_message", item("set", attribute="how_coached", key="wish-1",
                                                                          fields={"status": "ended"})))
    assert (await course(USER, SLUG, ZONE)).how_to_talk == ""


class _Users:
    """The user's record as the binding reads it; `slug` an exception: the read fails."""

    def __init__(self, slug):
        self.slug = slug

    async def get_user(self, user_id):
        if isinstance(self.slug, Exception):
            raise self.slug
        return SimpleNamespace(tutor_project=self.slug)


@pytest.mark.parametrize("held, learner, says", [
    (SLUG, True, tutor_binding_line(True)), ("other-project", True, tutor_binding_line(False)),
    (None, True, tutor_binding_line(False)), (RuntimeError("toy"), True, None), (SLUG, False, None),
], ids=["here", "elsewhere", "nowhere", "unread", "no-learner"])
async def test_the_learners_turn_says_whether_the_voice_partner_is_bound_to_the_course(world, held, learner, says):
    """The page asks to offer the voice partner when he is not bound, and nothing else shows it before a call."""
    world.hooks = joined_run_hooks(world.kernel.hooks, learning_run_hooks(
        world.words, TutorBindingService(_Users(held)), learning_lessons(REGISTRY, world.kernel.sittings)))
    summary = (await world.turn(learner=learner)).start.summary
    assert [said for said in summary if said in (tutor_binding_line(True), tutor_binding_line(False))] == (
        [says] if says else [])


async def test_the_line_on_the_voice_partner_says_what_is_known_of_calls_and_the_nearest_situation(world):
    def binds(held):
        world.hooks = joined_run_hooks(world.kernel.hooks, learning_run_hooks(
            world.words, TutorBindingService(_Users(held)), learning_lessons(REGISTRY, world.kernel.sittings)))

    async def said_of_him():
        [found] = [part for part in (await world.turn()).start.summary if part.startswith("Lelik")]
        return found.removeprefix("Lelik, the voice tutor: ")

    unbound = ("not bound to this project; a call still comes here when this is their only open course or they "
               "pick it on the call screen")
    binds(None)
    turn = await world.turn()
    for text, days, extra in (("Toy later", 9, {}), ("Toy counter", 4, {}), ("Toy done", 2, {"outcome": "Toy end"})):
        await world.wrote(turn.coaching("start", item("add", attribute="situations", fields={
            "text": text, "date": (DAY + timedelta(days=days)).isoformat(), **extra})))
    assert await said_of_him() == unbound                                            # before the first lesson, as it was
    await world.wrote(turn.lesson("open"))
    assert await said_of_him() == unbound
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    ahead = "the nearest dated situation is on Fri 2027-03-12, in"
    owed = "the call of the lesson of Mon 2027-03-08: nobody has rung for it yet, and the lesson counts once it is held, sent and read"
    owed += ", but the call alone does not make it count: its line was not run to its end or still lacks an answer"
    assert await said_of_him() == f"{unbound}; {owed}; no call reviewed yet, 1 lesson held; {ahead} 4 days"
    world.night(3)
    binds(SLUG)
    assert await said_of_him() == f"bound to this project; {owed}; no call reviewed yet, 1 lesson held; {ahead} 1 day"
    world.night(7)
    owed += (". One they held and did not send within its week is dropped and leaves no trace, so take their word for it if they "
             "say so")
    assert await said_of_him() == f"bound to this project; {owed}; no call reviewed yet, 1 lesson held"       # nothing lies ahead
    await world.wrote((await review(world)).lesson("close", line_ran="yes", evidence=[said("G01")]))
    assert await said_of_him() == f"bound to this project; {owed}; last call reviewed Thu 2027-03-18"     # one of no lesson
    world.night(1)
    await world.wrote((await world.turn()).lesson("open"))
    assert await said_of_him() == f"bound to this project; {owed}; last call reviewed Thu 2027-03-18"         # in a lesson too
