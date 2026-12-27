"""The hints of the runs a Learning course starts itself (COACHING_PLATFORM_RFC §5.3.7, §5.7): from the records to the text
placed in the run, over the real day task, the hooks composition joins (`day_course.py`) and the pilot as composition
installs it over the shipped tree. In its own file because its subject is the run without the learner, whatever started
it: which hint is certain, which is ranked, and which general text stays out. Every value is a marker."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from functools import partial

import pytest

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from src.composition import playbook_pilot_setup
from src.domain.coaching.day_message import day_event
from src.domain.coaching.day_plan import DayPlan, DayRow, SittingDay
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.summary_texts import SUMMARY_UNREAD
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN, ProjectView, RunStart
from src.domain.coaching_types.learning.learning_signal import SIGNAL_CARDS, CodeSignal, SignalKind
from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
from src.domain.llm import ToolCall
from src.domain.moment_index import MOMENT_EVENT_OVERRIDES
from src.domain.moment_playbook import load_moment_playbook
from src.domain.playbook import WORKER_RESULT_RUN_ORIGIN, PlaybookEvent, PlaybookGeneration
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent
from src.infrastructure.delegation_engine import DELEGATE_TOOL_NAME, ToolResult
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import word
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse, DayRun
from tests.unit.coaching_types.learning.lesson_world import EVENING, SETTING
from tests.unit.coaching_types.learning.test_call_desk import review
from tests.unit.coaching_types.learning.test_learning_day import _Judge, _pilot

COMEBACK, PAUSE_NOTE, WELCOME, REPORT = (f"playbook/events/{name}_for_learning-or-learning-assessment.md" for name in (
    "week-of-silence", "long-pause-note", "the-agreed-day-back", "call-report-in"))
UNFINISHED = "playbook/moments/message-lands-in-unfinished-talk_by_day-message_for_learning.md"
GENERAL = {event: f"playbook/events/{name}.md" for event, name in (
    (PlaybookEvent.WORKER_RESULT, "worker-result"), (PlaybookEvent.PROJECT_OPENED, "project-opened"),
    (PlaybookEvent.OWNER_RETURNS, "owner-returns"), (PlaybookEvent.FOLD, "after-fold"),
    (PlaybookEvent.MANY_ITEMS, "many-items"), (PlaybookEvent.DELEGATED_RESULT, "specialist-answer"))}
INSTALL = playbook_pilot_setup.install_playbook_pilot
LONG_AGO = datetime(2020, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
async def course(kit_db):
    held = await DayCourse(kit_db).begin()
    held.keep_words(word("W1", due=DAY - timedelta(days=1)), word("W2", due=DAY - timedelta(days=1)))
    return held


class Run:
    """One run's start as Smart takes it over the installed pilot: begin, the one ranking, the placement."""

    def __init__(self, monkeypatch, *favoured, stored=None):
        self.ranker = _Judge(*favoured)
        if stored is not None:
            async def read(user_id, slug):
                return stored
            monkeypatch.setattr(playbook_pilot_setup, "project_generation_reader", lambda sessions: read)
            monkeypatch.setattr(playbook_pilot_setup, "project_history_reader", lambda sessions: None)
            monkeypatch.setattr(playbook_pilot_setup, "install_playbook_pilot",
                                partial(INSTALL, sessions=object()))
        self.pilot = _pilot(monkeypatch, self.ranker)

    async def __call__(self, start, *, origin, message="[System: toy]", context=None, owner=False, kind="learning"):
        async def view(call):
            return ToolResult(name=call.name, result_str=self.pilot.playbook.get(call.args["path"]).text)
        context = context or {}
        self.trace = await self.pilot.begin(
            user_id=USER, slug=SLUG, project_type=kind, generation=0, title="Toy course", run_origin=origin,
            owner_turn=owner, mode="learning-words" if kind == "learning" else None, context=context,
            signals=start.cards, learning_state=start.summary, events=start.events, sitting_open=start.sitting_open)
        await self.pilot.rank_run_start(self.trace, message, context, account_id="acct-toy")
        self.text = (await self.pilot.place(view, [*self.trace.note_pointers, *self.trace.event_pointers],
                                            self.trace)).text
        return self

    async def day(self, run):
        return await self(run.turn.start, origin=COACHING_DAY_RUN_ORIGIN, context={TURN_EVENT_KEY: run.event.to_context()})

    @property
    def asked(self):
        """The cards each ranking call was asked about."""
        return [sorted({item.key.split(":", 1)[-1].split("_by_")[0].rsplit("/", 1)[-1] for table in request.tables
                        for item in table.items}) for _, _, request in self.ranker.calls]


