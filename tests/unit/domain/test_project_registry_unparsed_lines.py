"""A registry line that does not parse (PROJECT_CHANNELS_RFC §5.7): refused when the agent writes it
(`check_written_lines`, the workspace tool's check), and when one is there already, left as it is by a fold that does
not touch it and reported to the owner once instead of failing the fold."""
from typing import Any, Dict

from src.domain.project_checks import FoldCheck
from src.domain.project_registry import RegistryInput, check_written_lines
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
        assert result.violations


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
