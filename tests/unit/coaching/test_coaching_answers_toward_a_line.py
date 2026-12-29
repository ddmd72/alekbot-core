"""What is answered toward a line is one reckoning (`NamedThings.toward`, COACHING_PLATFORM_RFC §5.3.4, §5.5.5): what a
chat's summary says of the line at hand and what a close then decides, asserted together over the same store, on the toy
type; and how far back a close reads (`sitting_read.py`). Every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.facts import LOOKBACK_DAYS
from src.domain.coaching.names import Outcome, RecordKind
from src.domain.coaching.records import PlanRecord, SittingLine
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.sittings import SittingRead, left_behind
from src.domain.coaching.store_calls import Page
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.validation import TypeAssets
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.sitting_read import read_sittings
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, closed, drill, env, sitting
from tests.unit.coaching.test_coaching_sitting_service import BOX, COVER, CoverWorld
from tests.unit.coaching.write_world import DAY, item

YES, CUT = {"ran": "yes"}, {"ran": "cut_short"}
BOTH = {"what": "toy stand", "sides": ["left", "right"]}
OUTSIDE = "answered outside this line's sittings, so not counted"
LOOSE = "answered today outside this line's sittings, counts only once a sitting of it is opened today"
NOT_YET = "still to come"
LEAD = "  toward finishing this line: "                    # whose count it is, before the groups


class LineWorld(CoverWorld):
    """The world of the covered toy, with what a chat's summary says of the line at hand."""

    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.reader = ProgrammeReader(self.store, COVER, {toy.PACKAGE: self.services})

    async def plan(self, *outline, days=0):
        answer = await self.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=list(outline), in_force=True,
                                                    why="correction: toy reason"), run=self.run(f"t-plan-{days}", days=days))
        assert not answer.failed, answer.text

    async def side(self, side, days=0, turn=""):
        """A turn of its own each day: the same write of one turn is one record."""
        await super().side(side, days=days, turn=turn or f"t-drill-{days}")

    async def swing(self, side, days=0):
        """A side tried and not managed, now."""
        tried = drill("ev-swing", DAY + timedelta(days=days), side=side)
        await self.kit.append(replace(tried, evidence_kind="toy:swing", envelope=replace(tried.envelope, at=self.clock())))

    async def text(self, days=0):
        read = await self.reader.read(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=days), DAY, state=True)
        return render_summary(read, RunKind.CHAT).text

    async def says(self, days=0):
        """The groups of the line at hand's things, by the summary's own words."""
        text = await self.text(days)
        line = next(x for x in text.split("\n") if x.startswith("  ") and "client/gear.md" in x)
        assert line.startswith(LEAD), line
        return dict(group.split(": ") for group in line[len(LEAD):].split(" → ")[0].split(" · "))

    async def evening(self, *sides, line="u1:l1", days=0, fields=CUT, **stamp):
        opened = await self.open(days=days, line=self.line(line, **stamp))
        assert not isinstance(opened, str), opened
        for side in sides:
            await self.side(side, days=days)
        return await self.close(fields, days=days)


@pytest.fixture
async def world(kit_db):
    made = LineWorld(kit_db)
    await made.plan(BOTH, {"what": "toy lean", "sides": ["right"]}, {"what": "toy hop", "sides": ["left"]})
    return made


def _lacks(answer):
    return answer.record.outcome.value, toy.missing(answer.view)


async def _last_evening(world, side, days, before, inside, **stamp):
    """The evening that asks for the line's end: what the summary says before it opens and in it, and the close."""
    assert await world.says(days) == before
    await world.open(days=days, line=world.line(**stamp))
    await world.side(side, days=days)
    assert await world.says(days) == inside
    return _lacks(await world.close(YES, days=days))


async def test_an_answer_in_another_lines_sitting_is_said_apart_and_asked_for_again(world):
    await world.evening("left")
    world.clock.day(1)
    done = await world.evening("right", line="u1:l2", days=1, fields=YES)
    assert done.record.outcome is Outcome.DONE
    world.clock.day(1)
    assert await world.open(days=2, line=world.line("u1:l1")) and await world.close({**CUT, "next_line": "u1:l1"}, days=2)
    world.clock.day(1)
    assert await _last_evening(world, "left", 3, {"right": "left", OUTSIDE: "right"},
                               {"right today": "left", OUTSIDE: "right"}) == ("partial", ("right",))


