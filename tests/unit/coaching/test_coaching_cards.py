"""The cards whose moment code counts (`src/domain/coaching/cards.py`, COACHING_PLATFORM_RFC §5.5.4, §5.7), through hook 1
over the store kit: which kinds a run evaluates, what they hand the host, and that a kind which fails or is late takes
nothing from the run. On the toy; every value is invented."""
import logging
import time
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_run_hooks
from src.domain.code_signal import CodeSignal
from src.domain.coaching.day_message import DayMessage
from src.domain.coaching.day_message_texts import OFFER_LINE
from src.domain.coaching.day_plan import DayLine, DayRow
from src.domain.coaching.extension.dues import CardKind, RankedCard
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN, ProjectRun, ProjectView, RunEnd
from src.domain.turn_event import TURN_EVENT_KEY, TurnEvent
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching import kernel_hooks
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit
from tests.unit.coaching.write_world import ROOT

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)
STREAK = toy.descriptor().dues.cards[0]
DAY_EVENT = TurnEvent("toy header", ("row: practice", "toy practice", OFFER_LINE.format(what='"toy line"')))


def _late(facts):
    time.sleep(0.2)
    return RankedCard("toy:late", "cards/late.md")


def _broken(facts):
    raise RuntimeError("toy failure")


def _kind(name, evaluate, runs=(RunKind.CHAT,), fact="toy fact"):
    return CardKind(f"toy:{name}", evaluate, f"cards/{name}.md", fact, runs)


@pytest.fixture
async def start(kit_db):
    kit = CoachingStoreKit(kit_db)
    await kit.store.create_root(USER, SLUG, ROOT)

    async def begin(*cards, origin="chat", event=None, due=("a", "b", "c")):
        d = toy.descriptor()
        d = replace(d, dues=replace(d.dues, cards=cards))
        registry = CoachingRegistry.build([TypeRegistration(d, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
        hooks = coaching_run_hooks(registry, kit.store, {toy.PACKAGE: toy.ToyServices(due_items=due)})
        context = {TURN_ID_CONTEXT_KEY: "t-1", "current_message_parts": [SimpleNamespace(text="Toy words.")],
                   **({TURN_EVENT_KEY: event.to_context()} if event else {})}
        return await hooks.run_start(VIEW, ProjectRun(
            user_id=USER, owner_present=origin == "chat", context=context, zone="Europe/Berlin", run_origin=origin,
            generation=1))
    return begin


async def test_a_fact_that_holds_reaches_the_host_as_the_kinds_signal_and_is_gone_with_the_fact(start):
    assert (await start(STREAK)).cards == (CodeSignal("toy:streak", "3 things are due"),)
    assert (await start(STREAK, due=("a",))).cards == ()


async def test_a_kind_is_counted_in_the_runs_it_names_alone(start):
    day = _kind("day", lambda facts: RankedCard("toy:day", "cards/day.md"), (RunKind.DAY_MESSAGE,))
    assert [c.kind for c in (await start(STREAK, day)).cards] == ["toy:streak"]
    there = await start(STREAK, day, origin=COACHING_DAY_RUN_ORIGIN, event=DAY_EVENT)
    assert [c.kind for c in there.cards] == ["toy:day"]
    assert (await start(STREAK, day, origin="background:execute_reminder")).cards == ()


async def test_one_kind_finds_several_facts_each_with_its_subject(start):
    def each(facts):
        return tuple(RankedCard("toy:each", "cards/each.md", {"thing": t}, t) for t in ("G1", "G2"))
    assert (await start(_kind("each", each, fact="{thing} waits"))).cards == (
        CodeSignal("toy:each", "G1 waits", "G1"), CodeSignal("toy:each", "G2 waits", "G2"))


async def test_the_days_event_is_read_back_for_the_cards_of_its_run(start):
    seen = []

    def look(facts):
        seen.append(facts.day_message)
    await start(_kind("look", look, tuple(RunKind)), origin=COACHING_DAY_RUN_ORIGIN, event=DAY_EVENT)
    await start(_kind("look", look, tuple(RunKind)))
    assert seen == [DayMessage(DayRow.PRACTICE, (DayLine.SITTING_OFFER,)), None]


async def test_a_card_that_fails_is_late_or_names_another_is_left_out_logged_and_the_run_goes_on(
        start, caplog, monkeypatch):
    monkeypatch.setattr(kernel_hooks, "CARD_SECONDS", 0.05)
    other = _kind("other", lambda facts: RankedCard("toy:streak", "cards/other.md"))
    unsaid = _kind("unsaid", lambda facts: RankedCard("toy:unsaid", "cards/unsaid.md"), fact="{gone}")
    with caplog.at_level(logging.INFO):
        run = await start(_kind("broken", _broken), _kind("late", _late), other, unsaid, STREAK)
        plain = await start()
        await run.finish(RunEnd())
    assert [c.kind for c in run.cards] == ["toy:streak"] and run.summary == plain.summary and run.handlers
    refused = ("toy:broken", "toy:late", "toy:other", "toy:unsaid")
    assert all(any(name in r.getMessage() and r.levelno == logging.ERROR for r in caplog.records) for name in refused)
    [line] = [f for r in caplog.records if (f := getattr(r, "json_fields", {})).get("event") == "coaching.run"]
    assert line["cards"] == ["toy:streak"] and line["cards_failed"] == list(refused)


def _since(name, *days):
    """A kind whose facts began so many days ago; None: a fact of the run's own day, which names none."""
    return _kind(name, lambda facts: tuple(RankedCard(f"toy:{name}", f"cards/{name}.md", since=(
        None if ago is None else facts.day - timedelta(days=ago))) for ago in days))


async def test_of_many_kinds_the_few_whose_facts_began_last_are_handed_over_in_the_order_declared(start, caplog):
    """The newest fact of a kind speaks for it, and of two kinds of one day the one declared first."""
    with caplog.at_level(logging.INFO):
        run = await start(_since("old", 9), _since("two", 30, 1), _since("none"), _since("three", 3), _since("three_too", 3),
                          _since("today", None), _since("first", 2), _since("second", 2), _since("newest", 1))
    assert [c.kind for c in run.cards] == ["toy:two", "toy:two", "toy:three", "toy:today", "toy:first",
                                            "toy:second", "toy:newest"]
    assert any("2 cards wait" in r.getMessage() and "toy:old, toy:three_too" in r.getMessage() for r in caplog.records)
    few = await start(_since("old", 9), _since("three", 3))
    assert [c.kind for c in few.cards] == ["toy:old", "toy:three"]                     # nothing is held back needlessly
