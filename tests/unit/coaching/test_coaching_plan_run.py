"""The plan run (COACHING_PLATFORM_RFC §5.4.8), whole paths: the client's reply goes out, a run of the coach's own makes
the map and the first unit's plan, the check's findings are answered in another, and the client who writes meanwhile is
neither planned at nor kept waiting. Over the kernel as composition builds it, the real task, queue and store; the coach
and the checker are scripted and the test delivers the tasks (`plan_run_world.py`)."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.agent import AgentStatus
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching import plan_run_texts, summary_texts
from src.domain.coaching.facts import Facts
from src.domain.coaching.names import TRIAL_LINE
from src.domain.coaching.plan_run import RUNNING_FOR, WAITING_FOR
from src.domain.coaching.still_to_tell import still_to_tell
from src.domain.coaching_hooks import RunEnd
from src.domain.llm import ToolCall
from src.domain.notify_result import NotifyResult
from src.domain.project import ProjectArchive
from src.services.coaching.plan_run_queue import LOOK_WAIT_S
from src.services.coaching.plan_run_task import MAX_LOOKS, MAX_RUN_DELIVERIES
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import PROJECTS, SLUG, USER, at, sitting, value
from tests.unit.coaching.day_world import ACCOUNT, DAY, DEADLINE, MORNING
from tests.unit.coaching.plan_run_world import BOUND_PLAN, MAP, UNIT, UNIT_PLAN, PlanWorld, toy_with_planning
from tests.unit.coaching.write_world import item, programme_item

BOUND_UNIT = ("review", [item("set", why="correction: toy reason", attribute="bound_for", value="unit_plan")])


@pytest.fixture
async def world(kit_db, monkeypatch):
    toy_with_planning(monkeypatch)
    w = PlanWorld(kit_db)
    await w.programme()
    return w


def _record(world):
    return world.db.collection(PROJECTS).document(f"{USER}:{SLUG}")


async def _planned(world) -> None:
    """The map and the first unit are made, the check of the map still runs."""
    await world.chat(BOUND_PLAN)
    world.coach.runs = [[MAP, UNIT]]
    assert await world.deliver() == ({"planned": "map"}, 200)


# ----------------------------------------------------------------------------- from the reply to the plans


async def test_the_map_and_the_first_unit_are_made_after_the_reply_that_asked_for_them(world):
    await world.chat(BOUND_PLAN)
    [task] = world.tasks()
    assert task["payload"] == {"user_id": USER, "slug": SLUG, "key": "slack:ev-1:1", "look": 1}
    assert task["deadline_seconds"] == DEADLINE and await world.state() == "waiting"
    assert world.coach.calls == []                          # nothing was planned while the client waited

    world.coach.runs = [[MAP, UNIT]]
    assert await world.deliver() == ({"planned": "map"}, 200)
    assert (await world.plan("unit_plan"))["plan"] and len(world.kit.raw("coaching_plans")) == 2
    assert len(world.tasks("coaching_plan_check")) == 1 and await world.state() == "done"
    [call] = world.coach.calls
    assert (call["post"], call["project_slug"], call["account_id"]) == (False, SLUG, ACCOUNT)
    assert call["turn_event"].lines == plan_run_texts.plan_event(plan_run_texts.PlanNeed.MAP)[1]
    assert world.ensured == [USER] and len(world.tasks()) == 1          # the plan run asks for no other


async def test_the_findings_are_answered_and_the_map_brought_into_force_in_a_run_of_its_own(world):
    await _planned(world)
    assert await world.findings("toy finding") == ({"findings": 1}, 200)
    assert len(world.tasks()) == 2 and world.tasks()[-1]["payload"]["key"].startswith("check:")
    world.coach.runs = [[("plan_check", [item("set", attribute="finding", key="find-1", value="accepted")]),
                         ("plan", [programme_item(derived_from="plan-1", cites=["find-1"], in_force=True,
                                                  text="toy mended plan")])]]
    assert await world.deliver() == ({"planned": "findings"}, 200)
    assert (await world.plan("programme_plan"))["version"] == 2
    assert "due: the findings" in world.coach.calls[-1]["turn_event"].lines[0]


async def test_a_check_that_found_nothing_still_brings_the_map_into_force_without_the_client(world):
    await _planned(world)
    await world.findings()
    world.coach.runs = [[("plan_check", [item("set", attribute="programme_plan", value="plan-1")])]]
    assert await world.deliver() == ({"planned": "findings"}, 200)
    assert (await world.plan("programme_plan"))["plan"] == "plan-1"


async def test_the_next_unit_is_planned_after_the_reply_that_ended_the_last(world):
    await world.chat(BOUND_UNIT)
    world.coach.runs = [[UNIT]]
    assert await world.deliver() == ({"planned": "unit"}, 200)
    assert await world.plan("unit_plan") is not None


async def test_a_plan_the_chat_made_itself_leaves_the_task_nothing_to_do(world):
    await world.chat(BOUND_PLAN, MAP, UNIT)
    assert await world.deliver() == ({"skipped": "nothing_due"}, 200)
    assert world.coach.calls == [] and await world.state() == "done"


# ----------------------------------------------------------------------------- the client writes meanwhile


async def test_who_writes_while_the_plan_is_made_is_answered_with_talk_and_no_second_plan(world):
    first = await world.chat(BOUND_PLAN)
    assert summary_texts.PLAN_AHEAD not in first
    seen = await world.chat()
    assert summary_texts.PLAN_AHEAD in seen and "toy-planning" not in seen
    assert len(world.tasks()) == 1                          # one run is under way: no other is asked for
    during = []

    async def writes():
        during.append(await world.chat(("intake", [item("note", topic="footing", text="toy note")])))

    world.coach.runs = [[writes, MAP, UNIT]]
    assert await world.deliver() == ({"planned": "map"}, 200)
    assert summary_texts.PLAN_AHEAD in during[0] and len(world.tasks()) == 1
    assert summary_texts.PLAN_AHEAD not in await world.chat()


async def test_the_unit_in_progress_goes_on_while_the_findings_are_answered(world):
    await _planned(world)
    await world.findings("toy finding")
    seen = await world.chat()
    assert summary_texts.PLAN_AHEAD_IN_UNIT in seen and summary_texts.PLAN_AHEAD not in seen
    assert "u1:l1" in seen


async def test_a_message_being_answered_holds_the_run_back_for_a_few_looks_and_no_longer(world):
    await world.chat(BOUND_PLAN)
    await world.projects.mark_owner_turn_started(USER, SLUG, world.clock())
    for look in range(2, MAX_LOOKS + 1):
        assert await world.deliver() == ({"waits": "the client is in the talk"}, 200)
        assert world.tasks()[-1]["payload"]["look"] == look and world.tasks()[-1]["dedup_key"].endswith(f":{look}")
        assert await world.state() == "waiting"
        world.clock.now += timedelta(seconds=LOOK_WAIT_S)
    world.coach.runs = [[MAP, UNIT]]
    assert await world.deliver() == ({"planned": "map"}, 200)


async def test_while_a_sitting_is_open_nothing_is_asked_for_and_nothing_runs(world):
    await _planned(world)
    await world.sits()
    await world.findings("toy finding")
    assert len(world.tasks()) == 1                          # the check asked, and the open sitting said no
    await world.task({"user_id": USER, "slug": SLUG, "key": "toy", "look": 1}, {})
    assert len(world.coach.calls) == 1


async def _closes(world) -> str:
    """The client's goodbye: a chat turn that begins with the sitting open and closes it; its summary."""
    start = await world.begins()
    answer = await world.kernel.sittings.close(start.programme.run, toy.SESSION, "toy:close", {})
    assert not isinstance(answer, str), answer
    await start.finish(RunEnd())
    return start.summary[0]