async def test_an_answer_given_with_no_sitting_open_is_said_apart_and_asked_for_again(world):
    await world.evening("left")
    world.clock.day(1)
    await world.side("right", days=1)
    world.clock.day(1)
    assert await _last_evening(world, "left", 2, {"right": "left", OUTSIDE: "right"},
                               {"right today": "left", OUTSIDE: "right"}) == ("partial", ("right",))


async def test_an_answer_of_a_day_no_sitting_took_is_that_of_the_sitting_opened_on_it(world):
    await world.evening("left")
    world.clock.day(1)
    await world.side("right", days=1)
    assert await world.says(1) == {"right": "left", LOOSE: "right"}
    await world.open(days=1)
    assert await world.says(1) == {"right today": "right", "right on an earlier day": "left"}
    assert _lacks(await world.close(YES, days=1)) == ("done", ())


async def test_a_loose_answer_does_not_reach_an_evening_that_is_added_to(world):
    await world.evening("left")
    await world.side("right", turn="t-loose")
    assert await world.says() == {"right": "left", LOOSE: "right"}
    assert _lacks(await world.report(0, YES, days=0)) == ("partial", ("right",))
    assert await world.says() == {"right": "left", LOOSE: "right"}


async def test_a_loose_answer_goes_to_the_sitting_of_another_line_that_is_opened_first(world):
    await world.evening("left")
    await world.side("right", turn="t-loose")
    assert await world.says() == {"right": "left", LOOSE: "right"}
    taken = await world.evening(line="u1:l2", fields=YES)
    assert taken.record.outcome is Outcome.DONE and await world.says() == {"right": "left", OUTSIDE: "right"}
    await world.open()
    await world.side("left", turn="t-again")
    assert await world.says() == {"right today": "left", OUTSIDE: "right"}
    assert _lacks(await world.close(YES)) == ("partial", ("right",))


async def test_a_loose_answer_counts_once_a_sitting_of_the_line_is_opened_the_same_day(world):
    await world.evening("left")
    await world.side("right", turn="t-loose")
    assert await world.says() == {"right": "left", LOOSE: "right"}
    await world.open()
    assert await world.says() == {"right today": "right", "right in an earlier sitting today": "left"}
    assert _lacks(await world.close(YES)) == ("done", ())


async def test_an_answer_the_turn_that_closed_a_line_gave_in_the_next_counts_toward_both(world):
    await world.open()
    await world.side("left")
    await world.close(CUT, turn="t-both")
    await world.open(line=world.line("u1:l2"), turn="t-both")
    await world.side("right", turn="t-both")
    assert (await world.close(YES)).record.outcome is Outcome.DONE
    world.clock.day(1)
    assert await _last_evening(world, "left", 1, {"right": "left, right"},
                               {"right today": "left", "right on an earlier day": "right"}) == ("done", ())


async def test_what_another_lines_sitting_took_the_same_day_is_said_apart_and_asked_for(world):
    await world.evening("left", line="u1:l3")
    await world.open()
    await world.side("right")
    assert await world.says() == {"right today": "right", OUTSIDE: "left"}
    assert _lacks(await world.close(YES)) == ("partial", ("left",))


async def test_a_miss_in_another_lines_sitting_of_the_day_is_not_said_of_this_one(world):
    await world.evening("left", "right")
    world.clock.day(1)
    await world.open(days=1, line=world.line("u1:l3"))
    await world.swing("left", days=1)
    await world.close(CUT, days=1)
    await world.open(days=1)
    assert await world.says(1) == {"right on an earlier day": "left, right"}
    assert _lacks(await world.close(YES, days=1)) == ("partial", ())            # nothing of the line tonight


async def test_what_a_revision_adds_counts_when_an_evening_of_the_line_answered_it_in_passing(world):
    await world.plan({"what": "toy stand", "sides": ["left"]}, days=1)
    world.clock.day(1)
    first = await world.evening("left", "right", days=1, plan="plan-2", version=2)
    assert first.record.record["sides"] == ["left"]                             # what the line named then
    world.clock.day(1)
    await world.plan(BOTH, days=2)
    assert await _last_evening(world, "left", 2, {"right": "left, right"},
                               {"right today": "left", "right on an earlier day": "right"},
                               plan="plan-3", version=3) == ("done", ())


