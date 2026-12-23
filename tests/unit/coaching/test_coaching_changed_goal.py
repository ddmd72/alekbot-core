"""A changed goal (COACHING_PLATFORM_RFC §5.4.8), whole paths: once the client has said what takes the place of the reason
that is gone, the lines still to run are redrawn after that reply by a run of the coach's own, and the next sitting is of
the new ones; and what they are to hear of it stands until a sitting opened (`still_to_tell.py`). Over the kernel as
composition builds it (`plan_run_world.py`); the coach is scripted. Every value is invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.domain.coaching import plan_run_texts, summary_texts
from src.domain.coaching.anchors import Anchor, Anchors
from src.domain.coaching.api import StepUse
from src.domain.coaching.facts import Facts
from src.domain.coaching.coaching_tool_texts import BOUND_MEANWHILE
from src.domain.coaching.day_message import DayMessage
from src.domain.coaching.day_plan import DayRow
from src.domain.coaching.names import RecordKind
from src.domain.coaching.plan_due import PlanNeed
from src.domain.coaching.records import SittingLine
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.still_to_tell import still_to_tell
from src.domain.coaching.summary import SummaryInput, render_summary
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import value
from tests.unit.coaching.day_world import DAY
from tests.unit.coaching.plan_run_world import BOUND_PLAN, MAP, PlanWorld
from tests.unit.coaching.test_coaching_write_service import _toy_steps
from tests.unit.coaching.write_world import item

NEWS = ("client_message", [item("add", attribute="replan_trigger", fields={"text": "toy: the old floor is gone"})])
ANSWER = ("client_message", [item("add", attribute="goals", fields={"what": "toy: stand on a boat"}),
                             item("set", attribute="bound_for", value="review")])
NOON = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
CHANGED = "toy: the drills move from the floor to the boat"


def _unit_plan(*drills: str, **fields):
    return item("plan", kind="unit_plan", for_="u1", outline=[{"drill": d, "what": d} for d in drills], in_force=True, **fields)


def _review(goes_to: str = "unit_plan", **fields):
    return ("review", [item("set", attribute="bound_for", value=goes_to, why="correction: toy reason"),
                       item("set", attribute="last_replan", fields={"mode": "triggered", "changed": CHANGED,
                                                                    "triggers": ["trig-1"], **fields})])


REDRAWN = ("unit_plan", [item("set", attribute="bound_for", value="sitting", why="correction: toy reason"),
                         _unit_plan("toy boat stand", "toy boat sway", why="correction: toy reason")])


@pytest.fixture
async def world(kit_db, monkeypatch):
    """A programme whose map is in force and whose first unit runs on lines of the old goal."""
    _toy_steps(monkeypatch, uses=toy.STEPS.uses + (
        StepUse("plan", "toy-planning"), StepUse("unit_plan", "toy-unit"), StepUse("plan_check", "toy-check"),
        StepUse("review", "toy-review")))
    w = PlanWorld(kit_db)
    await w.programme()
    await w.chat(("toy:shift", [item("set", attribute="frame", value="toy:first_stand")]), BOUND_PLAN)
    w.coach.runs = [[MAP, ("unit_plan", [_unit_plan("toy floor stand", "toy floor sway")])],
                    [("plan_check", [item("set", attribute="bound_for", value="sitting"),
                                     item("set", attribute="programme_plan", value="plan-1")])]]
    await w.deliver()
    await w.findings()
    assert await w.deliver() == ({"planned": "findings"}, 200)
    w.queued = len(w.tasks())
    return w


def _asked(world) -> int:
    """The plan runs asked for since the old goal's plans stood."""
    return len(world.tasks()) - world.queued


async def _closes(world) -> None:
    run = await world._run_of_chat()
    answer = await world.kernel.sittings.close(run, toy.SESSION, "toy:close", {})
    assert not isinstance(answer, str), answer


# ----------------------------------------------------------------------------- the lines are redrawn


