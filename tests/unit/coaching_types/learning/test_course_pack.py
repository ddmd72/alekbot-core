"""A language's course pack (`domain/coaching_types/learning/course_pack.py`) and the shipped Spanish pack. Nothing
seeds a project from a pack
since the seed went with the profile (COACHING_PLATFORM_RFC §6.3 P5b2)."""
import re
import shutil
from itertools import groupby

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.coaching_setup import learning_packs
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.adapters.filesystem_project_template_loader import load_yaml_text
from src.domain.coaching_types.learning.course_pack import (
    CoursePack,
    PackStage,
    check_pack_names,
    parse_course_pack,
    parse_packs,
)
from src.domain.coaching_types.learning.pack import half_slug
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
ITEMS = {item.id: item for item in SPANISH.items}
TAUGHT = ("A1", "A1+", "A2", "A2+", "B1", "B1+", "B2")          # its half-levels, of the scale's twelve
FILES = {path.partition("/")[2]: text for path, text in PACKAGES.types[ProjectType.LEARNING].pack_files.items()
         if path.startswith("es/")}
ITEM_LINE = re.compile(r"^- ([GSHF]\d+[a-z]?) · ", re.MULTILINE)


def test_the_spanish_map_keeps_its_ids_and_each_parts_order():
    # the ids of the pack's first layout: a learner's marks point at them, so each stays, in its part
    first = {
        "grammar": ["G01", "G09a", "G02", "G09b", "G09c", "G09d", "G03", "G04", "G05", "G06", "G09e", "G09f", "G07",
                    "G08", "G10", "G11", "G12", "G14", "G15", "G16", "G13", "G17", "G19", "G18", "G20", "G21", "G22",
                    "G23", "G24", "G25", "G26", "G27"],
        "sound_produce": ["S01", "S02a", "S02b", "S02c", "S02d", "S03", "S04", "S05", "S06", "S07", "S08"],
        "sound_recognise": ["H01", "H02"],
        "phrase": ["F01", "F02", "F03", "F04", "F10", "F11", "F12", "F13", "F20", "F21", "F22", "F23", "F24", "F25",
                   "F26", "F27"],
    }
    assert {part: [i for i in ids if i in ITEMS and ITEMS[i].part == part and not ITEMS[i].retired]
            for part, ids in first.items()} == first
    # one order of teaching: the map's, half-level by half-level, is the one each half-level's file lists
    assert [half for half, _ in groupby(i.half for i in SPANISH.items if i.part == "grammar")] == list(TAUGHT)
    for half in TAUGHT:
        listed = ITEM_LINE.findall(FILES[f"levels/{half_slug(half)}.md"])
        for letters in ("G", "SH", "F"):
            assert [i for i in listed if i[0] in letters] == [
                i.id for i in SPANISH.items if i.half == half and i.id[0] in letters], (half, letters)
    # every phrase of the first stage stays marked for a person to check
    assert all("unchecked" in _line(i) for i in ("F01", "F02", "F03", "F04", "F20"))


def _line(item_id: str) -> str:
    return next(line for line in FILES["course_map.md"].splitlines() if line.startswith(f"- {item_id} · "))


def test_the_spanish_phrases_start_with_repair_and_each_first_phrase_block_has_its_half_level():
    phrases = [item for item in SPANISH.items if item.part == "phrase"]
    assert [item.id for item in phrases[:4]] == ["F01", "F02", "F03", "F04"] and phrases[0].half == "A1"
    named = ["F01", "F04", "F10", "F11", "F12", "F13", "F20", "F21", "F22", "F23", "F24", "F25", "F26", "F27"]
    assert {i: ITEMS[i].half for i in named} == {
        "F01": "A1", "F04": "A1", "F10": "A1", "F11": "A1", "F12": "A1", "F13": "A1", "F20": "A1+", "F21": "A2",
        "F22": "A1+", "F23": "A2", "F24": "A2", "F25": "A2", "F26": "B1+", "F27": "A2+"}


def test_the_spanish_pack_holds_no_dated_decision_and_says_what_it_is_for():
    for name, text in FILES.items():
        undated = re.sub(r"· retired: \d{4}-\d\d-\d\d", "", text)          # the format's own date
        assert not re.search(r"\b20\d\d-\d\d-\d\d\b", undated), name
    # the word is taught content on an item's line (an official decision), never a note of the pack's author
    prose = [line for line in FILES["course_map.md"].splitlines() if not ITEM_LINE.match(line)]
    assert [line for line in prose if "decision" in line.casefold()] == []
    head = FILES["course_map.md"].split("## Stages", 1)[0]
    assert "The course follows the map" in " ".join(head.split())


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
