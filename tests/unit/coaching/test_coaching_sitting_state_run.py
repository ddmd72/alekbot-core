"""The state of a sitting's plan through a run (COACHING_PLATFORM_RFC §5.3.2, §5.3.4): the key a type's declarations
bring, and what the end of a run of each kind makes of it, row by row of `sitting_state.py`'s table. The hooks composition
builds, over the store kit and the toy whose sittings open with a plan; a run is what the host makes of one, its end the
host's `RunEnd`. Every value is invented."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_run_hooks
from src.domain.answer_field import AnswerOutcome, FieldAnswer
from src.domain.coaching.names import SittingStatus
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN, ProjectRun, ProjectView, RunEnd
from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
from src.domain.project_turn_keys import RECORD_DAY_KEY
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching import kernel_hooks
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.test_coaching_sitting_plan_service import KEY, PLANNED, SENT, PlannedWorld, part
from tests.unit.coaching.write_world import DAY, REGISTRY

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)
WHOLE, LATER_ON = "p1 finished alone; p2 in work", "p1 finished alone; p2 finished with_help"
PLAIN = CoachingRegistry.build([TypeRegistration(toy.cover_descriptor(), assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
CALL = {RECORD_DAY_KEY: DAY.isoformat()}


def _end(value):
    """The run's end as the host tells it: `value` the key's, None a reply without it, an outcome for any other."""
    if isinstance(value, AnswerOutcome):
        answer = FieldAnswer(value)
    else:
        answer = FieldAnswer(AnswerOutcome.MISSING) if value is None else FieldAnswer(AnswerOutcome.GIVEN, value)
    return RunEnd(answers={"sitting_state": answer})


class Runs(PlannedWorld):
    """The planned world with the kernel's hooks over it."""

    def hooks(self, registry=PLANNED):
        return coaching_run_hooks(registry, self.store, {toy.PACKAGE: self.services}, clock=self.clock)

    async def start(self, turn="t-1", owner=True, origin="chat", registry=PLANNED, **context):
        run = ProjectRun(user_id=USER, owner_present=owner, zone="Europe/Berlin", run_origin=origin, generation=1, context={
            TURN_ID_CONTEXT_KEY: turn, "current_message_parts": [SimpleNamespace(text="Toy answer")], **context})
        return await self.hooks(registry).run_start(VIEW, run)

    async def reply(self, value, **run):
        await (await self.start(**run)).finish(_end(value))

    async def shut(self, turn="t-shut"):
        closed = await self.close(turn=turn)
        assert not isinstance(closed, str), closed

    async def held(self, key=KEY):
        since = (await self.store.sittings_since(USER, SLUG, DAY)).records
        return next(s for s in since if s.envelope.id == key)

    async def said(self, key=KEY):
        """What the record holds of the parts, in the value's own words; None when nothing was ever put on it."""
        state = (await self.held(key)).state
        return None if state is None else "; ".join(
            " ".join(w for w in (p.id, p.stands.value.replace("_", " "), p.mark.value if p.mark else "") if w) for p in state.parts)


@pytest.fixture
async def world(kit_db):
    made = Runs(kit_db)
    await made.root()
    await made.unit({"what": "toy stand", "sides": ["left"]}, {"what": "toy hop", "sides": ["right"]})
    return made


def _lines(caplog, event):
    return [r.json_fields for r in caplog.records if getattr(r, "json_fields", {}).get("event") == event]


@pytest.fixture
def misses(caplog):
    caplog.set_level("INFO")
    return lambda: _lines(caplog, "coaching.sitting_state")


@pytest.fixture
def outcomes(caplog):
    caplog.set_level("INFO")
    return lambda: [line["state"] for line in _lines(caplog, "coaching.run")]


# ----------------------------------------------------------------------------- the key


