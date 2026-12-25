"""The record layout's parser (`src/domain/coaching_types/learning/pack_parse.py`) on an invented pack: what each line
becomes, that nothing of a line is lost, and one case per refusal. The parser runs at every start of the bot, so a
refusal here is a bot that does not start: each has a test naming what it guards."""
import re

import pytest

from src.adapters.filesystem_project_template_loader import load_yaml_text
from src.domain.coaching_types.learning.course_pack import CoursePack, parse_packs
from src.domain.coaching_types.learning.pack_parse import _named
from src.domain.coaching_types.learning.pack import (CanDo, CheckTask, Layer, ListEntry, OrderStep, Pack, PackItem,
                                                      halves_of, parts_of)
from src.domain.project_template import TemplateError
from tests.support.invented_pack import FILES, LADDER, MANIFEST, ladder_files, pack_files, replaced, under


def parsed(files=FILES, code="tt") -> Pack:
    pack, = parse_packs(under(files, code), load_yaml_text)
    assert isinstance(pack, Pack)
    return pack


PACK = parsed()


def _by_id(records):
    return {r.id: r for r in records}


# --- what the files become -------------------------------------------------------------------------------------------


def test_the_manifest_gives_the_version_the_names_and_the_layers():
    assert (PACK.code, PACK.version, PACK.names) == ("tt", 3, ("testish", "testisch"))
    assert PACK.layers == (Layer("uk_ru", ("uk", "ru"), "l1/uk_ru.md"),)
    twice = parsed(replaced("pack.yaml", "[testish, Testisch]", "[testish, Testish]"))
    assert twice.names == ("testish",)


def test_an_item_takes_its_full_line_from_the_map_and_its_half_level_from_where_it_is_placed():
    items = _by_id(PACK.items)
    assert items["G01"] == PackItem("G01", "grammar", "A1", "toy item one", "A1", "say toy one", "", {
        "appears": "A1", "correct from": "A1, in toy frames", "source": "toy book"})
    assert [(i.id, i.part, i.half, i.correct_from) for i in PACK.items] == [
        ("G01", "grammar", "A1", "A1"), ("G02", "grammar", "A1+", "A2"), ("G03", "grammar", "A2+", None),
        ("G04", "grammar", "A2", "B1"), ("S01", "sound_produce", "A2", None), ("H01", "sound_recognise", "A1", None),
        ("F01", "phrase", "B1", "B1+"), ("F02", "phrase", "B1+", None)]


def test_no_segment_of_a_line_is_lost():
    items = _by_id(PACK.items)
    assert items["G03"].text == "toy item three · never corrected" and items["G03"].fields == {"note": "kept · as text"}
    assert items["S01"].fields == {"from": "A2 · call"} and items["F01"].fields["see"] == "F02"
    assert items["G04"].retired == "2027-01-05 · merged into G02"
    twice = parsed(replaced("course_map.md", "source: toy book\n- G02", "source: toy book · source: toy page\n- G02"))
    assert _by_id(twice.items)["G01"].fields["source"] == "toy book · toy page"


def test_the_words_right_after_the_id_are_the_text_though_they_look_like_a_field():
    items = _by_id(parsed(replaced("course_map.md", "- F02 · toy phrases two", "- F02 · from toy to toy")).items)
    assert items["F02"].text == "from toy to toy" and items["F02"].fields == {"source": "toy book"}


ORDER = """## 9. Order inside the half-level
1. **Toy step one.** G01 (its toy form), F01–F02, FN001; H01 again. Builds
   toward CD002, CD001. Reason: toy one comes
   before CD004.

2. Toy step two: S01, G77 → CD001 · reason: a toy reason
3. Toy step three, G02
- All along: G03 as it comes.
## 10. Toy notes
4. G04 is no step
"""