async def test_findings_that_come_during_a_sitting_are_no_work_in_it_and_the_run_after_it_answers_them(world):
    await _planned(world)
    await world.sits()
    assert "toy-check" in await world.chat()                # the check is awaited, as ever
    await world.findings("toy finding")
    seen = await world.chat()
    assert "toy-check" not in seen and "0 of 1" not in seen and len(world.tasks()) == 1
    assert "toy-check" not in await _closes(world)          # the goodbye is answered, and the run comes after it
    assert len(world.tasks()) == 2 and await world.state() == "waiting"
    world.coach.runs = [[("plan_check", [item("set", attribute="finding", key="find-1", value="accepted")]),
                         ("plan", [programme_item(derived_from="plan-1", cites=["find-1"], in_force=True,
                                                  text="toy mended plan")])]]
    assert await world.deliver() == ({"planned": "findings"}, 200)
    assert "toy-check" in world.coach.starts[-1].summary[0]
    assert (await world.plan("programme_plan"))["version"] == 2


async def test_findings_no_run_answered_after_the_sitting_are_the_next_chats(world):
    await _planned(world)
    await world.sits()
    await world.findings("toy finding")
    world.dispatch.fail = True
    await _closes(world)
    assert len(world.tasks()) == 1 and await world.state() == "done"        # the queue refused the run
    world.dispatch.fail = False
    seen = await world.chat()
    assert "toy-check" in seen and "0 of 1" in seen
    assert len(world.tasks()) == 2                          # and the run is asked for again

    world.coach.runs = [RuntimeError("toy provider down")] * MAX_RUN_DELIVERIES
    for n in range(MAX_RUN_DELIVERIES):
        await world.deliver(retries=n)
    assert await world.state() == "failed"
    await world.sits()
    assert "toy-check" not in await world.chat()
    await _closes(world)
    assert len(world.tasks()) == 2 and "0 of 1" in await world.chat()       # no run comes any more: the chat's


