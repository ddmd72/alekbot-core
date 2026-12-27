"""An assessment of the learner and the cards that may come in it (`domain/coaching_types/learning/assessment.py`): from the
course's records, through the hooks composition joins, to the shipped cards the installed pilot asks about and places. The
engine is a fake. Every value is a marker."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from src.domain.code_signal import CodeSignal
from src.domain.coaching_types.learning.assessment import ASSESSMENT, assessment_going_on, mode_now
from src.domain.coaching_types.learning.learning_signal import SIGNAL_CARDS, SignalKind
from src.domain.llm import ToolCall
from src.domain.moment_playbook import load_moment_playbook
from src.domain.playbook import PlaybookEvent
from src.infrastructure.delegation_engine import DELEGATE_TOOL_NAME, ToolResult
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_day import _Judge, _pilot

STAGE = "learning-words"
IN_ASSESSMENT = {
    "learner": """freezes-at-the-samples asks-if-right-during-a-check does-not-want-to-be-tested first-message
        started-before says-and-shows-differ goal-too-vague asks-their-level outside-result-differs
        puts-off-speaking spoke-a-lot-meanwhile sudden-leap""",
    "answer": """unclear-meaning misread part-left-out went-round ready-made-phrase right-where-two-answers-were-possible
        answers-by-voice slips-of-typing-and-accents""",
    "tutor": "broke-down-on-something-harder claims-more-than-shown",
    "lesson": "placed-wrong time-to-judge check-came-out-worse no-gain-for-weeks mistake-only-in-the-transcript",
}
# Speaks for an early lesson, and none comes before the assessment is over: it waits for the lessons.
EARLY_LESSON = "wants-to-start-at-once"
OWN_RUNS = {PlaybookEvent.COMEBACK: "week-of-silence", PlaybookEvent.PAUSE_NOTE: "long-pause-note",
            PlaybookEvent.WELCOME_BACK: "the-agreed-day-back", PlaybookEvent.CALL_REPORT: "call-report-in"}
JUDGE_DUE, WORD_FAILS = (CodeSignal(f"learning:{kind.value}", f"Toy fact of {kind.value}.")
                         for kind in (SignalKind.TIME_TO_JUDGE, SignalKind.WORD_LEECH))


def _shipped(table):
    return load_moment_playbook(load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)[0]).tables[table]


@pytest.mark.parametrize("bound, going_on", [
    (None, False), ("start", False), ("intake", True), ("goals", False), ("unit_plan", False),
    ("learning:early_check", False)])
def test_an_assessment_is_the_intake_and_no_other_step(bound, going_on):
    held = facts(*([value("b1", "bound_for", {"value": bound})] if bound else []))
    assert assessment_going_on(held) is going_on
    assert mode_now(held) == (ASSESSMENT if going_on else None)


def test_the_shipped_cards_of_an_assessment_are_these_and_each_exists():
    marked = [m for m in _shipped("moments") if ASSESSMENT in m.name.mode.values]
    assert {(m.card_list, m.name.moment) for m in marked} == {
        (card_list, name) for card_list, names in IN_ASSESSMENT.items() for name in names.split()}
    assert len(marked) == 27
    [early] = [m for m in _shipped("moments") if m.name.moment == EARLY_LESSON]
    assert early.card_list == "learner" and early not in marked
    assert {m.name.moment for m in _shipped("events") if ASSESSMENT in m.name.mode.values} == set(OWN_RUNS.values())


class Asked:
    """One run's start as Smart takes it: the course's own hooks, the installed pilot, the mode the run's start gives."""

    def __init__(self, monkeypatch, *favoured):
        self.ranker = _Judge(*favoured)
        self.pilot = _pilot(monkeypatch, self.ranker)

    async def __call__(self, start, *, owner=True, events=()):
        self.trace = await self.pilot.begin(
            user_id=USER, slug=SLUG, project_type="learning", generation=1, title="Toy course", run_origin="chat",
            owner_turn=owner, mode=start.mode or STAGE, signals=start.cards, learning_state=start.summary, events=events,
            sitting_open=start.sitting_open)
        await self.pilot.rank_run_start(self.trace, "Toy words", {}, account_id="acct-toy")
        self.text = (await self.pilot.place(self.view, [*self.trace.note_pointers, *self.trace.event_pointers],
                                            self.trace)).text
        return self

    async def view(self, call):
        """The tree this run is served, as the workspace shows it."""
        file = self.pilot.served_playbook(self.trace).get(call.args["path"])
        return ToolResult(name=call.name, result_str=file.text if file is not None else "no such file", failed=file is None)

    @property
    def names(self):
        return {item_.key.split(":", 1)[1].split("_by_")[0] for _, _, request in self.ranker.calls
                for table in request.tables for item_ in table.items}


