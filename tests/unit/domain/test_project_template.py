"""The parsed `template.yaml` of a project template (PROJECT_CHANNELS_RFC §5.7): what a valid mapping becomes, and that
every malformed field is refused with an error that names it."""
import copy
from datetime import date
from typing import Any, Callable, Dict

import pytest

from src.domain.project_template import (
    LedgerFile,
    SectionClass,
    StateSection,
    TemplateError,
    parse_project_template,
)


def _valid() -> Dict[str, Any]:
    return {
        "name": "demo",
        "state": {
            "max_chars": 10000,
            "sections": [
                {"heading": "Passport", "class": "owner_only"},
                {"heading": "Focus", "class": "regenerated"},
                {"heading": "Topic plan", "class": "itemised", "id_prefix": "T", "max_items": 30},
                {"heading": "Recurring mistakes", "class": "itemised", "id_prefix": "M", "max_items": 15},
                {"heading": "Handoff", "class": "regenerated"},
            ],
        },
        "log": {"tags": ["solved", "attempted", "retired"], "line_format": "- {date} [{tag}] {text}"},
        "ledgers": [{"path": "records.md", "id_prefix": "P"}, {"path": "review.md", "id_prefix": "Q"}],
    }


def test_a_valid_mapping_becomes_the_template():
    template = parse_project_template(_valid())

    assert template.name == "demo"
    assert template.state_max_chars == 10000
    assert template.headings() == ("Passport", "Focus", "Topic plan", "Recurring mistakes", "Handoff")
    assert template.sections[0] == StateSection("Passport", SectionClass.OWNER_ONLY)
    assert template.sections[2] == StateSection("Topic plan", SectionClass.ITEMISED, id_prefix="T", max_items=30)
    assert [s.heading for s in template.itemised_sections()] == ["Topic plan", "Recurring mistakes"]
    assert template.log_tags == ("solved", "attempted", "retired")
    assert template.ledgers == (LedgerFile("records.md", "P"), LedgerFile("review.md", "Q"))


def test_ledgers_are_optional():
    raw = _valid()
    del raw["ledgers"]
    assert parse_project_template(raw).ledgers == ()


def test_without_an_itemised_section_the_retired_tag_is_not_required():
    raw = _valid()
    raw["state"]["sections"] = [{"heading": "Focus", "class": "regenerated"}]
    raw["log"]["tags"] = ["solved"]
    assert parse_project_template(raw).log_tags == ("solved",)


def test_an_item_id_names_its_section_by_prefix():
    template = parse_project_template(_valid())
    section = template.section_for_item_id("M03")
    assert section is not None and section.heading == "Recurring mistakes"
    assert template.section_for_item_id("P017") is None  # a ledger prefix, not a section
    assert template.section_for_item_id("T") is None
    assert template.section_for_item_id("T07x") is None


def test_only_an_itemised_section_has_an_item_pattern():
    with pytest.raises(ValueError, match="not itemised"):
        StateSection("Focus", SectionClass.REGENERATED).item_id_pattern()


def test_the_log_line_format_renders_and_matches_its_own_lines():
    fmt = parse_project_template(_valid()).log_line_format
    line = fmt.render(date(2026, 11, 30), "solved", "P017 T07 two attempts")

    assert line == "- 2026-11-30 [solved] P017 T07 two attempts"
    assert fmt.match(line) == ("2026-11-30", "solved", "P017 T07 two attempts")


@pytest.mark.parametrize("line", [
    "2026-11-30 [solved] P017",          # no leading "- "
    "- 2026-11-30 solved P017",          # no brackets
    "- 26-11-30 [solved] P017",          # short year
    "- 2026-11-30 [solved] ",            # no text
    "- 2026-11-30 [solved]   ",          # blank text
    "- 2026-11-30 [solved] P017\nmore",  # two lines
])
def test_the_log_line_format_refuses_other_lines(line):
    assert parse_project_template(_valid()).log_line_format.match(line) is None


def test_a_format_with_the_text_first_still_matches():
    raw = _valid()
    raw["log"]["line_format"] = "{text} ({tag}, {date})"
    fmt = parse_project_template(raw).log_line_format
    assert fmt.match("entry one (solved, 2026-11-30)") == ("2026-11-30", "solved", "entry one")


def _set(path: str, value: Any) -> Callable[[Dict[str, Any]], None]:
    """A mutation setting `value` at a dotted path (`state.sections.2.max_items`); `value is _DROP` deletes it."""
    def mutate(raw: Dict[str, Any]) -> None:
        *parents, last = path.split(".")
        node: Any = raw
        for key in parents:
            node = node[int(key)] if isinstance(node, list) else node[key]
        if value is _DROP:
            del node[int(last) if isinstance(node, list) else last]
        elif isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value
    return mutate


_DROP = object()


