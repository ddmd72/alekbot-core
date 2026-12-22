"""A registry line that does not parse (PROJECT_CHANNELS_RFC §5.7): refused when the agent writes it
(`check_written_lines`, the workspace tool's check), and when one is there already, left as it is by a fold that does
not touch it and reported to the owner once instead of failing the fold."""
from typing import Any, Dict

import pytest

from src.domain.project_checks import FoldCheck
from src.domain.project_registry import RegistryInput, check_written_lines, parse_record_edits
from src.domain.ui_messages import UIMessage
from tests.unit.domain.project_type_fixtures import GOAL_TEMPLATE, character
from tests.unit.domain.test_project_registry import CHARACTERS, _apply, _inputs

BROKEN = "CH2 · Name two · broken"
WITH_BROKEN = CHARACTERS.replace(character(2, "Name two"), BROKEN)
LEDGER = GOAL_TEMPLATE.ledger_for_id("CH1")


def _characters(current: str, seen: str) -> Dict[str, RegistryInput]:
    return _inputs(**{"characters.md": RegistryInput(current, seen=seen)})


class TestAFoldLeavesAnUnparsedLine:
    def test_an_untouched_unparsed_line_does_not_fail_the_fold_and_stays_as_written(self):
        result = _apply([], _characters(WITH_BROKEN, CHARACTERS))
        assert not result.violations, result.violations
        assert "characters.md" not in result.texts
        assert "CH2" not in [record_id for record_id, _ in result.records["characters.md"]]

    def test_the_owner_is_told_once_on_the_fold_that_first_finds_it(self):
        first = _apply([], _characters(WITH_BROKEN, CHARACTERS))
        [notice] = [w for w in first.warnings if w.check is FoldCheck.REGISTRY_LINE_MALFORMED]
        assert notice.notice is UIMessage.PROJECT_FOLD_WARN_LINE_UNPARSED_KEPT
        assert dict(notice.notice_fields)["line"] == repr(BROKEN)
        again = _apply([], _characters(WITH_BROKEN, WITH_BROKEN))
        assert not again.violations and not again.warnings, (again.violations, again.warnings)

    def test_other_edits_of_the_same_fold_still_apply(self):
        fields: Dict[str, Any] = {"op": "update", "id": "CH1", "fields": {"role": "support"}}
        result = _apply([fields], _characters(WITH_BROKEN, CHARACTERS))
        assert not result.violations, result.violations
        assert BROKEN in result.texts["characters.md"].split("\n")

    def test_an_edit_that_leaves_the_record_unreadable_is_still_refused(self):
        result = _apply([{"op": "update", "id": "CH2", "fields": {"role": "lead"}}],
                        _characters(WITH_BROKEN, CHARACTERS))
        [violation] = result.violations
        assert violation.check is FoldCheck.RECORD_FIELD_INVALID
        assert violation.detail == "record CH2: 'name' = '' is not valid for 'name'"


