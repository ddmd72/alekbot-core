"""What code knows of the scene a call of a course plays (`domain/coaching_types/learning/call_scene.py`,
COACHING_PLATFORM_RFC §5.6.2): from facts alone, then over a stored course, where a call was agreed for a day and the
lessons before it were held or missed. Every value is invented."""
from dataclasses import replace
from datetime import timedelta
from functools import partial
from types import SimpleNamespace

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course
from src.domain.call_local_tool import serve
from src.domain.coaching.api import SittingLine
from src.domain.coaching.names import WEEKDAYS
from src.domain.coaching_types.learning import call_word_lists as lists
from src.domain.coaching_types.learning.call_course import CallCourse, call_course
from src.domain.coaching_types.learning.call_scene import (WORDS_MAX, Scene, UnitPlan, agreed_call, agreed_line, first_call,
                                                           real_talk, scene_of)
from src.domain.coaching_types.learning.kept_call import CallTask
from src.domain.coaching_types.learning.vocabulary import SENT_CALL_ORIGIN
from src.domain.coaching_types.learning.word_lists import NextUp, same_phrase, to_say
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER, sitting, value
from tests.support.learning_kit import DAY, WORDS, facts, word, words_file
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_call_desk import outcome, review
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY


def _at(n, version=1):
    return SittingLine("plan-1", version, "u1", 1, f"u1:l{n}")


def _day(days):
    return DAY + timedelta(days=days)


def _event(text="Toy call with Lelik, twelve minutes", days=0, key="evt-1", id="e1", **extra):
    return value(id, "events", {"text": text, "date": _day(days), **extra}, key=key)


def _unit(*fields, ran=(), cites=(), on=DAY):
    return UnitPlan(on, tuple((_at(n), of) for n, of in enumerate(fields, 1)), tuple(ran), tuple(cites))


def _ran(n, words=(), days=0, origin="chat", version=1):
    held = replace(sitting(1, on=_day(days)), line=_at(n, version), origin=origin, record={"words": list(words)})
    return f"u1:l{n}", held


PLAIN, CALL_A, CALL_B = {"what": "Toy one"}, {"call": "Toy task a"}, {"call": "Toy task b"}
EVERY_DAY = value("a1", "availability", {"value": list(WEEKDAYS)}, key="sittings")


# ----------------------------------------------------------------------------- phrases by their exact words


@pytest.mark.parametrize("said, word_, same", [
    ("Toy one", "toy one", True), ("Toy one!", "Toy one", True), ("«Toy one»", "Toy one", True),
    ("Toy one / Toy two", "Toy two", True), ("Toy one", "Toy two / Toy one", True),
    ("Toy one (to a guest)", "Toy one", True),
    ("The room is…", "The room is upstairs", True), ("The room is...", "The room is", True),
    ("I work from … to …", "I work from nine to six", True), ("The … floor", "the third floor", True),
    ("The … floor", "The floor", False), ("The … floor", "The third floor up", False), ("… please", "Please", True),
    ("The room is…", "The roomy isle", False), ("The room is", "The room is upstairs", False),
    ("Toy one", "Toy two", False), ("", "Toy one", False), ("…", "Toy one", False)])
def test_two_phrases_are_the_same_by_their_exact_words_alone(said, word_, same):
    assert same_phrase(said, word_) is same


@pytest.mark.parametrize("sent, phrases", [
    ("Toy one;  Toy two ;", ("Toy one", "Toy two")), (["Toy one", "Toy one", ""], ("Toy one",)),
    ("Toy one, please", ("Toy one, please",)), (None, ()), ({"a": 1}, ()), (7, ())])
def test_the_phrases_a_line_words_are_read_as_a_list_or_as_a_text_that_parts_them(sent, phrases):
    assert to_say(sent) == phrases


# ----------------------------------------------------------------------------- which line an agreed call is of


@pytest.mark.parametrize("event, stands", [
    (_event(), True), (_event("Дзвінок з Леліком"), True), (_event("Лёлик"), True),
    (_event("Дзвінок до Льолика"), True), (_event("Toy call in the evening"), False), (_event(days=-2), True), (_event(days=1), False),
    (_event("Toy dinner with a guest"), False), (_event(outcome="held"), False)],
    ids=["today", "ukrainian", "name-alone", "another-spelling", "not-by-name", "gone-by", "ahead", "no-call", "done"])
def test_an_agreed_call_stands_from_its_day_until_it_is_held(event, stands):
    assert (agreed_call(facts(event), UnitPlan()) is not None) is stands


