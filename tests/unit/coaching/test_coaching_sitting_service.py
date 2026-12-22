"""The kernel's sittings (COACHING_PLATFORM_RFC §5.3.2): `SittingService` over the store kit with the toy type's held
session box. `settle` closes the ended days' sittings by the box's rule, moves the pointer only to a line of the unit
plan in force, and replays the after-write mirrors; `open`, `close` and `report` run on the toy with `COVER_RULE`."""
import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import TRIAL_LINE, Outcome, SittingStatus
from src.domain.coaching.records import SittingLine
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_calls import SittingChange
from src.domain.coaching.validation import TypeAssets
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.sitting_service import SittingService
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting
from tests.unit.coaching.write_world import DAY, World, item

YESTERDAY = DAY - timedelta(days=1)


@pytest.fixture
def world(kit_db):
    return World(kit_db)


async def _unit_in_force(world: World) -> None:
    outline = [{"drill": "stand"}, {"drill": "heel walk"}, {"drill": "hop"}]
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True),
                               run=world.run(turn="t-plan"))
    assert not answer.failed, answer.text


async def _drills(world: World, *reps: int, turn: str = "t-1", days: int = 0) -> None:
    for n, count in enumerate(reps):
        answer = await world.write("sitting", item("observe", kind="toy:drill", fields={"reps": count}),
                                   run=world.run(turn=f"{turn}-{n}", days=days))
        assert not answer.failed, answer.text


async def test_settle_closes_the_sittings_of_ended_days_by_the_box_rule_and_replays_the_mirrors(world):
    yesterday = world.run(days=-1)
    await world.write("toy:retest_check", item("set", attribute="toy:level", fields={"grade": 3}, standing="tested"),
                      run=yesterday)
    opened = await world.kit.open(sitting(1, on=YESTERDAY))
    await _drills(world, 12, days=-1)
    world.services.mirrored.clear()
    done = await world.sittings.settle(world.run())
    [closed] = done
    assert (closed.envelope.id, closed.closed_by, closed.outcome) == (opened.envelope.id, "day_end", Outcome.PARTIAL)
    assert world.services.mirrored == [("val-1",)]          # the subscribed attribute's value in force, replayed
    assert await world.sittings.settle(world.run()) == ()   # nothing left open from an ended day


async def test_settle_leaves_todays_open_sitting_open(world):
    opened = await world.kit.open(sitting(1, on=DAY))
    assert await world.sittings.settle(world.run()) == ()
    assert world.raw("coaching_sittings")[opened.envelope.id]["status"] == "open"


async def test_settle_moves_the_pointer_by_the_boxs_advance_only_to_a_line_of_the_unit_plan_in_force(world):
    await _unit_in_force(world)                                   # the pointer starts on u1:l1
    stamp = {"plan": "plan-1", "version": 1, "attempt": 1}
    first = await world.kit.open(sitting(1, on=YESTERDAY - timedelta(days=1)))
    await _drills(world, 12, days=-2)
    [begun] = await world.sittings.settle(world.run(days=-1))
    assert (begun.envelope.id, begun.outcome) == (first.envelope.id, Outcome.PARTIAL)
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l1", **stamp}      # begun: the line stays
    second = await world.kit.open(sitting(1, on=YESTERDAY))
    await _drills(world, 12, 9, turn="t-2", days=-1)
    [closed] = await world.sittings.settle(world.run())
    assert (closed.envelope.id, closed.outcome) == (second.envelope.id, Outcome.DONE)
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l2", **stamp}


async def test_settle_leaves_the_pointer_when_no_unit_plan_is_in_force(world):
    await world.kit.open(sitting(1, on=YESTERDAY))
    await world.sittings.settle(world.run())
    assert "_pointer" not in world.raw("coaching_current")


# ----------------------------------------------------------------------------- open, close, report

