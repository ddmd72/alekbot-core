"""The typical mistakes in the project block (COACHING_PLATFORM_RFC §5.6.1, §5.7 hook 7): which records of the shipped
Spanish pack a learner's list holds and how they are grouped, checked by the records' own fields, and the list of an
invented learner as composition gives it, from the programme's own copy, with what the summary says when the level
moves. Learning is not registered, so nothing here runs live."""
import re
from types import SimpleNamespace

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.composition.coaching_setup import coaching_prompt_parts
from src.domain.coaching.extension.views import PageExtra
from src.domain.coaching.facts import Facts
from src.domain.coaching.prompt_block import block_notice
from src.domain.coaching_types.learning import typical_mistakes as tm
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.pack import parts_of
from src.domain.coaching_types.learning.pages import pages
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import DAY, SLUG, USER, value
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY, course  # noqa: F401

PACK = next(p for p in parse_packs(next(t for k, t in load_project_packages(PROJECT_PACKAGES_ROOT).types.items()
                                        if k.value == "learning").pack_files, load_yaml_text) if p.code == "es")
PARTS = parts_of(PACK)
RECORDS = {r["id"]: r for name, records in PARTS.items() if name.startswith("errors-uk_ru-") for r in records}
[SECTION] = LEARNING.views.prompt.sections


def _facts(first="uk", language="es", frame=None, **levels):
    values = {tm.LANGUAGE: (value("v-1", tm.LANGUAGE, {"value": language}),),
              tm.FIRST_LANGUAGE: (value("v-2", tm.FIRST_LANGUAGE, {"value": first}),),
              tm.LEVEL: tuple(value(f"v-{s}", tm.LEVEL, {"value": at}, key=s) for s, at in levels.items())}
    if frame:
        values["frame"] = (value("v-9", "frame", {"value": frame}),)
    return Facts(day=DAY, values=values)


def _listed(facts):
    text = SECTION.render(facts, {name: PARTS[name] for name in SECTION.parts(facts, tuple(PARTS))})
    return re.findall(r"^- (\S+)", text, re.M), text


def _field(record_id, name):
    return str(RECORDS[record_id].get("fields", {}).get(name) or "")


@pytest.mark.parametrize("level, count", [("A1", 53), ("A1+", 53), ("A2", 98), ("A2+", 98)])
def test_a_list_holds_every_mistake_of_the_pair_up_to_the_level_but_those_of_speech_and_summaries(level, count):
    ids, _ = _listed(_facts(writing=level))
    assert len(ids) == len(set(ids)) == count
    appear = {i for i, r in RECORDS.items() if not r.get("retired") and "uk" in r["languages"]
              and _field(i, "appears")[:2] <= level[:2]}
    left_out = appear - set(ids)
    assert set(ids) <= appear
    for i in left_out:                                          # each for a reason its own fields give
        sound = str(RECORDS[i].get("item") or "").startswith(("S", "H"))
        assert sound or _field(i, "shows in") == "speech" or "as the items it names" in _field(i, "correct from"), i
    assert not any(str(RECORDS[i].get("item") or "").startswith(("S", "H")) or _field(i, "shows in") for i in ids)


@pytest.mark.parametrize("level", ["A1", "A2", "B1", "B2"])
def test_the_list_ends_with_the_pages_that_hold_its_records_the_fullest_first(level):
    ids, text = _listed(_facts(writing=level))
    last = text.rsplit("\n", 1)[1]
    assert last.startswith("A mistake's whole record: grep its id in one page at a time")
    pages = re.findall(r"client/programme-items/(\S+?)\.md", last)
    counts = [sum(r["id"] in ids for r in PARTS[page]) for page in pages]
    assert sum(counts) == len(ids) and all(counts) and counts == sorted(counts, reverse=True)
    assert not text.endswith("\n") and "client/programme-items/." not in text + SECTION.about


@pytest.mark.parametrize("level", ["A1", "A2", "B1", "B2"])
def test_a_new_levels_line_names_pages_that_hold_most_of_the_mistakes_first_met_there(level):
    first = [i for i in _listed(_facts(writing=level))[0] if _field(i, "appears")[:2] == level]
    pages = re.findall(r"client/programme-items/(\S+?)\.md", SECTION.newer(_facts(writing=level)))
    assert 2 * sum(r["id"] in first for page in pages for r in PARTS[page]) > len(first)


def test_the_mistakes_marked_as_shown_only_in_speech_are_in_no_list_and_stay_on_the_errors_pages():
    marked = {i for i in RECORDS if _field(i, "shows in")}
    assert marked == {*(f"XL{n:03d}" for n in range(46, 53)), "XL055", "XL056", "XL057", "XL171", "XL173"}
    assert not marked & set(_listed(_facts(writing="B2"))[0])
    accents = {i for i in RECORDS if "no recast" in _field(i, "correct from")}
    assert accents and accents <= marked                         # no accent is left to the wording of `correct from`
    [page] = [p for p in pages(("uk_ru",)) if p.name == "programme-items/errors-uk_ru-a1.md"]
    text = page.render(_facts(), PageExtra(parts={"errors-uk_ru-a1": PARTS["errors-uk_ru-a1"]}))
    [line] = [ln for ln in text.split("\n") if "XL055" in ln]
    assert "shows in: speech" in line