ANSWERS = ("plan_check", [item("set", attribute="bound_for", value="sitting"),
                          item("set", attribute="finding", key="find-1", value="accepted")])
MENDED = ("plan", [programme_item(derived_from="plan-1", cites=["find-1"], in_force=True, text="toy mended plan")])


async def _tries(start, call) -> str:
    return (await start.handlers[texts.COACHING_TOOL](ToolCall(name=texts.COACHING_TOOL, args={
        "step": call[0], "records": call[1]}))).result_str


async def test_the_goodbye_cannot_start_the_work_the_run_after_it_does(world):
    """The coach closes the sitting and goes on to the findings in the same reply: every road to them is turned back."""
    await _planned(world)
    await world.sits()
    await world.findings("toy finding")
    start = await world.begins()
    assert summary_texts.PLAN_AFTER_SITTING in start.summary[0]
    await world.kernel.sittings.close(start.programme.run, toy.SESSION, "toy:close", {})
    for call in (ANSWERS, MENDED, UNIT, ("sitting", ANSWERS[1]), ("client_message", MENDED[1])):
        assert plan_run_texts.PLAN_AFTER_REPLY in await _tries(start, call)
    wish = ("client_message", [item("add", attribute="replan_trigger", fields={"text": "toy: more of the sway"})])
    assert "1 of 1 items written" in await _tries(start, wish)           # what they want of the plan is taken as ever
    await start.finish(RunEnd())
    assert len(world.kit.raw("coaching_plans")) == 2 and len(world.tasks()) == 2

    world.coach.runs = [[ANSWERS, MENDED]]
    assert await world.deliver() == ({"planned": "findings"}, 200)
    assert (await world.plan("programme_plan"))["version"] == 2


async def test_a_chat_beside_a_run_under_way_cannot_start_its_work_and_one_after_failed_runs_can(world):
    await _planned(world)
    await world.findings("toy finding")
    start = await world.begins()
    assert plan_run_texts.PLAN_AFTER_REPLY in await _tries(start, ANSWERS)
    await start.finish(RunEnd())
    world.coach.runs = [RuntimeError("toy provider down")] * MAX_RUN_DELIVERIES
    for n in range(MAX_RUN_DELIVERIES):
        await world.deliver(retries=n)
    assert "toy-check" in await world.chat(ANSWERS, MENDED)
    assert (await world.plan("programme_plan"))["version"] == 2


async def test_after_failed_runs_the_reply_that_ends_the_sitting_may_do_the_work(world):
    await _planned(world)
    await world.findings("toy finding")
    world.coach.runs = [RuntimeError("toy provider down")] * MAX_RUN_DELIVERIES
    for n in range(MAX_RUN_DELIVERIES):
        await world.deliver(retries=n)
    await world.sits()
    await world.chat(ANSWERS, MENDED)
    assert (await world.plan("programme_plan"))["version"] == 2


async def test_a_sitting_the_client_left_open_leaves_the_findings_to_the_day_task(world, monkeypatch):
    monkeypatch.setattr(world.day_task, "_settle", world.kernel.sittings.settle)
    await _planned(world)
    await world.sits()
    await world.findings("toy finding")
    world.clock.now = MORNING + timedelta(days=1)
    await world.run_day(DAY + timedelta(days=1))            # it closes the sitting and asks for the run
    assert len(world.tasks()) == 2 and await world.state() == "waiting"