COVER = CoachingRegistry.build([TypeRegistration(toy.cover_descriptor(), assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
BOX, YES = toy.SESSION, {"ran": "yes"}


class CoverWorld(World):
    """The world with the toy whose line needs both sides (`COVER_RULE`), and its interface's calls."""

    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)

        async def nothing(user_id, slug, package) -> None:
            return None

        self.writes = CoachingWriteService(self.store, COVER, self.dispatch.dispatch, clock=self.clock)
        self.sittings = SittingService(self.store, COVER, nothing, clock=self.clock)

    def line(self, line="u1:l1", plan="plan-1", version=1, attempt=1):
        return SittingLine(plan, version, "u1", attempt, line)

    async def open(self, days=0, line=None, turn="t-open", origin="chat", on=None, box=BOX):
        return await self.sittings.open(self.run(turn=turn, days=days), box, origin, line or self.line(),
                                        on or DAY + timedelta(days=days))

    async def close(self, fields=None, days=0, turn="t-close", closer="toy:close", box=BOX):
        return await self.sittings.close(self.run(turn=turn, days=days), box, closer, fields or {})

    async def report(self, back, fields, days=1, turn="t-late", why="they told it later", line=None, closer="toy:close"):
        return await self.sittings.report(self.run(turn=turn, days=days), BOX, closer, DAY + timedelta(days=days - back),
                                          fields, why, "chat", line or self.line())

    async def side(self, side, days=0, turn="t-drill"):
        answer = await self.write("sitting", item("observe", kind="toy:drill", fields={"side": side}),
                                  run=self.run(turn=turn, days=days))
        assert not answer.failed, answer.text

    def stored(self):
        return self.raw("coaching_sittings")

    def next_line(self):
        return self.raw("coaching_current")["_pointer"]["line"]


@pytest.fixture
async def cover(kit_db):
    world = CoverWorld(kit_db)
    outline = [{"drill": "stand"}, {"drill": "hop"}]
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True),
                               run=world.run(turn="t-plan"))
    assert not answer.failed, answer.text
    return world


async def test_an_opener_opens_one_sitting_and_the_next_one_that_day_feeds_it(cover):
    first = await cover.open()
    assert first.opened and first.record.envelope.id == f"{DAY}:{BOX}:1" and first.record.line == cover.line()
    assert (first.record.recorded_on, first.record.origin, first.record.envelope.turn.id) == (DAY, "chat", "t-open")
    again = await cover.open(turn="t-other", origin="toy:phone")
    assert not again.opened and again.record == first.record
    await cover.close()
    assert (await cover.open()).record.envelope.id == f"{DAY}:{BOX}:2" and len(cover.stored()) == 2


async def test_two_openers_at_once_make_one_sitting(cover):
    answers = await asyncio.gather(*(cover.open(turn=f"t-{n}") for n in range(4)))
    assert sorted(a.opened for a in answers) == [False, False, False, True] and len(cover.stored()) == 1
    assert len({a.record.envelope.id for a in answers}) == 1


async def test_an_opener_closes_what_an_ended_day_left_open_and_opens_its_own(cover):
    await cover.open()
    await cover.side("left")
    second = await cover.open(days=1)
    assert second.opened and second.record.performed_on == DAY + timedelta(days=1)
    yesterday = cover.stored()[f"{DAY}:{BOX}:1"]
    assert (yesterday["closed_by"], yesterday["outcome"], yesterday["record"]) == ("day_end", "partial",
                                                                                   {"sides": ["left"]})
    refused = await cover.open(days=1, on=DAY)          # a day before the one that is open
    assert isinstance(refused, str) and second.record.envelope.id in refused


async def test_an_opener_that_may_not_open_is_told_why(cover):
    assert "no box 'toy:gone'" in await cover.open(box="toy:gone")
    assert "makes no sittings" in await cover.open(box=toy.CHECKIN)
    assert "opens from chat, toy:phone, not from 'mail'" in await cover.open(origin="mail")
    assert "a line of a unit plan, or the trial" in await cover.open(line="u1:l1")
    assert "has not come yet" in await cover.open(on=DAY + timedelta(days=1))
    assert (await cover.open(line=TRIAL_LINE)).opened
    await cover.close()
    paused = await cover.write("start", item("add", attribute="pauses", fields={
        "start": str(DAY), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}))
    assert not paused.failed, paused.text
    assert await cover.open() == "a sitting opens only while the programme is active"


async def test_a_close_judges_the_sitting_and_moves_the_pointer_to_the_next_line_then_to_none(cover):
    await cover.open()
    await cover.side("left")
    await cover.side("right", turn="t-close")
    done = await cover.close({**YES, "felt": "steady"})
    assert (done.record.outcome, done.record.closed_by, done.record.closed_turn) == (Outcome.DONE, "toy:close", "t-close")
    assert done.record.record == {"ran": "yes", "felt": "steady", "sides": ["left", "right"]} and not done.opened
    assert done.pointer.line == cover.next_line() == "u1:l2" and done.view.line_fields == {"drill": "stand"}
    await cover.open(line=cover.line("u1:l2"))
    await cover.side("left", turn="t-2")
    await cover.side("right", turn="t-2")
    last = await cover.close(YES)
    assert last.pointer.line is None
    assert cover.raw("coaching_current")["_pointer"] == {"line": None, "plan": "plan-1", "version": 1, "attempt": 1}