async def test_an_answer_the_closing_turn_wrote_after_its_close_is_that_evenings(world):
    await world.open()
    await world.side("left")
    await world.close(CUT, turn="t-last")
    await world.side("right", turn="t-last")
    world.clock.day(1)
    assert await _last_evening(world, "left", 1, {"right": "left, right"},
                               {"right today": "left", "right on an earlier day": "right"}) == ("done", ())


async def test_a_thing_no_one_answered_anywhere_has_no_answer_yet(world):
    await world.evening("left")
    world.clock.day(1)
    assert await _last_evening(world, "left", 1, {"right": "left", NOT_YET: "right"},
                               {"right today": "left", NOT_YET: "right"}) == ("partial", ("right",))


# ----------------------------------------------------------------------------- an answer no sitting ever took


def _left(day, *sides):
    return texts.answered_left_behind([f"{', '.join(sides)} on {day:%a} {day}"])


async def test_an_answer_to_a_line_never_begun_is_shown_that_day_and_counts_once_a_sitting_is_opened(world):
    await world.side("left")
    assert await world.says() == {LOOSE: "left", NOT_YET: "right"}
    await world.open()
    assert (await world.says())["right today"] == "left"


async def test_an_answer_no_sitting_took_is_told_the_next_day_and_a_report_of_its_day_still_counts_it(world):
    """Nobody opened a sitting that evening: the answers stand in the record and in no sitting."""
    await world.side("left")
    await world.side("right", turn="t-second")
    world.clock.day(1)
    assert await world.says(1) == {OUTSIDE: "left, right"} and _left(DAY, "left", "right") in await world.text(1)
    assert _lacks(await world.report(1, YES)) == ("done", ())
    assert world.next_line() == "u1:l2" and "in no sitting" not in await world.text(1)


async def test_one_of_a_day_between_two_evenings_is_told_inside_a_sitting_too_and_a_report_brings_it(world):
    await world.evening("left")
    world.clock.day(1)
    await world.side("right", days=1)
    world.clock.day(1)
    left = _left(DAY + timedelta(days=1), "right")
    assert left in await world.text(2)
    await world.open(days=2)
    assert left in await world.text(2)
    await world.sittings.report(world.run(turn="t-told", days=2), BOX, "toy:close", DAY + timedelta(days=1), CUT,
                                "they told it later", "chat", world.line(), of_line=True)
    assert await world.says(2) == {"right on an earlier day": "left, right"}
    assert "in no sitting" not in await world.text(2)


async def test_what_no_report_would_bring_to_the_line_is_not_said_to_come_that_way(world):
    await world.evening("left", line="u1:l3")                       # another line's sitting took this one
    await world.evening()                                           # and the day has one of this line already
    await world.side("right", turn="t-after")
    world.clock.day(1)
    assert await world.says(1) == {OUTSIDE: "left, right"}
    assert "in no sitting" not in await world.text(1)


async def test_an_answer_that_lies_in_another_lines_sitting_unasked_there_is_not_said_to_lie_in_none(world):
    await world.evening("right", line="u1:l3")                      # that line names the left alone, and holds this one too
    world.clock.day(1)
    assert "in no sitting" not in await world.text(1)


async def test_an_answer_in_no_sitting_of_a_thing_the_line_has_already_is_not_told(world):
    await world.evening("left")
    world.clock.day(1)
    await world.side("left", days=1)
    world.clock.day(1)
    assert await world.says(2) == {"right": "left", NOT_YET: "right"}
    assert "in no sitting" not in await world.text(2)


async def test_an_answer_older_than_the_line_or_than_the_break_that_ends_an_evenings_count_is_not_offered(world):
    await world.side("left")
    world.clock.day(1)
    await world.plan({"what": "toy roll", "sides": ["left"]}, days=1)
    assert "in no sitting" not in await world.text(1)               # nobody had planned this line then
    read = SittingRead((drill("ev-1", DAY),), None, (), 3, (_version(1, 5),))
    line = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
    offered = [len(left_behind(line, toy.COVER_BOX, DAY + timedelta(days=n), read)) for n in range(5)]
    assert offered == [0, 1, 1, 0, 0]                               # three days on, that evening would not count


