"""A language's course pack (`domain/course_pack.py`), the shipped Spanish pack, and what a pack seeds into a Learning
project: its phrase stages as topics of topics.md in the pack's order, targets.md's heading line and the map, once."""
import re
import shutil
from datetime import date

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.course_map import COURSE_MAP_FILE, parse_course_map
from src.domain.course_pack import (
    CoursePack,
    PackStage,
    check_pack_names,
    pack_for_language,
    parse_course_pack,
    seed_course,
)
from src.domain.project_template import ProjectType, RegistryRole, TemplateError
from src.domain.topic_map import next_block, read_blocks

DAY = date(2026, 3, 2)
PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
TEMPLATE = PACKAGES.compose("vokabeln", ProjectType.LEARNING, [])
BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]
MAP = "## Grammar\n- G01 · one\n"
RAW = {"language": "Testish", "names": ["testish", "Testisch"],
       "stages": [{"topic": "Stage one", "blocks": ["first block", "second block"]},
                  {"topic": "Stage two", "blocks": ["third block"]}]}


def _pack(code: str = "tt", names=("testish",)) -> CoursePack:
    return CoursePack(code, "Testish", tuple(names), MAP, (PackStage("Stage one", ("first block", "second block")),
                                                           PackStage("Stage two", ("third block",))))


def test_a_pack_parses_its_names_case_folded_and_its_stages_in_order():
    pack = parse_course_pack("tt", RAW, MAP)
    assert pack.names == ("testish", "testisch") and pack.language == "Testish"
    assert [(s.topic, s.blocks) for s in pack.stages] == [("Stage one", ("first block", "second block")),
                                                          ("Stage two", ("third block",))]


@pytest.mark.parametrize("code, raw, map_text, message", [
    ("Spanish", RAW, MAP, "a pack folder is a language code"),
    ("tt", {**RAW, "extra": 1}, MAP, "unknown keys"),
    ("tt", {**RAW, "names": []}, MAP, "names: a list"),
    ("tt", {**RAW, "names": ["two words"]}, MAP, "one word"),
    ("tt", {**RAW, "stages": [{"topic": "a · b", "blocks": ["x"]}]}, MAP, "field separator"),
    ("tt", {**RAW, "stages": [{"topic": "a", "blocks": []}]}, MAP, "blocks: a list"),
    ("tt", RAW, "## Grammar\nno items\n", "no part holds an item"),
])
def test_a_pack_that_cannot_serve_is_refused_naming_the_field(code, raw, map_text, message):
    with pytest.raises(TemplateError, match=message):
        parse_course_pack(code, raw, map_text)


def test_a_profiles_language_selects_the_pack_only_when_the_whole_field_is_its_name():
    packs = [_pack()]
    assert pack_for_language(packs, "TESTISH") is packs[0] and pack_for_language(packs, "  testish ") is packs[0]
    assert pack_for_language(packs, "TESTISH (the coast)") is None
    assert pack_for_language(packs, "Other") is None and pack_for_language(packs, "") is None
    with pytest.raises(TemplateError, match="already a name of the tt pack"):
        check_pack_names([_pack(), _pack("uu")])


def test_a_new_project_gets_the_stages_in_order_the_targets_heading_and_the_map_last():
    seed = seed_course(_pack(), TEMPLATE, {}, "", DAY)
    assert list(seed.files) == ["topics.md", "targets.md", COURSE_MAP_FILE] and seed.blocks_added == 3
    blocks = read_blocks(BLOCKS, seed.files["topics.md"])
    assert [(b.record_id, b.topic, b.name, b.plan) for b in blocks] == [
        ("B1", "Stage one", "first block", "open"), ("B2", "Stage one", "second block", "open"),
        ("B3", "Stage two", "third block", "open")]
    assert next_block(blocks, []) == blocks[0]          # the first stage's first block is the queue's head
    assert seed.files["targets.md"] == "# T<n> · item · why\n"
    assert seed.files[COURSE_MAP_FILE] == MAP


