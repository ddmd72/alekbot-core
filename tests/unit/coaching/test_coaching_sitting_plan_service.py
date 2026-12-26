"""A sitting's plan through the sitting interface, the store and a chat's read (COACHING_PLATFORM_RFC §5.3.2, §5.3.4):
an opening that brings one, one that is refused or fails, a change while the sitting is open, and what is left of it when
the sitting closes, is told of later or was stored before there were plans. The real services over the store kit, on the
toy, whose opener is raised as ever. Every value is invented."""
import asyncio
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from src.composition.coaching_setup import coaching_run_hooks
from src.domain.coaching.names import LIST_PREFIXES, TRIAL_LINE, SittingStatus
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_hooks import ProjectRun, ProjectView
from src.domain.run_project import run_zone_scope
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.sitting_service import SittingService
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.test_coaching_sitting_service import BOX, CoverWorld
from tests.unit.coaching.write_world import DAY, item

PLANNED = CoachingRegistry.build([TypeRegistration(toy.planned_descriptor(), assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
KEY = f"{DAY}:{BOX}:1"


def part(name, *ids):
    return {"name": name, "text": f"does the {name} once", "ids": list(ids)}


SENT = {"why": "toy reason", "parts": [part("stand", "left"), part("hop", "right")], "leave_out_first": "p1"}


class PlannedWorld(CoverWorld):
    """The world of the toy whose sittings open with a plan."""

    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)

        async def nothing(user_id, slug, package) -> None:
            return None

        self.writes = CoachingWriteService(self.store, PLANNED, self.dispatch.dispatch, clock=self.clock)
        self.sittings = SittingService(self.store, PLANNED, nothing, clock=self.clock)
        self.reader = ProgrammeReader(self.store, PLANNED, {toy.PACKAGE: self.services})

    async def unit(self, *outline, days=0):
        answer = await self.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=list(outline), in_force=True,
                                                    why="correction: toy reason"), run=self.run(f"t-plan-{days}", days=days))
        assert not answer.failed, answer.text

    async def begin(self, plan=SENT, days=0, line=None, turn="t-open", origin="chat", attempt=1, known=()):
        return await self.sittings.open(self.run(turn=turn, days=days, attempt=attempt), BOX, origin, line or self.line(),
                                        DAY + timedelta(days=days), plan=plan, known=known)

    async def change(self, turn="t-change", days=0, attempt=1, known=(), box=BOX, **change):
        return await self.sittings.change_plan(self.run(turn=turn, days=days, attempt=attempt), box, change, known)

    async def says(self, days=0):
        read = await self.reader.read(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=days), DAY, state=True)
        return render_summary(read, RunKind.CHAT).text


@pytest.fixture
async def world(kit_db):
    made = PlannedWorld(kit_db)
    await made.unit({"what": "toy stand", "sides": ["left"]}, {"what": "toy hop", "sides": ["right"]})
    return made


# ----------------------------------------------------------------------------- the opening


async def test_an_opening_keeps_its_plan_on_the_record_and_the_next_message_shows_it(world):
    opened = await world.begin()
    assert opened.opened and [(p.id, p.ids) for p in opened.record.plan.parts] == [("p1", ("left",)), ("p2", ("right",))]
    assert (opened.record.plan.at, opened.record.plan.turn) == (opened.record.opened_at, opened.record.envelope.turn)
    [stored] = (await world.store.open_sittings(USER, SLUG)).records
    assert stored == opened.record
    text = await world.says()
    assert "THE PLAN OF THIS PRACTICE, u1:l1, as you made it at " in text and "\np2 hop: \"does the hop once\" · right\n" in text


@pytest.mark.parametrize("plan, said", [
    (None, "the practice has no plan yet, and it opens with one: send why"),
    ({**SENT, "parts": [part("stand", "left")] * 9}, "it has 9 parts and holds 8"),
    ({**SENT, "parts": [part("stand", "left", "gone")]}, "no record knows gone (part 1): name things by their ids, such as left, right"),
])
async def test_an_opening_whose_plan_is_refused_writes_nothing_and_the_next_one_opens(world, plan, said):
    assert said in await world.begin(plan)
    assert world.stored() == {}
    again = await world.begin(turn="t-open")
    assert again.opened and again.record.envelope.id == KEY


async def test_a_line_that_may_not_be_opened_is_said_before_its_plan(world):
    assert "has no line u1:l9" in await world.begin(None, line=world.line("u1:l9"))


