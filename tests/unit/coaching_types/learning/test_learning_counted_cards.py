"""Each card of a Learning course whose moment code counts (`cards.py`'s table, `course_cards.py`, `answer_cards.py`): it
stands when its fact holds, not beside it, and it is over. Whole runs over the store kit and the real reader, with the
records of many weeks written straight into the store, since no test talks for weeks; in its own file because the days
between the records are its subject. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import RecordKind, SittingStatus
from src.domain.coaching.records import EvidenceRecord, EvidenceSource
from src.domain.coaching.store_calls import CommitNames, CommitWrites, SittingChange
from src.domain.coaching_types.learning.learning_signal import SIGNAL_CARDS, SignalKind as Kind
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.services.coaching import kernel_hooks
from tests.support.coaching_store_kit import SLUG, USER, env, value
from tests.support.learning_kit import lesson, word
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import verdict
from tests.unit.coaching_types.learning.test_lesson_plan import part, plan, stands

FAIL, PASS = WordResult.FAIL, WordResult.PASS
W, S = "writing", "speaking"


def on(days):
    return DAY + timedelta(days=days)


class Weeks(DayCourse):
    """A course whose days are counted from DAY, its first: `seed` writes records as they stand in the store."""

    seeded = 0

    async def seed(self, *records):
        await self.store.commit(USER, SLUG, CommitNames(), lambda reads: CommitWrites(records=records))

    async def held(self, *days, **changes):
        """Lessons held and closed, one a day."""
        for day in days:
            done = lesson(on(day), **changes)
            opened = replace(done, status=SittingStatus.OPEN, closed_at=None, closed_by=None, outcome=None, record={})
            for before, record in ((None, opened), (SittingStatus.OPEN, done)):
                assert await self.store.sitting_conditional(USER, SLUG, done.envelope.id, before,
                                                            lambda stored, line, new=record: SittingChange(new))

    async def values(self, *records):
        for day, name, fields, key in records:
            self.seeded += 1
            await self.seed(value(f"val-{900 + self.seeded}", name, fields, on(day), 600 + self.seeded, key=key))

    async def answers(self, *answers):
        """The whole of what was answered, in the place of what stood: (day, item, skill, right) or (day, kind, fields)."""
        self.kit.raw("coaching_evidence").clear()
        records = []
        for n, answer in enumerate(answers):
            kind, fields = (answer[1], answer[2]) if len(answer) == 3 else ("learning:verdict", {
                "item": answer[1], "skill": answer[2], "verdict": "right" if answer[3] else "wrong"})
            records.append(EvidenceRecord(
                env(f"ev-9{n:02d}", RecordKind.EVIDENCE, on(answer[0]), n), kind, fields,
                EvidenceSource("file_quote" if fields.get("skill") == S else "turn_quote")))
        await self.seed(*records)

    async def chat(self, day):
        """The facts of the learner's message on `day`, by kind."""
        self.clock.now = self.clock.now.replace(month=3, day=8, hour=17) + timedelta(days=day)
        return _facts((await self.turn()).start.cards)

    async def open(self, *parts, **args):
        await self.wrote((await self.turn()).lesson("open", **({"lesson_plan": plan(*parts)} if parts else {}), **args))


def _facts(cards):
    found = {}
    for card in cards:
        found.setdefault(Kind(card.kind.partition(":")[2]), []).append(card.fact)
    return found


@pytest.fixture
async def course(kit_db):
    return await Weeks(kit_db).begin([{"what": "Toy line one", "items": ["G01", "F01"]},
                                      {"what": "Toy line two", "items": ["G02"]}])


ALWAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


# ----------------------------------------------------------------------------- the unit


@pytest.mark.parametrize("result,part_,kind,said", [
    ("met", None, Kind.UNIT_MANAGED, "its final task met"),
    ("not_met", "Toy part", Kind.UNIT_FAILED, 'as not met; what failed: "Toy part"')])
async def test_a_unit_closed_is_news_that_day_and_on_lesson_days_until_the_next_opens(course, result, part_, kind, said):
    await course.values((3, "unit_result", {"result": result, "unit": "u1", "attempt": 1, "part": part_}, None))
    [fact] = (await course.chat(3))[kind]
    assert fact.startswith("unit u1 was closed on Thu 2027-03-11") and said in fact
    assert {Kind.UNIT_MANAGED, Kind.UNIT_FAILED} & set(await course.chat(3)) == {kind}
    assert kind not in await course.chat(4)                                       # a day between two lessons
    await course.agree("wednesday")
    assert kind in await course.chat(9)
    assert kind not in await course.chat(23)                                      # a Wednesday, two weeks gone
    await course.chat(9)
    await course.plan([{"what": "Toy line three"}], unit="u2")
    assert kind not in await course.chat(9)


async def test_a_unit_to_be_planned_brings_both_choices_until_its_plan_is_there(course):
    both = {Kind.THEME_OPEN, Kind.LAST_TASK_OPEN}
    assert not both & set(await course.chat(3))                                   # a unit runs
    await course.values((3, "unit_result", {"result": "met", "unit": "u1", "attempt": 1}, None))
    found = await course.chat(3)
    assert both <= set(found) and "unit u1 was closed on Thu 2027-03-11" in found[Kind.THEME_OPEN][0]
    assert not both & set(await course.chat(4))
    await course.chat(3)
    await course.values((3, "bound_for", {"value": "review"}, None))
    assert not both & set(await course.chat(3))                                   # the course is gone over first
    await course.values((3, "bound_for", {"value": "unit_plan"}, None))
    assert both <= set(await course.chat(3))
    await course.plan([{"what": "Toy line three"}], unit="u2")
    assert not both & set(await course.chat(3))


async def test_the_first_unit_is_to_be_planned_once_the_course_has_its_map(kit_db):
    course = await Weeks(kit_db).begin([])
    assert Kind.THEME_OPEN not in await course.chat(1)
    await course.values((1, "programme_plan", {"plan": "plan-9", "version": 1}, None))
    assert (await course.chat(1))[Kind.THEME_OPEN] == [
        "the course has its plan since Tue 2027-03-09, and no unit after that has a plan yet"]


async def test_a_unit_opens_until_its_first_lesson_is_closed_and_not_for_the_same_unit_again(course):
    assert (await course.chat(0))[Kind.UNIT_OPENS] == [
        "unit u1 opened on Mon 2027-03-08, and none of its lessons has been held to the end yet"]
    assert Kind.UNIT_OPENS not in await course.chat(1)
    await course.open()
    assert Kind.UNIT_OPENS in await course.chat(1)
    await course.wrote((await course.turn()).lesson("close", line_ran="yes"))
    assert Kind.UNIT_OPENS not in await course.chat(1)
    await course.values((2, "unit_result", {"result": "not_met", "unit": "u1", "attempt": 1, "part": "Toy part"}, None))
    await course.chat(2)
    await course.plan([{"what": "Toy line three"}])
    assert Kind.UNIT_OPENS not in await course.chat(2)


