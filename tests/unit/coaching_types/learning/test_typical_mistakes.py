"""The page of a course's typical mistakes (COACHING_PLATFORM_RFC §5.6.1; decisions/coaching_texts_read_from_pages.md): which
records of the shipped Spanish pack a learner's list holds, by first language and level, and how they are grouped, checked
by the records' own fields. The page over a programme's own copy is `test_learning_pages.py`'s."""
import re

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.domain.coaching.extension.views import PageExtra
from src.domain.coaching.facts import Facts
from src.domain.coaching_types.learning import typical_mistakes as tm
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.pack import parts_of
from src.domain.coaching_types.learning.pages import pages
from tests.support.coaching_store_kit import DAY, value
from tests.support.invented_pack import ladder_files, under
from tests.unit.coaching_types.learning.test_learning_records import LEARNING

PACK = next(p for p in parse_packs(next(t for k, t in load_project_packages(PROJECT_PACKAGES_ROOT).types.items()
                                        if k.value == "learning").pack_files, load_yaml_text) if p.code == "es")
PARTS = parts_of(PACK)
RECORDS = {r["id"]: r for name, records in PARTS.items() if name.startswith("errors-uk_ru-") for r in records}
[PAGE] = [p for p in LEARNING.views.pages if p.name == tm.TYPICAL_MISTAKES_PAGE]


def _facts(first="uk", language="es", frame=None, **levels):
    values = {tm.LANGUAGE: (value("v-1", tm.LANGUAGE, {"value": language}),),
              tm.FIRST_LANGUAGE: (value("v-2", tm.FIRST_LANGUAGE, {"value": first}),),
              tm.LEVEL: tuple(value(f"v-{s}", tm.LEVEL, {"value": at}, key=s) for s, at in levels.items())}
    if frame:
        values["frame"] = (value("v-9", "frame", {"value": frame}),)
    return Facts(day=DAY, values=values)


def _page(facts):
    return PAGE.render(facts, PageExtra(parts={read.name: PARTS[read.name] for read in PAGE.reads}))


def _listed(facts):
    """The ids the page lists, and the list itself: what follows its title and the lines on what it is."""
    _, _, text = _page(facts).removesuffix("\n").split("\n\n")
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
    assert not text.endswith("\n") and "client/programme-items/." not in _page(_facts(writing=level))


@pytest.mark.parametrize("facts, first, level", [
    (_facts(writing="A1", speaking="A2+", reading="B2"), "uk", "A2"),       # the higher of the two that produce
    (_facts(writing="pre_A1"), "uk", "A1"), (_facts(writing="beyond"), "uk", "B2"),
    (_facts(frame="A1+"), "uk", "A1"), (_facts(frame="A2", speaking="A1"), "uk", "A1"), (_facts(first="ru", frame="A2"), "ru", "A2"),
    (_facts(), "uk", "A1")])
def test_the_list_is_that_of_the_first_language_and_the_level_the_learner_produces_at(facts, first, level):
    lists = {(f, at): _page(_facts(first=f, writing=at)) for f in ("uk", "ru") for at in ("A1", "A2", "B1", "B2")}
    assert len(set(lists.values())) == len(lists)
    assert _page(facts) == lists[first, level]


@pytest.mark.parametrize("facts", [_facts(first="other", writing="A1"), _facts(language="other", writing="A1")])
def test_a_pair_no_pack_covers_has_no_list(facts):
    assert _page(facts) == tm.NO_LIST + "\n"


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


@pytest.mark.parametrize("level, shown", [
    ("pre_A1", 2), ("A0", 2), ("A1", 2), ("A2", 4), ("B1", 5), ("B2", 6), ("C1", 7), ("C2", 9), ("C2+", 9), ("beyond", 9)])
def test_a_list_goes_as_far_as_the_whole_level_and_a0_is_part_of_a1(level, shown):
    pack, = parse_packs(under(ladder_files()), load_yaml_text)
    page = tm.mistakes_page((("es", "uk", "uk_ru"),), pack.halves)
    parts = parts_of(pack)
    text = page.render(_facts(writing=level), PageExtra(parts={read.name: parts[read.name] for read in page.reads}))
    assert re.findall(r"^- (XL\d+)", text, re.M) == [f"XL100{n}" for n in range(shown)]
    assert tm.MEND in text and tm.SAID_BACK not in text


def test_a_mistake_corrected_from_a_level_above_is_only_said_back_and_one_that_sums_up_ids_of_four_digits_is_left_out():
    files = ladder_files()
    files["l1/uk_ru.md"] = files["l1/uk_ru.md"].replace("item: none (toy list) · appears: C2 ·", "item: G1007 · appears: C2 ·") \
        .replace("appears: C1 · correct from: C1, prompt", "appears: C1 · correct from: C2, prompt") + (
        "- XL1009 · toy sum · item: none · items: G1007 · appears: C1 · correct from: as the items it names\n")
    files["ids.lock"] += "XL1009\n"
    pack, = parse_packs(under(files), load_yaml_text)
    page, parts = tm.mistakes_page((("es", "uk", "uk_ru"),), pack.halves), parts_of(pack)
    text = page.render(_facts(writing="C1"), PageExtra(parts={read.name: parts[read.name] for read in page.reads}))
    assert "- XL1006 · toy error C1" in text.split(tm.SAID_BACK)[1]
    full = page.render(_facts(writing="C2"), PageExtra(parts={read.name: parts[read.name] for read in page.reads}))
    assert "XL1007" in full and "XL1009" not in full


def test_the_fold_is_given_the_list_up_to_the_level_its_items_go_to_and_no_page_to_open():
    """An id comes from the items or from this list: one that ends lower would leave a mistake of a taught item without any."""
    facts, extra = _facts(frame="A2", writing="A1"), PageExtra(parts={read.name: PARTS[read.name] for read in PAGE.reads})
    given = tm.for_the_fold(PAGE).render(facts, extra)
    assert re.findall(r"^- (\S+)", given, re.M) and set(re.findall(r"^- (\S+)", given, re.M)) == set(_listed(_facts(writing="A2"))[0])
    assert "up to A2, the level the items below go to" in given and "client/" not in given
    assert _page(facts) == _page(_facts(writing="A1"))
    assert tm.for_the_fold(PAGE).render(_facts(first="other"), extra) == tm.NO_LIST + "\n"
    other = next(p for p in LEARNING.views.pages if p.name != tm.TYPICAL_MISTAKES_PAGE)
    assert tm.for_the_fold(other) is other


def test_the_folds_list_goes_to_the_level_answered_and_the_tutors_page_does_not():
    facts, extra = _facts(), PageExtra(parts={read.name: PARTS[read.name] for read in PAGE.reads})
    given = tm.for_the_fold(PAGE, "A2").render(facts, extra)
    assert set(re.findall(r"^- (\S+)", given, re.M)) == set(_listed(_facts(writing="A2"))[0]) and "up to A2," in given
    assert tm.index_level(_facts(writing="B1"), "A2") == "B1" and _page(facts) == _page(_facts(writing="A1"))
