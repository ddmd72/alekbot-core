"""What planning takes from the marks on forms and phrase blocks (COACHING_PLATFORM_RFC §5.6.1, §5.6.4): a map owes no unit to
what is whole in writing, an open lesson is told the corner not seen of what it works on, and the page of the items says how an
item came after its label was written. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching_types.learning import strands
from src.domain.coaching_types.learning.answers_since import AnswersSince
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.coaching_types.learning.map_count import MAP_COUNT
from src.domain.coaching_types.learning.pack import parts_of
from tests.support.coaching_store_kit import DAY as KIT_DAY
from tests.support.coaching_store_kit import SLUG, USER, drill, plan, sitting, value
from tests.support.learning_kit import DAY
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_pages import course  # noqa: F401  the course whose pages are read
from tests.unit.coaching_types.learning.test_learning_strands import _facts
from tests.unit.coaching_types.learning.test_pack_use import PACK, facts


def _label(key, name, on=DAY, minute=0, **more):
    return value(f"val-{key}", "learning:item_label", {"value": name, **more}, on, minute, key=key)


def _answer(id_, on, kind="learning:verdict", minute=0, **fields):
    return replace(drill(id_, on, minute), evidence_kind=kind, fields=fields)


# ----------------------------------------------------------------------------- the map's count


def _missing(*labels):
    parts, held = parts_of(PACK), facts(reading="A1", speaking="A1", writing="A1")
    held = replace(held, values={**held.values, "learning:item_label": labels})
    return MAP_COUNT.say("A1", held, {n: parts[n] for n in MAP_COUNT.reads("A1", held, tuple(parts))}, ({"items": ["H01"]},))


@pytest.mark.parametrize("key, name, needs", [
    ("G01:writing", "known_paper", False), ("G01:writing", "in_part", True), ("G01:reading", "known_paper", True),
    ("G01:writing", "shaky", True), ("G01:speaking", "known_use", False)])
def test_what_is_whole_in_writing_needs_no_unit_and_what_is_held_in_part_does(key, name, needs):
    said = _missing(_label(key, name))
    assert ("A1 grammar (1): G01" in said) is needs
    if needs:
        assert "known in use, known on paper in writing, too early or excused" in said


# ----------------------------------------------------------------------------- the open lesson


def _lesson(*labels, line=("G1",)):
    unit = replace(plan("plan-1"), plan_kind="unit_plan", for_="u1", outline=({"items": line},))
    opened = sitting(1, DAY, box="learning:lesson")
    return strands.lesson_forms(_facts(labels=labels, sittings=(opened,), plan=unit, versions=(unit,), line=opened.line))


def test_an_open_lesson_is_told_the_corner_not_seen_of_what_its_line_works_on():
    said = _lesson(_label("G1:writing", "in_part", check="not seen yet: toy corner"), _label("G2:writing", "in_part"))
    assert said == 'FORMS → client/programme-items/ · in part: G1 (writing), not seen yet: "toy corner"'


@pytest.mark.parametrize("name, more, said", [
    ("in_part", {}, "in part: G1 (writing), the corner not seen was not noted"), ("in_part", {"excused": True}, ""),
    ("known_paper", {"check": "toy"}, ""), ("shaky", {"check": "toy"}, "")])
def test_only_what_is_held_in_part_is_told_and_a_corner_nobody_noted_is_said_to_be_that(name, more, said):
    assert _lesson(_label("G1:writing", name, **more)).removeprefix("FORMS → client/programme-items/ · ") == said


def test_a_long_corner_ends_at_a_word_and_keeps_to_its_line():
    said = _lesson(_label("G1:writing", "in_part", check="not seen yet: " + "toy corner\n" * 40))
    assert "\n" not in said and len(said) < 220 and said.endswith(('toy"', 'corner"'))


async def test_the_corner_reaches_the_chat_of_a_lesson_through_the_hooks(kit_db):
    world = await LessonWorld(kit_db).begin([{"what": "Toy line one", "items": ["G01"]}])
    turn = await world.turn()
    await world.wrote(turn.coaching("sitting", item("set", attribute="learning:item_label", key="G01:writing", fields={
        "value": "in_part", "check": "not seen yet: toy corner"})))
    told = 'in part: G01 (writing), not seen yet: "toy corner"'
    assert told not in (await world.turn()).note
    await world.wrote((await world.turn()).lesson("open"))
    assert told in (await world.turn()).note


# ----------------------------------------------------------------------------- the answers after a label


def _since(label, *answers, day=DAY):
    return AnswersSince(CourseThings((PACK,)))(replace(facts(), day=day), answers)(label)


def _on(days):
    return DAY - timedelta(days=days)


def test_the_answers_after_a_label_are_told_by_day_in_their_order_and_the_earlier_ones_are_not():
    label = _label("G01:writing", "shaky", _on(4), 10)
    before = _answer("ev-1", _on(5), item="G01", skill="writing", verdict="wrong")
    same_instant = _answer("ev-2", _on(4), minute=10, item="G01", skill="writing", verdict="wrong")
    after = [_answer("ev-3", _on(4), minute=11, item="G01", skill="writing", verdict="wrong"),
             _answer("ev-4", _on(1), item="G01", skill="writing", verdict="right"),
             _answer("ev-5", _on(1), minute=1, item="G01", skill="writing", verdict="right")]
    assert _since(label, before, same_instant) == ""
    assert _since(label, *reversed(after), before, same_instant) == (
        f"since then: wrong on {_on(4).isoformat()}, right on {_on(1).isoformat()}")


@pytest.mark.parametrize("kind, fields, told", [
    ("learning:error", {"mistake": "XL001", "skill": "writing"}, "wrong"), ("learning:error", {"item": "G01"}, "wrong"),
    ("learning:verdict", {"item": "G01", "skill": "speaking", "verdict": "wrong"}, ""),
    ("learning:verdict", {"item": "G02", "skill": "writing", "verdict": "wrong"}, ""),
    ("learning:error", {"mistake": "XL002", "skill": "writing"}, "")])
def test_an_answer_is_of_a_label_by_its_item_or_a_mistake_of_it_in_the_labels_skill_or_none(kind, fields, told):
    said = _since(_label("G01:writing", "known_paper", _on(4)), _answer("ev-1", _on(1), kind, **fields))
    assert said == (f"since then: {told} on {_on(1).isoformat()}" if told else "")


def test_of_a_label_older_than_the_answers_read_it_is_said_how_far_back_they_go():
    answer = _answer("ev-1", _on(1), item="G01", skill="writing", verdict="right")
    assert _since(_label("G01:writing", "unknown", _on(14)), answer).startswith("since then: right on")
    assert _since(_label("G01:writing", "unknown", _on(15)), answer).startswith("since then, of the last 14 days alone: right on")


async def test_the_page_of_the_items_says_after_a_label_how_the_item_came_since(course):  # noqa: F811
    await course.append(_label("G01:writing", "in_part", KIT_DAY, 10), _label("G01:speaking", "known_use", KIT_DAY, 10),
                        _answer("ev-1", KIT_DAY, minute=5, item="G01", skill="writing", verdict="right"),
                        _answer("ev-2", KIT_DAY, minute=20, item="G01", skill="writing", verdict="wrong"))
    line = next(line for line in await course.lines("programme-items/grammar-a1.md") if line.startswith("G01 "))
    day = KIT_DAY.isoformat()
    assert f"writing: in_part, checked {day}, the corner not seen was not noted, since then: wrong on {day}" in line
    assert line.count("since then") == 1 and f"speaking: known_use, checked {day}" in line


async def test_a_page_says_once_what_the_answers_after_a_label_count_and_only_where_it_shows_one(course):  # noqa: F811
    page, other = "programme-items/grammar-a1.md", "programme-items/phrases.md"
    await course.append(_label("G01:writing", "in_part", KIT_DAY, 10))
    assert not any("newer than the label" in line for line in await course.lines(page))
    await course.append(_answer("ev-2", KIT_DAY, minute=20, item="G01", skill="writing", verdict="wrong"))
    assert sum("newer than the label" in line for line in await course.lines(page)) == 1
    assert not any("newer than the label" in line for line in await course.lines(other))


async def test_a_search_of_every_page_of_the_items_reads_the_answers_once(course, monkeypatch):  # noqa: F811
    asked, read = [], course.store.evidence_since

    async def counted(*args, **kwargs):
        asked.append(args)
        return await read(*args, **kwargs)

    monkeypatch.setattr(course.store, "evidence_since", counted)
    pages = await course.pages.texts(USER, SLUG, "programme-items/")
    assert len(pages) > 20 and len(asked) == 1