async def _pause(course, start, **fields):
    await course.wrote((await course.turn()).coaching("pause", item("add", attribute="pauses", fields={
        "start": start.isoformat(), "span_kind": "pause", "break_kind": "ordinary", "practice": "none",
        "contact": "unsaid", **fields})))


async def _comeback(course):
    return await course.day(DAY + timedelta(days=7))


async def _pause_note(course):
    """The day task sends no such message yet (Learning's box has no line for its row, `practice.compose`), so the event
    is written here as the task would write it."""
    await _pause(course, DAY)
    day = DAY + timedelta(days=30)
    assert (await course.day(day)).answer == {"skipped": "row pause_note, no box"}
    event = TurnEvent(*day_event(DayPlan(DayRow.PAUSE_NOTE), (), SittingDay()))
    return DayRun({}, event, await course.turn(text="", learner=False, origin=COACHING_DAY_RUN_ORIGIN,
                                               context={TURN_EVENT_KEY: event.to_context()}))


async def _welcome(course):
    await _pause(course, DAY, resumes_on=(DAY + timedelta(days=3)).isoformat())
    return await course.day(DAY + timedelta(days=3))


@pytest.mark.parametrize("day, row, card", [(_comeback, "comeback", COMEBACK), (_pause_note, "pause note", PAUSE_NOTE),
                                            (_welcome, "welcome", WELCOME)])
async def test_a_day_that_is_one_moment_gets_its_own_hint_alone_and_ranks_nothing(course, monkeypatch, day, row, card):
    run = await day(course)
    assert run.lines[0] == f"row: {row}"
    got = await Run(monkeypatch, "").day(run)                          # a judge that would place whatever it is asked
    assert got.trace.placed == [card] and got.ranker.calls == []
    assert got.text.count("\nWhen: ") + got.text.startswith("When: ") == 1 and "Rank:" not in got.text
    assert got.pilot.playbook.get(card).text.split("\n\n", 1)[1].strip() in got.text


async def test_an_ordinary_day_names_no_event_and_ranks_the_unfinished_talk_with_the_days_counted_cards(
        course, monkeypatch):
    run = await course.day(DAY + timedelta(days=1))
    assert run.lines[0] == "row: practice" and run.turn.start.events == ()
    got = await Run(monkeypatch, "message-lands-in-unfinished-talk").day(run)
    assert got.asked == [sorted([SignalKind.DAILY_WORDS.value, "message-lands-in-unfinished-talk"])]
    assert got.trace.placed == [UNFINISHED] and "Rank:" not in got.text
    none = await Run(monkeypatch).day(run)
    assert none.trace.placed == [] and none.text == ""                 # one ranking that chose nothing places nothing


async def test_the_unfinished_talk_and_a_counted_card_can_both_come_into_one_days_message(course, monkeypatch):
    run = await course.day(DAY + timedelta(days=1))
    got = await Run(monkeypatch, "message-lands-in-unfinished-talk", SignalKind.DAILY_WORDS.value).day(run)
    assert len(got.ranker.calls) == 1
    assert sorted(got.trace.placed) == sorted([UNFINISHED, SIGNAL_CARDS[SignalKind.DAILY_WORDS]])


async def test_a_certain_hint_stands_alone_while_counted_cards_are_pending(course, monkeypatch):
    """No kind is declared for these runs today, so the pending ones are an ordinary day's, handed in beside the event."""
    pending = (await course.day(DAY + timedelta(days=1))).turn.start.cards
    assert pending
    runs = {REPORT: (await review(course)).start, WELCOME: (await _welcome(course)).turn.start}
    for card, start in runs.items():
        got = await Run(monkeypatch, "")(replace(start, cards=pending), origin="background:toy")
        assert got.trace.signals and got.trace.placed == [card] and got.ranker.calls == []


async def test_the_unfinished_talk_is_asked_about_in_the_days_message_alone(course, monkeypatch):
    """On the learner's message a titled card is asked by its title when its input is there: the message, a fact code counted
    for this run, the state of an open lesson. Those of the day's message alone have no title."""
    titled = [m for m in load_moment_playbook(load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)[0]).tables["moments"] if m.title]
    said, state = ({m.name.moment for m in titled if value in m.name.input.values} for value in ("owner-message", "lesson-state"))
    assert len(said) > 160 and len(state) == 8
    of_the_day = {"message-lands-in-unfinished-talk", *(kind.value for kind in (
        SignalKind.NUDGE_UNANSWERED, SignalKind.DAILY_WORDS, SignalKind.NOTHING_DUE, SignalKind.LESSON_OFFER))}
    start = (await course.turn()).start
    fact = CodeSignal(f"learning:{SignalKind.TIME_TO_JUDGE.value}", "A toy fact.")
    for is_open, cards in ((False, ()), (True, ()), (False, (fact,)), (True, (fact,))):
        chat = await Run(monkeypatch, "message-lands")(replace(start, cards=cards, sitting_open=is_open), origin="chat",
                                                       message="Toy words", owner=True)
        there = said | (state if is_open else set()) | ({SignalKind.TIME_TO_JUDGE.value} if cards else set())
        assert [set(asked) for asked in chat.asked] == [there] and not there & of_the_day
        assert all(item.question for _, _, request in chat.ranker.calls for table in request.tables for item in table.items)
        assert chat.trace.placed == []


