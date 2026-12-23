"""How open points are shown (COACHING_PLATFORM_RFC §5.3.3, §5.3.4): their strand in a chat's summary, short with twenty of
them and absent with none, inside a practice only what its plan takes up; the page that holds them whole; what a chat reads
for them; a read that fails; and what startup refuses of the declaration. Every value is invented."""
import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.api import OpenPoints
from src.domain.coaching.summary import SUMMARY_MAX
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.exceptions import WorkspaceRefused
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.points_world import PAGE, PointsWorld, line, registry
from tests.unit.coaching.write_world import DAY

STAND, HOP, REST = line("toy stand", "left", "right"), line("toy hop", "hop"), line("toy rest", "calm")
ASSETS = TypeAssets(toy.SKILLS, toy.TEXTS)
HEAD = ("OPEN POINTS → client/open-points.md · planned and not reached: a hint for the next plan, not a debt, and not for the "
        "client · ")


async def _world(kit_db, rests=None):
    made = PointsWorld(kit_db, toy.pointed_descriptor(rests))
    await made.root()
    return made


@pytest.fixture
async def world(kit_db):
    made = await _world(kit_db, {"calm": ("right",)})
    await made.planned(STAND, HOP, REST)
    return made


# ----------------------------------------------------------------------------- the summary


async def test_with_none_the_summary_says_nothing_of_them(world):
    assert "open point" not in (await world.says()).lower() and "let_go" not in await world.says()


async def test_one_point_is_two_lines(world):
    await world.planned(line("toy stand", "right"), HOP, REST)
    assert await world.strand() == HEAD + "this unit 1\n  left: never taught, from u1:l1 of plan version 1"


async def test_the_needed_ones_come_first_with_why_each_is_open(world):
    await world.evening("left", "right", missed=["right"], begun=["left"])
    await world.planned(HOP, REST, days=1)
    assert await world.strand(1) == HEAD + (
        "this unit 2\n  right: tried without success, carried once, from u1:l1 of plan version 1, needed by u1:l2\n"
        "  left: never tried, carried once, from u1:l1 of plan version 1")


async def test_from_the_third_day_on_it_says_what_is_open_to_the_next_plan_as_a_fact(world):
    await world.planned(HOP, REST)
    for day in range(2):
        await world.evening("left", "right", days=day, missed=["right"])
    assert "Open to the next plan" not in await world.strand(1)
    await world.evening("left", "right", days=2, missed=["right"])
    text = await world.strand(2)
    assert "  right: tried without success, carried 3 times, " in text and text.endswith(
        "\n  carried three times or more: right · left: the same plan has not brought it. Open to the next plan are a part of "
        "its own, taken another way; a place in the unit's closing line; or letting go, by `let_go` with the reason, though "
        "not for right, which a line ahead needs")


async def test_one_of_an_earlier_unit_is_told_too_and_one_no_plan_took_up_apart(world):
    await world.planned(HOP, REST)
    for day in range(3):
        await world.evening("left", days=day)
    await world.ended(days=2)
    await world.planned(line("toy turn", "turn"), unit="u2", days=3)
    text = await world.strand(3)
    assert text.startswith(
        HEAD + "this unit none · unit u1: 4\n  carried three times or more: left: the same plan has not brought it; in the line "
        "on three days or more and in no sitting's plan: hop. Open to the next plan") and "\n  left:" not in text


async def test_the_points_of_earlier_units_are_a_count_but_for_what_a_line_ahead_needs(world):
    await world.ended()
    assert await world.strand() == HEAD + "unit u1: 4"              # no unit runs: the page tells which
    await world.planned(line("toy turn", "turn"), unit="u2", days=1)
    assert await world.strand(1) == HEAD + "this unit none · unit u1: 4"
    await world.planned(line("toy turn", "turn"), REST, unit="u2", days=2)
    assert await world.strand(2) == HEAD + "this unit none · unit u1: 3\n  right: never taught, from u1:l1 of plan version 1, needed by u2:l2"