def test_a_call_held_since_its_day_ends_an_agreement_and_one_held_before_does_not():
    of = facts(_event(days=-1))
    assert agreed_call(of, _unit(PLAIN, ran=[_ran(1, days=-1, origin=SENT_CALL_ORIGIN)])) is None
    assert agreed_call(of, _unit(PLAIN, ran=[_ran(1, days=-2, origin=SENT_CALL_ORIGIN)])) is not None
    assert agreed_call(of, _unit(PLAIN, ran=[_ran(1)])) is not None                              # a lesson is no call


def test_an_agreed_call_has_its_own_lines_scene_past_the_lessons_not_held():
    of, unit = facts(_event()), _unit(PLAIN, CALL_A, CALL_B, cites=["events:evt-1=val-3"])
    assert agreed_line(of, unit, unit.lines[0], agreed_call(of, unit)) == unit.lines[1]
    held = replace(unit, ran=(_ran(2, days=-1, origin=SENT_CALL_ORIGIN),))
    assert agreed_line(of, held, unit.lines[0], agreed_call(of, held)) == unit.lines[2]


@pytest.mark.parametrize("before, found", [(1, True), (2, True), (3, False)])
def test_a_plan_that_does_not_name_the_agreement_gives_a_line_only_when_its_turn_would_have_come(before, found):
    """Two lesson days were agreed between the plan and the call."""
    of = facts(_event(), EVERY_DAY)
    unit = _unit(*[PLAIN] * before, CALL_A, on=_day(-2))
    assert (agreed_line(of, unit, unit.lines[0], agreed_call(of, unit)) == unit.lines[before]) is found


def test_no_line_is_an_agreed_calls_without_an_agreement_or_a_call_ahead():
    of, unit = facts(_event()), _unit(PLAIN, CALL_A, cites=["events:evt-1=val-3"])
    assert agreed_line(of, unit, unit.lines[0], None) is None
    assert agreed_line(of, unit, None, agreed_call(of, unit)) is None
    assert agreed_line(of, _unit(PLAIN), unit.lines[0], agreed_call(of, unit)) is None


def test_todays_lesson_with_a_call_of_its_own_keeps_it_and_one_without_gives_way_to_the_agreed_call():
    of, unit = facts(_event()), _unit(CALL_A, CALL_B, PLAIN, cites=["events:evt-1=val-3"])
    kept = call_course(of, True, unit.lines[0], unit.lines[1], True, unit=unit)
    assert kept.task == CallTask("Toy task a", _at(1))
    other = call_course(of, True, unit.lines[2], unit.lines[0], True, unit=unit)
    assert other.task == CallTask("Toy task a", _at(1))
    chance = call_course(facts(_event(days=2)), True, None, (_at(3), PLAIN), False, unit=unit)
    assert chance.task == CallTask("Toy task b", _at(2))       # before its day: the last call reached and not held


def test_a_paused_course_gives_an_agreed_call_neither_a_scene_nor_the_agreement():
    unit = _unit(CALL_A, cites=["events:evt-1=val-3"])
    paused = call_course(facts(_event()), False, None, unit.lines[0], False, unit=unit)
    assert (paused.task, paused.agreed, paused.real_talk) == (None, "", "")


# ----------------------------------------------------------------------------- which phrases are a scene's


def test_a_scene_holds_what_the_lessons_before_it_brought_since_the_last_call_and_no_more():
    unit = _unit(PLAIN, CALL_A, {"to_say": "Toy said; The room is…"}, CALL_B, {"to_say": "Toy later"}, ran=[
        _ran(1, ["W1"]), _ran(2, ["W2"], origin=SENT_CALL_ORIGIN), _ran(3, ["W3"]), ("", _ran(9, ["W9"])[1])])
    scene = scene_of(unit.lines[3], unit, ())
    assert [scene.holds(f"W{n}", "toy") for n in (1, 2, 3, 9)] == [False, False, True, False]
    assert scene.holds("", "The room is upstairs") and scene.holds("", "toy said") and not scene.holds("", "Toy later")


def test_a_scene_holds_the_phrases_quoted_in_an_item_its_line_names():
    unit = _unit({**CALL_A, "items": ["F1"]})
    scene = scene_of(unit.lines[0], unit, [{"id": "F1", "text": 'greet: "Toy hello"'}, {"id": "F2", "text": '"Toy bye"'}])
    assert scene == Scene(frozenset(), ("Toy hello",))


def test_the_scene_of_todays_lesson_holds_its_words_though_a_newer_plan_moved_its_line():
    today = (_at(1), CALL_A)
    unit = UnitPlan(DAY, ((_at(1, 2), PLAIN), (_at(2, 2), CALL_A)), (("u1:l2", _ran(1, ["W1"])[1]),))
    assert scene_of(today, unit, ()).holds("W1", "toy")


def _must(scene, *lines):
    return [w.record_id for w in lists.course_must_say(WORDS, words_file(*lines), DAY, scene)]