async def test_a_unit_plan_never_comes_into_force_under_a_sitting_that_opened_meanwhile(world):
    await _planned(world)
    await world.chat(BOUND_UNIT)
    before = await world.plan("unit_plan")

    async def opens():
        await world.sits()

    second = dict(UNIT_PLAN, outline=[{"drill": "toy sway"}])
    world.coach.runs = [[opens, ("unit_plan", [second])]]
    assert await world.deliver() == ({"left": "sitting_open"}, 200)
    assert plan_run_texts.PLAN_SITTING_OPEN in world.coach.answers[-1]
    assert await world.plan("unit_plan") == before and await world.state() == "done"


async def test_the_plan_run_opens_no_sitting(world):
    await _planned(world)
    await world.chat(BOUND_UNIT)
    said = []

    async def tries():
        run = world.coach.starts[-1].programme.run
        line = await world.kernel.sittings.open(run, "toy:session", "chat", "trial", run.day(4))
        said.append(line)

    world.coach.runs = [[tries]]
    await world.deliver()
    assert said == [plan_run_texts.NO_SITTING_IN_A_PLAN_RUN] and world.kit.raw("coaching_sittings") == {}


# ----------------------------------------------------------------------------- twice, late, failed


async def test_two_deliveries_at_once_make_one_plan(world):
    await world.chat(BOUND_PLAN)
    task = world.tasks()[0]["payload"]
    other = dict(task, key="slack:ev-9:1")
    second = []

    async def meets():
        second.append(await world.task(other, {}))

    world.coach.runs = [[meets, MAP, UNIT]]
    assert await world.deliver() == ({"planned": "map"}, 200)
    assert second == [({"skipped": "under_way"}, 200)] and len(world.coach.calls) == 1
    assert await world.deliver(retries=1) == ({"skipped": "nothing_due"}, 200)      # the queue delivers it again
    assert len(world.kit.raw("coaching_plans")) == 2


async def test_two_triggers_at_once_queue_one_run(world):
    started = await asyncio.gather(*(world.plan_runs.start(USER, SLUG, f"toy-{n}") for n in range(3)))
    assert sorted(started) == [False, False, True] and len(world.tasks()) == 1


async def test_a_run_that_wrote_the_map_and_died_is_finished_by_the_next_try(world):
    await world.chat(BOUND_PLAN)

    async def dies():
        raise RuntimeError("toy provider down")

    world.coach.runs = [[MAP, dies], [UNIT]]
    assert await world.deliver(retries=0) == ({"error": "still_due"}, 503)
    assert await world.state() == "waiting"
    assert await world.deliver(retries=1) == ({"planned": "unit"}, 200)
    assert len(world.kit.raw("coaching_plans")) == 2
    first, second = (c["turn_id"] for c in world.coach.calls)
    assert first != second                                  # else the second's writes would be taken for the first's


async def test_a_need_whose_runs_all_failed_goes_back_to_the_chat_and_a_new_one_is_asked_for(world):
    await world.chat(BOUND_PLAN)
    world.coach.runs = [RuntimeError("toy provider down")] * MAX_RUN_DELIVERIES
    for n in range(MAX_RUN_DELIVERIES - 1):
        assert (await world.deliver(retries=n))[1] == 503
    assert await world.deliver(retries=MAX_RUN_DELIVERIES - 1) == ({"failed": MAX_RUN_DELIVERIES}, 200)
    seen = await world.chat()
    assert summary_texts.PLAN_AHEAD not in seen and "toy-planning" in seen          # it plans, as it did before the run
    assert len(world.tasks()) == 1
    await world.chat(BOUND_UNIT)
    assert len(world.tasks()) == 2


async def test_a_task_pays_for_three_runs_and_a_later_delivery_only_says_what_came_of_them(world, monkeypatch):
    await world.chat(BOUND_PLAN)
    world.coach.runs = [RuntimeError("toy provider down")] * (MAX_RUN_DELIVERIES + 1)
    for n in range(MAX_RUN_DELIVERIES - 1):
        await world.deliver(retries=n)
    move = world.store.move_plan_run

    async def down_after_the_run(*args, **kwargs):
        if len(world.coach.calls) == MAX_RUN_DELIVERIES:
            raise RuntimeError("toy store down")
        return await move(*args, **kwargs)

    monkeypatch.setattr(world.store, "move_plan_run", down_after_the_run)
    assert await world.deliver(retries=MAX_RUN_DELIVERIES - 1) == ({"error": "store_failed"}, 500)
    monkeypatch.setattr(world.store, "move_plan_run", move)
    assert (await world.deliver(retries=MAX_RUN_DELIVERIES))[1] == 200
    assert len(world.coach.calls) == MAX_RUN_DELIVERIES and await world.state() == "failed"


