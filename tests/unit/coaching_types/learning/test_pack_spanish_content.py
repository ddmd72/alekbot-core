"""The content of the shipped Spanish pack (COACHING_PLATFORM_RFC §5.6.4), as the bot's start parses it. The parser
refuses a record it cannot read; what is checked here only reads or teaches worse, or shows when a course is copied:
the counts of each kind, references inside the pack's own text, and the size and names of the stored parts."""
import re
from collections import Counter

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import learning_packs
from src.domain.coaching_types.learning.pack import HALVES, PACK_PARTS, Pack, half_slug, parts_of
from src.domain.project_template import ProjectType
from tests.unit.coaching_types.learning.test_pack_use import _stored_size

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
SPANISH: Pack = next(pack for pack in learning_packs(PACKAGES) if pack.code == "es")
FILES = {path.partition("/")[2]: text for path, text in PACKAGES.types[ProjectType.LEARNING].pack_files.items()
         if path.startswith("es/")}
PARTS = parts_of(SPANISH)
KNOWN = {record["id"] for records in PARTS.values() for record in records}

NAMED = re.compile(r"\b(?:(?:G|S|H|F|CD|XL|CHK|FN|NE|NG|OR|TG)\d{2,3}[a-z]?|FG\d+)\b")     # FG1 of a cell FG1.B1 too
# A line of the first-language file that says where the first language helps: a numbered note, never a record, so that
# no checker reads it as a mistake.
HELPS = re.compile(r"^- Helps \((XL\d{3})\)", re.MULTILINE)
ROOMY = 40 * 1024      # by the same measure as the bound of 48 KB (test_pack_use.py): the rest is room for the pack to grow


def test_the_pack_holds_this_many_records_of_each_kind():
    assert (SPANISH.code, SPANISH.version) == ("es", 1)
    assert Counter(item.part for item in SPANISH.items) == {
        "grammar": 165, "sound_produce": 21, "sound_recognise": 10, "phrase": 102}
    assert Counter(can_do.half for can_do in SPANISH.can_dos) == {
        "A1": 32, "A1+": 33, "A2": 34, "A2+": 32, "B1": 32, "B1+": 32, "B2": 25}
    assert (len(SPANISH.errors), len(SPANISH.checks), len(SPANISH.lists)) == (188, 28, 766)
    records = (*SPANISH.items, *SPANISH.can_dos, *SPANISH.errors, *SPANISH.checks)
    assert [record.id for record in records if record.retired] == ["XL035"]


def test_every_can_do_is_judged_by_a_check_task():
    covered = {id_ for check in SPANISH.checks if not check.retired for id_ in check.covers}
    assert [can_do.id for can_do in SPANISH.can_dos if not can_do.retired and can_do.id not in covered] == []


def test_every_id_the_pack_names_anywhere_is_one_of_its_records():
    notes = set(HELPS.findall(FILES["l1/uk_ru.md"]))
    assert notes and not notes & KNOWN
    named = {(name, id_) for name, text in FILES.items() for id_ in NAMED.findall(text)}
    allowed = {("l1/uk_ru.md", id_) for id_ in notes} | {("ids.lock", id_) for id_ in notes}
    assert len(named) > len(KNOWN)
    assert sorted((name, id_) for name, id_ in named if id_ not in KNOWN and (name, id_) not in allowed) == []


def test_a_copy_has_every_declared_part_and_no_other():
    declared = set()
    for shape in PACK_PARTS:
        for half in HALVES if "<half>" in shape else ("",):
            for layer in SPANISH.layers if "<layer>" in shape else (None,):
                declared.add(shape.replace("<half>", half_slug(half)).replace("<layer>", layer.name if layer else ""))
    assert set(PARTS) == declared


@pytest.mark.parametrize("part", sorted(PARTS))
def test_each_stored_part_has_room_to_grow(part):
    assert _stored_size({"part": part, "records": PARTS[part]}) <= ROOMY


def test_the_registers_are_one_part_and_what_each_half_level_takes_from_them_another():
    assert [r["id"] for r in PARTS["registers"]] == [e.id for e in SPANISH.lists if e.half is None]
    for half in HALVES:
        entries = PARTS[f"lists-{half_slug(half)}"]
        assert [r["id"] for r in entries] == [e.id for e in SPANISH.lists if e.half == half]
        assert {r["half"] for r in entries} == {half}
    assert sum(len(records) for part, records in PARTS.items() if part.startswith(("lists-", "registers"))) == 766


def test_the_pack_sends_the_tutor_to_no_file_a_project_no_longer_has():
    gone = re.compile(r"\bjournal\b|\btargets\.md\b|\bprofile\.md\b|\blearner_record\b", re.IGNORECASE)
    assert [(name, found) for name, text in FILES.items() for found in gone.findall(text)] == []


def test_the_order_of_each_half_level_is_read_whole_and_teaches_every_item_of_it():
    """The lesson takes its grammar from the order, so an item no step teaches would never be taught. The exceptions are
    the shipped text's own, for its next version."""
    assert Counter(step.half for step in SPANISH.order) == {
        "A1": 7, "A1+": 9, "A2": 10, "A2+": 10, "B1": 10, "B1+": 7, "B2": 6}
    taught = {item for step in SPANISH.order for item in step.items}
    assert {item.id for item in SPANISH.items if not item.retired} - taught == {"F26", "F67"}
    assert [step.id for step in SPANISH.order if not step.items] == []
    place = {record.id: HALVES.index(record.half) for record in (*SPANISH.items, *SPANISH.can_dos)}
    assert [(step.id, can_do) for step in SPANISH.order for can_do in step.can_dos
            if place[can_do] != HALVES.index(step.half)] == []


def test_the_orders_steps_are_numbered_from_one_without_a_gap_or_a_repeat():
    """The parser refuses no fault of this prose, since a refusal would stop the bot's start: a step whose number is
    mistyped, or whose line is no longer read as a step, is caught here and nowhere else."""
    for position, half in enumerate(HALVES, 1):
        ids = [step.id for step in SPANISH.order if step.half == half]
        along = [f"ST{position}00"] if half in ("A2", "A2+") else []           # what goes on along every step, said last
        steps = len(ids) - len(along)
        assert ids == [f"ST{position}{n:02d}" for n in range(1, steps + 1)] + along, half


def test_the_can_dos_no_step_builds_toward_are_these_and_no_other():
    """A can-do no step names is still planned from the half-level's can-dos; the list is the shipped text's own, for
    its next version."""
    placed = {can_do for step in SPANISH.order for can_do in step.can_dos}
    assert {c.id for c in SPANISH.can_dos if not c.retired} - placed == {
        "CD013", "CD201", "CD233", "CD245", "CD246", "CD247", "CD259", "CD303", "CD308", "CD310", "CD322"}