# ----------------------------------------------------------------------------- the lesson


async def test_a_lesson_begins_with_what_the_last_one_left_and_ends_with_its_last_part(course):
    await course.chat(0)
    await course.open(part("toy warm up", "G01"), part("toy talk", "F01"))
    assert Kind.LESSON_BEGINS not in await course.chat(0)                          # there was none before it
    turn = await course.turn()
    await stands(turn, "p1 finished alone; p2 in work")
    await course.wrote(turn.lesson("close", line_ran="yes"))
    assert not {Kind.LESSON_BEGINS, Kind.LESSON_ENDS} & set(await course.chat(2))
    await course.agree("wednesday")
    [fact] = (await course.chat(2))[Kind.LESSON_BEGINS]
    assert fact.startswith("today is agreed for a lesson") and 'Mon 2027-03-08, left unfinished: "toy talk"' in fact
    await course.open(part("toy one", "G02"), part("toy two"), part("toy three"))
    assert (await course.chat(2))[Kind.LESSON_BEGINS][0].startswith("a lesson is open and none of its parts")
    await stands(await course.turn(), "p1 finished alone; p2 in work; p3 not reached")
    assert not {Kind.LESSON_BEGINS, Kind.LESSON_ENDS} & set(await course.chat(2))
    await stands(await course.turn(), "p1 finished alone; p2 finished not_done; p3 not reached")
    assert (await course.chat(2))[Kind.LESSON_ENDS] == [
        '2 of the 3 parts of the open lesson\'s plan are finished; left is "toy three"']
    await course.wrote((await course.turn()).lesson("close", line_ran="yes"))
    assert not {Kind.LESSON_BEGINS, Kind.LESSON_ENDS} & set(await course.chat(2))


HOMEWORK = 'homework set on Mon 2027-03-08, "Toy homework": nothing recorded of it yet'


async def test_homework_waits_from_the_first_message_of_a_lesson_until_something_is_recorded_of_it(course):
    """Lessons from before calls were owed; the card of one that has a call: `test_call_state_in_the_chat.py`."""
    await course.chat(0)
    await course.open()
    await course.wrote((await course.turn()).lesson("close", line_ran="cut_short", homework="Toy homework"))
    await course.agree("wednesday")
    await course.open()
    course.of_before(0), course.of_before()
    assert Kind.HOMEWORK_WAITS not in await course.chat(0)                         # a second lesson of the same evening
    await course.wrote((await course.turn()).lesson("close", line_ran="cut_short"))
    assert Kind.HOMEWORK_WAITS not in await course.chat(1)                         # no lesson that day
    assert (await course.chat(2))[Kind.HOMEWORK_WAITS] == [HOMEWORK]              # agreed, and not opened yet
    await course.open(part("toy one"), part("toy two"))
    await stands(await course.turn(), "p1 finished alone; p2 in work")
    assert (await course.chat(2))[Kind.HOMEWORK_WAITS] == [HOMEWORK]              # the evening goes on, and it still waits
    await course.wrote((await course.turn()).lesson("record", evidence=[
        {"kind": "homework_done", "fields": {"outcome": "not"}}]))
    assert Kind.HOMEWORK_WAITS not in await course.chat(2)


async def test_homework_waits_no_longer_once_the_lesson_is_closed_and_the_next_lesson_asks_again(course):
    await course.held(0, homework="Toy homework")
    assert Kind.HOMEWORK_WAITS not in await course.chat(3)
    await course.open()                                                            # a day nobody agreed
    course.of_before()
    assert Kind.HOMEWORK_WAITS in await course.chat(3)
    await course.wrote((await course.turn()).lesson("close", line_ran="cut_short"))
    assert Kind.HOMEWORK_WAITS not in await course.chat(3)
    await course.chat(5)
    await course.open()
    assert (await course.chat(5))[Kind.HOMEWORK_WAITS] == [HOMEWORK]


async def test_homework_spoken_of_in_the_chat_waits_no_more_and_of_two_only_the_last_does(course):
    await course.held(0, homework="Toy homework")
    await course.agree("wednesday", "friday")
    await course.chat(1)
    await course.wrote((await course.turn()).lesson("record", evidence=[
        {"kind": "homework_done", "fields": {"outcome": "done"}}]))
    assert Kind.HOMEWORK_WAITS not in await course.chat(2)
    await course.held(2, homework="Toy homework two")
    assert (await course.chat(4))[Kind.HOMEWORK_WAITS] == [
        'homework set on Wed 2027-03-10, "Toy homework two": nothing recorded of it yet']


async def test_a_line_broken_off_and_taken_up_again_is_no_new_lesson(course):
    await course.chat(0)
    await course.open(part("toy warm up", "G01"), part("toy talk", "F01"))
    turn = await course.turn()
    await course.wrote(turn.lesson("record", evidence=[verdict("G01")]))
    await course.wrote(turn.lesson("close", line_ran="cut_short"))
    await course.agree(*ALWAYS)
    assert Kind.LESSON_BEGINS not in await course.chat(1)


async def test_a_lesson_is_under_way_from_its_first_answer_though_no_part_is_finished(course):
    await course.held(0)
    await course.chat(2)
    await course.open(part("toy form", "G01"), part("toy talk"))
    await stands(await course.turn(), "p1 in work; p2 not reached")
    await course.wrote((await course.turn()).lesson("record", evidence=[
        {"kind": "homework_done", "fields": {"outcome": "done"}}]))
    assert Kind.LESSON_BEGINS in await course.chat(2)                              # said of the lesson before
    await course.wrote((await course.turn()).lesson("record", evidence=[verdict("G01")]))
    assert Kind.LESSON_BEGINS not in await course.chat(2)


async def test_a_line_whose_lesson_the_days_end_closed_is_taken_up_again_too(course):
    await course.chat(0)
    await course.open(part("toy warm up", "G01"), part("toy talk", "F01"))
    await course.wrote((await course.turn()).lesson("record", evidence=[verdict("G01")]))
    await course.agree(*ALWAYS)
    assert Kind.LESSON_BEGINS not in await course.chat(1)
    assert course.lessons()[-1]["closed_by"] == "day_end"


async def test_a_lesson_gone_through_whole_whose_close_was_forgotten_did_not_break_off(course):
    await course.chat(0)
    await course.open(part("toy warm up", "G01"), part("toy talk", "F01"))
    await course.wrote((await course.turn()).lesson("record", evidence=[verdict("G01")]))
    await stands(await course.turn(), "p1 finished alone; p2 finished with_help")
    await course.agree(*ALWAYS)
    assert Kind.LESSON_BEGINS in await course.chat(1)
    assert course.lessons()[-1]["closed_by"] == "day_end"


async def test_grammar_and_phrases_are_new_until_an_answer_a_label_or_a_word_is_there(course):
    assert not {Kind.NEW_FORM, Kind.NEW_WORDS} & set(await course.chat(0))         # no lesson is open
    await course.open()
    found = await course.chat(0)
    assert found[Kind.NEW_FORM][0].endswith(": G01") and found[Kind.NEW_WORDS][0].endswith(": F01")
    turn = await course.turn()
    await course.wrote(turn.lesson("record", evidence=[verdict("G01", "wrong")]))
    await course.phrase(turn, "Toy phrase")
    assert not {Kind.NEW_FORM, Kind.NEW_WORDS} & set(await course.chat(0))


