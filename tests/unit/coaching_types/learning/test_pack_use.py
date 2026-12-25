"""What a course asks of its pack (`src/domain/coaching_types/learning/pack_use.py`): the pack by the course's
language, a copy's version and parts, and the content a plan is checked against. On the invented pack; the bounds a
stored copy must keep are checked over the shipped packs of records too."""
import re
from dataclasses import replace
from datetime import date

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.composition.coaching_setup import _type_data
from src.domain.coaching.api import PACK_COPY_AT_FRAME, PACK_COPY_AT_START, Facts, PackSpec, TypeData
from src.domain.coaching.ids import RECORD_PREFIXES
from src.domain.coaching.names import RecordKind
from src.domain.coaching.records import ValueRecord
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.pack import PACK_ID, PACK_PARTS, Pack, parts_of
from src.domain.coaching_types.learning.pack_use import pack_spec
from src.domain.coaching_types.learning.vocabulary import SKILLS
from tests.support.coaching_store_kit import env
from tests.support.invented_pack import FILES, ladder_files, pack_files, under

PACK_PARTS_HELD = ("order-a1", "order-a1plus", "order-a2", "order-b1", "sounds")
PACK, = parse_packs(under(FILES), load_yaml_text)
SPEC = pack_spec([PACK])
OLD = {"es/pack.yaml": "language: Testish\nnames: [testish]\nstages:\n  - topic: Toy stage\n    blocks: [toy block]\n",
       "es/course_map.md": "## Grammar\n- G01 · toy item one\n"}


def facts(language="tt", first="uk", **levels) -> Facts:
    def said(attribute, value, key=None):
        return ValueRecord(envelope=env("val-1", RecordKind.VALUE), attribute=attribute, fields={"value": value}, key=key)

    values = {"learning:level": tuple(said("learning:level", v, k) for k, v in levels.items())}
    if language:
        values["learning:language"] = (said("learning:language", language),)
    if first:
        values["learning:first_language"] = (said("learning:first_language", first),)
    return Facts(day=date(2027, 3, 8), values=values)


def content(spec, frame, held):
    """The content a plan is checked against, over the parts the plan's check reads of a copy of the course's pack."""
    code = spec.select(held)
    copy = spec.copy(code).parts if code else {}
    return spec.part_for(frame, held, {name: copy[name] for name in spec.part_reads(frame, held, tuple(copy))})


def sections(text) -> dict:
    """The content by its section: the ids of its lines."""
    out, title = {}, ""
    for line in text.splitlines():
        if line.startswith("- "):
            out[title].append(line.split(" · ")[0][2:])
        else:
            title = line.rstrip(":")
            out[title] = []
    return out


# --- select and copy -------------------------------------------------------------------------------------------------


def test_the_pack_is_the_one_of_the_courses_language():
    assert SPEC.select(facts()) == "tt" and SPEC.select_by == ("learning:language",)
    assert SPEC.select(facts(language=None)) is None and SPEC.select(facts(language="other")) is None
    assert SPEC.copy_points == (PACK_COPY_AT_START, PACK_COPY_AT_FRAME) and SPEC.parts == PACK_PARTS


def test_a_pack_of_the_first_layout_is_neither_chosen_nor_copied():
    old = pack_spec(parse_packs(OLD, load_yaml_text))
    assert old.select(facts(language="es")) is None and old.copy("es") is None
    assert content(old, "A1", facts(language="es")) is None
    assert old == pack_spec(()) and SPEC == pack_spec([PACK]) and SPEC != old and SPEC != PackSpec()


def test_a_copy_holds_the_packs_version_and_its_records_by_part():
    content = SPEC.copy("tt")
    assert content.version == 3 and SPEC.copy("uu") is None
    held = {part: [r["id"] for r in records] for part, records in content.parts.items()}
    assert held == {
        "grammar-a1": ["G01"], "grammar-a1plus": ["G02"], "grammar-a2": ["G04"], "grammar-a2plus": ["G03"],
        "sounds": ["S01", "H01"], "phrases": ["F01", "F02"], "cando-a1": ["CD001", "CD002"], "cando-a1plus": ["CD003"],
        "cando-a2": ["CD004"], "cando-b1": ["CD005"], "cando-b1plus": ["CD006"], "errors-uk_ru-a1": ["XL001"],
        "errors-uk_ru-a1plus": ["XL002", "XL004"], "errors-uk_ru-b1": ["XL003"], "checks": ["CHK01", "CHK02"],
        "lists-a1": ["FN001", "FN002", "TG001"], "registers": ["FG1", "FN001", "FN002", "TG001", "OR01"]}