async def test_twenty_points_stay_short_and_the_summary_under_its_bound(world):
    await world.planned(line("toy round", *(f"drill-{n}" for n in range(1, 21))), HOP)
    await world.planned(HOP, STAND, REST, days=1)
    text = await world.strand(1)
    assert "this unit 20" in text and "\n  drill-6: never taught, " in text and "drill-7" not in text and text.endswith("\n  14 more")
    assert len(text) < 700 and len(await world.says(1)) < SUMMARY_MAX
    whole = await world.page(1, "now.md")
    assert "  drill-20: never taught" in whole and " more\n" not in whole
    page = await world.page(1)
    assert page.count(" open point ") == 20


async def test_inside_a_practice_only_what_its_plan_takes_up_is_shown(world):
    await world.evening("left", "right", missed=["right"])
    await world.planned(HOP, REST, days=1)
    await world.opens("hop", "left", days=1)
    assert await world.strand(1) == ("OPEN POINTS this practice takes up, left by earlier plans → client/open-points.md\n"
                                     "  left: never taught, carried once, from u1:l1 of plan version 1")
    assert (await world.says(1)).index("OPEN POINTS") < (await world.says(1)).index("`sitting_state` in your answer")
    await world.shows("left", days=1)
    assert await world.strand(1) == ""                              # settled as soon as it succeeds
    await world.shuts(days=1)
    await world.opens("hop", days=2)
    assert await world.strand(2) == ""


async def test_inside_a_practice_a_thing_stands_once_and_nothing_is_said_of_the_next_plan(world):
    await world.planned(HOP, REST)
    for day in range(3):
        await world.evening("left", "right", days=day, missed=["right"])
    await world.opens("hop", "left", "right", days=3)
    text = await world.says(3)
    assert "\n  no answer yet: hop →" in text and "\n  right: tried without success, carried 3 times, " in text
    assert "missed on an earlier day" not in text and "Open to the next plan" not in text
    await world.shows("right", hit=False, days=3)
    text = await world.says(3)
    assert "\n  missed today: right · no answer yet: hop →" in text and "\n  right:" not in text and "\n  left: never" in text


async def test_only_a_chat_shows_them(world):
    await world.planned(HOP)
    read = await world.reader.read(USER, SLUG, toy.PACKAGE, world.run().now.date(), world.run().now.date())
    assert read.facts.standing is None


# ----------------------------------------------------------------------------- the page


async def test_the_page_holds_every_point_whole_with_its_line_and_where_its_answers_stand(world):
    await world.evening("left", "right", missed=["right"])
    await world.evening("left", "right", missed=["right"], days=1)
    await world.ended(days=1)
    await world.planned(line("toy turn", "turn", "lean"), REST, unit="u2", days=2)
    await world.planned(line("toy turn", "turn"), REST, unit="u2", days=2)
    await world.let_go("hop", days=2, why="the toy hop is not wanted")
    header, *rest = (await world.page(2)).rstrip("\n").split("\n")
    assert header.startswith("[client/open-points.md · read-only") and "a hint, not a debt" in header
    evidence = [r["id"] for r in world.raw("coaching_evidence").values()]
    assert rest == [
        "## unit u2, the one in progress (read back to 2027-02-24)",
        "lean open point never taught · from u2:l1 of plan version 1 · the line: toy turn",
        "## unit u1, an earlier one (read back to 2027-02-24)",
        "right open point tried without success · carried twice · from u1:l1 of plan version 1 · needed by u2:l2 · "
        f"the line: toy stand · answers {', '.join(sorted(evidence))} → client/evidence/2027-03.md",
        "left open point never taught · carried twice · from u1:l1 of plan version 1 · the line: toy stand",
        "## let go",
        rest[-1]]
    assert "let_go:letgo-1 · thing: hop" in rest[-1] and "why: the toy hop is not wanted" in rest[-1]