def test_only_a_type_whose_sittings_have_a_plan_gets_the_key():
    [field] = coaching_run_hooks(PLANNED, store=None).answer_fields[toy.PACKAGE]
    assert field.name == "sitting_state" and "practice" in field.description
    for registry in (REGISTRY, PLAIN, CoachingRegistry.build([])):
        assert coaching_run_hooks(registry, store=None).answer_fields == {}


async def test_a_type_with_no_plan_and_an_ordinary_project_end_their_runs_as_before(world, monkeypatch, outcomes):
    async def refused(*args, **kwargs):
        raise AssertionError("the end of the run read or wrote the store")

    runs = [await world.start(turn="t-1", registry=PLAIN), await world.start(turn="t-2", registry=REGISTRY)]
    monkeypatch.setattr(world.store, "sittings_since", refused)
    monkeypatch.setattr(world.store, "sitting_conditional", refused)
    for start in runs:
        await start.finish(_end("p1 in work"))
    assert outcomes() == ["", ""]
    ordinary = await world.hooks().run_start(ProjectView(slug=SLUG, project_type="goal"), ProjectRun(user_id=USER, owner_present=True))
    await ordinary.finish(_end("p1 in work"))
    assert ordinary.summary == () and outcomes() == ["", ""]


# ----------------------------------------------------------------------------- the client's message


async def test_a_message_with_the_sitting_open_keeps_its_state_and_the_next_one_shows_it(world, misses, outcomes):
    await world.begin()
    await world.reply(WHOLE)
    assert await world.said() == WHOLE and (await world.held()).status is SittingStatus.OPEN
    assert misses() == [] and outcomes() == ["kept"]
    [summary] = (await world.start(turn="t-2")).summary
    assert "\nfinished: p1 stand, alone: no answer recorded for left\nin work: p2 hop\n" in summary


async def test_a_part_in_work_left_as_not_done_is_shown_so_under_the_next_message(world, misses, outcomes):
    await world.begin()
    await world.reply("p1 in work; p2 not reached")
    await world.reply("p1 not_done; p2 in work", turn="t-2")
    assert await world.said() == "p1 finished not_done; p2 in work" and misses() == [] and outcomes() == ["kept", "kept"]
    [summary] = (await world.start(turn="t-3")).summary
    assert "did not come right: p1 stand" in summary and "in work: p2 hop" in summary


async def test_a_reply_that_opens_the_sitting_says_the_parts_it_sent(world, misses):
    run = await world.start()
    await world.begin()
    await run.finish(_end(WHOLE))
    assert await world.said() == WHOLE and misses() == []