async def test_a_mark_whose_run_died_with_its_process_lapses(world):
    await world.chat(BOUND_PLAN)
    world.clock.now += WAITING_FOR
    assert summary_texts.PLAN_AHEAD not in await world.chat()
    assert len(world.tasks()) == 2                          # the lost one is asked for again
    assert RUNNING_FOR > WAITING_FOR


async def test_a_queue_that_refuses_leaves_no_mark_and_the_reply_whole(world):
    world.dispatch.fail = True
    await world.chat(BOUND_PLAN)
    assert await world.state() == "done"
    assert summary_texts.PLAN_AHEAD not in await world.chat()


async def test_a_queue_that_hangs_does_not_hold_the_reply(world, monkeypatch):
    from src.services.coaching import kernel_hooks

    async def hangs(*args, **kwargs):
        await asyncio.sleep(60)

    monkeypatch.setattr(kernel_hooks, "PLAN_SECONDS", 0.05)
    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", hangs)
    await asyncio.wait_for(world.chat(BOUND_PLAN), 5)


async def test_a_store_that_fails_costs_no_try(world, monkeypatch):
    await world.chat(BOUND_PLAN)

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "read_projection", down)
    assert await world.deliver() == ({"error": "store_failed"}, 500) and world.coach.calls == []


# ----------------------------------------------------------------------------- no longer wanted


async def _pauses(world):
    await world.pause(DAY)


@pytest.mark.parametrize("reason, make", [
    ("nothing_due", _pauses),
    ("user_inactive", lambda w: w.db.collection("users").document(USER).update({"is_active": False})),
    ("not_a_running_programme", lambda w: _record(w).update({"bound_channel": None})),
    ("not_a_running_programme", lambda w: _record(w).update({"archived": ProjectArchive(
        outcome="closed", archived_at=MORNING).model_dump(mode="json")})),
])
async def test_a_task_that_comes_after_the_course_stood_still_runs_nothing(world, reason, make):
    await world.chat(BOUND_PLAN)
    await make(world)
    assert await world.deliver() == ({"skipped": reason}, 200)
    assert world.coach.calls == [] and await world.state() == "done"


async def test_a_malformed_task_is_refused(world):
    assert await world.task({"user_id": USER, "slug": SLUG}, {}) == ({"error": "malformed payload"}, 400)


# ----------------------------------------------------------------------------- the day's message


async def test_the_days_message_waits_for_the_plan_and_starts_the_run_nobody_started(world, monkeypatch):
    world.dispatch.fail = True                              # the reply's own ask was lost
    await world.chat(BOUND_PLAN)
    world.dispatch.fail = False
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    assert world.notify.calls == [] and world.claim()["state"] == "released"
    assert world.tasks()[-1]["payload"]["key"].startswith("day:")
    world.coach.runs = [[MAP, UNIT]]
    assert await world.deliver() == ({"planned": "map"}, 200)
    await world.claimed()                                   # the next hour's tick
    await world.day_task(world.payload(), {})
    assert len(world.notify.calls) == 1


async def test_the_days_message_waits_once_for_a_run_that_comes_to_nothing(world):
    world.dispatch.fail = True
    await world.chat(BOUND_PLAN)
    world.dispatch.fail = False
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    world.clock.now += timedelta(hours=1)                   # the task was never delivered
    await world.claimed()
    answer, _ = await world.day_task(world.payload(), {})
    assert answer != {"skipped": "held"} and world.claim()["state"] != "released"
    assert len(world.tasks()) == 2 and await world.state() == "waiting"             # and the plan is asked for again


async def test_the_days_message_goes_out_when_the_plan_cannot_be_asked_for(world):
    world.dispatch.fail = True
    await world.chat(BOUND_PLAN)
    await world.claimed()
    answer, _ = await world.day_task(world.payload(), {})
    assert answer != {"skipped": "held"} and world.claim()["state"] != "released"


# ----------------------------------------------------------------------------- where the new unit leads


def _leads(unit: str, day=DAY) -> str:
    return summary_texts.unit_to_tell(unit, day.isoformat())