# --- the parts as they are stored ------------------------------------------------------------------------------------

# The stored field names of the parts' records, an empty one left out: changed by a migration from P18, never by an edit.
STORED = {
    ("grammar", "sounds", "phrases"): "id part half text correct_from check retired fields",
    ("cando",): "id skill half text cells genres prompts uses life source retired",
    ("errors",): "id layer languages half item text correct_from counts_from retired fields",
    ("checks",): "id kind text covers retired fields",
    ("lists",): "id text half",
    ("registers",): "id text",
}


def test_the_names_each_parts_records_are_stored_under():
    retired = " · retired: 2027-01-05"
    changed = pack_files({name: FILES[name].replace(old, old + retired) for name, old in (
        ("l1/uk_ru.md", "counts from: never"), ("checks.md", "covers: none"))})
    seen: dict = {}
    for pack in (PACK, *parse_packs(under(changed), load_yaml_text)):
        for part, records in parts_of(pack).items():
            for record in records:
                seen.setdefault(part.split("-")[0], set()).update(record)
    assert {parts: set().union(*(seen[p] for p in parts)) for parts in STORED} == {
        parts: set(names.split()) for parts, names in STORED.items()}
    assert set(seen) == {part for parts in STORED for part in parts}
    first = parts_of(PACK)["cando-a1"][0]
    assert first["prompts"] == [{"kind": "p1", "text": "a toy till"}, {"kind": "p2", "text": "a toy note"}]


def _stored_size(value) -> int:
    """A value's size in a Firestore document, by its documented rule: a text is its UTF-8 bytes and one, a number
    eight, a map its names and values."""
    if isinstance(value, str):
        return len(value.encode()) + 1
    if isinstance(value, (tuple, list)):
        return sum(map(_stored_size, value))
    if isinstance(value, dict):
        return sum(len(name.encode()) + 1 + _stored_size(held) for name, held in value.items())
    return 8


DATA = _type_data(load_project_packages(PROJECT_PACKAGES_ROOT), "learning")
SHIPPED = [pack for pack in parse_packs(DATA.packs, load_yaml_text) if isinstance(pack, Pack)]
SHAPES = [re.compile(re.escape(part).replace("<layer>", "[a-z][a-z0-9_]*")
                     .replace("<half>", "(?:(?:a1|a2|b1)(?:plus)?|b2)")) for part in PACK_PARTS]


@pytest.mark.parametrize("pack", [PACK, *SHIPPED], ids=lambda p: p.code)
def test_a_copy_of_a_pack_can_be_stored(pack):
    """Every part has a declared name and fits its document well (48 KB at most of its megabyte), its
    records are plain maps, and no id of a record could be read as one of the programme's own (`ev-7`)."""
    kernel = re.compile("|".join(f"{prefix}-" for prefix in RECORD_PREFIXES.values()))
    for part, records in parts_of(pack).items():
        assert any(shape.fullmatch(part) for shape in SHAPES), part
        assert _stored_size({"part": part, "records": records}) <= 48 * 1024, part
        for record in records:
            assert PACK_ID.fullmatch(record["id"]) or re.fullmatch(r"FG\d+", record["id"])
            assert not kernel.match(record["id"])


def test_every_id_a_shipped_record_points_at_is_in_its_pack():
    for pack in [PACK, *SHIPPED]:
        known = {r["id"] for records in parts_of(pack).values() for r in records}
        used = {(c.id, id_) for c in pack.can_dos for id_ in c.uses + c.genres} | {
            (c.id, id_) for c in pack.checks for id_ in c.covers}
        assert {pair for pair in used if pair[1] not in known} == set()
        registered = {entry.id for entry in pack.lists if entry.half is None}
        assert {entry.id for entry in pack.lists} - registered == set()         # what a half-level takes from the lists
        served = {layer.name: set(layer.languages) for layer in pack.layers}
        assert [e.id for e in pack.errors if not set(e.languages) <= served[e.layer]] == []     # shown to no learner


# --- the content a plan is checked against ---------------------------------------------------------------------------