def test_an_existing_projects_topics_stay_and_a_half_done_seed_adds_only_what_is_missing():
    own = "B1 · At Farmácia Exemplo · Asking for vitamin C · open\nB2 · Stage one · first block · open\n"
    seed = seed_course(_pack(), TEMPLATE, {"topics.md": own, "targets.md": "# T<n> · item · why\n"}, "", DAY)
    assert seed.blocks_added == 2 and "targets.md" not in seed.files
    assert seed.files["topics.md"].startswith(own)
    assert [b.name for b in read_blocks(BLOCKS, seed.files["topics.md"])] == [
        "Asking for vitamin C", "first block", "second block", "third block"]


def test_a_project_that_holds_a_map_is_not_seeded_again():
    seed = seed_course(_pack(), TEMPLATE, {COURSE_MAP_FILE: "## Grammar\n- G01 · one\n"}, "", DAY)
    assert seed.files == {} and seed.blocks_added == 0


# --- the shipped Spanish pack ----------------------------------------------------------------------------------------

SPANISH = next(p for p in PACKAGES.type_package(ProjectType.LEARNING).course_packs if p.code == "es")


def test_the_spanish_pack_is_selected_by_the_names_a_profile_may_give_it():
    for language in ("Spanish", "español", "castellano", "испанский", "Іспанська"):
        assert PACKAGES.course_pack("learning", language) is SPANISH, language
    for language in ("español (España)", "испанский язык"):
        assert PACKAGES.course_pack("learning", language) is None, language
    assert PACKAGES.course_pack("learning", "German") is None
    assert PACKAGES.course_pack("goal", "Spanish") is None


def test_the_spanish_map_keeps_its_ids_and_each_parts_order():
    course = parse_course_map(SPANISH.map_text)
    assert {p.name: list(i.item_id for i in p.items) for p in course.parts} == {
        "Grammar": ["G01", "G09a", "G02", "G09b", "G09c", "G09d", "G03", "G04", "G05", "G06", "G09e", "G09f", "G07",
                    "G08", "G10", "G11", "G12", "G14", "G15", "G16", "G13", "G17", "G19", "G18", "G20", "G21", "G22",
                    "G23", "G24", "G25", "G26", "G27"],
        "Sounds": ["S01", "S02a", "S02b", "S02c", "S02d", "H01", "H02", "S03", "S04", "S05", "S06", "S07", "S08"],
        "Phrases": ["F01", "F02", "F03", "F04", "F10", "F11", "F12", "F13", "F20", "F21", "F22", "F23", "F24", "F25",
                    "F26", "F27"],
    }
    # every phrase of the first stage stays marked for a person to check
    assert all("unchecked" in course.item(i).text for i in ("F01", "F02", "F03", "F04", "F20"))


def test_the_spanish_stages_start_with_repair_and_name_the_maps_phrase_items():
    assert SPANISH.stages[0].blocks[0].startswith("F01-F04")
    named = re.findall(r"\bF\d{2}\b", " ".join(b for s in SPANISH.stages for b in s.blocks))
    assert named == ["F01", "F04", "F10", "F11", "F12", "F13", "F20", "F21", "F22", "F23", "F24", "F25", "F26", "F27"]


def test_the_spanish_pack_holds_no_dated_decision_and_says_what_it_is_for():
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", SPANISH.map_text)
    assert "decision" not in SPANISH.map_text.casefold()
    head = SPANISH.map_text.split("## Stages", 1)[0]
    assert "The course follows the map" in head and "learner_record" in head


def test_the_loader_refuses_a_pack_folder_with_a_stray_file(tmp_path):
    root = tmp_path / "projects"
    shutil.copytree(PROJECT_PACKAGES_ROOT, root)
    (root / "types" / "learning" / "packs" / "es" / "notes.txt").write_text("x", encoding="utf-8")
    with pytest.raises(TemplateError, match="unknown file in a project package"):
        load_project_packages(root)


@pytest.mark.parametrize("language, selected", [
    ("Spanish", True), ("  SPANISH ", True), ("castellano", True), ("Іспанська", True),
    ("Portuguese (close to Spanish)", False), ("Spanish (Spain)", False), ("испанский язык", False),
    ("German", False), ("", False),
])
def test_only_the_whole_language_field_naming_a_pack_selects_it(language, selected):
    assert (PACKAGES.course_pack("learning", language) is SPANISH) is selected, language