async def test_the_page_with_none_says_so_and_its_history_is_that_of_what_was_let_go(world):
    assert (await world.page()).split("\n")[1].startswith("none: ")
    await world.planned(STAND, REST)
    await world.let_go("hop")
    assert "let_go:letgo-1" in await world.pages.history(USER, SLUG, PAGE, "hop")


async def test_the_index_and_the_listing_name_the_page_of_a_type_that_declares_them_alone(world, kit_db):
    assert PAGE in await world.pages.listing(USER, SLUG, "")
    index = await world.page(path="index.md")
    assert f"- {PAGE}: " in index and f"- let_go · on {PAGE} · " in index
    other = PointsWorld(kit_db, toy.planned_descriptor())
    await other.root()
    assert PAGE not in await other.pages.listing(USER, SLUG, "")
    index = await other.page(path="index.md")
    assert PAGE not in index and "let_go" not in index
    with pytest.raises(WorkspaceRefused):
        await other.page()


async def test_the_clients_own_page_holds_nothing_of_them(world):
    await world.planned(STAND, REST)
    await world.let_go("hop")
    text = await world.page(path="for-client.md")
    assert "let_go" not in text and "hop" not in text


# ----------------------------------------------------------------------------- the reads


async def test_a_failed_read_says_not_computed_and_the_rest_still_shows(world, monkeypatch):
    await world.evening("left", "right", missed=["right"], begun=["left"])      # `left` may have a day it is checked on
    await world.planned(HOP, REST, days=1)
    values_of = world.store.values_of

    async def fails(user_id, slug, attribute, keys):
        raise RuntimeError("the store is down")

    monkeypatch.setattr(world.store, "values_of", fails)
    assert await world.strand(1) == "OPEN POINTS: not computed" and "u1:l1" in await world.says(1)
    assert "not computed" in await world.page(1)
    monkeypatch.setattr(world.store, "values_of", values_of)
    monkeypatch.setattr(world.store, "evidence_since", fails)
    assert "OPEN POINTS: not computed" in await world.says(1)


async def test_the_reads_wait_for_each_other_no_more_often_than_without_them(world, monkeypatch):
    """The store's calls that a chat's start makes, by the round they go out in: a declaring type's have as many rounds."""
    await world.evening("left", "right", missed=["right"])
    await world.planned(HOP, REST, days=1)

    async def rounds(descriptor):
        found, waiting = [], []

        class Slow:
            def __getattr__(self, name):
                async def call(*args, **kwargs):
                    waiting.append(name)
                    await asyncio.sleep(0)
                    await asyncio.sleep(0)
                    if waiting:
                        found.append(sorted(waiting))
                        waiting.clear()
                    return await getattr(world.store, name)(*args, **kwargs)
                return call

        await ProgrammeReader(Slow(), registry(descriptor), {toy.PACKAGE: world.services}).read(
            USER, SLUG, toy.PACKAGE, DAY + timedelta(days=1), DAY, state=True)
        return found

    with_points, without = await rounds(world.type), await rounds(toy.planned_descriptor())
    assert len(with_points) == len(without), (with_points, without)


# ----------------------------------------------------------------------------- startup


def _problems(**points):
    d = toy.pointed_descriptor()
    named = replace(d.sitting_box.named, open_points=OpenPoints(**points))
    return descriptor_problems(replace(d, boxes=(replace(d.sitting_box, named=named), d.boxes[1])), ASSETS)


def test_startup_takes_the_declaration_and_refuses_one_nothing_could_be_counted_by():
    assert not descriptor_problems(toy.pointed_descriptor({"calm": ("right",)}), ASSETS)
    assert any("'toy:kit' is no attribute of open keys with a day" in p for p in _problems(checks="toy:kit"))
    d = toy.pointed_descriptor()
    silent = replace(d.sitting_box, named=replace(d.sitting_box.named, answers=()))
    assert any("open points: they are of a box" in p for p in descriptor_problems(replace(d, boxes=(silent, d.boxes[1])), ASSETS))