def test_the_order_inside_a_half_level_is_its_steps_with_what_each_teaches_and_why():
    assert PACK.order == ()                                             # a pack whose files hold no such list
    files = pack_files({"levels/a1plus.md": FILES["levels/a1plus.md"] + ORDER})
    assert parsed(files).order == (
        OrderStep("ST201", "A1+", "**Toy step one.** G01 (its toy form), F01–F02, FN001; H01 again. Builds toward CD002, "
                                  "CD001.", ("G01", "F01", "F02", "FN001", "H01"), ("CD002", "CD001"),
                  "toy one comes before CD004."),
        OrderStep("ST202", "A1+", "Toy step two: S01, G77 → CD001", ("S01",), ("CD001",), "a toy reason"),
        OrderStep("ST203", "A1+", "Toy step three, G02", ("G02",)),
        OrderStep("ST200", "A1+", "All along: G03 as it comes.", ("G03",)))
    assert [r["id"] for r in parts_of(parsed(files))["order-a1plus"]] == ["ST201", "ST202", "ST203", "ST200"]


def test_an_item_a_step_names_twice_is_taught_once():
    files = pack_files({"levels/a1plus.md": FILES["levels/a1plus.md"] + "## 9. Order inside the half-level\n"
                        "1. F02, G01, then F01–F02 and G01 again → CD002, CD001, CD002\n"})
    step, = parsed(files).order
    assert (step.items, step.can_dos) == (("F02", "G01", "F01"), ("CD002", "CD001"))


def test_a_range_goes_by_the_ids_numbers_and_never_by_their_spelling():
    known = {"G1", "G09", "G10", "G11", "G104", "G105", "G105a", "G106", "G110", "G111", "H105", "FG1"}
    assert _named("G104–G110", known) == ("G104", "G105", "G105a", "G106", "G110")
    assert _named("G09-G11, then G105a–G106", known) == ("G09", "G10", "G11", "G105a", "G106")


def test_a_range_across_a_change_of_length_comes_in_the_order_of_the_numbers():
    assert _named("G98-G101", {"G101", "G100", "G99", "G98", "G9", "G10"}) == ("G98", "G99", "G100", "G101")


def test_line_ends_blanks_and_an_indented_line_change_nothing():
    assert parsed({n: t.replace("\n", "\r\n") for n, t in FILES.items()}) == PACK
    assert parsed({n: t.replace("\n", "  \n") for n, t in FILES.items()}) == PACK
    assert parsed({n: t.replace("- G0", "  - G0") for n, t in FILES.items()}) == PACK