async def test_an_id_is_known_from_any_version_of_the_unit_the_clients_entries_and_the_types_word(world):
    await world.unit({"what": "toy lean", "sides": ["right"]}, days=0)      # the second version names no left
    answer = await world.write("goals", item("add", attribute="events", as_="day", fields={"text": "toy fair", "date": "2027-03-12"}))
    assert not answer.failed, answer.text
    line = world.line(plan="plan-2", version=2)
    ids = ("left", "right", "evt-1", "toy-9")
    assert "no record knows toy-9 (part 1)" in await world.begin({**SENT, "parts": [part("stand", *ids)], "leave_out_first": ""}, line=line)
    opened = await world.begin({**SENT, "parts": [part("stand", *ids)], "leave_out_first": ""}, line=line, known={"toy-9"})
    assert not isinstance(opened, str), opened
    assert opened.record.plan.touches == ids


async def test_an_id_only_an_earlier_version_names_is_known_and_so_are_goals_and_situations(world):
    # The toy knows its two sides without any plan (what a line that names nothing works on), so the id is a third one.
    await world.unit({"what": "toy lean", "sides": ["both"]})
    await world.unit({"what": "toy hop", "sides": ["right"]})
    for attribute, fields in (("goals", {"what": "stand a minute"}), ("situations", {"text": "a toy ledge"})):
        answer = await world.write("goals", item("add", attribute=attribute, fields=fields))
        assert not answer.failed, answer.text
    ids, now = ("both", "goal-1", "situ-1"), world.line(plan="plan-3", version=3)
    opened = await world.begin({"why": "toy reason", "parts": [part("stand", *ids)]}, line=now)
    assert not isinstance(opened, str), opened
    changed = await world.change(why="more", parts=[part("lean", *ids)])
    assert opened.record.plan.touches == changed.record.plan.parts_now[-1].ids == ids


async def test_only_an_opening_that_plans_reads_the_clients_entries(world, monkeypatch):
    read, commit = [], world.store.commit

    async def noted(user_id, slug, names, apply):
        read.append({doc.attribute for doc in names.docs})
        return await commit(user_id, slug, names, apply)

    monkeypatch.setattr(world.store, "commit", noted)
    await world.begin(None, origin="toy:phone")
    await world.begin()
    assert read[0] == {"pauses"} and read[1] == set(LIST_PREFIXES)          # every list that shows its entries by an id
    assert {"pauses", "goals", "situations", "events", "requests", "interests", "material"} < read[1]


async def test_a_trial_plans_what_every_line_that_names_nothing_works_on(world):
    opened = await world.begin(line=TRIAL_LINE)
    assert opened.record.plan.touches == toy.SIDES


async def test_a_repeated_opening_changes_nothing(world):
    first = await world.begin()
    other = {"why": "another reason", "parts": [part("lean", "right")]}
    for turn, attempt, plan in (("t-open", 1, SENT), ("t-open", 2, other), ("t-open", 2, None), ("t-later", 1, other)):
        again = await world.begin(plan, turn=turn, attempt=attempt)
        assert not again.opened and again.record == first.record
    assert (await world.store.open_sittings(USER, SLUG)).records == (first.record,)


async def test_two_openings_at_once_keep_the_plan_of_the_one_that_opened(world):
    answers = await asyncio.gather(*(world.begin({**SENT, "why": f"toy reason {n}"}, turn=f"t-{n}") for n in range(3)))
    assert sorted(a.opened for a in answers) == [False, False, True] and len({a.record.plan.why for a in answers}) == 1


async def test_an_opening_that_fails_leaves_no_sitting_and_no_plan(world, monkeypatch):
    async def down(*args, **kwargs):
        raise RuntimeError("the store is down")

    with monkeypatch.context() as broken:
        broken.setattr(world.store, "commit", down)
        with pytest.raises(RuntimeError):
            await world.begin()
    assert world.stored() == {} and (await world.begin()).record.plan.why == "toy reason"


async def test_a_sitting_code_opens_has_no_plan_until_the_coach_sends_one(world):
    opened = await world.begin(None, origin="toy:phone")
    assert opened.opened and opened.record.plan is None
    assert "PLAN OF THIS" not in await world.says()
    assert "the practice has no plan yet" in await world.change(why="late", leave_out=["p1"])
    given = await world.change(**SENT)
    assert [p.id for p in given.record.plan.parts] == ["p1", "p2"] and given.record.plan.changes == ()
    assert "THE PLAN OF THIS PRACTICE" in await world.says()


