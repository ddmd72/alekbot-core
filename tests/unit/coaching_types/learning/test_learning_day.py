"""The daily message of a Learning course, from the records to the run code starts (COACHING_PLATFORM_RFC §5.4, §5.5.4):
what is due stands in it, and each card whose moment code counts (`coaching_types/learning/cards.py`) is pending from its
fact to that fact's end. Whole runs over the real day task and the hooks composition joins (`day_course.py`); in its own
file because its subject is one run across the row (`practice.py`), the sections (`views.py`) and the cards. Every value
is a marker."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition import playbook_pilot_setup
from src.domain.coaching.day_message import DayMessage
from src.domain.coaching.day_plan import DayRow
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN
from src.domain.coaching_types.learning.cards import CARDS
from src.domain.coaching_types.learning.learning_signal import SIGNAL_CARDS, SignalKind
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.domain.llm import ToolCall
from src.domain.ranking import Judgement
from src.domain.turn_event import TURN_EVENT_KEY
from src.infrastructure.delegation_engine import DELEGATE_TOOL_NAME, ToolResult
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.fake_ranker import FakeRanker
from tests.support.learning_kit import facts, word
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.coaching_types.learning.test_lesson_plan import part, plan, stands

FAIL, PASS = WordResult.FAIL, WordResult.PASS
MONDAY, TUESDAY, WEDNESDAY = DAY, DAY + timedelta(days=1), DAY + timedelta(days=2)
DAILY, FAILING, NOTHING, OFFER = (f"learning:{kind.value}" for kind in (
    SignalKind.DAILY_WORDS, SignalKind.WORD_LEECH, SignalKind.NOTHING_DUE, SignalKind.LESSON_OFFER))


def _ago(days):
    return DAY - timedelta(days=days)


def _answers(*results, first=20):
    return tuple(HistoryEntry(_ago(first - 2 * n), r) for n, r in enumerate(results))


STUCK = _answers(PASS, FAIL, FAIL, FAIL)


@pytest.fixture
async def course(kit_db):
    """A course whose first evening was held on DAY and left a phrase, so that a day with no word due has something to
    recall; G01 of its line was answered, the line was cut short, a homework was set. An evening from before calls were
    owed, as each here whose homework waits (`of_before`): the homework of a lesson that has a call is that call."""
    held = await DayCourse(kit_db).begin([{"what": "Toy line one", "items": ["G01", "G02", "G03"]},
                                          {"what": "Toy line two", "items": ["G04", "G05"]}])
    turn = await held.turn()
    await held.wrote(turn.lesson("open"))
    await held.phrase(turn, "Toy phrase")
    await held.wrote(turn.lesson("record", evidence=[verdict("G01")]))
    await held.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy homework"))
    held.of_before()
    return held


def _kinds(run):
    return [card.kind for card in run.cards]


# ----------------------------------------------------------------------------- the cards, from their fact to its end


async def test_words_due_bring_their_card_and_with_none_due_a_free_day_brings_the_other(course):
    course.keep_words(word("W1", due=_ago(2)))
    assert _kinds(await course.day(TUESDAY)) == [DAILY]
    course.keep_words(word("W1", due=DAY + timedelta(days=9)))
    assert _kinds(await course.day(WEDNESDAY)) == [NOTHING]
    assert (await course.turn()).start.cards == ()                     # both are the day's message's alone


async def test_an_agreed_day_brings_the_invitation_and_a_lesson_held_takes_it_away(course):
    await course.agree("tuesday", "wednesday")
    course.keep_words(word("W1", due=DAY + timedelta(days=9)))
    offered = await course.day(TUESDAY)
    assert _kinds(offered) == [OFFER] and any(line.startswith("sitting offer:") for line in offered.lines)
    course.clock.now += timedelta(hours=22)                                           # Wednesday, before the message
    turn = await course.turn()
    await course.wrote(turn.lesson("open"))
    await course.wrote(turn.lesson("close", line_ran="yes"))
    held = await course.day(WEDNESDAY)
    assert OFFER not in _kinds(held) and NOTHING not in _kinds(held)


async def test_a_lesson_moved_away_takes_the_invitation_with_it(course):
    await course.agree("tuesday")
    course.keep_words(word("W1", due=DAY + timedelta(days=9)))
    await course.wrote((await course.turn()).coaching("client_message", item("add", attribute="agreed_dates", fields={
        "moved_from": TUESDAY.isoformat(), "moved_to": WEDNESDAY.isoformat()})))
    assert _kinds(await course.day(TUESDAY)) == [NOTHING]
    assert _kinds(await course.day(WEDNESDAY)) == [OFFER]


@pytest.mark.parametrize("line", [
    word("W1", due=_ago(1), history=_answers(PASS, FAIL, FAIL)),                                   # not yet stuck
    word("W1", due=_ago(1), history=_answers(PASS, FAIL, FAIL, FAIL, *[PASS] * 10, first=28)),   # learnt since
])
async def test_a_word_that_keeps_failing_stands_in_a_chat_and_the_days_message_until_it_no_longer_does(course, line):
    course.keep_words(word("W1", due=_ago(1), history=STUCK))
    chat, day = (await course.turn()).start.cards, (await course.day(TUESDAY)).cards
    assert [(c.kind, c.subject) for c in chat] == [(FAILING, "W1")] and 'W1 "toy W1"' in chat[0].fact
    assert [c.kind for c in day] == [FAILING, DAILY] and day[0] == chat[0]
    course.keep_words(line)
    assert (await course.turn()).start.cards == ()


async def test_a_pause_brings_no_card_of_the_words(course):
    course.keep_words(word("W1", due=_ago(1), history=STUCK))
    await course.wrote((await course.turn()).coaching("pause", item("add", attribute="pauses", fields={
        "start": DAY.isoformat(), "span_kind": "pause", "break_kind": "ordinary", "practice": "a_little",
        "contact": "unsaid"})))
    for on in (TUESDAY, WEDNESDAY):
        assert _kinds(await course.day(on)) == []


def test_words_that_were_not_read_are_neither_due_nor_none():
    ordinary = DayMessage(DayRow.PRACTICE)
    held = {kind.id: kind.evaluate for kind in CARDS}
    for read, pending in ((None, None), (0, NOTHING), (3, DAILY)):
        seen = replace(facts(**({} if read is None else {"words_due": read})), day_message=ordinary)
        assert [id_ for id_ in (DAILY, NOTHING) if held[id_](seen) is not None] == ([pending] if pending else [])


# ----------------------------------------------------------------------------- what the message is written from


async def test_the_words_of_the_day_stand_with_how_they_went_and_the_way_each_is_asked(course):
    course.keep_words(word("W1", due=_ago(4)), word("W2", due=_ago(1), history=_answers(PASS, FAIL, first=3)),
                      word("W3", due=DAY + timedelta(days=9), history=_answers(PASS, first=1)))
    lines = (await course.day(TUESDAY)).lines
    [going] = [x for x in lines if x.startswith("WORDS → client/words.md")]
    assert "2 due today" in going and "last answered on" in going
    [asked] = [x for x in lines if x.startswith("words due today")]
    assert 'W1 "toy W1"' in asked and asked.index("W1") < asked.index("W2") and "W3" not in asked
    assert all(part[-1] in "<>" for part in asked.split(": ", 1)[1].split(", "))


async def test_each_word_has_the_sign_of_its_own_way_and_the_words_last_missed_are_named(course):
    course.keep_words(word("W1", due=_ago(4)).replace(" · toy W1 · - · - · ", " · toy W1 · - · say · "),
                      word("W2", due=_ago(1), history=_answers(PASS, FAIL, first=3)))
    lines = (await course.day(TUESDAY)).lines
    [asked] = [x for x in lines if x.startswith("words due today")]
    assert asked.endswith('W1 "toy W1" >, W2 "toy W2" <')
    assert any("> from its meaning" in x and "< shown" in x for x in lines)
    [going] = [x for x in lines if x.startswith("WORDS → ")]
    assert going.endswith(': 1, 0 right; missed: W2 "toy W2"')


async def test_a_small_message_says_neither_how_much_waits_nor_what_was_set(course):
    """Smaller, the comeback, a pause's practice and the welcome; of the homework, the last three."""
    course.keep_words(*(word(f"W{n}", due=_ago(n)) for n in range(1, 20)))
    runs = [await course.day(DAY + timedelta(days=n)) for n in (4, 7)]
    await course.wrote((await course.turn()).coaching("pause", item("add", attribute="pauses", fields={
        "start": (DAY + timedelta(days=7)).isoformat(), "span_kind": "pause", "break_kind": "ordinary",
        "practice": "a_little", "contact": "unsaid", "resumes_on": (DAY + timedelta(days=11)).isoformat()})))
    runs += [await course.day(DAY + timedelta(days=n)) for n in (9, 11)]
    assert [run.lines[0] for run in runs] == ["row: practice", "row: comeback", "row: pause practice", "row: welcome"]
    assert not any("due today" in line for run in runs for line in run.lines)
    assert not any("HOMEWORK" in run.note for run in runs[1:])