class TestAWriteIsChecked:
    def test_a_well_formed_write_brings_no_problem(self):
        new = CHARACTERS + character(3, "Name three") + "\n## More\n\n"
        assert check_written_lines(CHARACTERS, new, LEDGER) == []

    def test_a_new_line_that_does_not_parse_is_named_with_the_shape(self):
        [problem] = check_written_lines(CHARACTERS, CHARACTERS + "CH3 · Name three\n", LEDGER)
        assert problem.startswith("line 'CH3 · Name three' does not parse as <id> · name · aliases")

    def test_a_line_led_by_no_id_and_a_padded_id_are_named(self):
        problems = check_written_lines(CHARACTERS, CHARACTERS + "Name three\nCH03 · x\n", LEDGER)
        assert problems[0].startswith("line 'Name three' is led by no CH id; write it as <id> · name")
        assert problems[1] == "line 'CH03 · x': the id CH03 carries a leading zero; write CH3"

    def test_a_line_that_was_there_before_is_not_judged(self):
        assert check_written_lines(WITH_BROKEN, WITH_BROKEN + character(3, "Name three") + "\n", LEDGER) == []

    def test_a_new_file_is_judged_whole(self):
        assert len(check_written_lines("", WITH_BROKEN, LEDGER)) == 1

    def test_a_new_line_whose_id_leads_another_line_is_refused_with_the_next_free_id(self):
        [problem] = check_written_lines(CHARACTERS, CHARACTERS + character(2, "Name two again") + "\n", LEDGER)
        assert problem == (f"line {character(2, 'Name two again')!r}: CH2 already leads another line; a new record "
                           "takes the next free id, CH3, and a change to CH2 edits its line in place")

    def test_a_padded_id_whose_canonical_id_is_taken_is_steered_to_the_next_free_id(self):
        padded = character(2, "Name two again").replace("CH2", "CH02", 1)
        [problem] = check_written_lines(CHARACTERS, CHARACTERS + padded + "\n", LEDGER)
        assert problem == f"line {padded!r}: the id CH02 carries a leading zero; CH2 already leads another line; write CH3"

    def test_rewriting_a_record_in_place_is_not_a_duplicate(self):
        new = CHARACTERS.replace(character(2, "Name two"), character(2, "Name two", "Alias two"))
        assert check_written_lines(CHARACTERS, new, LEDGER) == []

    def test_the_shape_names_a_merged_status_as_it_is_written(self):
        [problem] = check_written_lines(CHARACTERS, CHARACTERS + "CH3 · Name three\n", LEDGER)
        assert "status:active|inactive|merged→<id>" in problem


    def test_reads_are_tolerant_of_a_line_written_before_the_registry_grew_but_a_new_short_line_is_refused(self):
        from src.adapters.filesystem_project_template_loader import load_project_packages
        from src.composition.project_setup import PROJECT_PACKAGES_ROOT
        from src.domain.project_registry import read_registry
        from src.domain.project_template import ProjectType, RegistryRole
        template = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
        words = template.ledgers_with_role(RegistryRole.WORDS)[0]
        short = "W1 · phrase one · meaning one · say · - · 2026-03-01 · 0 · 2026-03-01 · - · 0 · - · - · -"
        [record] = read_registry(short, words)                         # without the later fields: read, each empty
        assert record.fields is not None
        assert [record.fields[f] for f in ("block", "origin", "corrected", "said_in_call")] == ["", "", "", ""]
        assert check_written_lines(short, short + "\n", words) == []   # a line there before is not judged
        [problem] = check_written_lines("", short + "\n", words)       # the same line new in a write is refused
        assert problem.startswith(f"line {short!r} does not parse as <id> · word")
        [problem] = check_written_lines("", short + " · - · lesson\n", words)        # so is one without the hold's two days
        assert problem.startswith(f"line {short + ' · - · lesson'!r} does not parse as <id> · word")
        assert check_written_lines("", short + " · - · lesson · - · -\n", words) == []


class TestTheFieldSeparator:
    def test_a_dot_inside_a_record_value_is_kept(self):
        fields: Dict[str, Any] = {"op": "update", "id": "CH1", "fields": {"description": "the 3·4 plan, a ·draft"}}
        result = _apply([fields], _characters(CHARACTERS, CHARACTERS))
        assert not result.violations, result.violations
        [line] = [line for line in result.texts["characters.md"].split("\n") if line.startswith("CH1 ")]
        assert " · the 3·4 plan, a ·draft · " in line

    @pytest.mark.parametrize("value", ["a · b", "trailing ·", "·leading"])
    def test_the_separator_or_a_dot_at_a_values_edge_is_refused(self, value):
        with pytest.raises(ValueError) as caught:
            parse_record_edits([{"op": "update", "id": "CH1", "fields": {"description": value}}])
        assert "holds the field separator ' · ' (or begins or ends with '·')" in str(caught.value)