@pytest.mark.parametrize("mutate, field", [
    (lambda raw: raw.clear() or raw.update({"x": 1}), "template.name: required"),
    (_set("extra", 1), "template.extra: unknown field"),
    (_set("name", "Demo Project"), "name:"),
    (_set("name", ""), "name:"),
    (_set("state", []), "state: must be a mapping"),
    (_set("state.max_chars", 0), "state.max_chars:"),
    (_set("state.max_chars", True), "state.max_chars:"),
    (_set("state.max_chars", "10000"), "state.max_chars:"),
    (_set("state.max_chars", _DROP), "state.max_chars: required"),
    (_set("state.sections", []), "state.sections:"),
    (_set("state.sections", {"heading": "Focus"}), "state.sections: must be a list"),
    (_set("state.sections.1", "Focus"), "state.sections[1]: must be a mapping"),
    (_set("state.sections.1.heading", "## Focus"), "state.sections[1].heading:"),
    (_set("state.sections.1.heading", "Passport"), "state.sections[1].heading: 'Passport' is already"),
    (_set("state.sections.1.heading", "Fokusé"), "state.sections[1].heading:"),
    (_set("state.sections.1.heading", "Focus\nmore"), "state.sections[1].heading:"),
    (_set("state.sections.1.heading", 5), "state.sections[1].heading:"),
    (_set("state.sections.1.class", "rewritten"), "state.sections[1].class:"),
    (_set("state.sections.1.class", ["regenerated"]), "state.sections[1].class:"),
    (_set("state.sections.1.colour", "red"), "state.sections[1].colour: unknown field"),
    (_set("state.sections.1.id_prefix", "F"), "state.sections[1].id_prefix: only an itemised"),
    (_set("state.sections.0.max_items", 3), "state.sections[0].max_items: only an itemised"),
    (_set("state.sections.2.id_prefix", _DROP), "state.sections[2].id_prefix: required"),
    (_set("state.sections.2.max_items", _DROP), "state.sections[2].max_items: required"),
    (_set("state.sections.2.max_items", -1), "state.sections[2].max_items:"),
    (_set("state.sections.2.id_prefix", "t"), "state.sections[2].id_prefix:"),
    (_set("state.sections.2.id_prefix", "TOPC"), "state.sections[2].id_prefix:"),
    (_set("state.sections.3.id_prefix", "T"), "state.sections[3].id_prefix: 'T' is already"),
    (_set("ledgers.0.id_prefix", "M"), "ledgers[0].id_prefix: 'M' is already"),
    (_set("log", "tags"), "log: must be a mapping"),
    (_set("log.tags", []), "log.tags:"),
    (_set("log.tags", "solved"), "log.tags: must be a list"),
    (_set("log.tags.0", "Solved"), "log.tags[0]:"),
    (_set("log.tags.1", "solved"), "log.tags[1]: 'solved' is listed twice"),
    (_set("log.tags.2", "noted"), "log.tags: must hold 'retired'"),
    (_set("log.line_format", "- {date} [{tag}]"), "log.line_format: must hold {text}"),
    (_set("log.line_format", "- {date} {date} [{tag}] {text}"), "log.line_format: must hold {date}"),
    (_set("log.line_format", "- {date} [{tag}] {text} {who}"), "log.line_format: only"),
    (_set("log.line_format", "- {date} [{tag}] {text} }"), "log.line_format: only"),
    (_set("log.line_format", _DROP), "log.line_format: required"),
    (_set("ledgers", {"path": "records.md"}), "ledgers: must be a list"),
    (_set("ledgers.0.path", "state.md"), "ledgers[0].path:"),
    (_set("ledgers.0.path", "../records.md"), "ledgers[0].path:"),
    (_set("ledgers.0.path", "records.txt"), "ledgers[0].path:"),
    (_set("ledgers.1.path", "records.md"), "ledgers[1].path: 'records.md' is listed twice"),
    (_set("ledgers.0.id_prefix", _DROP), "ledgers[0].id_prefix: required"),
])
def test_a_malformed_field_is_refused_by_name(mutate, field):
    raw = copy.deepcopy(_valid())
    mutate(raw)
    with pytest.raises(TemplateError) as caught:
        parse_project_template(raw)
    assert str(caught.value).startswith(field)


@pytest.mark.parametrize("line_format", ["{date}{tag} {text}", "- {date} [{tag}{text}]", "{text}{date} {tag}"])
def test_adjacent_placeholders_are_refused(line_format):
    raw = _valid()
    raw["log"]["line_format"] = line_format
    with pytest.raises(TemplateError, match="^log.line_format: two placeholders need at least one character"):
        parse_project_template(raw)


def test_a_non_mapping_is_refused():
    with pytest.raises(TemplateError, match="^template: must be a mapping"):
        parse_project_template(["name", "demo"])