async def test_a_phrase_that_mends_a_mistake_is_none_of_the_lines_new_ones(course):
    await course.open()
    turn = await course.turn()
    await course.wrote(turn.tool(kind="word", op="add", word="Toy mended one", is_correction=True))
    assert course.lessons()[0]["record"]["words"] == ["W1"] and Kind.NEW_WORDS in await course.chat(0)
    await course.phrase(turn, "Toy phrase")
    assert Kind.NEW_WORDS not in await course.chat(0)


def _typical(mistake, quote="Línea uno"):
    """A typical mistake as `coach-lesson` has it recorded on one of the evening's points: by its own id, with no item."""
    return {"kind": "learning:error", "quote": quote, "fields": {"mistake": mistake, "skill": W}}


async def test_a_typical_mistake_of_the_form_made_in_the_open_lesson_ends_its_being_new(course):
    await course.wrote((await course.turn()).coaching("start", item("set", attribute="learning:language", value="es")))
    await course.wrote((await course.turn()).lesson("open"))
    await course.wrote((await course.turn()).lesson("record", evidence=[_typical("XL006")]))      # of the articles, G02
    assert Kind.NEW_FORM in await course.chat(0)
    await course.wrote((await course.turn()).lesson("record", evidence=[_typical("XL001", "Línea dos")]))     # of G01
    assert Kind.NEW_FORM not in await course.chat(0)


async def test_a_typical_mistake_made_before_the_lesson_does_not_say_that_the_form_was_worked_on(course):
    await course.answers((0, "learning:error", {"mistake": "XL001", "skill": W}))
    await course.chat(1)
    await course.open()
    assert (await course.chat(1))[Kind.NEW_FORM][0].endswith(": G01")


async def test_a_form_with_a_label_is_not_new(course):
    await course.values((0, "learning:item_label", {"value": "known_paper"}, "G01:reading"))
    await course.chat(0)
    await course.open()
    assert Kind.NEW_FORM not in await course.chat(0)


# ----------------------------------------------------------------------------- the checks, and the course


async def test_a_check_set_for_a_day_stands_on_lesson_days_until_it_is_recorded(course):
    await course.values((0, "learning:item_label", {"value": "shaky", "next_check": on(5)}, "G02:writing"))
    await course.agree("saturday", "sunday")
    await course.chat(6)
    assert (await course.chat(6))[Kind.TIME_TO_JUDGE] == [
        "the check of G02 (writing) was set for Sat 2027-03-13 and is not recorded yet"]
    assert Kind.TIME_TO_JUDGE not in await course.chat(7)                          # a Monday: no lesson
    assert Kind.TIME_TO_JUDGE not in await course.chat(19)                         # a Saturday, two weeks gone
    await course.chat(6)
    await course.wrote((await course.turn()).coaching("sitting", item(
        "set", attribute="learning:item_label", key="G02:writing", fields={"value": "known_use"})))
    assert Kind.TIME_TO_JUDGE not in await course.chat(6)


async def test_two_checks_without_gain_stand_until_the_course_goes_on(course):
    await course.values((3, "check_progress", {"value": "no_gain"}, None))
    assert Kind.NO_GAIN not in await course.chat(3)
    await course.values((3, "bound_for", {"value": "plateau"}, None))
    assert Kind.NO_GAIN in await course.chat(3) and Kind.NO_GAIN not in await course.chat(4)
    await course.chat(3)
    await course.values((3, "bound_for", {"value": "plan"}, None))
    assert Kind.NO_GAIN not in await course.chat(3)


async def test_the_first_lessons_ask_how_it_suits_them_on_three_evenings_and_no_more_once_it_is_known(course):
    for day in range(5):
        await course.held(day)
        assert (Kind.FIRST_WEEKS in await course.chat(day)) is (day >= 2), day
    assert Kind.FIRST_WEEKS not in await course.chat(5)
    await course.values((3, "engagement", {"text": "Toy word"}, None))
    assert Kind.FIRST_WEEKS not in await course.chat(4)


async def test_a_sixth_lesson_ends_the_first_weeks(course):
    await course.held(0, 1, 2, 3, 4, 5)
    assert Kind.FIRST_WEEKS not in await course.chat(5)


async def test_two_units_closed_ask_for_a_look_back_until_the_review(course):
    await course.agree(*ALWAYS)
    for n, day in ((2, 10), (3, 20)):
        assert Kind.LOOK_BACK not in await course.chat(day)
        await course.plan([{"what": f"Toy line of {n}"}], unit=f"u{n}")
    [fact] = (await course.chat(21))[Kind.LOOK_BACK]
    assert "Mon 2027-03-08, when its first unit opened, 3 weeks" in fact and fact.endswith("closed since: 2")
    assert Kind.LOOK_BACK not in await course.chat(28)                             # a week of it is enough
    await course.chat(21)
    await course.values((21, "last_replan", {"mode": "review", "changed": "Toy change"}, None))
    assert Kind.LOOK_BACK not in await course.chat(21)
    assert Kind.LOOK_BACK in await course.chat(21 + 56)                            # eight weeks later, by the days alone


async def test_no_rhythm_is_agreed_until_one_is_recorded(course):
    await course.values((1, "programme_plan", {"plan": "plan-9", "version": 1}, None))
    assert Kind.NO_RHYTHM in await course.chat(1) and Kind.NO_RHYTHM not in await course.chat(4)
    await course.open()
    assert Kind.NO_RHYTHM in await course.chat(4)
    await course.agree("monday")
    assert Kind.NO_RHYTHM not in await course.chat(4)


# ----------------------------------------------------------------------------- the learner's own days


def _talk(day, told=0, **fields):
    return told, "situations", {"text": "Toy counter", "date": on(day), **fields}, "situ-1"


async def test_a_talk_ahead_comes_up_once_in_its_two_weeks_and_once_more_in_its_last(course):
    await course.values(_talk(20))
    await course.agree("monday", "wednesday", "saturday")                          # days 7, 9, 12, 14, 16, 19
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (5, 6, 7, 8)] == [False, False, True, False]
    assert (await course.chat(7))[Kind.REAL_TALK_AHEAD] == [
        '"Toy counter" is on Sun 2027-03-28, in 13 days; agreed lessons before it: 6; no call reviewed yet']
    await course.held(7)
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (7, 9, 12)] == [False, False, False]
    assert (await course.chat(14))[Kind.REAL_TALK_AHEAD] == [
        '"Toy counter" is on Sun 2027-03-28, in 6 days; agreed lessons before it: 3; no call reviewed yet']
    await course.open()
    assert "agreed lessons before it: 2;" in (await course.chat(14))[Kind.REAL_TALK_AHEAD][0]
    await course.wrote((await course.turn()).lesson("close", line_ran="yes"))
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (14, 16, 19, 20)] == [False] * 4