def test_a_record_that_sums_up_others_stays_when_most_of_its_items_have_no_mistake_of_their_own():
    named = {i for i in RECORDS if "as the items it names" in _field(i, "correct from") and _field(i, "appears")[:2] == "A1"}
    kept = named & set(_listed(_facts(writing="A1"))[0])
    own = {r["item"] for r in RECORDS.values() if r.get("item")}

    def covered(i):
        items = re.findall(r"\b[GSHF]\d{2,3}[a-z]?\b", _field(i, "items"))
        return 2 * sum(item in own for item in items) > len(items)
    assert kept and named - kept and not any(map(covered, kept)) and all(map(covered, named - kept))


def test_each_line_gives_the_records_id_item_and_words_under_how_to_correct_it():
    ids, text = _listed(_facts(writing="A1"))
    groups = {}
    for line in text.split("\n"):
        if line.startswith("A mistake's whole record"):
            continue
        if not line.startswith("- "):
            group = groups.setdefault(line.rstrip(":"), [])
        else:
            group.append(line.split()[1])
            record = RECORDS[line.split()[1]]
            assert record["text"] in line and (not record.get("item") or f" {record['item']} · " in line)
    assert {how: len(found) for how, found in groups.items()} == {
        tm.MEND: 19, tm.LIGHT: 8, tm.WORD: 18, tm.ROUTINE: 3, tm.SAID_BACK: 5}
    assert all(RECORDS[i].get("correct_from", "")[:2] == "A1" for i in groups[tm.MEND] + groups[tm.LIGHT])
    assert not any(RECORDS[i].get("correct_from") for i in groups[tm.WORD])


@pytest.mark.parametrize("facts, state", [
    (_facts(writing="A1", speaking="A2+", reading="B2"), "es.uk.A2"),       # the higher of the two that produce
    (_facts(writing="pre_A1"), "es.uk.A1"), (_facts(writing="beyond"), "es.uk.B2"),
    (_facts(frame="A1+"), "es.uk.A1"), (_facts(frame="A2", speaking="A1"), "es.uk.A1"), (_facts(first="ru", frame="A2"), "es.ru.A2"),
    (_facts(), "es.uk.A1"), (_facts(first="other", writing="A1"), ""), (_facts(language="other", writing="A1"), "")])
def test_the_state_is_the_pack_the_first_language_and_the_level_the_learner_produces_at(facts, state):
    assert SECTION.holds(facts) == state
    assert bool(_listed(facts)[1]) == bool(state)


def test_a_language_no_pack_covers_gives_no_addresses_and_a_covered_one_names_pages_the_pack_has():
    addresses = LEARNING.named.addresses
    assert addresses(_facts(language="other", writing="A1")) == ""
    words = addresses(_facts(writing="A1"))
    assert "client/programme-items/grammar-a1.md or client/programme-items/grammar-a1plus.md" in words
    for part in ("grammar-a1", "grammar-a1plus", "phrases", "sounds", "checks"):
        assert part in PARTS and f"client/programme-items/{part}.md" in words


async def test_an_invented_learners_block_has_the_plan_then_the_mistakes_and_the_summary_names_a_new_level(course):  # noqa: F811
    begun = await course.write("start", item("set", attribute="learning:language", fields={"value": "es"}))
    told = await course.write("intake", item("set", attribute="learning:first_language", fields={"value": "uk"}),
                       item("set", attribute="learning:level", key="writing", fields={"value": "A1"}, standing="provisional"))
    assert not begun.failed and not told.failed, told.text
    saved = await course.write("unit_plan", item(
        "plan", kind="unit_plan", for_="u1", in_force=True, text="Final task: a new neighbour asks for the pharmacy.",
        outline=[{"what": "greet the neighbour", "items": ["F14", "G09a"], "can_dos": ["CD028"]}]))
    assert not saved.failed, saved.text
    project = SimpleNamespace(slug=SLUG, template="learning", session=SimpleNamespace(generation=0),
                              execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE))
    found = await coaching_prompt_parts(REGISTRY, course.store)(USER, project)
    plan, mistakes = found.parts
    assert "Final task: a new neighbour asks for the pharmacy." in plan.text
    assert 'u1:l1 "greet the neighbour" · items: F14, G09a · can_dos: CD028' in plan.text
    assert "Where an id is explained: grep it in client/programme-items/grammar-a1.md" in plan.text
    assert (mistakes.name, mistakes.text) == (tm.TYPICAL_MISTAKES, _listed(_facts(writing="A1"))[1])
    assert found.holds[1] == "typical_mistakes=es.uk.A1"

    async def summary():
        read = await ProgrammeReader(course.store, REGISTRY, {}).read(USER, SLUG, "learning", DAY, DAY)
        return block_notice(read, found.holds)
    assert await summary() == ()
    moved = await course.write("intake", item("set", attribute="learning:level", key="writing", fields={"value": "A2"},
                                              standing="provisional", why="correction: toy reason"), turn="t-9")
    assert not moved.failed, moved.text
    assert await summary() == (SECTION.newer(_facts(writing="A2")),)
    for page in re.findall(r"client/programme-items/(\S+?)\.md", SECTION.newer(_facts(writing="A2"))):
        assert page in PARTS