@pytest.fixture
async def in_intake(kit_db):
    return await LessonWorld(kit_db).begin((), bound_for="intake")


async def _start(world, *, is_open=False, cards=()):
    return replace((await world.turn()).start, sitting_open=is_open, cards=cards)


async def test_in_an_intake_only_its_cards_are_asked_whatever_brings_them(in_intake, monkeypatch):
    said = {m.name.moment for m in _shipped("moments")
            if ASSESSMENT in m.name.mode.values and "owner-message" in m.name.input.values}
    assert len(said) == 23 and EARLY_LESSON not in said
    for is_open, cards, more in ((False, (), set()), (True, (), set()), (True, (WORD_FAILS,), set()),
                                 (True, (WORD_FAILS, JUDGE_DUE), {"time-to-judge"})):
        got = await Asked(monkeypatch, "form-wrong", "main-thing-untried", "word-keeps-failing", EARLY_LESSON)(
            await _start(in_intake, is_open=is_open, cards=cards))
        assert got.names == said | more
        assert got.trace.placed == [] and got.text == "" and got.trace.selector_failures == []     # none fits: none comes


async def test_after_the_intake_the_same_message_asks_every_card_as_before(in_intake, monkeypatch):
    await in_intake.acquainted()
    turn = await in_intake.turn()
    assert turn.start.mode == ASSESSMENT                               # until the intake's own end is written
    await in_intake.wrote(turn.coaching("goals", item("set", attribute="bound_for", value="unit_plan")))
    start = await _start(in_intake, is_open=True, cards=(WORD_FAILS, JUDGE_DUE))
    assert start.mode is None
    got = await Asked(monkeypatch, "form-wrong", "main-thing-untried")(start)
    at_hand = {m.name.moment for m in _shipped("moments")
               if m.title and m.name.input.values & {"owner-message", "lesson-state"}}
    assert got.names == at_hand | {"word-keeps-failing", "time-to-judge"}
    assert {path.rsplit("/", 1)[-1].split("_by_")[0] for path in got.trace.placed} == {"form-wrong", "main-thing-untried"}


async def test_a_card_of_an_assessment_comes_whole_and_a_counted_one_with_its_fact(in_intake, monkeypatch):
    got = await Asked(monkeypatch, "freezes-at-the-samples", "time-to-judge")(
        await _start(in_intake, cards=(WORD_FAILS, JUDGE_DUE)))
    assert set(got.trace.placed) == {SIGNAL_CARDS[SignalKind.TIME_TO_JUDGE], next(
        m.path for m in _shipped("moments") if m.name.moment == "freezes-at-the-samples")}
    assert JUDGE_DUE.line() in got.text and WORD_FAILS.line() not in got.text


async def test_the_run_is_served_no_other_card_and_a_tool_result_asks_none(in_intake, monkeypatch):
    got = await Asked(monkeypatch)(await _start(in_intake))
    served = got.pilot.served_playbook(got.trace).files
    assert {p for p in served if p.startswith("playbook/moments/") and not p.endswith("index.md")} == {
        m.path for m in _shipped("moments") if ASSESSMENT in m.name.mode.values}
    calls = len(got.ranker.calls)
    call = ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web", "query": "toy"})
    await got.pilot.result_guidance(got.trace, got.view, call, ToolResult(name="search_web", result_str="Toy."),
                                    account_id="acct-toy")
    assert len(got.ranker.calls) == calls


@pytest.mark.parametrize("event", list(OWN_RUNS))
@pytest.mark.parametrize("mode", [ASSESSMENT, None])
async def test_the_runs_a_course_starts_itself_keep_their_one_hint_in_an_assessment(in_intake, monkeypatch, event, mode):
    start = replace(await _start(in_intake), mode=mode)
    got = await Asked(monkeypatch, "")(start, owner=False, events=(event,))
    [placed] = got.trace.placed
    assert placed.startswith(f"playbook/events/{OWN_RUNS[event]}_for_") and got.ranker.calls == []
    assert got.pilot.playbook.get(placed).text.split("\n\n", 1)[1].strip() in got.text