async def test_a_talk_ahead_with_no_lesson_agreed_comes_on_the_first_three_days_of_each_time(course):
    await course.values(_talk(20))
    assert [day for day in range(1, 21) if Kind.REAL_TALK_AHEAD in await course.chat(day)] == [6, 7, 8, 13, 14, 15]
    assert (await course.chat(13))[Kind.REAL_TALK_AHEAD] == [
        '"Toy counter" is on Sun 2027-03-28, in 7 days; no call reviewed yet']
    await course.chat(17)
    await course.open()                                                            # a lesson nobody agreed
    assert Kind.REAL_TALK_AHEAD in await course.chat(17)


async def test_a_talk_told_of_late_waits_a_day_and_one_with_an_outcome_is_over(course):
    await course.agree(*ALWAYS)
    await course.values(_talk(5, told=2))
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (2, 3, 4, 5)] == [False, True, True, False]
    assert "in 1 day; agreed lessons before it: 1;" in (await course.chat(4))[Kind.REAL_TALK_AHEAD][0]
    await course.values(_talk(5, told=2, outcome="Toy end"))
    assert Kind.REAL_TALK_AHEAD not in await course.chat(3)


async def test_of_two_talks_each_has_its_time_and_one_that_is_moved_or_dropped_has_it_no_more(course):
    async def put(op, day, **fields):
        dated = {"date": on(day).isoformat()} if day else {}
        await course.wrote((await course.turn()).coaching("start", item(op, attribute="situations",
                                                                        fields={**dated, **fields}, **named)))

    await course.agree(*ALWAYS)
    named = {}
    await course.chat(0)
    await put("add", 5, text="Toy counter")
    await put("add", 9, text="Toy desk")
    first, second = (await course.chat(3))[Kind.REAL_TALK_AHEAD]
    assert first.startswith('"Toy counter" is on Sat 2027-03-13, in 2 days; agreed lessons before it: 2;')
    assert second.startswith('"Toy desk" is on Wed 2027-03-17, in 6 days; agreed lessons before it: 6;')
    named = {"key": "situ-1"}
    await put("set", 30, text="Toy counter")
    named = {"key": "situ-2"}
    await put("set", 0, status="ended")
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (3, 4, 15, 16)] == [False, False, False, True]
    assert (await course.chat(16))[Kind.REAL_TALK_AHEAD][0].startswith('"Toy counter" is on Wed 2027-04-07, in 14 days;')


async def test_how_far_a_talk_is_goes_by_the_learners_day(course):
    """Half past midnight is the evening before."""
    await course.agree(*ALWAYS)
    await course.values(_talk(3))
    await course.chat(2)
    course.clock.now = course.clock.now.replace(hour=23, minute=30)                # 00:30 of the talk's date in Berlin
    [fact] = _facts((await course.turn()).start.cards)[Kind.REAL_TALK_AHEAD]
    assert fact.startswith('"Toy counter" is on Thu 2027-03-11, in 1 day;')
    course.clock.now = (course.clock.now + timedelta(days=1)).replace(hour=5)
    assert Kind.REAL_TALK_AHEAD not in _facts((await course.turn()).start.cards)


def _pause(start, end):
    fields = {"start": on(start), "span_kind": "pause", "break_kind": "ordinary", "practice": "a_little", "contact": "unsaid"}
    return start, "pauses", {**fields, **({"resumes_on": on(end)} if end is not None else {})}, "brk-1"


async def _talk_days(course, last):
    return [day for day in range(1, last + 1) if Kind.REAL_TALK_AHEAD in await course.chat(day)]


@pytest.mark.parametrize("start,end,days", [
    (4, 9, [9, 10, 11, 13, 14, 15]),        # over the first day of the first time
    (7, 10, [6, 10, 11, 13, 14, 15]),       # within it: two of its three days were left
    (9, 11, [6, 7, 8, 13, 14, 15]),         # after it: it had its days
    (4, 12, [13, 14, 15]),                  # a day before the last week: that week's alone
    (4, 17, [17, 18, 19]), (4, 20, []), (4, None, [])])
async def test_a_talk_ahead_is_silent_in_a_pause_and_its_time_begins_when_the_pause_ends(course, start, end, days):
    await course.values(_talk(20), _pause(start, end))
    assert await _talk_days(course, 20) == days


async def test_after_a_pause_a_talk_ahead_waits_for_the_agreed_lesson(course):
    await course.values(_talk(20), _pause(4, 17))
    await course.agree("monday", "saturday")                                       # days 7, 12, 14, 19
    assert await _talk_days(course, 20) == [19]


async def test_with_no_lesson_agreed_a_talk_ahead_stands_three_days_or_until_a_lesson_is_held(course):
    await course.values(_talk(20))
    assert await _talk_days(course, 12) == [6, 7, 8]
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (13, 14)] == [True, True]
    await course.open()
    assert Kind.REAL_TALK_AHEAD in await course.chat(14)
    await course.wrote((await course.turn()).lesson("close", line_ran="yes"))
    assert [Kind.REAL_TALK_AHEAD in await course.chat(day) for day in (14, 15)] == [False, False]


@pytest.mark.parametrize("left,days", [(12, [3, 4, 5, 7, 8, 9]), (11, [6, 7, 8]), (10, [5, 6, 7]), (9, [4, 5, 6]), (8, [3, 4, 5]), (7, [3, 4, 5])])
async def test_a_talk_told_of_eight_to_eleven_days_before_comes_up_in_its_last_week_alone(course, left, days):
    await course.values(_talk(2 + left, told=2))
    assert await _talk_days(course, 2 + left) == days


async def test_a_talk_ahead_says_when_the_last_call_was_reviewed_and_an_event_is_no_talk(course):
    await course.agree(*ALWAYS)
    await course.values((0, "events", {"text": "Toy trip", "date": on(4)}, "evt-1"))
    assert Kind.REAL_TALK_AHEAD not in await course.chat(2)
    await course.seed(EvidenceRecord(env("ev-901", RecordKind.EVIDENCE, on(1), 1), "learning:call_task", {"held": "yes"},
                                     EvidenceSource("file_quote", file="projects/toy/calls/toy.md")))
    await course.values(_talk(4))
    assert (await course.chat(2))[Kind.REAL_TALK_AHEAD][0].endswith("; last call reviewed Tue 2027-03-09")


@pytest.mark.parametrize("day,said", [(3, False), (4, True), (6, True), (7, False)])
async def test_the_day_of_a_situation_goes_by_for_three_days(course, day, said):
    await course.values((0, "situations", {"text": "Toy counter", "date": on(3)}, "situ-1"))
    course.keep_words(word("W1", due=on(1)))
    found = await course.chat(day)
    assert found.get(Kind.DAY_PASSED) == ([
        '"Toy counter" was dated Thu 2027-03-11, and no outcome of it is recorded'] if said else None)
    if day == 6:
        assert Kind.DAY_PASSED in _facts((await course.day(on(day))).cards)        # the day's message too
        await course.values((4, "situations", {"text": "Toy counter", "date": on(3), "outcome": "Toy end"}, "situ-1"))
        assert Kind.DAY_PASSED not in await course.chat(day)


