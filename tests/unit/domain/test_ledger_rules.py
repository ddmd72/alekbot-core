"""A ledger's rules (COACHING_PLATFORM_RFC §6.2 row 11): the host's `LedgerRules` protocol on `LedgerFile.rules`, read by
`_initial`, the row check and `code_fields` whoever calls, and Learning's words rules
(`domain/coaching_types/learning/ledger_rules.py`) that the shipped template's words ledger carries."""
from dataclasses import dataclass
from datetime import date
from typing import Mapping, Optional, Tuple

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.coaching_types.learning.ledger_rules import LEDGER_RULES, MAX_STEP, WORD_CODE_FIELDS, WordsRules
from src.domain.project_registry import RecordEdit, RecordOp, apply_record_edit, read_registry
from src.domain.project_template import (
    FieldKind,
    LedgerRules,
    ProjectType,
    RegistryRole,
    TemplateError,
    parse_ledger,
    parse_project_template,
)
from src.domain.coaching_types.learning.word_schedule import LAST_STEP, STEP_DAYS, clock_from_fields, new_word

DAY = date(2026, 3, 2)


@dataclass(frozen=True)
class ToyRules:
    """Invented rules: a `level` field code starts at "1", and a line whose level is "0" has a problem."""

    fields: Tuple[Tuple[str, FieldKind], ...] = (("item", FieldKind.TEXT), ("level", FieldKind.INT))
    code_fields: Tuple[str, ...] = ("level",)

    def initial(self, name: str, today: date) -> str:
        return "1" if name == "level" else ""

    def problem(self, fields: Mapping[str, str]) -> Optional[str]:
        return "level 0 is no level" if fields.get("level") == "0" else None


def _template(**ledger):
    return parse_project_template({
        "name": "demo", "state": {"max_chars": 100, "sections": [{"heading": "Focus", "class": "regenerated"}]},
        "log": {"tags": ["note"], "line_format": "- {date} [{tag}] {text}"},
        "ledgers": [{"path": "items.md", "id_prefix": "IT", "fields": ["item!", "level:int"], **ledger}]})


def test_learnings_words_rules_follow_the_protocol_and_start_a_word_as_the_clock_does():
    rules = LEDGER_RULES["words"]
    assert isinstance(rules, WordsRules) and isinstance(rules, LedgerRules)
    assert rules.code_fields == WORD_CODE_FIELDS
    # the values a new line's code fields get are the clock of a word just added
    assert clock_from_fields({name: rules.initial(name, DAY) for name in rules.code_fields}) == new_word(DAY)
    # the step bound the line check holds is the schedule's last step
    assert MAX_STEP == LAST_STEP == len(STEP_DAYS)


def test_the_shipped_words_ledger_carries_learnings_rules_and_is_written_by_the_tool_only():
    template = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
    words = template.ledgers_with_role(RegistryRole.WORDS)[0]
    assert words.rules is LEDGER_RULES["words"] and words.code_fields == WORD_CODE_FIELDS
    assert words.tool_written
    assert [ledger.path for ledger in template.ledgers if ledger.role is not None] == ["words.md", "topics.md"]


def test_a_ledger_with_rules_takes_its_new_values_code_fields_and_row_check_from_them():
    [ledger] = _template(rules=ToyRules()).ledgers
    assert ledger.code_fields == ("level",)
    text, violations = apply_record_edit("", ledger, RecordEdit(RecordOp.ADD, "IT1", {"item": "Item one"}), DAY)
    assert not violations and text.strip() == "IT1 · Item one · 1"
    # a line the rules find a problem in does not read, for every reader of the file
    [record] = read_registry("IT1 · Item one · 0\n", ledger)
    assert record.fields is None
    [record] = read_registry("IT1 · Item one · 2\n", ledger)
    assert record.fields == {"item": "Item one", "level": "2"}


def test_a_ledger_without_rules_keeps_the_generic_defaults():
    [ledger] = _template().ledgers
    assert ledger.rules is None and ledger.code_fields == ()
    [record] = read_registry("IT1 · Item one · 0\n", ledger)
    assert record.fields == {"item": "Item one", "level": "0"}


@pytest.mark.parametrize("rules, message", [
    ("words", "a name only the template loader resolves"),
    (object(), "does not follow LedgerRules"),
    (ToyRules(fields=(("item", "text"),)), r"\(name, FieldKind\) pairs"),
    (ToyRules(code_fields=("level", 3)), "code_fields are field names"),
    (ToyRules(fields=(("level", FieldKind.DATE),)), "its rules need 'level' of kind date"),
    (ToyRules(fields=(("missing", FieldKind.TEXT),)), "its rules need 'missing' of kind text"),
])
def test_rules_the_parser_cannot_trust_are_refused_naming_the_ledger(rules, message):
    with pytest.raises(TemplateError, match=message) as refused:
        _template(rules=rules)
    assert "ledgers[0]" in str(refused.value)


def test_rules_on_a_ledger_with_no_fields_are_refused():
    with pytest.raises(TemplateError, match="only a registry with fields has lines its rules read"):
        parse_ledger({"path": "items.md", "id_prefix": "IT", "rules": ToyRules()}, "ledgers[0]")


def test_the_shipped_blocks_ledger_is_written_by_its_tool_only():
    template = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
    [blocks] = [ledger for ledger in template.ledgers if ledger.path == "topics.md"]
    assert blocks.tool_written and blocks.rules is None