@pytest.mark.parametrize("pasted", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c"])
def test_a_pasted_line_separator_inside_a_record_drops_no_field(pasted):
    items = _by_id(parsed(replaced("course_map.md", "- F02 · toy phrases two", f"- F02 · toy{pasted}phrases two")).items)
    assert items["F02"].text == f"toy{pasted}phrases two" and items["F02"].fields == {"source": "toy book"}


def test_a_can_do_takes_its_prompts_apart_by_kind():
    can_dos = _by_id(PACK.can_dos)
    assert can_dos["CD001"] == CanDo(
        "CD001", "listening", "A1", "do toy thing one", ("FG1.A1",), (), (("p1", "a toy till"), ("p2", "a toy note")),
        ("G01", "F01"), "everyday", "toy list")
    assert [kind for kind, _ in can_dos["CD002"].prompts] == ["p1", "p2", "p3"]
    assert PACK.cells == ("FG1.A1", "FG1.B1", "FG2.A1")


def test_a_transfer_error_takes_the_half_level_of_its_item_and_without_one_the_level_it_appears_at():
    assert [(e.id, e.layer, e.languages, e.half, e.item, e.correct_from, e.counts_from) for e in PACK.errors] == [
        ("XL001", "uk_ru", ("uk", "ru"), "A1", "G01", "A1", "B2"), ("XL002", "uk_ru", ("uk",), "A1+", "G02", None, None),
        ("XL003", "uk_ru", ("uk", "ru"), "B1", None, None, None), ("XL004", "uk_ru", ("uk", "ru"), "A1+", None, None, None)]


def test_the_check_tasks_and_the_lists():
    assert PACK.checks == (
        CheckTask("CHK01", "both", "a toy text read for its facts", ("CD002", "CD004"), "", {"skill": "reading"}),
        CheckTask("CHK02", "level", "a toy grammar gap"))
    assert PACK.lists[0] == ListEntry("FG1", "toy group one")
    assert [e for e in PACK.lists if e.half] == [
        ListEntry("FN001", "the toy forms", "A1"), ListEntry("FN002", "the toy forms", "A1"),
        ListEntry("TG001", "very short", "A1")]


# --- one layout or the other, never half of one ----------------------------------------------------------------------

OLD = {"pack.yaml": "language: Testish\nnames: [testish]\nstages:\n  - topic: Toy stage\n    blocks: [toy block]\n",
       "course_map.md": "## Grammar\n- G01 · toy item one\n"}


def test_both_layouts_are_read_side_by_side_and_their_names_compared():
    old = {f"uu/{name}": text.replace("testish", "uutish") for name, text in OLD.items()}
    assert [type(p) for p in parse_packs({**under(FILES), **old}, load_yaml_text)] == [Pack, CoursePack]
    with pytest.raises(TemplateError, match="packs/uu/pack.yaml.names: 'testish' is already a name of the tt pack"):
        parse_packs({**under(FILES), **under(OLD, "uu")}, load_yaml_text)


@pytest.mark.parametrize("name", sorted(n for n in FILES if not n.startswith("levels/")))
def test_a_pack_of_records_with_any_one_file_missing_is_refused(name):
    files = {n: t for n, t in FILES.items() if n != name}
    with pytest.raises(TemplateError, match=f"packs/tt/{name}: missing"):
        parsed(files)


@pytest.mark.parametrize("name, untaught", [
    ("levels/a1.md", "G01"), ("levels/a1plus.md", "G02"), ("levels/a2.md", "G04"), ("levels/a2plus.md", "G03"),
    ("levels/b1.md", "F01"), ("levels/b1plus.md", "F02")])
def test_a_level_file_missing_is_refused_by_an_item_it_alone_taught(name, untaught):
    """Which half-levels a pack has is its own choice, so the file is not asked for by its name."""
    with pytest.raises(TemplateError, match=f"packs/tt/course_map.md: line .*{untaught} is taught at no half-level"):
        parsed({n: t for n, t in FILES.items() if n != name})


def test_the_file_of_a_half_level_that_teaches_nothing_may_be_missing():
    without = parsed({n: t for n, t in FILES.items() if n != "levels/b2.md"})
    assert without == parsed(FILES) and "B2" not in without.halves


@pytest.mark.parametrize("files, message", [
    ({**OLD, "checks.md": FILES["checks.md"]}, "has the keys"),                      # one new file beside the old two
    ({**OLD, "pack.yaml": MANIFEST}, "packs/tt/checks.md: missing"),                 # the new manifest, the old files
    ({**OLD, "pack.yaml": OLD["pack.yaml"] + "version: 2\n"}, "has the keys"),       # one new key in the old manifest
    (pack_files({"pack.yaml": OLD["pack.yaml"]}), "has the keys"),                   # the old manifest, the new files
    (pack_files({"pack.yaml": "- tt\n"}), "a mapping"),
    (pack_files({"pack.yaml": MANIFEST + "1: toy\n"}), "has the keys"),              # a key that is no text
    (pack_files({"l1/other.md": "x"}), "packs/tt/l1/other.md: no layer of the manifest names it"),
    (pack_files({"levels/c1plus.md": "x"}), "packs/tt/levels/c1plus.md: unknown file"),
])
def test_a_folder_between_the_two_layouts_is_refused_whole(files, message):
    with pytest.raises(TemplateError, match=message):
        parsed(files)


def test_a_folder_that_is_no_language_code_is_refused():
    with pytest.raises(TemplateError, match="named by its language code"):
        parsed(pack_files({"pack.yaml": MANIFEST.replace("code: tt", "code: Toy")}), "Toy")


# --- one case per refusal --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("old, new, message", [
    ("code: tt", "code: uu", "code: 'uu' is not its folder's"),
    ("version: 3", "version: 0", "version: a whole number from 1"),
    ("version: 3", "version: true", "version: a whole number from 1"),
    ("version: 3", "version: '3'", "version: a whole number from 1"),
    ("[testish, Testisch]", "[]", "names: a list"),
    ("[testish, Testisch]", "testish", "names: a list"),
    ("[testish, Testisch]", "[two words]", "names: a list"),
    ("[testish, Testisch]", "[1]", "names: a list"),
    ("  uk_ru: {languages: [uk, ru], file: l1/uk_ru.md}", "  - uk", "layers: a mapping"),
    ("uk_ru: {", "UK-RU: {", "layers.UK-RU: a name of small letters"),
    ("languages: [uk, ru], ", "", "layers.uk_ru: a name of small letters"),
    ("{languages: [uk, ru], file: l1/uk_ru.md}", "[uk]", "layers.uk_ru: a name of small letters"),
    ("[uk, ru]", "[]", "layers.uk_ru.languages: a list of language codes"),
    ("[uk, ru]", "uk", "layers.uk_ru.languages: a list of language codes"),
    ("[uk, ru]", "[Toyish]", "layers.uk_ru.languages: a list of language codes"),
    ("l1/uk_ru.md", "uk_ru.md", "layers.uk_ru.file: l1/<name>.md"),
    ("l1/uk_ru.md}", "l1/uk_ru.md}\n  toy: {languages: [xx], file: l1/uk_ru.md}", "layers.toy.file: l1/<name>.md, one"),
    ("l1/uk_ru.md}", "l1/uk_ru.md}\n  toy: {languages: [ru], file: l1/toy.md}", "ru is already a language of the layer"),
])
def test_a_manifest_that_cannot_serve_is_refused(old, new, message):
    with pytest.raises(TemplateError, match="packs/tt/pack.yaml: ") as e:
        parsed(replaced("pack.yaml", old, new))
    assert message in str(e.value)