async def test_a_lesson_open_holds_the_days_message(course):
    course.keep_words(word("W1", due=_ago(1)))
    course.clock.now += timedelta(hours=12)                                         # Tuesday, before the message
    await course.wrote((await course.turn()).lesson("open", lesson_plan=plan(part("toy warm up", "G02"))))
    assert "toy warm up" in (await course.turn()).note
    assert (await course.day(TUESDAY)).answer == {"skipped": "held"}


async def test_what_is_recorded_of_an_earlier_homework_is_not_said_of_the_last_which_waits_on(course):
    first = course.lessons()[0]["id"]

    async def done(outcome):
        await course.wrote((await course.turn()).coaching("sitting", item(
            "observe", kind="learning:homework_done", about=[first], fields={"outcome": outcome})))
    await done("done")
    course.clock.now += timedelta(hours=12)                                         # Tuesday, before the message
    turn = await course.turn()
    await course.wrote(turn.lesson("open"))
    await course.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy second homework"))
    course.of_before()
    assert "HOMEWORK · set on Tue 2027-03-09: nothing recorded of it yet" in (await course.day(WEDNESDAY)).note
    await done("partly")          # the newest is of the first again; each answer of the last weeks is read, so the second waits
    note = (await course.day(WEDNESDAY + timedelta(days=1))).note
    assert "HOMEWORK · set on Tue 2027-03-09: nothing recorded of it yet" in note and "partly" not in note