def _held(id_, waited, text="toy"):
    return word(id_, 2, due=_day(9), corrected=_day(-waited), text=text)


def test_the_scenes_phrases_come_first_and_the_longest_waiting_fill_the_room_left():
    waiting = [_held("W1", 9), _held("W2", 8), _held("W3", 7), _held("W4", 2), _held("W5", 1, "The room is upstairs")]
    assert _must(Scene(), *waiting) == ["W1", "W2", "W3"]
    assert _must(Scene(frozenset({"W4"}), ("The room is…",)), *waiting) == ["W4", "W5", "W1"]
    assert _must(Scene(frozenset({"W1", "W2", "W3", "W4"})), *waiting) == ["W1", "W2", "W3"]       # among themselves as before


def test_a_hold_one_call_passed_over_has_the_last_place_of_the_next_however_full_its_scene():
    waiting = [_held("W1", 9), _held("W2", 8), _held("W3", 3), _held("W4", 3), _held("W5", 3)]
    scene = Scene(frozenset({"W3", "W4", "W5"}))

    def must(last_call, *lines):
        return [w.record_id for w in lists.course_must_say(WORDS, words_file(*lines), DAY, scene, last_call)]
    assert must(None, *waiting) == ["W3", "W4", "W5"]                                       # no call has passed it over
    assert must(_day(-9), *waiting) == ["W3", "W4", "W5"]                             # corrected that day: not asked then
    assert must(_day(-5), *waiting) == ["W3", "W4", "W1"]
    assert must(_day(-5), *waiting[1:]) == ["W3", "W4", "W2"]                                      # and so each in its turn
    assert must(_day(-5), *waiting[:4]) == ["W3", "W4", "W1"]                                  # room left: the old order
    answered = word("W1", 2, history=(HistoryEntry(_day(-1), WordResult.PASS),), due=_day(9), corrected=_day(-9), text="toy")
    assert must(_day(-5), answered, *waiting[2:]) == ["W3", "W4", "W1"]                # a round's answer ends no hold


def test_a_phrase_of_the_scene_that_waits_for_nothing_is_not_asked():
    assert _must(Scene(frozenset({"W1"}), ("Toy never taught",)), word("W1", 5), _held("W2", 3)) == ["W2"]


# ----------------------------------------------------------------------------- what comes next


def _next(course, *lines, must_say=()):
    return serve(lists.course_tools(WORDS, words_file(*lines), None, "", DAY, must_say, course)[-1], {}, set())


def test_what_comes_next_names_no_phrase_the_learner_was_given_before():
    course = CallCourse(next_up=NextUp(phrases=("Toy one", "Toy two", "Toy three")), next_about="toy subject")
    answer, named = _next(course, word("W1", text="toy one"), word("W2", text="Toy two", dropped=DAY))
    assert list(named) == ["toy three"] and "Toy one" not in answer
    assert _next(replace(course, next_up=NextUp(phrases=("Toy one",))), word("W1", text="Toy one"))[0] == (
        lists.next_about("toy subject"))


def test_the_next_line_brings_the_phrases_it_words_itself_before_those_of_its_items():
    records = [{"id": "F1", "text": '"Toy quoted"'}]
    line = (_at(1), {"what": "Toy one", "items": ["F1"], "to_say": "Toy worded; Toy other"})
    course = call_course(facts(), True, None, line, False, records)
    assert course.next_up == NextUp(phrases=("Toy worded", "Toy other")) and course.next_about == "Toy one"


def test_a_call_that_plays_the_coming_lines_scene_tells_of_the_line_after_it():
    unit = _unit({**CALL_A, "to_say": "Toy now"}, {"to_say": "Toy then"})
    assert call_course(facts(), True, None, unit.lines[0], False, unit=unit).next_up == NextUp(phrases=("Toy then",))
    last = _unit({**CALL_A, "to_say": "Toy now"})
    assert call_course(facts(), True, None, last.lines[0], False, unit=last).next_up == NextUp()


# ----------------------------------------------------------------------------- what is known of the call


def test_a_call_is_the_first_until_the_records_hold_one():
    assert first_call(facts(), UnitPlan()) and first_call(facts(), _unit(PLAIN, ran=[_ran(1)]))
    assert not first_call(facts(), _unit(PLAIN, ran=[_ran(1, origin=SENT_CALL_ORIGIN)]))

    def has(kind, file=""):
        found = SimpleNamespace(source=SimpleNamespace(file=file), envelope=SimpleNamespace(on=DAY))
        return replace(facts(), latest_evidence={kind: found})
    assert not first_call(has("learning:call_task"), UnitPlan()) and not first_call(has("learning:sample", "a.md"), UnitPlan())
    assert first_call(has("learning:sample"), UnitPlan())