async def test_a_close_that_may_not_close_is_told_why(cover):
    assert "no box" in await cover.close(box="toy:gone")
    assert await cover.close() == f"no sitting of the box '{BOX}' is open"
    await cover.open()
    assert "is closed by toy:close, not by 'day_end'" in await cover.close(closer="day_end")
    assert "field 'laps' is not declared" in await cover.close({"laps": 2})
    assert "a line of the unit plan: u1:l1, u1:l2" in await cover.close({"next_line": "u9:l1"})
    assert cover.stored()[f"{DAY}:{BOX}:1"]["status"] == "open"


async def test_a_line_is_finished_the_next_evening(cover):
    await cover.open()
    await cover.side("left")
    first = await cover.close(YES)
    assert first.record.outcome is Outcome.PARTIAL and toy.missing(first.view) == ("right",)
    assert first.pointer is None and cover.next_line() == "u1:l1"
    assert cover.stored()[first.record.envelope.id]["flags"] == ["yes_kept_partial"]
    await cover.open(days=1)
    await cover.side("right", days=1)
    second = await cover.close(YES, days=1)
    assert second.record.outcome is Outcome.DONE and second.view.earlier == (first.record,)
    assert cover.next_line() == "u1:l2"


async def _paused_and_back(cover, days: int) -> None:
    """A pause started on DAY, ended by the client's first active day `days` later."""
    fields = {"start": str(DAY), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}
    paused = await cover.write("start", item("add", attribute="pauses", fields=fields), run=cover.run(turn="t-pause"))
    assert "closed partial" in paused.text
    back = await cover.write("start", item("set", attribute="pauses", key="brk-1", fields={
        "resumes_on": str(DAY + timedelta(days=days))}, why="correction: they are back"),
        run=cover.run("t-back", days=days))
    assert not back.failed, back.text


@pytest.mark.parametrize("days", [1, 14, 28])
async def test_an_evening_a_short_pause_cut_off_still_counts_after_it(cover, days):
    """Below PP-2 (29 days) a return holds nothing back, and a lesson in progress is taken up where it stood (kernel
    concept §4.5; pause_and_return §5, §6.1): one side before the pause and one after it finish the line."""
    await cover.open()
    await cover.side("left")
    await _paused_and_back(cover, days)
    shut = cover.stored()[f"{DAY}:{BOX}:1"]
    assert (shut["closed_by"], shut["outcome"], shut["closed_turn"], shut["record"]) == (
        "pause", "partial", "t-pause", {"sides": ["left"]})
    assert cover.next_line() == "u1:l1"
    await cover.open(days=days)
    await cover.side("right", days=days)
    after = await cover.close(YES, days=days)
    assert [s.envelope.id for s in after.view.earlier] == [f"{DAY}:{BOX}:1"]
    assert after.record.outcome is Outcome.DONE and cover.next_line() == "u1:l2"


@pytest.mark.parametrize("declared", [True, False])
async def test_an_evening_before_a_break_of_29_days_no_longer_counts(cover, declared):
    """From PP-2 on a conclusion waits for evidence since the return (concept §4.5), declared a pause or not."""
    await cover.open()
    await cover.side("left")
    if declared:
        await _paused_and_back(cover, 29)
    else:
        await cover.close()
    await cover.open(days=29)
    await cover.side("right", days=29)
    after = await cover.close(YES, days=29)
    assert after.view.earlier == () and after.record.outcome is Outcome.PARTIAL and cover.next_line() == "u1:l1"
    await cover.open(days=30)               # the line is gone over again, from the return on
    await cover.side("left", days=30, turn="t-again")
    assert (await cover.close(YES, days=30)).record.outcome is Outcome.DONE and cover.next_line() == "u1:l2"