def test_each_skill_brings_its_half_level_and_the_next_and_the_items_the_union():
    text = content(SPEC, "A2", facts(listening="A1", speaking="A1", reading="A1", writing="A1+"))
    assert sections(text) == {
        "listening, can-dos at A1 and A1+": ["CD001"], "speaking, can-dos at A1 and A1+": ["CD003"],
        "reading, can-dos at A1 and A1+": ["CD002"], "writing, can-dos at A1+ and A2": ["CD004"],
        "grammar": ["G01", "G02"],                  # G04, taught at A2, is retired
        "sounds to say": ["S01"], "sounds to recognise": ["H01"],
        "typical errors (uk)": ["XL001", "XL002", "XL004"]}
    assert "- G02 · A1+ · toy item two · corrected from A2" in text.splitlines()
    assert "- CD001 · A1 · do toy thing one" in text.splitlines()       # no prompt, no source


def test_a_skill_with_no_level_is_taken_at_the_half_level_the_frame_starts_at():
    assert sections(content(SPEC, "B1", facts())) == {
        "listening, can-dos at B1 and B1+": ["CD006"],                   # CD005 is retired
        "phrases": ["F01", "F02"], "typical errors (uk)": ["XL003"]}


@pytest.mark.parametrize("level, can_dos", [("pre_A1", ["CD001"]), ("B2", None), ("beyond", None)])
def test_the_ends_of_the_scale(level, can_dos):
    text = content(SPEC, "B2", facts(**{skill: level for skill in SKILLS}))
    found = sections(text or "")
    assert next((ids for title, ids in found.items() if title.startswith("listening")), None) == can_dos


def test_the_errors_are_those_of_the_learners_first_language_and_none_when_no_layer_serves_it():
    def errors(first):
        levels = {skill: "A1" for skill in SKILLS}
        return [ids for title, ids in sections(content(SPEC, "A1", facts(first=first, **levels))).items()
                if title.startswith("typical")]

    assert errors("uk") == [["XL001", "XL002", "XL004"]] and errors("ru") == [["XL001", "XL004"]]
    assert errors("other") == [] and errors(None) == []


def test_an_error_says_from_which_level_it_is_corrected_and_a_retired_one_is_left_out():
    levels = {skill: "A1" for skill in SKILLS}
    lines = content(SPEC, "A1", facts(**levels)).splitlines()
    assert "- XL001 · A1 · toy error one · corrected from A1" in lines and "- XL004 · A1+ · toy error four" in lines
    gone = pack_files({"l1/uk_ru.md": FILES["l1/uk_ru.md"].replace("counts from: never", "retired: 2027-01-05")})
    text = content(pack_spec(parse_packs(under(gone), load_yaml_text)), "A1", facts(**levels))
    assert "XL001" in text and "XL004" not in text


def test_a_plans_check_reads_the_parts_of_its_half_levels_and_the_content_is_the_copys_own():
    levels = facts(listening="A1", speaking="A1", reading="A1", writing="A1")
    copy = dict(SPEC.copy("tt").parts)
    assert set(SPEC.part_reads("A2", levels, tuple(copy))) == {
        "sounds", "phrases", "grammar-a1", "grammar-a1plus", "cando-a1", "cando-a1plus", "errors-uk_ru-a1",
        "errors-uk_ru-a1plus"}
    assert SPEC.part_reads("A2", facts(**{skill: "beyond" for skill in SKILLS}), tuple(copy)) == ()
    copy["grammar-a1"] = ({**copy["grammar-a1"][0], "text": "toy item as it was copied"},)
    text = SPEC.part_for("A2", levels, copy)
    assert "- G01 · A1 · toy item as it was copied · corrected from A1" in text.splitlines()
    assert text == content(SPEC, "A2", levels).replace("toy item one", "toy item as it was copied")


def test_the_checker_reads_the_order_of_the_half_levels_in_question_each_step_with_its_reason():
    order = "## 9. Order inside the half-level\n1. Toy step, {} → CD001. Reason: a toy reason\n2. Toy step two, {}\n"
    files = pack_files({f"levels/{half}.md": FILES[f"levels/{half}.md"] + order.format(item, item)
                        for half, item in (("a1", "G01"), ("a1plus", "G02"), ("b1", "F01"))})
    spec = pack_spec(parse_packs(under(files), load_yaml_text))
    levels = facts(**{skill: "A1" for skill in SKILLS})
    assert {p for p in spec.part_reads("A1", levels, PACK_PARTS_HELD) if p.startswith("order")} == {
        "order-a1", "order-a1plus"}
    lines = content(spec, "A1", levels).splitlines()
    at = lines.index("the order the course teaches in; a plan may depart from it with a reason:")
    assert lines[at + 1:] == ["- ST101 · A1 · Toy step, G01 → CD001. · why: a toy reason",
                              "- ST102 · A1 · Toy step two, G01",
                              "- ST201 · A1+ · Toy step, G02 → CD001. · why: a toy reason",
                              "- ST202 · A1+ · Toy step two, G02"]
    assert "ST301" not in "".join(lines) and "ST501" not in "".join(lines)