async def test_a_quiet_life_is_said_a_week_long_every_three_weeks_while_lessons_go_on(course):
    await course.agree(*ALWAYS)
    await course.values((1, "situations", {"text": "Toy counter"}, "situ-1"))
    assert Kind.LIFE_QUIET not in await course.chat(23)                            # no lessons went on
    await course.held(0, 14, 18, 30, 38)
    assert [Kind.LIFE_QUIET in await course.chat(day) for day in (21, 22, 28, 29, 41, 43)] == [
        False, True, True, False, False, True]
    await course.values((43, "events", {"text": "Toy trip"}, "evt-1"))
    assert Kind.LIFE_QUIET not in await course.chat(43)


async def test_lessons_missed_while_the_words_go_on(course):
    await course.held(0)
    await course.agree("wednesday", "thursday")
    words = [word("W1", due=on(9), history=tuple(HistoryEntry(on(n), PASS) for n in (1, 3)))]
    course.keep_words(*words)
    for day in (2, 3):                                                             # each day's message invites
        await course.day(on(day))
    assert Kind.LESSONS_MISSED not in await course.chat(3)                         # one of them missed
    [fact] = (await course.chat(4))[Kind.LESSONS_MISSED]
    assert fact.startswith("2 agreed lessons in a row were not held (Wed 2027-03-10, Thu 2027-03-11)")
    assert Kind.LESSONS_MISSED not in await course.chat(7)
    course.keep_words(word("W1", due=on(9)))
    assert Kind.LESSONS_MISSED not in await course.chat(4)                         # silence on everything
    course.keep_words(*words)
    await course.open()
    assert Kind.LESSONS_MISSED not in await course.chat(4)


async def test_a_smaller_days_message_says_that_the_last_ones_stand_unanswered(course):
    course.keep_words(word("W1", due=on(1)))
    await course.chat(0)
    found = [set(_facts((await course.day(on(day))).cards)) for day in (3, 4, 6, 7)]
    assert [Kind.NUDGE_UNANSWERED in kinds for kinds in found] == [False, True, True, False]
    assert Kind.DAILY_WORDS not in found[1]


async def test_a_word_known_in_its_rounds_alone(course):
    rounds = tuple(HistoryEntry(on(n), PASS) for n in (1, 5))
    course.keep_words(word("W1", step=2, due=on(20), history=rounds, corrected=on(6)),
                      word("W2", step=2, due=on(20), history=rounds[:1], corrected=on(6)))
    assert (await course.chat(6))[Kind.KNOWN_THERE_ONLY] == [
        'W1 "toy W1" was right in its last 2 rounds and had to be put right in a talk on Sun 2027-03-14']
    assert Kind.KNOWN_THERE_ONLY not in await course.chat(7)
    course.keep_words(word("W1", step=2, due=on(20), history=rounds, corrected=on(6), said_in_call=on(7)))
    await course.agree(*ALWAYS)
    assert Kind.KNOWN_THERE_ONLY not in await course.chat(8)


# ----------------------------------------------------------------------------- what the answers show


PATTERNS = {
    Kind.RIGHT_ON_PAPER: ([(1, "G01", W, True), (8, "G01", W, True), (9, "G01", S, False), (16, "G01", S, False)], 16,
                          (17, "G01", S, True)),
    Kind.DOES_NOT_COME: ([(1, "G01", W, False), (8, "G01", W, True), (9, "G01", W, False), (16, "G01", W, False),
                          (24, "G01", W, False)], 24, (25, "G01", W, True)),
    Kind.NOW_AND_THEN: ([(1, "G07", W, True), (8, "G07", W, False), (15, "G07", W, True)], 15, None),
    Kind.ONLY_IN_TRANSCRIPT: ([(1, "G01", W, True), (8, "G01", S, False)], 8, (9, "G01", W, False)),
    Kind.SOUND: ([(1, "S01", S, False), (8, "S01", S, False), (15, "S01", S, False)], 15, (16, "S01", S, True)),
}


@pytest.mark.parametrize("kind", PATTERNS)
async def test_a_things_answers_show_one_pattern_from_its_last_day_on(course, kind):
    answers, since, after = PATTERNS[kind]
    of_things = set(PATTERNS)
    await course.answers(*answers[:-1])
    assert kind not in await course.chat(since)                                    # one answer less
    await course.answers(*answers)
    found = await course.chat(since)
    assert of_things & set(found) == {kind} and answers[0][1] in found[kind][0]
    assert kind not in await course.chat(since + 1)                                # no lesson that day
    await course.agree(*ALWAYS)
    assert kind in await course.chat(since + 13) and kind not in await course.chat(since + 14)
    if after is None:                                                              # it is let go
        await course.values((since + 1, "let_go", {"thing": answers[0][1]}, "letgo-1"))
    else:
        await course.answers(*answers, after)
    assert kind not in await course.chat(since + 2)


async def test_mistakes_that_stood_for_two_months_with_nothing_new(course):
    old = [(day, thing, W, False) for thing in ("G01", "G02", "G03") for day in (1, 30, 62)]
    await course.answers(*old[:-1])
    assert Kind.STANDING_STILL not in await course.chat(62)
    await course.answers(*old)
    assert "G01, G02, G03" in (await course.chat(62))[Kind.STANDING_STILL][0]
    assert Kind.STANDING_STILL not in await course.chat(63)
    await course.answers(*old, (60, "G09", W, True))                               # something new has come
    assert Kind.STANDING_STILL not in await course.chat(62)


def _check(day, score):
    return day, "learning:check_task", {"task": "CHK01", "skill": W, "score": score, "max": 3}


async def test_a_check_task_that_gave_less_or_an_evening_that_lost_three_things(course):
    await course.answers(_check(1, 2), _check(20, 2))
    assert Kind.CAME_OUT_WORSE not in await course.chat(20)
    await course.answers(_check(1, 2), _check(20, 1))
    assert (await course.chat(20))[Kind.CAME_OUT_WORSE] == [
        "check task CHK01 (writing) gave 1 of 3 on Sun 2027-03-28, after 2 of 3 on Tue 2027-03-09"]
    assert Kind.CAME_OUT_WORSE not in await course.chat(21)
    things = ("G01", "G02", "G03")
    await course.answers(*((day, thing, W, day == 22) for day in (22, 25) for thing in things))
    assert "3 items that were right the time before" in (await course.chat(25))[Kind.CAME_OUT_WORSE][0]
    assert Kind.CAME_OUT_WORSE not in await course.chat(26)


def _attempt(day, help_):
    return day, "learning:can_do_attempt", {"can_do": "CD001", "skill": W, "help": help_}