@pytest.mark.parametrize("days, cited, told", [(3, True, True), (0, True, True), (14, True, True), (15, True, False),
                                               (-1, True, False), (3, False, False)])
def test_the_real_talk_is_told_when_the_plan_names_it_and_it_is_near(days, cited, told):
    held = value("s1", "situations", {"text": "Toy talk at a gate", "date": _day(days)}, key="situ-1")
    said = real_talk(facts(held), _unit(CALL_A, cites=["situations:situ-1=val-1"] if cited else []), None)
    assert (said.endswith("Toy talk at a gate") and _day(days).isoformat() in said) if told else said == ""


def test_on_its_own_day_a_real_talk_may_be_over():
    unit = _unit(CALL_A, cites=["situations:situ-1=val-1"])

    def told(days):
        return real_talk(facts(value("s1", "situations", {"text": "Toy talk", "date": _day(days)}, key="situ-1")), unit, None)
    assert "may be over" in told(0) and "may be over" not in told(1)


def test_what_was_agreed_reaches_the_call_in_its_own_words_cut_between_two():
    unit = _unit(CALL_A)
    whole = call_course(facts(_event()), True, None, unit.lines[0], False, unit=unit)
    assert whole.known["agreed"] == "Toy call with Lelik, twelve minutes"
    long = call_course(facts(_event("Lelik " + "toyword " * 60)), True, None, unit.lines[0], False, unit=unit).agreed
    assert len(long) <= WORDS_MAX and long.endswith("toyword")


def test_a_course_that_could_not_be_read_claims_no_first_call():
    assert CallCourse(read=False).known == {} and CallCourse().known == {"first_call": "yes"}


# ----------------------------------------------------------------------------- over a stored course

STORED = ({"what": "Toy one", "to_say": "Toy hello; The room is…"}, {"what": "Toy two", "call": "Toy task"},
          {"what": "Toy three", "to_say": "Toy bye"})


async def _course(world, monkeypatch):
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    return await learning_call_course(REGISTRY, world.store)(USER, SLUG, ZONE)


@pytest.fixture
async def world(kit_db):
    """A unit planned today, and a call agreed for tomorrow."""
    made = await LessonWorld(kit_db).begin(STORED)
    turn = await made.turn()
    await made.wrote(turn.coaching("intake", item("set", attribute="availability", key="sittings", fields={"value": ["monday", "tuesday"]}),
                                   item("add", attribute="events", fields={
                                       "text": "Toy call with Lelik, twelve minutes", "date": _day(1).isoformat()})))
    return made


async def _lesson(world, ran, *phrases):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    for phrase in phrases:
        await world.wrote(world.phrase(turn, phrase))
    await world.wrote(turn.lesson("close", line_ran=ran, evidence=[{"kind": "sample", "fields": {
        "skill": "writing", "help": "alone"}}]))


@pytest.mark.parametrize("ran, brought", [("yes", ("Toy hello",)), ("cut_short", ("Toy hello",)), (None, ())],
                         ids=["held", "cut-short", "missed"])
async def test_the_agreed_call_has_its_lines_scene_whatever_became_of_the_lesson_before_it(world, monkeypatch, ran, brought):
    before = await _course(world, monkeypatch)
    assert before.task is None and before.agreed == ""                                  # the day before: as it was
    if ran:
        await _lesson(world, ran, *brought)
    assert world.next_line() == ("u1:l2" if ran == "yes" else "u1:l1")
    world.night()
    course = await _course(world, monkeypatch)
    assert course.task == CallTask("Toy task", _at(2)) and course.agreed.endswith("twelve minutes") and not course.called_before
    ids = [i for lesson in world.lessons() for i in lesson["record"].get("words", ())]
    assert len(ids) == len(brought) and all(course.scene.holds(i, "") for i in ids)
    assert course.scene.holds("", "The room is upstairs")


async def test_a_call_held_before_a_missed_lesson_counts_for_its_own_line_and_the_missed_one_stays_next(world, monkeypatch):
    world.night()
    done = await (await review(world, "u1:l2", day=_day(1))).lesson("close", line_ran="yes", evidence=[
        {"kind": "sample", "fields": {"skill": "speaking", "help": "alone"}, "quote": "marker number two"}])
    assert not done.failed, done.result_str
    assert [(x["line"]["line"], outcome(x), x["origin"]) for x in world.lessons()] == [("u1:l2", "done", SENT_CALL_ORIGIN)]
    assert world.next_line() == "u1:l1"
    world.night()
    after = await _course(world, monkeypatch)
    assert after.task == CallTask("Toy task", None, practice=True) and after.known["repeat"] == "yes"
    assert after.agreed == "" and after.called_before
    await _lesson(world, "yes", "Toy hello")
    assert world.next_line() == "u1:l3"                                      # the line whose call was held does not come back