async def test_an_opening_gives_a_sitting_code_opened_the_plan_it_has_not(world):
    opened = (await world.begin(None, origin="toy:phone")).record
    refused = await world.begin({**SENT, "parts": [part("stand", "gone")]}, turn="t-2")
    assert "no record knows gone (part 1)" in refused
    assert (await world.store.open_sittings(USER, SLUG)).records == (opened,)
    given = await world.begin(turn="t-2")
    assert not given.opened and [p.id for p in given.record.plan.parts] == ["p1", "p2"]
    assert replace(given.record, plan=None) == opened and given.record.plan.turn.id == "t-2"
    assert (await world.store.open_sittings(USER, SLUG)).records == (given.record,)
    other = await world.begin({"why": "another reason", "parts": [part("lean", "right")]}, turn="t-3")
    assert other.record == given.record                                       # a plan that stands stays


@pytest.mark.parametrize("sent", ["u1:l2", "u1:l77", TRIAL_LINE])
async def test_a_plan_for_another_line_is_not_given_to_the_sitting_that_is_open(world, sent):
    opened = (await world.begin(None, origin="toy:phone")).record
    refused = await world.begin(line=sent if sent == TRIAL_LINE else world.line(sent), turn="t-2")
    name = "the trial" if sent == TRIAL_LINE else f"{sent} (version 1 of the plan)"
    assert refused == (
        f"the practice open now is on u1:l1 (version 1 of the plan), not on {name}, so this plan is not taken. To plan the "
        "one that is open, send a plan for its line, with this call or a later one while it is open; to run another line, "
        "close it first")
    assert (await world.store.open_sittings(USER, SLUG)).records == (opened,)
    assert (await world.begin(None, line=world.line("u1:l2"), turn="t-3")).record == opened     # no plan sent: fed as ever
    assert (await world.begin(turn="t-4")).record.plan is not None


async def test_the_open_sittings_line_is_known_by_its_words_in_a_newer_version_and_a_trial_by_itself(world):
    await world.begin(None, origin="toy:phone")
    await world.unit({"what": "toy lean", "sides": ["right"]}, {"what": "toy stand", "sides": ["left"]})
    assert "is on u1:l1 (version 1 of the plan), not on u1:l1 (version 2" in await world.begin(
        line=world.line("u1:l1", plan="plan-2", version=2), turn="t-2")
    given = await world.begin(line=world.line("u1:l2", plan="plan-2", version=2), turn="t-2")
    assert given.record.plan is not None and given.record.line == world.line()


async def test_a_trial_code_opened_takes_the_plan_sent_for_the_trial(world):
    await world.begin(None, line=TRIAL_LINE, origin="toy:phone")
    assert (await world.begin(line=TRIAL_LINE, turn="t-2")).record.plan.touches == toy.SIDES


async def test_two_openings_at_once_give_a_sitting_with_no_plan_one(world):
    await world.begin(None, origin="toy:phone")
    answers = await asyncio.gather(*(world.begin({**SENT, "parts": [part(f"stand {n}")]}, turn=f"t-{n}") for n in range(3)))
    assert len({a.record.plan for a in answers}) == 1 and answers[0].record.plan.changes == ()


async def test_a_runs_summary_and_the_pages_say_the_clients_own_time(world):
    await world.root()
    held = (await world.begin()).record
    local = f"{held.plan.at.astimezone(ZoneInfo('Asia/Tokyo')):%H:%M}"
    hooks = coaching_run_hooks(PLANNED, world.store, {toy.PACKAGE: world.services}, clock=world.clock)
    run = ProjectRun(user_id=USER, owner_present=True, zone="Asia/Tokyo", run_origin="chat", generation=1, context={})
    [summary] = (await hooks.run_start(ProjectView(slug=SLUG, project_type=toy.PACKAGE), run)).summary
    assert f"as you made it at {local}: what" in summary and f"opened {local} · " in summary
    pages = ClientPagesService(world.reader, world.store, clock=world.clock)
    with run_zone_scope("Asia/Tokyo"):
        assert f"as you made it at {local}: what" in await pages.read(USER, SLUG, "now.md")
        assert f"plan of {local} · why" in await pages.read(USER, SLUG, f"sittings/{DAY:%Y-%m}.md")
    assert f"as you made it at {held.plan.at:%H:%M} UTC: what" in await pages.read(USER, SLUG, "now.md")     # no zone known


async def test_code_that_opens_may_bring_a_plan_and_it_is_held_to_the_same(world):
    assert "it has 9 parts" in await world.begin({**SENT, "parts": [part("stand")] * 9}, origin="toy:phone")
    assert (await world.begin(origin="toy:phone")).record.plan.why == "toy reason"


# ----------------------------------------------------------------------------- a change