async def test_the_lines_are_redrawn_after_the_answer_and_the_next_sitting_is_of_the_new_goal(world):
    await world.chat(NEWS)
    assert await world.deliver() == ({"skipped": "nothing_due"}, 200)       # nobody knows yet what takes its place
    runs = len(world.coach.calls)
    await world.chat(ANSWER)
    world.coach.runs = [[_review(), REDRAWN]]
    assert await world.deliver() == ({"planned": "review"}, 200)
    call = world.coach.calls[-1]
    assert len(world.coach.calls) == runs + 1 and call["post"] is False
    assert call["turn_event"].lines == plan_run_texts.plan_event(PlanNeed.REVIEW)[1]
    seen = await world.chat()
    assert "toy boat stand" in seen and "toy floor" not in seen and "trig-1" not in seen
    assert CHANGED in seen
    opened = await world.sits()
    assert opened is not None and (await world.plan("unit_plan"))["version"] == 2


async def test_news_and_answer_in_one_message_ask_for_one_run(world):
    await world.chat(NEWS, ANSWER)
    assert _asked(world) == 1 and await world.state() == "waiting"


async def test_a_trigger_beside_a_standing_binding_asks_for_the_run_too(world):
    await world.chat(ANSWER)                                # bound for the regular review: the chat's
    assert await world.deliver() == ({"skipped": "nothing_due"}, 200)
    before = _asked(world)
    await world.chat(NEWS)
    assert _asked(world) == before + 1
    world.coach.runs = [[_review(), REDRAWN]]
    assert await world.deliver() == ({"planned": "review"}, 200)


async def test_who_writes_while_the_lines_are_redrawn_gets_no_sitting_on_the_old_ones(world):
    assert "The text to run it by" in await world.chat()
    await world.chat(NEWS, ANSWER)
    seen = await world.chat()
    assert summary_texts.PLAN_AHEAD_LINES_MOVE in seen and "The text to run it by" not in seen
    assert "toy-review" not in seen and summary_texts.PLAN_AHEAD_IN_UNIT not in seen
    assert _asked(world) == 1


async def test_news_told_in_a_sitting_waits_for_its_end_and_is_no_work_in_it(world):
    await world.sits()
    await world.chat(NEWS, ANSWER)
    seen = await world.chat()
    assert _asked(world) == 0
    assert "toy-review" not in seen and "trig-1" in seen
    await _closes(world)
    await world.chat()
    assert _asked(world) == 1
    world.coach.runs = [[_review(), REDRAWN]]
    assert await world.deliver() == ({"planned": "review"}, 200)


async def test_a_sitting_that_opens_while_the_lines_are_redrawn_goes_on_and_the_lines_follow_it(world):
    await world.chat(NEWS, ANSWER)
    during = []

    async def opens():
        await world.sits()
        during.append(await world.chat())

    world.coach.runs = [[_review(), opens, REDRAWN]]
    assert await world.deliver() == ({"left": "sitting_open"}, 200)
    assert summary_texts.PLAN_AHEAD_IN_UNIT in during[0]
    assert (await world.plan("unit_plan"))["version"] == 1
    await _closes(world)
    await world.chat()
    world.coach.runs = [[REDRAWN]]
    assert (await world.deliver())[1] == 200 and (await world.plan("unit_plan"))["version"] == 2


async def test_a_run_that_reviewed_and_died_is_finished_by_the_next_try(world):
    await world.chat(NEWS, ANSWER)

    async def dies():
        raise RuntimeError("toy provider down")

    world.coach.runs = [[_review(), dies], [REDRAWN]]
    assert await world.deliver(retries=0) == ({"error": "still_due"}, 503)
    assert await world.deliver(retries=1) == ({"planned": "unit"}, 200)
    assert (await world.plan("unit_plan"))["version"] == 2