async def test_a_can_do_that_came_with_help_at_last(course):
    await course.answers(_attempt(1, "not_done"), _attempt(10, "with_help"))
    assert Kind.LESS_HELP not in await course.chat(10)                             # nine days are no weeks
    await course.answers(_attempt(1, "not_done"), _attempt(15, "with_help"))
    assert "CD001 (writing) was not managed even with help on Tue 2027-03-09" in (
        await course.chat(15))[Kind.LESS_HELP][0]
    assert Kind.LESS_HELP not in await course.chat(16)
    await course.agree(*ALWAYS)
    assert Kind.LESS_HELP in await course.chat(16)
    await course.answers(_attempt(1, "not_done"), _attempt(15, "with_help"), _attempt(16, "alone"))
    assert Kind.LESS_HELP not in await course.chat(16)


async def test_a_thing_right_and_unseen_for_six_weeks_comes_on_the_next_lesson_day(course):
    await course.answers((1, "G01", W, True), (1, "G02", W, False))
    assert Kind.LONG_UNSEEN not in await course.chat(43)                           # no lesson that day
    await course.agree(*ALWAYS)
    assert [Kind.LONG_UNSEEN in await course.chat(day) for day in (42, 43, 45, 46)] == [False, True, True, False]
    assert (await course.chat(43))[Kind.LONG_UNSEEN] == [
        "G01 was right the last time, on Tue 2027-03-09, and has had no recorded answer since, six weeks now"]


async def test_writing_goes_on_and_nothing_is_spoken(course):
    await course.agree(*ALWAYS)
    await course.held(0)
    typed = [(day, "G01", W, True) for day in (5, 12, 19)]
    await course.answers(*typed)
    assert [Kind.DOES_NOT_SPEAK in await course.chat(day) for day in (20, 21, 27, 28)] == [False, True, False, False]
    await course.answers(*typed, (15, "G02", S, True))
    assert Kind.DOES_NOT_SPEAK not in await course.chat(21)


# ----------------------------------------------------------------------------- all of them together


async def test_an_evening_of_many_facts_hands_over_six_kinds_those_that_began_last(course):
    await course.agree(*ALWAYS)
    await course.held(0, 1, line="u1:l2")
    await course.answers((1, "G08", W, True), (3, "G08", S, False), (2, "G07", W, True), (3, "G07", W, False),
                         (4, "G07", W, True), _check(1, 3), _check(5, 0))
    await course.values((0, "situations", {"text": "Toy counter", "date": on(4)}, "situ-1"),
                        (0, "learning:item_label", {"value": "shaky", "next_check": on(2)}, "G06:writing"),
                        (1, "check_progress", {"value": "no_gain"}, None), (1, "bound_for", {"value": "plateau"}, None))
    found = set(await course.chat(5))
    assert found == {Kind.LESSON_BEGINS, Kind.CAME_OUT_WORSE, Kind.DAY_PASSED, Kind.NOW_AND_THEN, Kind.ONLY_IN_TRANSCRIPT,
                     Kind.TIME_TO_JUDGE}                                           # the check without gain is the oldest


async def test_a_day_of_words_alone_between_two_lessons_brings_none_of_the_courses_cards(course):
    """The learner of an ordinary week: lessons twice, words every day."""
    await course.agree("monday", "thursday")
    await course.held(0, 3, 7)
    await course.answers(*((day, thing, W, day != 3) for day in (0, 3, 7) for thing in ("G01", "G02", "G03")),
                         (4, "G05", S, False), (0, "G05", W, True))
    course.keep_words(*(word(f"W{n}", due=on(n)) for n in range(1, 9)))
    assert [len(await course.chat(day)) for day in (5, 6, 8, 9)] == [0, 0, 0, 0]


async def test_a_phrase_kept_on_a_day_between_two_lessons_is_no_lesson(course):
    """Code opens one to keep it in (`by_code_alone`): it makes no lesson day, and counts among no lessons."""
    await course.held(0, 3)
    await course.answers(*PATTERNS[Kind.NOW_AND_THEN][0][:2], (4, "G07", W, True))
    before = await course.chat(5)
    await course.phrase(await course.turn(), "Toy phrase")
    assert (await course.turn()).start.cards == () and before == {}
    await course.held(6)
    assert "this is lesson 3 of the course" in (await course.chat(6))[Kind.FIRST_WEEKS][0]


async def test_the_cards_cost_a_chats_start_no_read(course, monkeypatch):
    await course.answers(*PATTERNS[Kind.NOW_AND_THEN][0])
    await course.chat(15)
    course.kit.meter.take()
    assert (await course.turn()).start.cards
    reads = course.kit.meter.take()
    monkeypatch.setattr(kernel_hooks, "kinds_of", lambda descriptor, run_kind: ())
    assert not (await course.turn()).start.cards and course.kit.meter.take() == reads


# ----------------------------------------------------------------------------- the same facts in another situation


PAUSE = {"start": on(8), "resumes_on": on(29), "practice": "none", "contact": "unsaid", "break_kind": "ordinary"}


async def test_an_agreed_day_inside_a_pause_is_no_lesson_day(course):
    await course.agree("monday", "thursday")
    await course.held(0, 3, 7)
    await course.answers(*((day, "G01", W, True) for day in (1, 3, 7)))
    await course.values((0, "learning:item_label", {"value": "shaky", "next_check": on(10)}, "G02:writing"),
                        (1, "situations", {"text": "Toy counter"}, "situ-1"), (7, "pauses", PAUSE, "brk-1"))
    assert [set(await course.chat(day)) for day in (10, 14, 21, 24, 28)] == [set()] * 5
    assert Kind.LESSON_BEGINS in await course.chat(31)                             # they are back


async def test_a_fall_or_a_standstill_across_a_pause_is_not_said(course):
    await course.values((7, "pauses", PAUSE, "brk-1"))
    await course.answers(_check(1, 3), _check(31, 1))
    assert Kind.CAME_OUT_WORSE not in await course.chat(31)
    things = ("G01", "G02", "G03")
    await course.answers(*((day, thing, W, day == 7) for day in (7, 31) for thing in things))
    assert Kind.CAME_OUT_WORSE not in await course.chat(31)
    old = [(day, thing, W, False) for thing in things for day in (1, 70)]
    await course.values((40, "pauses", {**PAUSE, "start": on(41), "resumes_on": on(69)}, "brk-2"))
    await course.answers(*old)
    assert Kind.STANDING_STILL not in await course.chat(70)


async def test_a_day_told_of_after_it_was_there_has_been_mentioned(course):
    await course.values((4, "situations", {"text": "Toy counter", "date": on(3)}, "situ-1"))
    assert Kind.DAY_PASSED not in await course.chat(4)


async def test_a_second_go_at_one_unit_closes_no_second_unit(course):
    await course.agree(*ALWAYS)
    for day in (5, 9):
        await course.values((day, "unit_result", {"result": "not_met", "unit": "u1", "attempt": 1 + (day == 9)}, None))
        await course.chat(day)
        await course.plan([{"what": f"Toy line of {day}"}])
    assert Kind.LOOK_BACK not in await course.chat(9)