async def test_a_calls_report_gets_its_hint_and_a_call_the_learner_said_nothing_in_gets_none(course, monkeypatch):
    start = (await review(course)).start
    got = await Run(monkeypatch, "")(start, origin="background:toy_call")
    assert got.trace.placed == [REPORT] and got.ranker.calls == []
    silent = (await review(course, name="call-b", said=" ")).start
    got = await Run(monkeypatch, "")(silent, origin="background:toy_call")
    assert silent.events == () and got.trace.placed == [] and got.ranker.calls == []


async def test_a_reminder_gets_no_hint_and_costs_no_ranking(course, monkeypatch):
    start = (await course.turn(text="", learner=False, origin=REMINDER_RUN_ORIGIN)).start
    got = await Run(monkeypatch, "")(start, origin=REMINDER_RUN_ORIGIN, message="[System: Toy check\nToy instruction.]")
    assert start.events == () and got.trace.placed == [] and got.ranker.calls == []


@pytest.mark.parametrize("started", ["day", "call"])
async def test_a_run_whose_records_cannot_be_read_goes_on_without_its_hint(course, monkeypatch, started):
    """The hook answers with its unread line instead of failing: the message still goes out, and names no event."""
    run = await _comeback(course)

    async def down(*args, **kwargs):
        raise RuntimeError("toy outage")
    monkeypatch.setattr(course.store, "read_projection", down)
    if started == "day":
        start = (await course.turn(text="", learner=False, origin=COACHING_DAY_RUN_ORIGIN,
                                   context={TURN_EVENT_KEY: run.event.to_context()})).start
    else:
        start = (await review(course)).start
    assert start.summary == (SUMMARY_UNREAD,) and start.events == () and start.cards == ()
    got = await Run(monkeypatch)(start, origin="background:toy")
    assert got.trace.placed == [] and got.text == ""


# ----------------------------------------------------------------------------- the general texts of a manager


def _stored(**known):
    return PlaybookGeneration(turns=(), after_fold=False, **known)


@pytest.mark.parametrize("event, origin, owner, stored", [
    (PlaybookEvent.WORKER_RESULT, WORKER_RESULT_RUN_ORIGIN, False, _stored()),
    (PlaybookEvent.PROJECT_OPENED, "chat", True, _stored(owner_turn_stored=False)),
    (PlaybookEvent.OWNER_RETURNS, "chat", True, _stored(owner_turn_stored=True, last_owner_turn_at=LONG_AGO)),
])
async def test_a_course_gets_no_managers_text_for_a_result_a_new_project_or_a_return_and_a_goal_does(
        monkeypatch, event, origin, owner, stored):
    for kind, placed in (("learning", []), ("goal", [GENERAL[event]])):
        got = await Run(monkeypatch, stored=stored)(RunStart(), origin=origin, message="Toy words", owner=owner, kind=kind)
        assert (got.trace.events, got.trace.placed) == ([event.value], placed)


async def test_a_specialists_answer_keeps_its_general_text_in_a_course_and_a_fold_has_none(monkeypatch):
    got = await Run(monkeypatch, stored=replace(_stored(), after_fold=True))(RunStart(), origin="chat",
                                                                           message="Toy words", owner=True)
    assert (got.trace.events, got.trace.placed) == ([PlaybookEvent.FOLD.value], [])       # seen, and nothing said of it
    call = ToolCall(name=DELEGATE_TOOL_NAME, args={"intent": "search_web", "query": "toy"})
    await got.pilot.result_guidance(got.trace, None, call, ToolResult(name="search_web", result_str="Toy."),
                                    account_id="acct-toy")
    assert GENERAL[PlaybookEvent.DELEGATED_RESULT] in [path for _, paths in got.trace.guidance for path in paths]


