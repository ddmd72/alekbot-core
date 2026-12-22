"""A language's course pack (`domain/coaching_types/learning/course_pack.py`) and the shipped Spanish pack. Nothing
seeds a project from a pack
since the seed went with the profile (COACHING_PLATFORM_RFC §6.3 P5b2)."""
import re
import shutil

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.coaching_setup import learning_packs
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.coaching_types.learning.course_map import parse_course_map
from src.adapters.filesystem_project_template_loader import load_yaml_text
from src.domain.coaching_types.learning.course_pack import (
    CoursePack,
    PackStage,
    check_pack_names,
    parse_course_pack,
    parse_packs,
)
from src.domain.project_template import ProjectType, TemplateError

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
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


def test_two_packs_claiming_one_name_are_refused():
    with pytest.raises(TemplateError, match="already a name of the tt pack"):
        check_pack_names([_pack(), _pack("uu")])


# --- the shipped Spanish pack ----------------------------------------------------------------------------------------

SPANISH = next(p for p in learning_packs(PACKAGES) if p.code == "es")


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
        learning_packs(load_project_packages(root))   # the startup parse of the type's packs (P8: in composition)


# --- a type's packs folder, parsed at startup (P8: the host's loader carries it as text) ----------------------------

PACK_YAML = "language: Testish\nnames: [testish]\nstages:\n  - topic: Stage one\n    blocks: [first block]\n"


def test_every_pack_of_the_folder_is_parsed_by_its_code():
    packs = parse_packs({"tt/pack.yaml": PACK_YAML, "tt/course_map.md": MAP,
                         "uu/pack.yaml": PACK_YAML.replace("testish", "uutish"), "uu/course_map.md": MAP},
                        load_yaml_text)
    assert [(p.code, p.names, p.map_text) for p in packs] == [("tt", ("testish",), MAP), ("uu", ("uutish",), MAP)]
    assert parse_packs({}, load_yaml_text) == ()


@pytest.mark.parametrize("files, message", [
    ({"tt/pack.yaml": PACK_YAML}, "packs/tt/course_map.md: missing"),
    ({"tt/course_map.md": MAP}, "packs/tt/pack.yaml: missing"),
    ({"tt/pack.yaml": PACK_YAML, "tt/course_map.md": MAP, "tt/notes.txt": "x"},
     "packs/tt/notes.txt: unknown file in a project package"),
    ({"README.md": "x"}, "packs/README.md: unknown file in a project package"),
    ({"tt/deeper/pack.yaml": PACK_YAML}, "packs/tt/deeper/pack.yaml: unknown file in a project package"),
    ({"tt/pack.yaml": "language: [Testish", "tt/course_map.md": MAP}, "packs/tt/pack.yaml: not valid YAML"),
    ({"tt/pack.yaml": "language: Testish\nlanguage: Again\n", "tt/course_map.md": MAP},
     "packs/tt/pack.yaml: not valid YAML"),
    ({"tt/pack.yaml": PACK_YAML + "extra: 1\n", "tt/course_map.md": MAP}, "packs/tt/pack.yaml: .*unknown keys"),
    ({"tt/pack.yaml": PACK_YAML, "tt/course_map.md": MAP, "uu/pack.yaml": PACK_YAML, "uu/course_map.md": MAP},
     "already a name of the tt pack"),
])
def test_a_packs_folder_that_cannot_serve_refuses_naming_the_file(files, message):
    with pytest.raises(TemplateError, match=message):
        parse_packs(files, load_yaml_text)