async def test_a_goal_that_changed_while_the_map_was_checked_is_taken_up_after_the_findings(kit_db, monkeypatch):
    w = PlanWorld(kit_db)
    await w.programme()
    await w.chat(("toy:shift", [item("set", attribute="frame", value="toy:first_stand")]), BOUND_PLAN)
    w.coach.runs = [[MAP, ("unit_plan", [_unit_plan("toy floor stand", "toy floor sway")])],
                    [("plan_check", [item("set", attribute="bound_for", value="review"),
                                     item("set", attribute="programme_plan", value="plan-1")])],
                    [_review(), REDRAWN]]
    await w.deliver()
    await w.chat(NEWS)                                      # the course stays bound for the check's findings
    await w.findings()
    assert await w.deliver(retries=0) == ({"error": "still_due"}, 503)
    assert await w.deliver(retries=1) == ({"planned": "review"}, 200)
    assert (await w.plan("unit_plan"))["version"] == 2


async def test_a_goal_that_changed_while_the_findings_were_answered_keeps_its_review_and_the_next_try_makes_it(kit_db,
                                                                                                                 monkeypatch):
    w = PlanWorld(kit_db)
    await w.programme()
    await w.chat(("toy:shift", [item("set", attribute="frame", value="toy:first_stand")]), BOUND_PLAN)

    async def news():
        await w.chat(NEWS, ANSWER)

    w.coach.runs = [[MAP, ("unit_plan", [_unit_plan("toy floor stand", "toy floor sway")])],
                    [news, ("plan_check", [item("set", attribute="bound_for", value="sitting"),
                                           item("set", attribute="programme_plan", value="plan-1")])],
                    [_review(), REDRAWN]]
    await w.deliver()
    await w.findings()
    assert await w.deliver(retries=0) == ({"error": "still_due"}, 503)
    assert BOUND_MEANWHILE in w.coach.answers[-1] and (await w.plan("programme_plan"))["plan"] == "plan-1"
    assert await w.deliver(retries=1) == ({"planned": "review"}, 200)       # the run's own second binding is not held back
    assert (await w.plan("unit_plan"))["version"] == 2


# ----------------------------------------------------------------------------- the answer has not come


async def test_until_the_answer_comes_every_evening_says_that_a_line_of_the_old_goal_is_not_opened(world):
    assert summary_texts.REASON_GONE not in await world.chat()
    await world.chat(NEWS)
    for _ in range(3):
        world.clock.now += timedelta(days=1)
        assert summary_texts.REASON_GONE in await world.chat()
    await world.sits()                                      # on a line that holds: the talk of it waits for the end
    assert summary_texts.REASON_GONE not in await world.chat()


async def test_a_question_that_stayed_without_an_answer_still_has_the_lines_redrawn_and_the_word_of_it_ends(world):
    await world.chat(NEWS)
    world.clock.now += timedelta(days=1)
    await world.chat(("client_message", [item("set", attribute="bound_for", value="review")]))
    world.coach.runs = [[_review(), REDRAWN]]
    assert await world.deliver() == ({"planned": "review"}, 200)
    seen = await world.chat()
    assert "toy boat stand" in seen and summary_texts.REASON_GONE not in seen


async def test_while_the_lines_are_redrawn_the_word_of_a_reason_gone_gives_way_to_that(world):
    await world.chat(NEWS, ANSWER)
    seen = await world.chat()
    assert summary_texts.PLAN_AHEAD_LINES_MOVE in seen and summary_texts.REASON_GONE not in seen


@pytest.mark.parametrize("smaller", [False, True])
def test_the_days_message_is_told_not_to_name_a_line_whose_reason_is_gone(smaller):
    gone = value("val-1", "replan_trigger", {"text": "toy: the old floor is gone"}, DAY, 5, key="trig-1", status="open")
    ended = value("val-1", "replan_trigger", {"text": "toy: the old floor is gone"}, DAY, 5, key="trig-1", status="ended")

    def told(*values, line=("u1:l1", {"what": "toy floor sway"})):
        facts = Facts(day=DAY, values={"replan_trigger": tuple(values)}, day_message=DayMessage(DayRow.PRACTICE, smaller=smaller))
        inp = SummaryInput(facts=facts, descriptor=toy.descriptor(), switches=None, next_line=line, unit_in_progress=True)
        return render_summary(inp, RunKind.DAY_MESSAGE).text

    assert summary_texts.REASON_GONE_DAY in told(gone) and "toy: the old floor is gone" in told(gone)
    for text in (told(ended), told(), told(gone, line=None)):
        assert summary_texts.REASON_GONE_DAY not in text and "trig-1" not in text