async def test_evenings_add_up_over_more_than_29_days_when_no_gap_between_them_is_that_long(cover):
    await cover.open()
    await cover.side("left")
    await cover.close()
    await cover.open(days=20)
    await cover.close({"felt": "steady"}, days=20)
    await cover.open(days=40)
    await cover.side("right", days=40)
    assert (await cover.close(YES, days=40)).record.outcome is Outcome.DONE


async def test_an_opener_names_a_line_of_the_plan_in_force(cover):
    """A lesson on a line of a version since replaced could move nothing: the client would be taught it again."""
    revised = await cover.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "hop"}],
                                                  in_force=True, why="correction: one line is enough"),
                                run=cover.run("t-revise"))
    assert not revised.failed, revised.text
    for gone in (cover.line(), cover.line(plan="plan-2", version=2, attempt=2)):
        assert isinstance(await cover.open(line=gone), str) and cover.stored() == {}
    assert (await cover.open(line=cover.line(plan="plan-2", version=2))).opened


async def test_a_line_of_a_plan_since_revised_closes_and_moves_nothing(cover):
    await cover.open()
    await cover.side("left")
    await cover.side("right")
    revised = await cover.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=[{"drill": "hop"}],
                                                  in_force=True, why="correction: one line is enough"),
                                run=cover.run("t-revise"))
    assert "goes on under this version" in revised.text
    done = await cover.close(YES)
    assert done.record.outcome is Outcome.DONE and done.pointer is None
    assert cover.raw("coaching_current")["_pointer"] == {"line": "u1:l1", "plan": "plan-2", "version": 2, "attempt": 1}


async def test_a_late_report_amends_the_closed_record_and_moves_the_pointer_it_left(cover):
    await cover.open()
    await cover.side("left")
    await cover.close(YES)
    await cover.side("right", days=1, turn="t-late")            # what the client tells the next day
    late = await cover.report(1, {"felt": "shaky"})
    assert late.record.outcome is Outcome.DONE and len(cover.stored()) == 1 and not late.opened
    assert [(a.turn, a.why, a.on) for a in late.record.amendments] == [
        ("t-late", "they told it later", DAY + timedelta(days=1))]
    assert late.pointer.line == cover.next_line() == "u1:l2" and late.view.closer is None
    assert "needs its why" in await cover.report(1, {"felt": "steady"}, why=" ")
    assert "names a line of the unit plan" in await cover.report(1, {"next_line": "u7:l1"})
    assert len(cover.stored()[late.record.envelope.id]["amendments"]) == 1


async def test_a_late_report_closes_a_sitting_still_open_and_writes_one_closed_when_the_day_has_none(cover):
    await cover.open()
    await cover.side("left", turn="t-late")
    await cover.side("right", turn="t-late")
    shut = await cover.report(0, YES, days=0)
    assert (shut.record.closed_by, shut.record.outcome) == ("toy:close", Outcome.DONE) and cover.next_line() == "u1:l2"
    await cover.side("left", days=3, turn="t-3")
    await cover.side("right", days=3, turn="t-3")
    told = await cover.report(2, YES, days=3, turn="t-3", line=cover.line("u1:l2"))
    assert told.opened and told.record.status is SittingStatus.CLOSED and told.record.outcome is Outcome.DONE
    assert (told.record.performed_on, told.record.recorded_on) == (DAY + timedelta(days=1), DAY + timedelta(days=3))
    assert told.pointer.line is None and cover.next_line() is None
    kept = (await cover.store.read_projection(USER, SLUG, ())).exits["sitting"].by_step["sitting"]
    assert kept.id == told.record.envelope.id


async def test_a_report_that_may_not_be_taken_is_told_why(cover):
    assert "has not come yet" in await cover.report(-1, YES)
    assert "not by 'pause'" in await cover.report(1, YES, closer="pause")
    assert "names a line of the unit plan" in await cover.report(1, {"next_line": "u7:l1"})
    assert "no box" in await cover.sittings.report(cover.run(), "toy:gone", "toy:close", DAY, YES, "late", "chat",
                                                   cover.line())
    assert cover.stored() == {}


async def test_a_report_by_a_role_agent_adds_its_fields_and_decides_nothing(cover):
    await cover.open()
    held = (await cover.close()).record
    run = replace(cover.run(turn="t-review", days=1), actor="role_agent:toy")
    added = await cover.sittings.report(run, BOX, "toy:close", DAY, YES, "", "chat", cover.line())
    assert added.record.outcome is held.outcome and added.record.amendments[0].actor.value == "role_agent"