@pytest.mark.parametrize("name, old, new, message", [
    # A line that starts as a record and does not read as one is never skipped.
    ("course_map.md", "- G02 · toy", "- G02 toy", "line 8: G02 is neither"),
    ("course_map.md", "- G02 · toy", "- G02: toy", "line 8: G02 is neither"),
    ("course_map.md", "- G02 · toy", "- G02. toy", "line 8: G02 is neither"),
    ("registers.md", "- FN002: toy", "- FN002-FN004: toy", "FN002 is neither"),
    ("registers.md", "- FN002: toy", "- FN002 · toy", "FN002 is no list's entry"),
    ("registers.md", "- FG1: toy", "- FG1.A1: toy", "FG1 is neither"),
    ("course_map.md", "- F02 · toy", "- XL009 · toy", "XL009 is no record of this file (G, S, H, F)"),
    ("checks.md", "- CHK02 · a", "- CD001: a", "CD001 is neither"),
    ("checks.md", "- CHK02 · a toy grammar gap", "- FN001: a toy", "FN001 is a list's entry, not a record of this file"),
    # An id is one record.
    ("course_map.md", "- G02 ·", "- G01 ·", "G01 is already in packs/tt/course_map.md: line 7"),
    ("levels/a1.md", "- CD002 ·", "- CD001 ·", "CD001 is already in"),
    ("levels/a2.md", "- CD004 ·", "- CD001 ·", "CD001 is already in packs/tt/levels/a1.md"),
    ("registers.md", "- FN002:", "- FN001:", "FN001 is already in packs/tt/registers.md"),
    # An item is taught at one half-level.
    ("levels/a1.md", "- G01 · toy item one\n", "", "G01 is taught at no half-level"),
    ("levels/a2.md", "- S01 · toy sound one", "- S01 · toy sound one\n- G01 · toy item one", "G01 is taught at A1 already"),
    ("levels/a1.md", "- G01 · toy item one\n", "- G09 · toy item\n", "G09 is no item of course_map.md"),
    ("levels/a1.md", "- G01 · toy item one\n", "- G01 · toy item one · correct from A1\n", "by its short name alone"),
    # A can-do that no check could show, or that would count for nothing.
    ("levels/a1.md", "prompts: p1 a toy till; p2 a toy note", "prompts: p1 a toy till", "fewer than two kinds of prompt"),
    ("levels/a1.md", "p1 a toy till; p2 a toy note", "p1 a toy till; p1 a toy note", "fewer than two kinds of prompt"),
    ("levels/a1.md", "p1 a toy till; p2 a", "a toy till; p2 a", "each starts with its kind"),
    ("levels/a1.md", " · cells: FG1.A1", "", "listening or speaking can-do without a cell"),
    ("levels/a1plus.md", " · cells: FG1.A1, FG2.A1", "", "listening or speaking can-do without a cell"),
    ("levels/a1.md", " · genres: TG001", "", "reading or writing can-do without a genre"),
    ("levels/a2.md", " · genres: TG001", "", "reading or writing can-do without a genre"),
    ("levels/a1.md", "FG1.A1", "FG1.A1+", "cells: 'FG1.A1+' is no id"),
    ("levels/a1.md", "uses: G01, F01", "uses: G01 and F01", "uses: 'G01 and F01' is no id"),
    ("levels/a1.md", "skill: listening", "skill: humming", "skill: one of listening, reading, speaking, writing"),
    ("levels/a1.md", "skill: listening · half: A1", "skill: listening · half: A2", "CD001 is a can-do of A2 in the file of A1"),
    ("levels/a1.md", "skill: listening · half: A1", "skill: listening", "CD001 is a can-do of no half-level in the file"),
    ("checks.md", "check: level", "check: month", "check: one of block, both, level, not 'month'"),
    # A transfer error with no half-level, or that would be corrected at another level than its item.
    ("l1/uk_ru.md", "item: G01", "item: G09", "XL001 names G09, no item of the pack"),
    ("l1/uk_ru.md", "(toy list) · appears: B1", "(toy list)", "names neither an item of the course nor a level"),
    ("l1/uk_ru.md", "(toy list) · appears: B1", "(toy list) · appears: C1", "names neither an item of the course nor"),
    ("l1/uk_ru.md", "correct from: A1,", "correct from: B1,", "'correct from B1' and its item G01 'correct from A1'"),
    ("l1/uk_ru.md", "correct from: when the word is taught", "counts from: B1", "'counts from B1' and its item G02 'counts"),
    # The lock: an id lives for ever.
    ("ids.lock", "CD001\n", "", "CD001 is not listed; add the pack's new ids"),
    ("ids.lock", "CD001\n", "CD001\nCD001\n", "'CD001' is no pack id, or is listed twice"),
    ("ids.lock", "CD001\n", "CD001\npc-1\n", "'pc-1' is no pack id"),
    ("ids.lock", "CD001\n", "CD001\nCD099\n", "CD099 is in no file of the pack: a record is retired, never removed"),
])
def test_a_record_that_cannot_serve_is_refused_naming_its_file_and_line(name, old, new, message):
    with pytest.raises(TemplateError) as e:
        parsed(replaced(name, old, new))
    assert str(e.value).startswith("packs/tt/") and message in str(e.value)