def test_a_course_with_no_pack_brings_no_content():
    assert content(SPEC, "A1", facts(language=None)) is None and content(SPEC, "A1", facts(language="other")) is None


# --- the descriptor over a package's packs ---------------------------------------------------------------------------


def _with(files) -> TypeData:
    return replace(DATA, packs=under(files, "es"))


SPANISH = pack_files({"pack.yaml": FILES["pack.yaml"].replace("code: tt", "code: es")})


def test_the_descriptor_takes_its_pack_point_from_the_packages_packs():
    made = descriptor(_with(SPANISH)).pack
    assert made.select(facts(language="es")) == "es" and made.copy("es").version == 3
    assert descriptor(DATA).pack == pack_spec(parse_packs(DATA.packs, load_yaml_text))


@pytest.mark.parametrize("languages, served", [("[uk]", r"\['uk'\]"), ("[uk, ru, xx]", r"\['ru', 'uk', 'xx'\]")])
def test_a_first_language_the_vocabulary_and_the_layers_disagree_on_is_refused(languages, served):
    files = pack_files({"pack.yaml": SPANISH["pack.yaml"].replace("[uk, ru]", languages)})
    if languages == "[uk]":
        files["l1/uk_ru.md"] = files["l1/uk_ru.md"].replace("l1: uk, ru", "l1: uk")
    with pytest.raises(ValueError, match=r"learning:first_language takes \['ru', 'uk'\], the packs' layers serve " + served):
        descriptor(_with(files))


# --- a pack with half-levels of its own ------------------------------------------------------------------------------

LONG, = parse_packs(under(ladder_files()), load_yaml_text)
LONG_SPEC = pack_spec([LONG])


def _reading(frame, level):
    """The half-levels whose can-dos of reading the check of a plan for `frame` is given, all skills at `level`."""
    held = facts(**{skill: level for skill in SKILLS if level})
    text = content(LONG_SPEC, frame, held)
    return next((t.partition(" at ")[2] for t in sections(text or "") if t.startswith("reading")), None)


@pytest.mark.parametrize("level, two", [
    ("pre_A1", "A0 and A1"), ("A0", "A0 and A1"), ("A1", "A1 and A2"), ("A1+", "A2 and A2+"), ("A2", "A2 and A2+"),
    ("A2+", "A2+ and B1"), ("B1", "B1 and B2"), ("B1+", "B2 and C1"), ("B2", "B2 and C1"), ("B2+", "C1 and C2"),
    ("C1", "C1 and C2"), ("C2", "C2 and C2+"), ("C2+", "C2+"), ("beyond", None)])
def test_the_next_half_level_is_the_next_one_the_pack_has(level, two):
    assert _reading("A1", level) == two


@pytest.mark.parametrize("frame, two", [("A1", "A0 and A1"), ("A2", "A2 and A2+"), ("B1", "B1 and B2"), ("C2", "C2 and C2+")])
def test_a_skill_nobody_placed_is_taken_from_the_first_half_level_of_the_frame(frame, two):
    assert _reading(frame, None) == two


def test_skills_far_apart_each_get_the_next_half_level_of_the_pack_and_not_of_one_another():
    levels = facts(reading="A0", speaking="C2", writing="B1", listening="beyond")
    found = sections(content(LONG_SPEC, "A1", levels))
    assert {t.partition(",")[0]: t.partition(" at ")[2] for t in found if "can-dos" in t} == {
        "reading": "A0 and A1", "speaking": "C2 and C2+"}
    assert found["grammar"] == ["G1000", "G1001", "G1004", "G1005", "G1007", "G1008"]


def test_a_level_above_what_an_older_copy_has_brings_nothing_of_it():
    copy = tuple(SPEC.copy("tt").parts)
    assert SPEC.part_reads("B2", facts(**{skill: "C1" for skill in SKILLS}), copy) == ()