async def test_homework_answered_in_the_lesson_that_sets_the_next_does_not_hide_the_next(course):
    course.clock.now += timedelta(hours=12)                                         # Tuesday, before the message
    turn = await course.turn()
    await course.wrote(turn.lesson("open", evidence=[{"kind": "homework_done", "fields": {"outcome": "done"}}]))
    await course.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy second homework"))
    course.of_before()
    assert "HOMEWORK · set on Tue 2027-03-09: nothing recorded of it yet" in (await course.day(WEDNESDAY)).note


async def test_what_was_left_of_the_last_lesson_and_its_homework_stand_beside_the_next_line(course):
    note = (await course.day(TUESDAY)).note
    assert "next line of the unit plan in force: u1:l1" in note and "right: G01 · still to come: G02, G03" in note
    assert "HOMEWORK · set on Mon 2027-03-08: nothing recorded of it yet" in note
    await course.wrote((await course.turn()).coaching("sitting", item(
        "observe", kind="learning:homework_done", about=[course.lessons()[0]["id"]], fields={"outcome": "partly"})))
    assert "HOMEWORK · set on Mon 2027-03-08: partly, recorded on" in (await course.day(WEDNESDAY)).note


async def test_what_the_last_plan_did_not_reach_and_a_check_that_is_due_stand_in_the_days_message(course):
    turn = await course.turn()
    await course.wrote(turn.coaching("sitting", item(
        "set", attribute="learning:item_label", key="G04:writing", fields={
            "value": "shaky", "next_check": TUESDAY.isoformat()})))
    await course.wrote(turn.lesson("open", lesson_plan=plan(part("toy warm up", "G02"), part("toy talk", "G05"))))
    turn = await course.turn()
    await course.wrote(turn.lesson("record", evidence=[verdict("G02")]))
    await stands(turn, "p1 finished alone; p2 not reached")
    await course.wrote((await course.turn()).lesson("close", line_ran="cut_short"))
    await course.plan([{"what": "Toy line three", "items": ["G01"]}])                 # G05 is in no line ahead now
    note = (await course.day(TUESDAY)).note
    assert "1 of 2 parts finished" in note and "OPEN POINTS" in note and "G05" in note
    assert "FORMS" in note and "G04 (writing) shaky" in note


async def test_the_day_records_nothing_and_names_no_minutes(course):
    course.keep_words(word("W1", due=_ago(2)))
    run = await course.day(TUESDAY)
    refused = await run.turn.coaching("sitting", item("note", topic="toy", text="toy"))
    assert "nothing was written" in refused.result_str and "minute" not in run.whole


# ----------------------------------------------------------------------------- what the learner asked to work on


async def test_a_wish_of_one_evening_is_in_view_when_the_next_unit_is_planned_and_not_inside_a_lesson(kit_db):
    course = await LessonWorld(kit_db).begin()
    await course.wrote((await course.turn()).coaching(
        "client_message", item("add", attribute="requests", value="Toy wish"),
        item("add", attribute="situations", fields={"text": "Toy counter"}),
        item("add", attribute="interests", value="Toy theme")))
    course.night()
    turn = await course.turn()
    [line] = [x for x in turn.note.split("\n") if x.startswith("ASKED FOR")]
    assert all(said in line for said in ('"Toy wish"', '"Toy counter"', '"Toy theme"'))
    await course.wrote(turn.lesson("open"))
    assert "ASKED FOR" not in (await course.turn()).note