async def test_the_break_a_type_declares_of_its_own_ends_the_offer(world):
    await world.side("left")
    world.clock.day(3)
    assert _left(DAY, "left") in await world.text(3)
    declared = replace(toy.cover_descriptor(), policies={"return_line_only_below": 3})
    registry = CoachingRegistry.build([TypeRegistration(declared, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    world.reader = ProgrammeReader(world.store, registry, {toy.PACKAGE: world.services})
    assert "in no sitting" not in await world.text(3)


# ----------------------------------------------------------------------------- how far back a close reads


class Records:
    """The three queries of `read_sittings` over records held in memory; `asked`: which ran, in order."""

    def __init__(self, plans=(), sittings=(), evidence=()) -> None:
        self.held = {"plans": plans, "sittings": sittings, "evidence": evidence}
        self.asked = []

    async def plans(self, user_id, slug, kind, for_):
        self.asked.append("plans")
        return Page(tuple(p for p in self.held["plans"] if p.for_ == for_), 0)

    async def sittings_since(self, user_id, slug, day):
        self.asked.append("sittings")
        return Page(tuple(s for s in self.held["sittings"] if s.performed_on >= day), 0)

    async def evidence_since(self, user_id, slug, day, kinds=None, page_by=None):
        self.asked.append("evidence")
        return Page(tuple(e for e in self.held["evidence"] if e.envelope.on >= day and e.evidence_kind in kinds), 0)


TONIGHT = replace(sitting(1, DAY), line=SittingLine("plan-2", 2, "u1", 1, "u1:l1"))


def _version(n, back):
    return PlanRecord(env(f"plan-{n}", RecordKind.PLAN, on=DAY - timedelta(days=back)), "unit_plan", "u1", n, outline=(BOTH,))


def _short(back):
    return replace(closed(sitting(1, DAY - timedelta(days=back))), outcome=Outcome.PARTIAL, record={"sides": ["left"]})


def _programme(first_plan, *evenings):
    return Records((_version(1, first_plan), _version(2, 2)), (*(_short(back) for back in evenings), TONIGHT),
                   tuple(drill(f"ev-{back}", DAY - timedelta(days=back)) for back in (*evenings, 0)))


def _entry(own=False):
    entry = COVER.entry(toy.PACKAGE)
    if not own:
        return entry
    rule = replace(toy.COVER_BOX.rule, by_line=None)
    d = replace(entry.descriptor, boxes=(replace(toy.COVER_BOX, rule=rule), *entry.descriptor.boxes[1:]))
    return replace(entry, descriptor=d)


async def _read(store, own=False):
    read = (await read_sittings(store, USER, SLUG, _entry(own), (TONIGHT,)))[TONIGHT.envelope.id]
    return tuple(sorted(((DAY - day).days for day in days), reverse=True) for days in (
        (s.performed_on for s in read.sittings), (e.envelope.on for e in read.evidence)))


async def test_a_close_reads_the_sittings_to_the_first_version_of_its_line_and_the_evidence_to_the_first_that_counts():
    store = _programme(70, 69, 12, 5)
    assert await _read(store) == ([69, 12, 5, 0], [12, 5, 0])            # 57 days apart: the first evening counts no more
    assert store.asked == ["plans", "sittings", "evidence"]


async def test_no_close_reads_further_back_than_the_look_back():
    weekly = (LOOKBACK_DAYS + 1, *range(LOOKBACK_DAYS, 0, -20))
    sittings, evidence = await _read(_programme(200, *weekly))
    assert max(sittings) == max(evidence) == LOOKBACK_DAYS


async def test_a_rule_a_type_wrote_itself_is_read_for_as_before():
    store = _programme(70, 12, 5)
    store.held["sittings"] += (replace(_short(1), line=TONIGHT.line),)          # one that counts toward the line
    store.held["evidence"] += (drill("ev-1", DAY - timedelta(days=1)),)
    assert await _read(store, own=True) == ([1, 0], [0])                 # its own version's days, its own day's evidence
    assert store.asked == ["plans", "sittings", "evidence"]