async def test_what_a_run_was_started_for_stands_alone_in_the_first_run_after_a_fold(course, monkeypatch):
    """The idle fold runs in the pause, so the welcome is the first run of the new generation; a call's report can be too."""
    folded = replace(_stored(), after_fold=True)
    runs = {REPORT: (await review(course)).start, WELCOME: (await _welcome(course)).turn.start}
    for card, start in runs.items():
        got = await Run(monkeypatch, "", stored=folded)(start, origin="background:toy")
        assert PlaybookEvent.FOLD.value in got.trace.events and got.trace.placed == [card] and got.ranker.calls == []
    # A goal has no text for such an event, so its fold comes as in any run.
    got = await Run(monkeypatch, stored=folded)(runs[WELCOME], origin="background:toy", kind="goal")
    assert got.trace.placed == [GENERAL[PlaybookEvent.FOLD]]


async def test_the_first_message_of_a_new_course_is_met_by_its_hint_and_the_steps_of_the_intake(kit_db, monkeypatch):
    """No text of a project's opening comes; the hint is one ranked card, and what to do stands in the summary's step."""
    course = DayCourse(kit_db)
    await course.host.sessions.create_project(USER, SLUG, "learning", SETTING)
    registries = (await course.host.guard.catalogues(USER, SLUG)).registries()
    course.view = ProjectView(slug=SLUG, project_type="learning", registries=registries)
    await course.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=EVENING,
                                                             start_on=DAY))
    start = (await course.turn(text="Toy greeting")).start
    got = await Run(monkeypatch, "first-message", stored=_stored(owner_turn_stored=False))(
        start, origin="chat", message="Toy greeting", owner=True)
    assert got.trace.placed == ["playbook/moments/first-message_by_owner-message_for_learning-or-learning-assessment.md"]
    assert "coach-intake" in "\n".join(start.summary) and "coach-" not in got.text


# ----------------------------------------------------------------------------- no other type


async def test_the_runs_a_course_starts_bring_no_text_to_another_type(monkeypatch):
    own = [event for event in PlaybookEvent if event not in GENERAL]
    for kind in ("goal", "area", "work", "case"):
        got = await Run(monkeypatch)(RunStart(events=tuple(own)), origin="background:toy", kind=kind)
        assert got.trace.placed == [] and not got.trace.start_settled


@pytest.mark.parametrize("kind", ["goal", "learning"])
async def test_only_an_event_the_start_names_settles_it_and_only_without_the_owner(course, monkeypatch, kind):
    """A general text the host itself decides on (here: after a fold) settles nothing: the run's start is ranked beside
    it in a manager's project, and alone in a course, where that text is silenced; and an owner's message is ranked
    whatever the start names."""
    after_fold = replace(_stored(), after_fold=True)
    if kind == "goal":
        got = await Run(monkeypatch, stored=after_fold)(
            RunStart(), origin=REMINDER_RUN_ORIGIN, message="[System: Toy check\nToy instruction.]", kind=kind)
    else:
        got = await Run(monkeypatch, stored=after_fold).day(await course.day(DAY + timedelta(days=1)))
    assert PlaybookEvent.FOLD.value in got.trace.events and len(got.ranker.calls) == 1
    assert got.trace.placed == ([GENERAL[PlaybookEvent.FOLD]] if kind == "goal" else [])
    named = RunStart(events=(PlaybookEvent.CALL_REPORT,))
    got = await Run(monkeypatch)(named, origin="chat", message="Toy words", owner=True, kind=kind)
    assert len(got.ranker.calls) == 1 and not got.trace.start_settled


def test_the_hints_of_these_runs_have_the_form_of_a_card(monkeypatch):
    pilot = _pilot(monkeypatch, _Judge())
    paths = [path for by_type in MOMENT_EVENT_OVERRIDES.values() for held in by_type.values() for path in held]
    assert sorted(paths) == sorted((COMEBACK, PAUSE_NOTE, WELCOME, REPORT))
    for path in (*paths, UNFINISHED):
        when, body = pilot.playbook.get(path).text.strip().split("\n\n")
        assert when.startswith("When: ") and "\n" not in when + body and 40 <= len(body.split()) <= 70, path


async def test_the_text_for_the_first_turn_after_a_fold_is_a_managers_and_no_courses(monkeypatch):
    """`after-fold` speaks of a project's files and tasks; what carries a course over a fold is its summary."""
    folded = replace(_stored(), after_fold=True)
    for kind, placed in (("learning", []), ("goal", [GENERAL[PlaybookEvent.FOLD]])):
        got = await Run(monkeypatch, stored=folded)(RunStart(), origin="chat", message="Toy words", owner=True, kind=kind)
        assert got.trace.placed == placed and len(got.ranker.calls) == 1