def test_a_retired_record_is_held_to_its_shape_and_place_only():
    gone = " · retired: 2027-01-05 · toy reason"
    assert _by_id(PACK.can_dos)["CD005"].prompts == ()          # retired in the pack itself, with no cell and no prompt
    check = parsed(replaced("checks.md", "check: level", "retired: 2027-01-05"))
    assert check.checks[1].retired == "2027-01-05"
    error = parsed(replaced("l1/uk_ru.md", "correct from: A1, prompt", "correct from: B1" + gone))
    assert error.errors[0].retired == "2027-01-05 · toy reason"
    with pytest.raises(TemplateError, match="G04 is taught at no half-level"):
        parsed(replaced("levels/a2.md", "- G04 · toy item four\n", ""))


def test_a_transfer_error_may_say_it_shows_only_in_speech_and_nothing_else_of_where_it_shows():
    marked = "(toy list) · appears: B1 · shows in: "
    kept = _by_id(parsed(replaced("l1/uk_ru.md", "(toy list) · appears: B1", marked + "speech")).errors)
    assert kept["XL003"].fields["shows in"] == "speech" and "shows in" not in kept["XL001"].fields
    with pytest.raises(TemplateError, match=r"packs/tt/l1/uk_ru\.md.*XL003 shows in: speech, or no such field, not 'writing'"):
        parsed(replaced("l1/uk_ru.md", "(toy list) · appears: B1", marked + "writing"))