async def test_a_lesson_sees_the_plans_reason_and_a_lines_own_words(kit_db):
    """The unit's plan carries what no id can: a moment of the situation, a phrase no list has."""
    course = await LessonWorld(kit_db).begin([{"what": "Toy line one", "items": ["G01"],
                                               "scene": "Toy moment one; toy meaning no list has"}])
    assert "Toy moment one; toy meaning no list has" in (await course.turn()).note


# ----------------------------------------------------------------------------- from the fact to the placed card


class _Judge(FakeRanker):
    """Full marks for the cards named, none for the rest."""

    def __init__(self, *kinds):
        super().__init__()
        self.kinds = kinds

    def _judge(self, table, item):
        return Judgement((0.0, 0.0, 1.0, 0.0) if any(kind in item.key for kind in self.kinds) else (1.0, 0.0, 0.0, 0.0))


def _pilot(monkeypatch, ranker):
    """The pilot as composition installs it, over the shipped cards and Learning registered."""
    monkeypatch.setenv("PROJECT_PLAYBOOK_PILOT", "1")
    monkeypatch.setenv("PROJECT_PLAYBOOK_RANKING", "1")
    monkeypatch.setattr(playbook_pilot_setup, "GeminiDecisionRankerAdapter", lambda *a, **k: ranker)
    container = SimpleNamespace(workspace_service=None, playbook_pilot=None, prompt_content_store=None)
    return playbook_pilot_setup.install_playbook_pilot(
        container, gemini_api_key="k", signal_cards=playbook_pilot_setup.coaching_signal_cards(REGISTRY)).pilot


async def _placed(pilot, start, **turn):
    """The start of a run as Smart takes it: begin, the one ranking, the placement."""
    async def view(call):
        return ToolResult(name=call.name, result_str=pilot.playbook.get(call.args["path"]).text)
    trace = await pilot.begin(user_id=USER, slug=SLUG, project_type="learning", generation=1, title="Toy course",
                              mode="learning-words", signals=start.cards, learning_state=start.summary, **turn)
    await pilot.rank_run_start(trace, "[System: toy]", turn["context"], account_id="acct-toy")
    return trace, (await pilot.place(view, trace.note_pointers, trace)).text


async def test_a_counted_card_comes_into_the_days_message_by_the_one_ranking_with_its_fact(course, monkeypatch):
    course.keep_words(word("W1", due=_ago(1), history=STUCK))
    run = await course.day(TUESDAY)
    ranker = _Judge("word-keeps-failing")
    pilot = _pilot(monkeypatch, ranker)
    trace, placed = await _placed(pilot, run.turn.start, run_origin=COACHING_DAY_RUN_ORIGIN, owner_turn=False,
                                  context={TURN_EVENT_KEY: run.event.to_context()})
    [(_, _, request)] = ranker.calls                                       # only the cards whose fact stands
    asked = [item.key.split(":", 1)[-1] for table in request.tables for item in table.items]
    assert sorted(k.split("_by_")[0].rsplit("/", 1)[-1] for k in asked) == [
        SignalKind.DAILY_WORDS.value, "message-lands-in-unfinished-talk", SignalKind.WORD_LEECH.value]
    card = SIGNAL_CARDS[SignalKind.WORD_LEECH]
    assert list(trace.placed) == [card] and f"### 1 of 1 · {card}" in placed and run.cards[0].line() in placed
    assert "\nRank:" not in placed and run.cards[1].fact not in placed
    call = ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web", "query": "toy"})
    await pilot.result_guidance(trace, None, call, ToolResult(name="search_web", result_str="Toy."), account_id="acct-toy")
    assert len(ranker.calls) == 1                                          # a tool result of the day's run costs none


async def test_a_day_with_no_card_pending_asks_only_about_the_card_of_the_message_itself(course, monkeypatch):
    course.keep_words(word("W1", due=_ago(1)))
    run = await course.day(TUESDAY)
    ranker = _Judge("daily-words")
    _, placed = await _placed(_pilot(monkeypatch, ranker), replace(run.turn.start, cards=()), owner_turn=False,
                              run_origin=COACHING_DAY_RUN_ORIGIN, context={TURN_EVENT_KEY: run.event.to_context()})
    [(_, _, request)] = ranker.calls
    [asked] = [item.key for table in request.tables for item in table.items]
    assert asked.endswith(":message-lands-in-unfinished-talk_by_day-message_for_learning") and placed == ""


def test_every_declared_card_is_in_the_shipped_tree(monkeypatch, caplog):
    pilot = _pilot(monkeypatch, _Judge())
    assert all(pilot.playbook.get(kind.card_file) is not None for kind in CARDS)
    assert "not in the playbook" not in caplog.text