async def test_a_change_is_kept_under_the_plan_and_shown_the_next_message(world):
    first = (await world.begin()).record
    more = await world.change(why="they asked for it", parts=[part("lean", "left")], leave_out=["p2"])
    assert not more.opened and more.record.status is SittingStatus.OPEN and more.record.record == first.record
    assert [p.id for p in more.record.plan.parts_now] == ["p1", "p3"] and more.record.plan.parts == first.plan.parts
    assert '"they asked for it": added p3 lean: "does the lean once" · left; left out p2 hop' in await world.says()
    again = await world.change(why="other words", leave_out=["p1"], attempt=2)          # the turn run again
    assert again.record == more.record == (await world.store.open_sittings(USER, SLUG)).records[0]


async def test_a_change_that_may_not_be_made_is_told_why_and_writes_nothing(world):
    assert await world.change(why="late", leave_out=["p1"]) == f"no sitting of the box '{BOX}' is open"
    opened = (await world.begin()).record
    assert "p9 does not stand in the plan" in await world.change(why="late", leave_out=["p9"])
    assert "no record knows gone (part 1)" in await world.change(why="more", parts=[part("lean", "gone")])
    assert (await world.change(why="more", parts=[part("lean", "gone")], known=("gone",))).record.plan.touches[-1] == "gone"
    assert "no box 'toy:gone'" in await world.change(box="toy:gone", why="late")
    await world.close()
    assert "no sitting" in await world.change(turn="t-after", why="late", leave_out=["p1"])
    assert opened.plan.parts == (await world.store.sittings_since(USER, SLUG, DAY)).records[0].plan.parts


async def test_what_is_fed_into_a_sitting_leaves_its_plan(world):
    opened = (await world.begin()).record
    fed = await world.sittings.feed(world.run(), BOX, lambda record: {"felt": "steady"})
    assert fed.record.record == {"felt": "steady"} and fed.record.plan == opened.plan


async def test_a_box_that_declares_no_plan_takes_none(kit_db):
    cover = CoverWorld(kit_db)
    said = "a sitting of the box 'toy:session' keeps no plan; send the call without one"
    assert await cover.sittings.open(cover.run(), BOX, "chat", TRIAL_LINE, DAY, plan=SENT) == said
    assert (await cover.open(line=TRIAL_LINE)).record.plan is None
    assert await cover.sittings.change_plan(cover.run(), BOX, SENT) == said


# ----------------------------------------------------------------------------- closed, told of later, older


async def test_a_closed_sitting_keeps_its_plan_whoever_closes_it(world):
    plan = (await world.begin()).record.plan
    assert (await world.close({"ran": "cut_short"})).record.plan == plan
    second = (await world.begin(turn="t-2")).record
    [ended] = await world.sittings.settle(world.run(turn="t-3", days=1))
    assert (ended.envelope.id, ended.closed_by, ended.plan) == (second.envelope.id, "day_end", second.plan)
    assert "PLAN OF THIS" not in await world.says(days=1)
    amended = await world.report(1, {"felt": "steady"})
    assert amended.record.plan == second.plan and amended.record.amendments


async def test_a_pause_keeps_the_plan_of_the_sitting_it_closes(world):
    plan = (await world.begin()).record.plan
    paused = await world.write("pause", item("add", attribute="pauses", fields={
        "start": str(DAY), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}))
    assert not paused.failed, paused.text
    [held] = (await world.store.sittings_since(USER, SLUG, DAY)).records
    assert (held.closed_by, held.plan) == ("pause", plan)


async def test_a_sitting_told_of_later_has_no_plan_and_is_asked_for_none(world):
    told = await world.report(1, {"ran": "cut_short"})
    assert told.opened and told.record.plan is None


async def test_a_sitting_stored_before_there_were_plans_reads_with_none(world):
    await world.begin()
    assert world.kit.raw("coaching_sittings")[KEY].pop("plan")                 # as it was written then
    [held] = (await world.store.open_sittings(USER, SLUG)).records
    assert held.plan is None and "PLAN OF THIS" not in await world.says()


# ----------------------------------------------------------------------------- what a chat reads


async def test_the_labels_of_what_the_plan_touches_reach_the_types_section(world):
    for side, label in (("left", "shaky"), ("right", "steady")):
        answer = await world.write("sitting", item("set", attribute="toy:skill_label", key=side, fields={"label": label}))
        assert not answer.failed, answer.text
    await world.begin()                                             # its line names the left alone
    assert "LABELS · left shaky · right steady" in await world.says()
    await world.change(why="late", leave_out=["p2"])
    assert "LABELS · left shaky\n" in await world.says()


async def test_a_plan_costs_a_chats_start_no_read(world):
    async def documents():
        world.kit.meter.take()
        await world.says()
        return world.kit.meter.take()

    await world.begin(None, origin="toy:phone")
    before = await documents()
    await world.change(why="toy reason", parts=[part("stand", "left")])         # what the line names, so no key is added
    assert await documents() == before > 0