# --- a pack has the half-levels it has files for ---------------------------------------------------------------------


def test_a_pack_may_start_from_nothing_leave_half_levels_out_and_end_above_c2_and_no_id_of_four_digits_is_lost():
    pack = parsed(ladder_files())
    assert pack.halves == LADDER == halves_of(parts_of(pack))
    assert [i.id for i in pack.items] == [f"G100{n}" for n in range(len(LADDER))]
    assert [(e.half, e.correct_from) for e in pack.errors][:3] == [("A0", "A0"), ("A1", "A1"), ("A2", "A2")]
    assert pack.checks[0].covers == tuple(f"CD100{n}" for n in range(len(LADDER)))
    assert pack.cells == ("FG1.A0", "FG1.A1", "FG1.A2", "FG1.B1", "FG1.B2", "FG1.C1", "FG1.C2")
    assert pack.can_dos[0].uses == ("G1000",)
    # A1 keeps the place 1 it always had, whatever stands before it
    assert [(s.id, s.items) for s in pack.order] == [
        (f"ST{place}01", (f"G100{n}",)) for n, place in enumerate((0, 1, 3, 4, 5, 7, 9, 10, 11))]


def test_a_range_and_a_list_read_ids_of_four_digits():
    assert _named("G998–G1001", {"G998", "G1000", "G1001", "G1002", "G99"}) == ("G998", "G1000", "G1001")
    files = replaced("registers.md", "- FN001: toy function one\n- FN002:", "- FN001, FN1002: toy function one\n- FN002:")
    files["ids.lock"] += "FN1002\n"
    assert "FN1002" in {entry.id for entry in parsed(files).lists}


@pytest.mark.parametrize("name, message", [
    ("levels/a0.md", "G1000 is taught at no half-level"), ("levels/c2plus.md", "G1008 is taught at no half-level")])
def test_a_level_file_that_was_forgotten_still_refuses_the_pack(name, message):
    with pytest.raises(TemplateError, match=message):
        parsed({n: t for n, t in ladder_files().items() if n != name})


@pytest.mark.parametrize("name, old, new, message", [
    ("levels/a0.md", "FG1.A0", "FG1.B0", "cells: 'FG1.B0' is no id"),
    ("levels/a0.md", "- G1000 · toy item A0", "- G10000 · toy item A0", "taught at no half-level"),
    ("l1/uk_ru.md", "appears: A2+", "appears: B2+", "names neither an item of the course nor a level"),     # not of this pack
])
def test_the_edges_of_what_the_longer_scale_reads(name, old, new, message):
    files = ladder_files()
    assert files[name].count(old) == 1
    with pytest.raises(TemplateError, match=re.escape(message)):
        parsed({**files, name: files[name].replace(old, new)})