async def test_a_sitting_that_changed_meanwhile_is_not_written_over(cover, monkeypatch):
    opened = (await cover.open()).record
    read = cover.store.open_sittings

    async def closed_since(user_id, slug):
        page = await read(user_id, slug)
        await cover.store.sitting_conditional(USER, SLUG, opened.envelope.id, SittingStatus.OPEN, lambda s, p: (
            SittingChange(replace(s, status=SittingStatus.CLOSED, closed_at=cover.clock(), closed_by="toy:close",
                                  outcome=Outcome.UNKNOWN))))
        return page

    monkeypatch.setattr(cover.store, "open_sittings", closed_since)
    assert "changed while this was written" in await cover.close(YES)
    assert cover.stored()[opened.envelope.id]["outcome"] == "unknown"


async def test_settle_reports_only_the_sittings_it_closed_itself(cover, monkeypatch):
    from src.domain.coaching.store_calls import Page
    opened = (await cover.open()).record
    await cover.close()

    async def as_it_was(user_id, slug):
        return Page((opened,))

    monkeypatch.setattr(cover.store, "open_sittings", as_it_was)
    assert await cover.sittings.settle(cover.run(days=1)) == ()
    assert cover.stored()[opened.envelope.id]["closed_by"] == "toy:close"


async def test_two_late_reports_of_a_day_with_no_record_write_one(cover, monkeypatch):
    read = cover.store.sittings_since
    other = {}

    async def reported_since(user_id, slug, day):
        page = await read(user_id, slug, day)
        if not other:
            other["first"] = None
            other["first"] = await cover.report(1, YES, turn="t-first")
        return page

    monkeypatch.setattr(cover.store, "sittings_since", reported_since)
    second = await cover.report(1, YES)
    assert other["first"].opened and isinstance(second, str) and other["first"].record.envelope.id in second
    assert len(cover.stored()) == 1


async def test_a_failed_write_is_logged_and_raised_and_settle_goes_on(cover, monkeypatch, caplog):
    await cover.open()

    async def down(*args, **kwargs):
        raise RuntimeError("the store is down")

    monkeypatch.setattr(cover.store, "sitting_conditional", down)
    with pytest.raises(RuntimeError):
        await cover.close(YES)
    assert await cover.sittings.settle(cover.run(days=1)) == ()             # the next settle closes it
    monkeypatch.setattr(cover.store, "commit", down)
    with pytest.raises(RuntimeError):
        await cover.report(1, YES, days=5)
    assert caplog.text.count("not written: RuntimeError") == 3


async def test_a_sitting_of_a_box_with_no_rule_is_left_and_stops_nothing(cover):
    gone = await cover.kit.open(sitting(1, on=DAY, box=toy.CHECKIN))
    assert await cover.close() == f"no sitting of the box '{BOX}' is open"
    mine = (await cover.open()).record
    assert [s.envelope.id for s in await cover.sittings.settle(cover.run(days=1))] == [mine.envelope.id]
    assert cover.stored()[gone.envelope.id]["status"] == "open"


async def test_an_opener_of_the_day_a_sitting_is_still_open_on_feeds_it_after_that_day_too(cover):
    first = (await cover.open()).record
    again = await cover.open(days=1, on=DAY)
    assert not again.opened and again.record == first and len(cover.stored()) == 1


async def test_a_line_the_coach_takes_again_is_not_left_by_an_addition_to_the_evening_that_did_it(cover):
    await cover.open()
    await cover.side("left")
    await cover.side("right")
    done = await cover.close({**YES, "next_line": "u1:l1"})
    assert done.record.outcome is Outcome.DONE and done.pointer is None
    added = await cover.report(0, {"felt": "steady"}, days=0)
    assert added.record.outcome is Outcome.DONE and added.pointer is None and cover.next_line() == "u1:l1"


async def test_a_day_told_of_after_a_later_lesson_names_no_line_to_take(cover):
    await cover.open(days=2)
    told = await cover.report(1, {**YES, "next_line": "u1:l2"}, days=2)
    assert told.opened and told.pointer is None and cover.next_line() == "u1:l1"


async def test_a_close_judged_and_then_overtaken_is_not_answered_as_made(cover, monkeypatch):
    opened = (await cover.open()).record

    async def overtaken(user_id, slug, key, expected, change):
        assert change(opened, None) is not None         # the first run of the transaction; the second finds it closed
        return None

    monkeypatch.setattr(cover.store, "sitting_conditional", overtaken)
    assert "changed while this was written" in await cover.close(YES)