async def test_a_review_that_changes_nothing_lets_the_lines_go_on(world):
    await world.chat(NEWS, ANSWER)
    world.coach.runs = [[_review("sitting")]]
    assert await world.deliver() == ({"planned": "review"}, 200)
    seen = await world.chat()
    assert "toy floor stand" in seen and CHANGED not in seen


async def test_after_failed_runs_the_chat_reviews_and_a_new_trigger_asks_again(world):
    await world.chat(NEWS, ANSWER)
    world.coach.runs = [RuntimeError("toy provider down")] * 3
    for n in range(3):
        await world.deliver(retries=n)
    assert await world.state() == "failed"
    assert "toy-review" in await world.chat()
    assert _asked(world) == 1
    await world.chat(NEWS)
    assert _asked(world) == 2


async def test_the_days_message_does_not_offer_the_old_line_while_the_new_ones_are_made(world):
    await world.chat(NEWS, ANSWER)
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    assert world.notify.calls == [] and world.claim()["state"] == "released"


# ----------------------------------------------------------------------------- what they are still to hear


def _way(world) -> str:
    return summary_texts.way_to_tell(DAY.isoformat())


async def test_what_they_are_to_hear_outlives_a_talk_and_ends_with_the_next_sitting(world):
    assert _way(world) in await world.chat()
    world.clock.now += timedelta(days=1)
    assert _way(world) in await world.chat()                # neither the talk nor the night used it up
    await world.sits()
    assert _way(world) not in await world.chat()
    await _closes(world)
    assert summary_texts.STILL_TO_TELL not in await world.chat()


async def test_a_change_is_told_once_and_not_again_with_a_later_plan(world):
    await world.chat(NEWS, ANSWER)
    world.coach.runs = [[_review(), REDRAWN]]
    await world.deliver()
    assert CHANGED in await world.chat()
    await world.sits()
    await _closes(world)
    world.clock.now += timedelta(days=1)
    await world.chat(("unit_plan", [_unit_plan("toy boat turn")]))
    assert CHANGED not in await world.chat()


async def test_the_way_is_not_told_while_a_newer_map_waits_for_its_check(world):
    pending = {"status": "pending", "plan": "plan-9", "version": 9, "milestone": "first_plan"}
    await world.kit.append(value("val-90", "plan_check", pending, DAY + timedelta(days=1), 1, by="plan"))
    world.clock.now += timedelta(days=1)
    assert summary_texts.STILL_TO_TELL not in await world.chat()


async def test_an_evening_reported_later_told_them_nothing(world):
    world.clock.now += timedelta(days=1)
    run = await world._run_of_chat()
    plan = await world.plan("unit_plan")
    line = SittingLine(plan=plan["plan"], version=plan["version"], unit="u1", attempt=1, line="u1:l1")
    answer = await world.kernel.sittings.report(run, toy.SESSION, "toy:close", DAY - timedelta(days=1), {},
                                                "toy: told of it later", "chat", line)
    assert not isinstance(answer, str), answer
    assert _way(world) in await world.chat()


@pytest.mark.parametrize("last, told", [(None, False), (DAY - timedelta(days=30), False), (DAY - timedelta(days=20), True)])
def test_a_plan_older_than_the_sittings_read_goes_by_the_day_of_the_last_one(last, told):
    said = value("val-1", "programme_plan", {"plan": "plan-1", "version": 1}, DAY - timedelta(days=30), 5)
    anchors = {RecordKind.SITTING.value: Anchors(by_step={"sitting": Anchor("toy", last, NOON)})} if last is not None else {}
    facts = Facts(day=DAY, values={"programme_plan": (said,)}, anchors=anchors)
    assert facts.last_sitting_on == last
    assert (still_to_tell(facts, toy.descriptor()).way is None) is told