async def test_a_reply_that_adds_a_part_and_leaves_one_out_owes_what_then_stands(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    run = await world.start(turn="t-2")
    await world.change(turn="t-2", why="they asked for it", parts=[part("lean", "left")], leave_out=["p2"])
    await run.finish(_end("p1 finished alone; p3 not reached"))
    assert misses() == []
    assert await world.said() == "p1 finished alone; p2 in work; p3 not reached"       # what was said of p2 stays
    await world.reply("p1 finished alone; p2 finished alone", turn="t-3")
    assert [(m["outcome"], m["due"], m["unread"]) for m in misses()] == [("partly", ["p1", "p3"], ["p3"])]


async def test_a_close_that_wins_over_the_states_write_is_met_and_the_state_is_kept_on_the_closed_sitting(world, outcomes):
    """The close reads the sitting first, so the state's transaction waits for it, aborts and runs again over a closed
    one: what the reply said is not told as kept until it is on the record."""
    await world.begin()
    run = await world.start()
    await asyncio.gather(world.shut(), run.finish(_end(WHOLE)))
    assert (await world.held()).status is SittingStatus.CLOSED
    assert await world.said() == WHOLE and outcomes() == ["kept"]


async def test_a_reply_that_closes_the_sitting_owes_its_state_and_the_close_stays_as_judged(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    run = await world.start(turn="t-2")
    await world.shut(turn="t-2")
    before = await world.held()
    await run.finish(_end(LATER_ON))
    after = await world.held()
    assert await world.said() == LATER_ON and misses() == []
    assert (after.outcome, after.closed_at, after.closed_by, after.record, after.amendments, after.envelope) == (
        before.outcome, before.closed_at, before.closed_by, before.record, before.amendments, before.envelope)
    [summary] = (await world.start(turn="t-3")).summary
    assert " · 2 of 2 parts finished: stand, alone; hop, with help" in summary


async def test_the_reply_that_closes_and_says_nothing_is_a_miss_also_when_its_turn_runs_again(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    first = await world.start(turn="t-2")
    await world.shut(turn="t-2")
    await first.finish(_end(AnswerOutcome.NO_REPLY))            # another provider takes the turn over
    await world.reply(None, turn="t-2")
    assert [m["outcome"] for m in misses()] == ["missing"] and await world.said() == WHOLE
    [summary] = (await world.start(turn="t-3")).summary
    assert "1 of 2 parts finished: stand, alone · begun: hop · its last reply did not say" in summary


@pytest.mark.parametrize("value, outcome", [(None, "missing"), ("none", "none"), ("it goes well", "unreadable")])
async def test_a_miss_keeps_the_state_logs_one_line_and_the_next_message_says_so(world, caplog, misses, value, outcome):
    await world.begin()
    await world.reply(WHOLE)
    await world.reply(value, turn="t-2")
    assert await world.said() == WHOLE
    [line] = misses()
    assert line == {"event": "coaching.sitting_state", "user": USER[:8], "package": toy.PACKAGE, "run_kind": "chat",
                    "outcome": outcome, "due": ["p1", "p2"], "unread": ["p1", "p2"]}
    assert "it goes well" not in caplog.text and SENT["why"] not in caplog.text and SLUG not in str(line)
    [summary] = (await world.start(turn="t-3")).summary
    assert "carried no sitting_state that reads; what follows stands as of " in summary
    await world.reply(LATER_ON, turn="t-3")
    [mended] = (await world.start(turn="t-4")).summary
    assert "that reads" not in mended and await world.said() == LATER_ON


async def test_with_no_sitting_nothing_is_due_and_nothing_is_a_miss(world, misses, outcomes):
    for n, value in enumerate(("none", None, "p1 in work", AnswerOutcome.NO_REPLY, AnswerOutcome.NOT_ASKED)):
        await world.reply(value, turn=f"t-{n}")
    assert misses() == [] and world.stored() == {}
    assert outcomes() == ["not_due", "not_due", "not_due", "no_reply", "not_asked"]


async def test_after_the_sitting_none_is_due_but_a_whole_state_still_reaches_it(world, misses):
    await world.begin()
    await world.shut()
    for turn, value in (("t-2", "none"), ("t-3", None), ("t-4", "p1 in work")):
        await world.reply(value, turn=turn)
    assert misses() == [] and (await world.held()).state is None
    await world.reply(LATER_ON, turn="t-5")
    assert await world.said() == LATER_ON and (await world.held()).status is SittingStatus.CLOSED


@pytest.mark.parametrize("outcome", [AnswerOutcome.NO_REPLY, AnswerOutcome.NOT_ASKED])
async def test_a_run_with_no_reply_or_that_was_not_asked_counts_the_message_and_changes_nothing_else(world, misses, outcome):
    await world.begin()
    await world.reply(WHOLE)
    before = await world.held()
    await world.reply(outcome, turn="t-2")
    assert await world.held() == replace(before, messages=before.messages + 1, last_message="t-2",
                                         message_parts=(*before.message_parts, "p2")) and misses() == []


async def test_a_sitting_code_opened_owes_nothing_until_it_has_a_plan(world, misses):
    await world.begin(None, origin="toy:phone")
    await world.reply("none")
    assert misses() == [] and (await world.held()).state is None
    run = await world.start(turn="t-2")
    await world.change(turn="t-2", **{k: v for k, v in SENT.items() if k != "leave_out_first"})
    await run.finish(_end(None))
    assert [m["outcome"] for m in misses()] == ["missing"]


async def test_a_sitting_the_days_end_closed_keeps_its_state_and_the_new_day_owes_none(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    world.clock.day(1)
    run = await world.start(turn="t-2")
    [summary] = run.summary
    assert " · 1 of 2 parts finished: stand, alone · begun: hop" in summary
    before = await world.held()
    await run.finish(_end(LATER_ON))
    assert await world.held() == before and before.status is SittingStatus.CLOSED and misses() == []


# ----------------------------------------------------------------------------- runs with no message of the client's


@pytest.mark.parametrize("origin", [COACHING_DAY_RUN_ORIGIN, REMINDER_RUN_ORIGIN, "task"])
@pytest.mark.parametrize("value", [LATER_ON, None, "none", AnswerOutcome.NO_REPLY])
async def test_a_run_code_starts_is_never_read(world, misses, outcomes, origin, value):
    await world.begin()
    await world.reply(WHOLE)
    before = await world.held()
    await world.reply(value, turn="bg-1", owner=False, origin=origin)
    assert await world.held() == before and misses() == [] and outcomes()[-1] == "not_due"


async def test_the_review_of_a_call_is_given_the_plan_and_writes_the_state(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    run = await world.start(turn="call-1", owner=False, origin="task", **CALL)
    [summary] = run.summary
    assert "THE PLAN OF THIS PRACTICE, u1:l1" in summary and "in work: p2 hop\n`sitting_state` in your answer: p1, p2" in summary
    await run.finish(_end(LATER_ON))
    held = await world.held()
    assert await world.said() == LATER_ON and misses() == [] and held.status is SittingStatus.OPEN
    await world.reply(None, turn="call-2", owner=False, origin="task", **CALL)
    [line] = misses()
    assert (line["run_kind"], line["outcome"]) == ("call_review", "missing") and await world.said() == LATER_ON


async def test_the_review_of_a_call_leaves_the_marks_of_a_closed_sitting_as_they_are(world, misses, outcomes):
    await world.begin()
    await world.reply(WHOLE)
    world.clock.day(1)
    await world.start(turn="t-2")                               # the new day's first run closed the day's sitting
    before = await world.held()
    assert before.status is SittingStatus.CLOSED
    for turn, value in enumerate((LATER_ON, "none", None)):
        run = await world.start(turn=f"call-{turn}", owner=False, origin="task", **CALL)
        [summary] = run.summary
        assert "THE PLAN OF THIS PRACTICE, u1:l1" in summary and "in work: p2 hop" in summary
        assert "`sitting_state` in your answer" not in summary
        await run.finish(_end(value))
        assert await world.held() == before and misses() == [] and outcomes()[-1] == "not_due"


async def test_a_sitting_closed_while_the_review_of_a_call_ran_keeps_its_marks(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    review = await world.start(turn="call-1", owner=False, origin="task", **CALL)
    assert "`sitting_state` in your answer" in review.summary[0]
    world.clock.day(1)
    await world.start(turn="t-2")
    before = await world.held()
    await review.finish(_end(LATER_ON))
    assert before.status is SittingStatus.CLOSED and await world.held() == before and misses() == []


async def test_a_sitting_the_review_of_a_call_closed_itself_takes_its_marks(world, misses):
    await world.begin()
    await world.reply(WHOLE)
    review = await world.start(turn="call-1", owner=False, origin="task", **CALL)
    await world.shut(turn="call-1")
    await review.finish(_end(LATER_ON))
    assert await world.said() == LATER_ON and (await world.held()).status is SittingStatus.CLOSED and misses() == []


async def test_the_review_of_a_call_on_a_day_with_no_plan_owes_nothing(world, misses):
    for value in ("none", None, WHOLE):
        run = await world.start(turn="call-1", owner=False, origin="task", **CALL)
        assert "sitting_state" not in run.summary[0]
        await run.finish(_end(value))
    assert misses() == [] and world.stored() == {}


# ----------------------------------------------------------------------------- two runs


async def test_of_two_runs_the_later_started_wins_whichever_ends_first(world, misses, outcomes):
    await world.begin()
    first, second = await world.start(turn="t-1"), await world.start(turn="t-2")
    await second.finish(_end(LATER_ON))
    stored = await world.held()
    await first.finish(_end(WHOLE))
    assert await world.held() == stored
    again = await world.start(turn="t-3")
    late = await world.start(turn="t-4")
    await late.finish(_end(LATER_ON))
    await again.finish(_end(None))                              # nor is an overtaken run's miss put over it
    assert (await world.held()).state.missed is None and misses() == []
    assert outcomes() == ["kept", "overtaken", "kept", "overtaken"]


@pytest.mark.parametrize("value", ["none", None, "p1 in work"])
async def test_a_message_that_came_before_the_sitting_was_opened_owes_nothing_and_drops_nothing(world, misses, outcomes, value):
    first, second = await world.start(turn="t-1"), await world.start(turn="t-2")
    await world.begin(turn="t-1")
    await second.finish(_end(value))
    assert misses() == [] and (await world.held()).state is None
    await first.finish(_end(WHOLE))
    assert await world.said() == WHOLE and misses() == [] and outcomes() == ["not_due", "kept"]


async def test_a_reply_that_opens_the_sitting_and_says_nothing_is_a_miss(world, misses):
    run = await world.start(turn="t-1")
    await world.begin(turn="t-1")
    await run.finish(_end(None))
    assert [m["outcome"] for m in misses()] == ["missing"]


@pytest.mark.parametrize("value, outcome", [(None, "missing"), ("none", "none"), ("it goes well", "unreadable")])
async def test_a_later_run_that_ends_first_and_says_nothing_leaves_room_for_the_earlier_ones_state(
        world, misses, outcomes, value, outcome):
    await world.begin()
    first, second = await world.start(turn="t-1"), await world.start(turn="t-2")
    await second.finish(_end(value))
    await first.finish(_end(WHOLE))
    held = await world.held()
    assert await world.said() == WHOLE and held.state.missed is None
    assert [m["outcome"] for m in misses()] == [outcome] and outcomes() == [outcome, "kept"]


async def test_an_earlier_run_that_ends_first_keeps_its_state_through_a_later_miss(world, misses):
    await world.begin()
    first, second = await world.start(turn="t-1"), await world.start(turn="t-2")
    await first.finish(_end(WHOLE))
    await second.finish(_end(None))
    assert await world.said() == WHOLE and (await world.held()).state.missed is not None
    assert [m["outcome"] for m in misses()] == ["missing"]


async def test_two_ends_at_once_leave_the_later_started_ones_state(world):
    await world.begin()
    runs = [await world.start(turn=f"t-{n}") for n in range(4)]
    await asyncio.gather(*(run.finish(_end(LATER_ON if n == 3 else WHOLE)) for n, run in enumerate(runs)))
    assert await world.said() == LATER_ON


async def test_the_same_run_heard_twice_changes_nothing(world, misses):
    await world.begin()
    run = await world.start()
    await run.finish(_end(WHOLE))
    before = await world.held()
    for value in (WHOLE, LATER_ON, None):
        await run.finish(_end(value))
    assert await world.held() == before and misses() == []


async def test_a_sitting_closed_while_its_state_is_kept_takes_it_all_the_same(world, monkeypatch, outcomes):
    await world.begin()
    run, read, met = await world.start(), world.store.sittings_since, []

    async def closed_since(user_id, slug, day):
        page = await read(user_id, slug, day)
        if not met:
            met.append(day)
            await world.shut()
        return page

    monkeypatch.setattr(world.store, "sittings_since", closed_since)
    await run.finish(_end(WHOLE))
    held = await world.held()
    assert met and held.status is SittingStatus.CLOSED and await world.said() == WHOLE and outcomes()[-1] == "kept"


async def test_a_later_runs_state_that_lands_between_the_read_and_the_write_stands(world, monkeypatch, misses, outcomes):
    await world.begin()
    run, later, read, met = await world.start(), await world.start(turn="t-2"), world.store.sittings_since, []

    async def said_since(user_id, slug, day):
        page = await read(user_id, slug, day)
        if not met:
            met.append(day)
            await later.finish(_end(LATER_ON))
        return page

    monkeypatch.setattr(world.store, "sittings_since", said_since)
    await run.finish(_end(WHOLE))
    assert met and await world.said() == LATER_ON and outcomes()[-1] == "overtaken" and misses() == []


# ----------------------------------------------------------------------------- what it costs, and what it never costs


async def test_the_end_of_a_run_costs_one_query_and_one_transaction_and_a_start_nothing_more(world, monkeypatch):
    calls = []
    for name in ("sittings_since", "sitting_conditional", "open_sittings", "commit", "read_projection", "evidence_since",
                 "plans", "read_root", "records_on"):
        def counted(user_id, *args, name=name, real=getattr(world.store, name), **kwargs):
            calls.append(name)
            return real(user_id, *args, **kwargs)
        monkeypatch.setattr(world.store, name, counted)

    async def cost(value, **run):
        start = await world.start(**run)
        calls.clear()
        await start.finish(_end(value))
        return list(calls)

    assert await cost("none") == ["sittings_since"]                                             # no sitting that day
    await world.begin()
    assert await cost(WHOLE, turn="t-2") == ["sittings_since", "sitting_conditional"]
    assert await cost(None, turn="t-3") == ["sittings_since", "sitting_conditional"]
    assert await cost(WHOLE, turn="bg", owner=False, origin=REMINDER_RUN_ORIGIN) == []
    assert await cost(AnswerOutcome.NO_REPLY, turn="t-4") == []


@pytest.mark.parametrize("broken", ["sittings_since", "sitting_conditional"])
async def test_a_store_that_fails_costs_the_client_nothing(world, monkeypatch, caplog, misses, outcomes, broken):
    async def down(*args, **kwargs):
        raise RuntimeError("the store is down")

    await world.begin()
    await world.reply(WHOLE)
    run = await world.start(turn="t-2")
    with monkeypatch.context() as fault:
        fault.setattr(world.store, broken, down)
        await run.finish(_end(LATER_ON))
    assert outcomes()[-1] == "failed" and misses() == [] and await world.said() == WHOLE
    assert [r for r in caplog.records if r.levelname == "ERROR" and "sitting state not kept" in r.message]
    await world.reply(LATER_ON, turn="t-3")
    assert await world.said() == LATER_ON


def test_a_reply_waits_two_seconds_for_its_state_at_most():
    assert kernel_hooks.STATE_SECONDS == 2.0


async def test_a_store_that_hangs_is_not_waited_for(world, monkeypatch, outcomes):
    async def hangs(*args, **kwargs):
        await asyncio.Event().wait()

    await world.begin()
    run = await world.start()
    monkeypatch.setattr(kernel_hooks, "STATE_SECONDS", 0.01)
    monkeypatch.setattr(world.store, "sittings_since", hangs)
    await run.finish(_end(WHOLE))
    assert outcomes() == ["failed"]


async def test_a_state_is_put_beside_what_the_sitting_holds_and_moves_nothing_but_the_count_of_messages(world):
    await world.begin()
    before, pointer = await world.held(), world.raw("coaching_current").get("_pointer")
    await world.reply(WHOLE)
    after = await world.held()
    assert after.state is not None and before.state is None
    # the message came before any state was said, so it is of the plan's first part
    assert after == replace(before, state=after.state, messages=before.messages + 1, last_message="t-1", message_parts=("p1",))
    assert world.raw("coaching_current").get("_pointer") == pointer