# ----------------------------------------------------------------------------- a line replaced, and the switch


async def test_a_types_own_days_decide_which_evenings_count(cover):
    """`return.line_only_below` is a type's to change."""
    declared = replace(toy.cover_descriptor(), policies={"return_line_only_below": 3})
    registry = CoachingRegistry.build([TypeRegistration(declared, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    cover.sittings = SittingService(cover.store, registry, cover.sittings._replay, clock=cover.clock)
    await cover.open()
    await cover.side("left")
    await cover.close()
    for days, counted in ((2, 1), (5, 0)):
        await cover.open(days=days)
        await cover.side("left", days=days)
        assert len((await cover.close(days=days)).view.earlier) == counted


async def test_an_opener_on_a_replaced_line_is_told_what_to_send_instead(cover):
    gone = cover.line("u1:l2", plan="plan-0")
    told = await cover.open(line=gone)
    assert "u1:l2 (plan plan-0, version 1, attempt 1)" in told
    assert "send u1:l1, the next line of the plan in force, with its plan plan-1, version 1, attempt 1" in told
    assert isinstance(await cover.open(line=cover.line(attempt=2)), str) and cover.stored() == {}
    for line in ("u1:l1", "u1:l2"):
        await cover.open(line=cover.line(line))
        for side in ("left", "right"):
            await cover.side(side, turn=f"t-{line}")
        await cover.close(YES)
    assert cover.next_line() is None
    assert "send a line of the plan in force to run again (none of its lines is left to run)" in await cover.open(line=gone)
    assert (await cover.open()).opened                              # a line of the plan in force, run again


async def test_an_opener_is_not_refused_for_what_moves_nothing_or_is_told_of_later(cover):
    await cover.open()
    fed = await cover.open(line=cover.line(plan="plan-0"))          # an open sitting is fed, whatever line is named
    assert not fed.opened and fed.record.line == cover.line()
    await cover.close()
    assert (await cover.open(line=TRIAL_LINE)).opened               # the trial is of no plan
    await cover.close()
    told = await cover.report(1, YES, days=1, line=cover.line(plan="plan-0"))
    assert not isinstance(told, str)                                # a report tells what was run then


async def test_an_opener_with_no_pointer_to_read_opens(kit_db):
    cover = CoverWorld(kit_db)
    assert (await cover.open()).opened and "_pointer" not in cover.raw("coaching_current")


async def test_a_line_the_plan_in_force_does_not_hold_is_refused_and_nothing_is_written(cover):
    """The coach writes the line's id. Taken as given, a mistyped one would close `done` and move nothing, a next line
    named at its close included: a lesson taught and never counted."""
    for refused in (await cover.open(line=cover.line("u1:l9")),
                    await cover.report(1, {**YES, "next_line": "u1:l2"}, line=cover.line("u1:l9"))):
        assert isinstance(refused, str) and "u1:l1" in refused and "u1:l2" in refused       # the lines there are
    assert cover.stored() == {} and cover.next_line() == "u1:l1"


async def test_a_line_of_a_unit_the_plan_in_force_is_not_of_is_refused_and_nothing_is_written(cover):
    """The other half of a mistyped id: no version of `u2` is `plan-1`, so the plan is not found and cannot refuse it."""
    refused = await cover.open(line=SittingLine("plan-1", 1, "u2", 1, "u2:l1"))
    assert isinstance(refused, str) and "u2:l1" in refused and "send u1:l1" in refused
    late = await cover.report(1, YES, line=SittingLine("plan-1", 1, "u2", 1, "u2:l1"))
    assert late == refused and cover.stored() == {} and cover.next_line() == "u1:l1"
    assert (await cover.report(1, YES, line=SittingLine("plan-0", 1, "u0", 1, "u0:l1"))).opened     # an older plan's


async def test_an_openers_line_is_looked_up_once_and_after_what_the_programme_says_first(cover, monkeypatch):
    asked, plans = [], cover.store.plans

    async def counted(*args):
        asked.append(args)
        return await plans(*args)

    monkeypatch.setattr(cover.store, "plans", counted)
    replaced = await cover.open(line=cover.line("u1:l9", plan="plan-0"))
    assert "send u1:l1, the next line of the plan in force" in replaced     # not the lines of the plan since replaced
    refused = await cover.open(line=cover.line("u1:l9"))
    assert refused == "the plan plan-1, version 1, has no line u1:l9; send one of its lines: u1:l1, u1:l2"
    assert (await cover.open()).opened and len(asked) == 3
    assert not (await cover.open(line=cover.line("u1:l9"))).opened          # an open sitting is fed, whatever is named
    await cover.close()
    asked.clear()
    assert (await cover.open(line=TRIAL_LINE)).opened
    assert len(asked) == 0                                                  # the trial is of no plan


async def test_the_day_of_the_last_sitting_is_known_however_it_was_closed_and_never_goes_back(cover):
    """`Facts.last_sitting_on`: an open sitting is none yet; one a pause closed counts by its own day; an addition to
    it and a report of an earlier day told of later leave the day as it is."""
    reader = ProgrammeReader(cover.store, COVER, {toy.PACKAGE: cover.services})

    async def last(days):
        day = DAY + timedelta(days=days)
        return (await reader.read(USER, SLUG, toy.PACKAGE, day, DAY)).facts.last_sitting_on

    assert await last(0) is None
    cover.clock.day(3)
    await cover.open(days=3)
    assert await last(3) is None
    fields = {"start": str(DAY + timedelta(days=3)), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}
    paused = await cover.write("start", item("add", attribute="pauses", fields=fields), run=cover.run(days=3))
    assert not paused.failed, paused.text
    assert await last(3) == await last(60) == DAY + timedelta(days=3)
    cover.clock.day(1)
    assert not isinstance(await cover.report(1, YES, days=4), str)
    assert not isinstance(await cover.report(3, YES, days=4, turn="t-later"), str)
    assert await last(60) == DAY + timedelta(days=3)


# ----------------------------------------------------------------------------- what a type's opener reads and feeds


async def test_where_a_box_stands_names_the_line_next_with_its_stamp_and_writes_nothing(cover):
    before = {name: dict(cover.raw(name)) for name in ("coaching_current", "coaching_sittings")}
    standing = await cover.sittings.standing(cover.run(), BOX)
    assert (standing.today, standing.status, standing.active) == (DAY, "active", True)
    assert standing.lines == ("u1:l1", "u1:l2") and standing.next == cover.line()
    assert standing.at("u1:l2") == cover.line("u1:l2") and standing.at("u1:l9") is None
    assert (standing.last, standing.open_now) == (None, None)
    assert before == {name: dict(cover.raw(name)) for name in before}


async def test_an_open_sitting_of_an_ended_day_is_the_last_and_not_todays(cover):
    await cover.open(days=-1)
    standing = await cover.sittings.standing(cover.run(), BOX)
    assert standing.open_now is None and standing.last.performed_on == YESTERDAY
    opened = await cover.open()
    standing = await cover.sittings.standing(cover.run(), BOX)
    assert standing.open_now == standing.last == opened.record


async def test_a_paused_programme_and_one_with_no_unit_plan_stand_so(world):
    standing = await world.sittings.standing(world.run(), "toy:session")
    assert (standing.pointer, standing.next, standing.at("u1:l1"), standing.lines) == (None, None, None, ())
    span = {"start": str(DAY), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}
    answer = await world.write("start", item("add", attribute="pauses", fields=span))
    assert not answer.failed, answer.text
    standing = await world.sittings.standing(world.run(), "toy:session")
    assert (standing.status, standing.active) == ("paused", False)


async def test_a_look_at_an_open_sitting_is_the_view_its_rule_would_judge(cover):
    opened = await cover.open()
    await cover.side("left")
    view = await cover.sittings.look(cover.run(turn="t-look"), opened.record)
    assert [e.fields["side"] for e in view.evidence] == ["left"] and view.closer is None
    assert cover.stored()[opened.record.envelope.id]["status"] == "open"


async def test_feeding_an_open_sitting_merges_what_it_is_given_for_what_it_holds(cover):
    opened = await cover.open()
    held = []

    def add(record):
        held.append(dict(record))
        return {"felt": "steady"}

    fed = await cover.sittings.feed(cover.run(), BOX, add)
    assert held == [{}] and fed.record.record == {"felt": "steady"}
    again = await cover.sittings.feed(cover.run(), BOX, lambda record: {"ran": "yes"})
    assert again.record.record == {"felt": "steady", "ran": "yes"}
    assert cover.stored()[opened.record.envelope.id]["status"] == "open" and cover.next_line() == "u1:l1"


async def test_a_feed_that_may_not_be_taken_is_told_why_and_writes_nothing(cover, monkeypatch):
    none = await cover.sittings.feed(cover.run(), BOX, lambda held: {"felt": "steady"})
    assert isinstance(none, str) and BOX in none
    assert isinstance(await cover.sittings.feed(cover.run(), "toy:unknown", lambda held: {}), str)
    opened = await cover.open()
    refused = await cover.sittings.feed(cover.run(), BOX, lambda held: {"undeclared": "x"})
    assert "undeclared" in refused and cover.stored()[opened.record.envelope.id]["record"] == {}

    async def moved(*args, **kwargs):
        return None

    monkeypatch.setattr(cover.store, "sitting_conditional", moved)
    assert opened.record.envelope.id in await cover.sittings.feed(cover.run(), BOX, lambda held: {"felt": "steady"})

    async def broken(*args, **kwargs):
        raise RuntimeError("Toy failure")

    monkeypatch.setattr(cover.store, "sitting_conditional", broken)
    with pytest.raises(RuntimeError):
        await cover.sittings.feed(cover.run(), BOX, lambda held: {"felt": "steady"})


# ----------------------------------------------------------------------------- the day's evidence, and a named line


async def test_evidence_of_the_day_before_the_opener_is_the_sittings_up_to_the_close_of_the_one_before(cover):
    await cover.side("left", days=-1, turn="t-0")           # another day's is no part of it
    await cover.side("right", turn="t-1")
    await cover.open()
    first = await cover.close(YES)
    assert first.record.outcome is Outcome.PARTIAL and [e.fields["side"] for e in first.view.evidence] == ["right"]
    await cover.side("left", turn="t-2")
    await cover.open(turn="t-open-2")
    second = await cover.close(YES, turn="t-close-2")
    assert [e.fields["side"] for e in second.view.evidence] == ["left"] and second.record.outcome is Outcome.DONE
    amended = await cover.report(0, {"felt": "steady"}, days=0, turn="t-3")
    assert [e.fields["side"] for e in amended.view.evidence] == ["left"]        # its own bound, whenever it is judged


async def test_a_trials_evidence_too_starts_at_the_close_of_the_trial_before_it(cover):
    await cover.side("left", turn="t-1")
    await cover.open(line=TRIAL_LINE)
    assert len((await cover.close(YES)).view.evidence) == 1
    await cover.open(line=TRIAL_LINE, turn="t-open-2")
    assert (await cover.close(YES, turn="t-close-2")).view.evidence == ()


async def test_a_report_that_names_its_line_leaves_a_sitting_of_another_line_alone(cover):
    async def told(line, fields, turn):
        return await cover.sittings.report(cover.run(turn=turn), BOX, "toy:close", DAY, fields, "told", "chat",
                                           cover.line(line), of_line=True)

    opened = await cover.open()
    other = await told("u1:l2", YES, "t-2")
    assert other.opened and other.record.line == cover.line("u1:l2") and other.pointer is None
    assert cover.stored()[opened.record.envelope.id]["status"] == "open"
    again = await told("u1:l2", {"felt": "steady"}, "t-3")
    assert again.record.envelope.id == other.record.envelope.id and len(again.record.amendments) == 1
    shut = await told("u1:l1", {"felt": "steady"}, "t-4")
    assert shut.record.envelope.id == opened.record.envelope.id and shut.record.status is SittingStatus.CLOSED
    assert len(cover.stored()) == 2


async def test_a_sitting_reported_while_another_was_open_keeps_its_evidence_when_it_is_judged_again(cover):
    await cover.side("left", turn="t-1")
    await cover.side("right", turn="t-1")
    await cover.open()
    told = await cover.sittings.report(cover.run(turn="t-2"), BOX, "toy:close", DAY, YES, "told", "chat",
                                       cover.line("u1:l2"), of_line=True)
    assert told.record.outcome is Outcome.DONE
    await cover.close(YES)                      # the first closes after the second was written
    again = await cover.sittings.report(cover.run(turn="t-3"), BOX, "toy:close", DAY, {"felt": "steady"}, "more", "chat",
                                        cover.line("u1:l2"), of_line=True)
    assert again.record.outcome is Outcome.DONE and len(again.view.evidence) == 2