async def test_a_change_of_plan_is_not_called_a_look_back(course):
    await course.agree(*ALWAYS)
    await course.values((10, "last_replan", {"mode": "triggered", "changed": "Toy change"}, None))
    [fact] = (await course.chat(66))[Kind.LOOK_BACK]
    assert "when its plan was last changed" in fact and "gone over" not in fact


async def test_a_thing_right_twice_running_goes_to_and_fro_no_more(course):
    await course.agree(*ALWAYS)
    answers = PATTERNS[Kind.NOW_AND_THEN][0]
    await course.answers(*answers)
    assert Kind.NOW_AND_THEN in await course.chat(16)
    await course.answers(*answers, (16, "G07", W, True))
    assert Kind.NOW_AND_THEN not in await course.chat(16)


async def test_a_mistake_of_one_transcript_is_over_once_it_is_said_right(course):
    await course.agree(*ALWAYS)
    await course.answers(*PATTERNS[Kind.ONLY_IN_TRANSCRIPT][0], (12, "G01", S, True))
    assert Kind.ONLY_IN_TRANSCRIPT not in await course.chat(13)


@pytest.mark.parametrize("helps", [("with_help", "not_done", "with_help"), ("not_done", "with_help", "not_done", "with_help")])
async def test_help_that_comes_and_goes_is_no_progress(course, helps):
    days = (0, 1, 8, 20)
    await course.answers(*(_attempt(day, help_) for day, help_ in zip(days, helps[:-1])), _attempt(20, helps[-1]))
    assert Kind.LESS_HELP not in await course.chat(20)


async def test_a_parked_item_has_no_check_to_judge(course):
    await course.agree(*ALWAYS)
    await course.values((0, "learning:item_label", {"value": "shaky", "next_check": on(5)}, "G02:writing"))
    assert Kind.TIME_TO_JUDGE in await course.chat(6)
    await course.values((6, "let_go", {"thing": "G02"}, "letgo-1"))
    assert Kind.TIME_TO_JUDGE not in await course.chat(6)


async def test_a_second_lesson_of_one_day_follows_the_first(course):
    for day, names in ((0, ("toy one", "toy left")), (1, ("toy noon", "toy still open"))):
        await course.chat(day)
        await course.open(*(part(name) for name in names))
        await stands(await course.turn(), "p1 finished alone; p2 in work")
        await course.wrote((await course.turn()).lesson("close", line_ran="yes"))
    await course.open(part("toy evening"), part("toy last"))
    [fact] = (await course.chat(1))[Kind.LESSON_BEGINS]
    assert 'on Tue 2027-03-09, left unfinished: "toy still open"' in fact


async def test_after_a_month_without_a_lesson_none_was_the_last(course):
    await course.agree(*ALWAYS)
    await course.held(0)
    assert Kind.LESSON_BEGINS in await course.chat(28) and Kind.LESSON_BEGINS not in await course.chat(29)


async def test_what_a_finished_part_worked_on_is_new_no_more(course):
    await course.open(part("toy phrases", "F01"), part("toy form", "G01"), part("toy talk"))
    await stands(await course.turn(), "p1 finished alone; p2 in work; p3 not reached")
    found = await course.chat(0)
    assert Kind.NEW_WORDS not in found and Kind.NEW_FORM in found
    await stands(await course.turn(), "p1 finished alone; p2 finished alone; p3 in work")
    assert Kind.NEW_FORM not in await course.chat(0)


async def test_a_form_is_said_to_be_new_once_a_lesson_while_the_talk_still_shows_it(course):
    async def with_hint(at):
        return _facts((await course.turn(hints={SIGNAL_CARDS[Kind.NEW_FORM]: at})).start.cards)
    await course.open(part("toy form", "G01"), part("toy talk"))
    before, opened = course.clock.now - timedelta(hours=2), course.clock.now
    assert Kind.NEW_FORM in await with_hint(before)                               # it came in a lesson before this one
    course.clock.now += timedelta(minutes=10)
    assert Kind.NEW_FORM not in await with_hint(opened + timedelta(minutes=5))
    assert Kind.NEW_FORM in _facts((await course.turn()).start.cards)             # a fold took it from the talk


async def test_a_form_that_a_begun_part_of_an_earlier_lesson_worked_on_is_not_new(course):
    async def broken_off(stood):
        await course.open(part("toy form", "G01"), part("toy talk"))
        await stands(await course.turn(), stood)
        await course.wrote((await course.turn()).lesson("close", line_ran="cut_short"))
    await broken_off("p1 not reached; p2 in work")
    await course.chat(2)
    await course.open(part("toy form", "G01"), part("toy talk"))
    assert Kind.NEW_FORM in _facts((await course.turn()).start.cards)
    await stands(await course.turn(), "p1 in work; p2 not reached")
    await course.wrote((await course.turn()).lesson("close", line_ran="cut_short"))
    await course.chat(4)
    await course.open(part("toy form", "G01"), part("toy talk"))
    assert Kind.NEW_FORM not in _facts((await course.turn()).start.cards)


# ----------------------------------------------------------------------------- a level that moved, a course left and opened again


END = {"start": on(8), "resumes_on": on(60), "practice": "none", "contact": "do_not_write", "break_kind": "ordinary",
       "span_kind": "end"}
JUDGING = {Kind.RIGHT_ON_PAPER, Kind.DOES_NOT_COME, Kind.NOW_AND_THEN, Kind.ONLY_IN_TRANSCRIPT, Kind.SOUND, Kind.CAME_OUT_WORSE,
           Kind.STANDING_STILL, Kind.TIME_TO_JUDGE, Kind.LONG_UNSEEN, Kind.LOOK_BACK, Kind.DOES_NOT_SPEAK, Kind.LIFE_QUIET,
           Kind.LESSONS_MISSED, Kind.LESSON_BEGINS}


async def test_a_level_that_moved_is_no_standstill(course):
    await course.agree(*ALWAYS)
    await course.answers(*((day, thing, W, False) for thing in ("G01", "G02", "G03") for day in (1, 30, 62)))
    assert Kind.STANDING_STILL in await course.chat(63)
    await course.seed(value("val-801", "learning:level", {"value": "A2"}, on(62), 700, by="learning:level_change", key=W))
    assert Kind.STANDING_STILL not in await course.chat(63)


async def test_the_plan_of_a_new_level_opens_the_theme_and_starts_the_look_back_anew(course):
    await course.agree(*ALWAYS)
    await course.chat(5)
    await course.plan([{"what": "Toy line two"}], unit="u2")
    await course.values((20, "unit_result", {"result": "met", "unit": "u2", "attempt": 1}, None))
    assert Kind.LOOK_BACK in await course.chat(20)
    await course.values((40, "programme_plan", {"plan": "plan-9", "version": 2}, None),
                        (40, "bound_for", {"value": "unit_plan"}, None))
    found = await course.chat(41)
    assert Kind.LOOK_BACK not in found and Kind.UNIT_MANAGED not in found
    assert found[Kind.THEME_OPEN] == ["the course has its plan since Sat 2027-04-17, and no unit after that has a plan yet"]
    assert "when its plan was last changed" in (await course.chat(40 + 56))[Kind.LOOK_BACK][0]


