"""What the record holds against an item, told when its label is written as known (COACHING_PLATFORM_RFC §5.5.5,
`known_marks.py`). Through the course's real hooks and its two tools, over the store kit. Every value is a marker."""
from dataclasses import replace

import pytest

from src.domain.coaching.api import KnownMark
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY, ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict
from tests.unit.coaching_types.learning.test_learning_records import LEARNING

WRONG = "that it went wrong"
FIRST = "before this, its first judgement,"
SINCE = "since it was last judged"


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def error(quote="Línea dos", **fields):
    return item("observe", kind="learning:error", fields={"skill": "writing", **fields}, quote=quote)


def right(item_id="G01", mark="right"):
    return item("observe", **verdict(item_id, mark, skill="writing"))


def label(value="known_paper", key="G01:writing", **more):
    return item("set", attribute="learning:item_label", key=key, fields={"value": value}, **more)


async def said(world, *records):
    """The answer's line for the last of `records`, written in a turn of its own."""
    answer = (await world.wrote((await world.turn()).coaching("sitting", *records))).result_str
    return answer.split("\n")[len(records)]


async def test_known_after_a_miss_is_written_and_the_answer_names_the_miss(world):
    got = await said(world, right(mark="wrong"), error(item="G01"), right(), label())
    assert "written as val-" in got and f"{FIRST} 2 records say {WRONG}" in got
    assert '(ev-2 of 2027-03-08, "Línea dos"; ev-1 of 2027-03-08, "Línea uno")' in got       # the newest first
    assert "It stands as you wrote it" in got and "ev-3" not in got
    stored = await world.store.history(USER, SLUG, "learning:item_label", "G01:writing")
    assert [r.fields["value"] for r in stored.records] == ["known_paper"]


async def test_a_label_before_ends_what_is_counted_whatever_it_said(world):
    await said(world, error(item="G01"), label("shaky"))
    world.night()
    got = await said(world, right(), label("known_paper"))
    assert "written as" in got and WRONG not in got
    world.night()
    got = await said(world, error(item="G01"), right(), label("known_use"))
    assert f"{SINCE} 1 record says {WRONG} (ev-3 of 2027-03-10" in got


async def test_a_typical_mistake_of_the_item_is_told_though_the_error_names_no_item(world):
    """XL001 belongs to G01 in the pack of the course's language."""
    await world.wrote((await world.turn()).coaching("start", item("set", attribute="learning:language", value="es")))
    assert "ev-1" in await said(world, error(mistake="XL001"), label())


async def test_what_is_of_another_item_or_another_skill_is_not_told(world):
    got = await said(world, error(item="G02"), error(mistake="XL001"), right(mark="wrong"), label(key="G01:speaking"))
    assert "written as" in got and WRONG not in got
    assert "3 records" not in await said(world, label(key="G02:writing"))


@pytest.mark.parametrize("value", ["shaky", "unknown", "too_early", "assumed"])
async def test_a_label_that_does_not_say_known_is_answered_as_before(world, value):
    got = await said(world, error(item="G01"), label(value))
    assert "written as" in got and WRONG not in got and "judged" not in got


async def test_a_day_of_the_check_written_alone_calls_nothing_known(world):
    await said(world, label())
    world.night()
    got = await said(world, error(item="G01"), item(
        "set", attribute="learning:item_label", key="G01:writing", fields={"next_check": "2027-03-20"}))
    assert "written as" in got and WRONG not in got


async def test_a_label_that_a_correction_replaces_was_no_judgement(world):
    """The miss, "shaky", and the same evening "known" over it: what the first label weighed is told to the second."""
    await said(world, error(item="G01"), label("shaky"))
    got = await said(world, right(), label("known_paper", why="correction: toy second look"))
    assert f"{FIRST} 1 record says {WRONG} (ev-1 of" in got
    world.night()
    assert WRONG not in await said(world, label("known_use"))


async def test_a_day_of_the_check_with_no_value_was_no_judgement(world):
    await said(world, error(item="G01"), item(
        "set", attribute="learning:item_label", key="G01:writing", fields={"next_check": "2027-03-20"}))
    world.night()
    assert f"{FIRST} 1 record says {WRONG} (ev-1 of" in await said(world, right(), label())


async def test_what_is_written_after_the_label_of_an_earlier_day_is_told(world):
    """A call's or a file's evidence is of its own day, which may be before the label's."""
    world.night(2)
    await said(world, label("shaky", "G01:speaking"))
    world.night()
    late = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=world.clock.now, file_id="toy-call.md",
                       file_text="Línea uno de prueba.", record_day=DAY)
    wrote = await world.kernel.write(late, {"step": "sitting", "records": [error("Línea uno", item="G01", skill="speaking")]})
    assert not wrote.failed, wrote.text
    world.night()
    assert f"{SINCE} 1 record says {WRONG} (ev-1 of {DAY}" in await said(world, label(key="G01:speaking"))


async def test_many_are_counted_and_the_newest_three_named_each_cut_between_words(world):
    sentences = [f"Toy sentence {n} " + "marker " * 15 + "end." for n in range(1, 6)]
    turn = await world.turn(" ".join(sentences))
    await world.wrote(turn.coaching("sitting", *(error(s, item="G01") for s in sentences)))
    got = await said(world, label())
    assert f"5 records say {WRONG} (ev-5 of" in got and "; ev-3 of" in got and "; and 2 before them)" in got
    assert "ev-2 of" not in got and got.count('marker"') == 3 and "end." not in got


async def test_a_reference_that_points_nowhere_is_said_after_it(world):
    got = await said(world, error(item="G01"), label(cites=["$gone"]))
    assert got.index(WRONG) < got.index("points at no record")


async def test_a_failed_read_costs_the_telling_and_not_the_label(world, monkeypatch):
    await said(world, error(item="G01"))

    async def broken(*_args, **_more):
        raise RuntimeError("toy failure")

    turn = await world.turn()
    monkeypatch.setattr(world.store, "evidence_since", broken)
    got = (await world.wrote(turn.coaching("sitting", label()))).result_str
    assert "written as val-" in got and "is not known: a read failed" in got


def _with(mark):
    boxes = tuple(replace(b, named=replace(b.named, known=mark)) if b.makes_sittings else b for b in LEARNING.boxes)
    return [p for p in descriptor_problems(replace(LEARNING, boxes=boxes), TypeAssets()) if "known:" in p]


def test_a_declaration_nothing_could_meet_is_refused_at_start():
    mark = LEARNING.sitting_box.named.known
    assert _with(mark) == [] and _with(None) == []
    assert _with(KnownMark("learning:homework", mark.values, mark.of)) and _with(replace(mark, values=("toy",)))
    assert _with(replace(mark, values=()))


def test_a_declaration_reads_only_attributes_with_one_value():
    mark = LEARNING.sitting_box.named.known
    assert mark.reads == ("learning:language",)
    for name in ("learning:item_label", "learning:toy"):
        assert _with(replace(mark, reads=(name,))) == [
            f"box {LEARNING.sitting_box.id}: known: it reads {name}, no attribute with one value"]


async def test_a_mistake_told_against_a_label_is_one_of_the_courses_own_language(world):
    """XL001 belongs to G01 in the Spanish pack; a course whose language is not known or another's asks no pack of it."""
    assert WRONG not in await said(world, error(mistake="XL001"), label())
    world.night()
    await world.wrote((await world.turn()).coaching("start", item("set", attribute="learning:language", value="es")))
    assert WRONG in await said(world, error(mistake="XL001"), label())