async def test_where_a_new_unit_leads_outlives_talk_and_the_days_message_until_its_first_sitting(world):
    await world.chat(("toy:shift", [item("set", attribute="frame", value="toy:first_stand")]))
    await _planned(world)
    assert _leads("u1") not in await world.chat()           # its map is at the check, which may move it
    await world.findings()
    world.coach.runs = [[("plan_check", [item("set", attribute="programme_plan", value="plan-1")])]]
    await world.deliver()
    assert _leads("u1") in await world.chat()
    await world.run_day(DAY + timedelta(days=1))
    world.clock.now += timedelta(hours=1)
    await world.chat(("intake", [item("note", topic="footing", text="toy note")]))
    assert _leads("u1") in await world.chat()               # neither the talk nor the day's message used it up
    await world.sits()
    assert _leads("u1") not in await world.chat()
    await _closes(world)
    assert summary_texts.STILL_TO_TELL not in await world.chat()

    world.clock.now += timedelta(days=1)
    await world.chat(("unit_plan", [dict(UNIT_PLAN, outline=[{"drill": "toy sway"}])]))
    assert summary_texts.STILL_TO_TELL not in await world.chat()            # its lines redrawn: no new unit


async def test_a_newer_unit_takes_the_place_of_one_that_was_never_told(world):
    await _planned(world)
    await world.findings()
    world.coach.runs = [[("plan_check", [item("set", attribute="programme_plan", value="plan-1")])]]
    await world.deliver()
    world.clock.now += timedelta(days=1)
    await world.chat(("unit_plan", [dict(UNIT_PLAN, **{"for": "u2"})]))
    seen = await world.chat()
    assert _leads("u2", DAY + timedelta(days=1)) in seen and _leads("u1") not in seen


def _unit(minute: int, id: str = "u1"):
    return {"unit_plan": (value("val-1", "unit_plan", {"plan": "plan-1", "version": 1}, minute=minute),),
            "unit": (value("val-2", "unit", {"id": id, "attempt": 1}, minute=minute),)}


@pytest.mark.parametrize("held, told", [
    (sitting(), True),                                          # of this unit, under the version before
    (replace(sitting(), line=TRIAL_LINE), False),               # the intake's trial, before the unit was planned
    (replace(sitting(), line=replace(sitting().line, attempt=2)), False),
    (replace(sitting(), opened_at=at(DAY, 50)), True),          # any sitting after the plan
])
def test_where_the_unit_leads_is_told_by_a_sitting_of_it_or_after_it(held, told):
    facts = Facts(day=DAY, values=_unit(40), recent_sittings=(held,))
    assert (still_to_tell(facts, toy.descriptor()).unit is None) is told


# ----------------------------------------------------------------------------- what comes due within one chat


async def test_findings_that_land_while_the_goodbye_is_answered_are_asked_for_by_that_reply(world):
    await _planned(world)
    await world.sits()
    start = await world.begins()                            # it reads the records before the findings are in
    await world.findings("toy finding")
    assert len(world.tasks()) == 1                          # the check's own ask: the sitting is still open
    await world.kernel.sittings.close(start.programme.run, toy.SESSION, "toy:close", {})
    await start.finish(RunEnd())
    assert len(world.tasks()) == 2
    world.coach.runs = [[ANSWERS, MENDED]]
    assert await world.deliver() == ({"planned": "findings"}, 200)


async def test_a_reply_beside_a_check_with_no_result_costs_no_run_of_the_coach(world):
    await _planned(world)
    await world.sits()
    await world.chat()
    assert len(world.tasks()) == 1                          # in the middle of the sitting nothing is queued
    await _closes(world)
    runs = len(world.coach.calls)
    assert await world.deliver() == ({"skipped": "nothing_due"}, 200)
    assert len(world.coach.calls) == runs and await world.state() == "done"
    await world.findings("toy finding")
    assert len(world.tasks()) == 3 and await world.state() == "waiting"


@pytest.mark.parametrize("error,ended", [("empty_answer", "silent"), ("provider down", "failed provider down")])
async def test_a_run_that_said_nothing_is_logged_as_silent_and_a_failed_one_as_failed(world, monkeypatch, caplog, error, ended):
    async def notify(**kwargs):
        await world.coach(**kwargs)
        return NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=error, turn_started=True)

    await world.chat(BOUND_PLAN)
    world.coach.runs = [[MAP, UNIT]]
    monkeypatch.setattr(world.task, "_notify", notify)
    with caplog.at_level(logging.INFO):
        assert await world.deliver() == ({"planned": "map"}, 200)
    assert [m.rsplit("the run ended ", 1)[1] for m in caplog.messages if "the run ended" in m] == [ended]