@pytest.mark.parametrize("ended", [True, False])
async def test_no_card_judges_on_the_first_evenings_of_a_course_opened_again(course, ended):
    """Ended by the learner's word, which the records hold, or closed as a project, of which they hold nothing."""
    await course.agree(*ALWAYS)
    await course.held(0, 3, 7)
    course.keep_words(word("W1", due=on(9), history=(HistoryEntry(on(5), PASS),)))
    await course.values((0, "learning:item_label", {"value": "shaky", "next_check": on(55)}, "G02:writing"),
                        *([(7, "pauses", END, "brk-1")] if ended else []))
    before = [*((day, thing, skill, skill == W) for thing in ("G01", "G02", "G03") for day in (0, 3, 7) for skill in (W, S)),
              *((day, "G07", W, False) for day in (0, 3, 7)), (0, "S01", S, False), (3, "S01", S, False), _check(7, 3)]
    back = [*((60, thing, skill, False) for thing in ("G01", "G02", "G03", "G07") for skill in (W, S)), (60, "S01", S, False),
            _check(60, 0)]
    await course.answers(*before)
    assert not JUDGING & set(await course.chat(60))
    await course.held(60)
    await course.answers(*before, *back)
    assert [JUDGING & set(await course.chat(day)) for day in (60, 61)] == [set(), {Kind.LESSON_BEGINS}]
    await course.held(61, 62)
    found = set(await course.chat(64))                                             # the return is over, the break still told
    assert Kind.DOES_NOT_COME in found and not {Kind.CAME_OUT_WORSE, Kind.LIFE_QUIET, Kind.STANDING_STILL} & found


async def test_the_weeks_of_silence_begin_anew_after_a_break(course):
    await course.agree(*ALWAYS)
    await course.values((0, "situations", {"text": "Toy counter"}, "situ-1"), (7, "pauses", PAUSE, "brk-1"))
    await course.held(0, 3, 7, 30, 34, 38, 42, 46)
    await course.answers(*((day, "G08", W, True) for day in (30, 34, 38, 42, 46)))
    quiet = {Kind.LIFE_QUIET, Kind.DOES_NOT_SPEAK}
    assert [quiet & set(await course.chat(day)) for day in (34, 42, 49)] == [set(), set(), set()]
    found = await course.chat(50)                                                  # three weeks after the pause
    assert quiet <= set(found) and "since Tue 2027-04-06" in found[Kind.LIFE_QUIET][0]


async def test_a_silence_longer_than_the_look_back_still_comes_round(course):
    await course.agree(*ALWAYS)
    days = tuple(range(0, 212, 5))
    await course.held(*days)
    await course.answers(*((day, "G08", W, True) for day in days))
    came = [day for day in range(150, 212) if Kind.DOES_NOT_SPEAK in await course.chat(day)]
    assert came == [day for day in range(150, 212) if day % 21 < 7 and day not in days]
    assert "recorded for 20 weeks and more, and" in (await course.chat(191))[Kind.DOES_NOT_SPEAK][0]


async def test_in_an_old_course_what_an_earlier_unit_worked_on_is_not_new(course):
    await course.held(*range(0, 160, 20))
    await course.chat(150)
    await course.plan([{"what": "Toy line three", "items": ["G01", "G05"]}], unit="u2")
    await course.open()
    assert (await course.chat(150))[Kind.NEW_FORM][0].endswith(": G05")


async def test_one_day_is_said_as_one(course):
    await course.held(0)
    await course.agree("wednesday", "thursday")
    course.keep_words(word("W1", due=on(9), history=(HistoryEntry(on(3), PASS),)))
    for day in (2, 3):
        await course.day(on(day))
    assert (await course.chat(4))[Kind.LESSONS_MISSED][0].endswith("answered on 1 day from the first of them to the last")


@pytest.mark.parametrize("gap", [100, 139, 200])
async def test_an_absence_as_long_as_the_look_back_is_one_until_the_third_lesson(course, gap):
    """The last lesson before it is not read any more once the first one back was held."""
    await course.agree(*ALWAYS)
    back = 14 + gap
    await course.held(0, 7, 14, back)
    await course.values((0, "learning:item_label", {"value": "shaky", "next_check": on(back)}, "G02:writing"))
    assert Kind.TIME_TO_JUDGE not in await course.chat(back + 1)
    await course.held(back + 1)
    assert Kind.TIME_TO_JUDGE not in await course.chat(back + 2)
    await course.held(back + 2)
    assert Kind.TIME_TO_JUDGE in await course.chat(back + 3)


async def test_lessons_missed_in_one_row_are_said_once_however_long_it_grows(course):
    await course.held(0)
    await course.agree("monday", "thursday")
    came = []
    for day in range(1, 32):
        course.keep_words(word("W1", due=on(day), history=tuple(HistoryEntry(on(n), PASS) for n in range(1, day))))
        await course.day(on(day))
        came += [day] if Kind.LESSONS_MISSED in await course.chat(day) else []
    assert came == [8, 9, 10]                                                      # the second was missed on day 7


async def test_lessons_never_begun_are_not_missed_for_ever(course):
    """One agreed day a week: each week's miss is the second of those still read, and four weeks end it."""
    await course.agree("monday")
    came = []
    for day in range(1, 50):
        course.keep_words(word("W1", due=on(day), history=tuple(HistoryEntry(on(n), PASS) for n in range(1, day))))
        await course.day(on(day))
        came += [day] if Kind.LESSONS_MISSED in await course.chat(day) else []
    assert came and max(came) <= 28


async def test_the_look_back_counts_from_a_plan_that_changed_the_course_and_not_from_its_first(kit_db):
    """Whatever version it came into force as: a first plan may be the check's second, a new one a first."""
    course = await Weeks(kit_db).begin([])
    await course.agree(*ALWAYS)
    await course.values((1, "programme_plan", {"plan": "plan-9", "version": 2}, None))
    await course.chat(2)
    await course.plan([{"what": "Toy line one"}])
    await course.held(3, 30, 50)
    assert "when its first unit opened" in (await course.chat(58))[Kind.LOOK_BACK][0]
    await course.values((58, "programme_plan", {"plan": "plan-19", "version": 1}, None))
    assert Kind.LOOK_BACK not in await course.chat(59)


async def test_a_form_missed_under_its_own_id_and_as_a_typical_mistake_is_one_thing(course):
    await course.wrote((await course.turn()).coaching("start", item("set", attribute="learning:language", value="es")))
    typical = "learning:error", {"mistake": "XL001", "skill": W}                          # of G01
    await course.answers((1, *typical), (8, "G01", W, True), (9, *typical), (16, "G01", W, False), (24, *typical))
    [fact] = (await course.chat(24))[Kind.DOES_NOT_COME]
    assert "G01" in fact and "XL001" not in fact
