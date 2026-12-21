"""The parsed `template.yaml` of a project template (PROJECT_CHANNELS_RFC §5.7): what a valid mapping becomes, and that
every malformed field is refused with an error that names it."""
import copy
from datetime import date
from typing import Any, Callable, Dict

import pytest

from src.domain.project_template import (
    CodeView,
    FieldKind,
    FieldSpec,
    LedgerFile,
    ProjectType,
    RegistryRole,
    SectionClass,
    StateSection,
    TemplateError,
    cadence_parts,
    canonical_id,
    is_canonical_id,
    join_fields,
    merged_target,
    parse_field_spec,
    parse_iso_date,
    parse_project_template,
    read_fields,
    split_fields,
)
from tests.unit.domain.project_type_fixtures import AREA_TEMPLATE, CASE_TEMPLATE, GOAL_TEMPLATE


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
    (_set("ledgers.0.path", "rules.md"), "ledgers[0].path:"),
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


# --- C1: typed templates, fields and registries ----------------------------------------------------------------------

def _typed() -> Dict[str, Any]:
    """A typed template in the B1 shape plus every C1 key: a Goal with milestones, a catalogue and Learning's files."""
    return {
        "name": "demo",
        "type": "goal",
        "status_values": ["active", "paused"],
        "settings": {"review_window_days": 2, "leech_lapses": 4},
        "state": {"max_chars": 10000, "sections": [
            {"heading": "Passport", "class": "regenerated", "view": "passport"},
            {"heading": "Due", "class": "regenerated", "view": "due"},
            {"heading": "Milestones", "class": "itemised", "id_prefix": "MS", "max_items": 9,
             "fields": ["milestone", "target:date", "status"]},
            {"heading": "Recurring mistakes", "class": "regenerated", "view": "recurring_mistakes"},
            {"heading": "Handoff", "class": "regenerated"},
        ]},
        "log": {"tags": ["progress", "retired"], "line_format": "- {date} [{tag}] {text}"},
        "ledgers": [
            {"path": "characters.md", "id_prefix": "CH", "role": "catalogue",
             "fields": ["name", "aliases", "status:active|inactive|merged"]},
            {"path": "review.md", "id_prefix": "Q", "role": "review",
             "fields": ["item", "box:int", "due:date", "last_reviewed:date", "last_result:pass|partial|fail",
                        "lapses:int"]},
            {"path": "mistakes.md", "id_prefix": "M", "role": "mistakes",
             "fields": ["what", "times_seen:int", "status:open|fixed"]},
            {"path": "notes.md", "id_prefix": "N", "fields": ["text", "every:cadence"]},
        ],
    }


def test_a_typed_template_parses_its_type_views_fields_and_registries():
    template = parse_project_template(_typed())

    assert template.project_type is ProjectType.GOAL
    assert template.status_values == ("active", "paused")
    assert template.settings == {"review_window_days": 2, "leech_lapses": 4}
    assert [s.view for s in template.sections] == [CodeView.PASSPORT, CodeView.DUE, None,
                                                   CodeView.RECURRING_MISTAKES, None]
    milestones = template.section_with_prefix("MS")
    assert milestones is not None and milestones.fields == (
        FieldSpec("milestone"), FieldSpec("target", FieldKind.DATE), FieldSpec("status"))
    assert template.section_with_prefix("ZZ") is None
    characters = template.ledger_for_id("CH12")
    assert characters is not None and characters.role is RegistryRole.CATALOGUE
    assert characters.statuses == ("active", "inactive", "merged")
    assert not characters.append_only and characters.code_fields == ()
    reviews = template.ledgers_with_role(RegistryRole.REVIEW)
    assert [r.path for r in reviews] == ["review.md"] and reviews[0].code_fields == ("box", "due", "lapses")
    assert reviews[0].statuses == ()
    assert template.ledger_for_id("P1") is None
    assert [r.path for r in template.registries()] == ["characters.md", "review.md", "mistakes.md", "notes.md"]


def test_a_field_spec_round_trips_through_its_text():
    specs = [parse_field_spec(text, "f") for text in ("name", "due:date", "box:int", "every:cadence", "s:a|b-c")]
    assert [s.spec_text() for s in specs] == ["name", "due:date", "box:int", "every:cadence", "s:a|b-c"]


@pytest.mark.parametrize("spec, value, accepted", [
    ("name", "", True), ("name", "any text", True),
    ("status:open|fixed", "", False), ("status:open|fixed", "open", True), ("status:open|fixed", "shut", False),
    ("day:date", "2026-11-02", True), ("day:date", "2026-11-31", False), ("day:date", "2026-11-02T10:00", False),
    ("day:date", "", True), ("n:int", "12", True), ("n:int", "-1", False), ("n:int", "١٢", False),
    ("every:cadence", "2w", True), ("every:cadence", "0d", False), ("every:cadence", "3y", False),
    ("status:active|merged", "merged→CH2", True), ("status:active|merged", "merged", False),
    ("status:active|merged", "merged→ch2", False), ("status:open|fixed", "merged→CH2", False),
])
def test_a_field_accepts_only_values_of_its_kind(spec, value, accepted):
    assert parse_field_spec(spec, "f").accepts(value) is accepted


def test_fields_split_join_and_read_by_name():
    assert split_fields("· a · - · c ") == ["a", "", "c"]
    assert split_fields("a · b") == ["a", "b"]
    assert split_fields("  ") == [] and split_fields("·") == []
    assert join_fields("CH3", ["Name one", "", "active"]) == "CH3 · Name one · - · active"
    specs = (FieldSpec("name"), FieldSpec("due", FieldKind.DATE))
    assert read_fields("· Name one · 2026-11-02", specs) == {"name": "Name one", "due": "2026-11-02"}
    assert read_fields("· Name one", specs) is None
    assert read_fields("· Name one · soon", specs) is None


@pytest.mark.parametrize("value, target", [("merged→CH2", "CH2"), ("merged", None), ("merged→", None),
                                           ("active→CH2", None), ("merged→CH2x", None)])
def test_a_merged_status_names_its_target(value, target):
    assert merged_target(value) == target


@pytest.mark.parametrize("text, parts", [("2d", (2, "d")), ("12w", (12, "w")), ("1m", (1, "m")), ("w", None)])
def test_a_cadence_has_a_count_and_a_unit(text, parts):
    assert cadence_parts(text) == parts


def test_a_date_is_iso_and_nothing_else():
    assert parse_iso_date("2026-11-02") == date(2026, 11, 2)
    assert parse_iso_date("20261102") is None and parse_iso_date("2026-02-30") is None


@pytest.mark.parametrize("mutate, field", [
    (_set("type", "novel"), "type: must be one of goal, work, area, case"),
    (_set("status_values", _DROP), "status_values: required with a type"),
    (_set("status_values", []), "status_values: must hold at least one value"),
    (_set("status_values", ["Active"]), "status_values[0]: must be lower-case"),
    (_set("status_values", ["active", "active"]), "status_values[1]: 'active' is listed twice"),
    (_set("notes_folder", "Topics"), "notes_folder:"),
    (_set("settings", []), "settings: must be a mapping"),
    (_set("settings.speed", 3), "settings.speed: unknown setting"),
    (_set("settings.leech_lapses", 0), "settings.leech_lapses: must be an integer of at least 1"),
    (_set("settings.review_window_days", True), "settings.review_window_days: must be an integer of at least 0"),
    (_set("state.sections.0.view", "weather"), "state.sections[0].view: must be one of"),
    (_set("state.sections.4.view", "passport"), "state.sections[4].view: 'passport' is already a section's view"),
    (_set("state.sections.2.view", "due"), "state.sections[2].view: only a regenerated section is a code view"),
    (_set("state.sections.4.fields", ["x"]), "state.sections[4].fields: only an itemised section has one"),
    (_set("state.sections.2.max_lines", 3), "state.sections[2].max_lines: only a regenerated section the fold writes"),
    (_set("state.sections.1.max_lines", 3), "state.sections[1].max_lines: only a regenerated section the fold writes"),
    (_set("state.sections.4.max_lines", 0), "state.sections[4].max_lines: must be a positive integer"),
    (_set("state.sections.2.fields", []), "state.sections[2].fields: must hold at least one field"),
    (_set("state.sections.2.fields", "milestone"), "state.sections[2].fields: must be a list"),
    (_set("state.sections.2.fields.0", "Milestone"), "state.sections[2].fields[0]: the field name must be"),
    (_set("state.sections.2.fields.1", "target:datetime"), "state.sections[2].fields[1]: the kind must be"),
    (_set("state.sections.2.fields.1", "target:a"), "state.sections[2].fields[1]: the kind must be"),
    (_set("state.sections.2.fields.1", "target:a|a"), "state.sections[2].fields[1]: the kind must be"),
    (_set("state.sections.2.fields.1", "target:A|b"), "state.sections[2].fields[1]: the kind must be"),
    (_set("state.sections.2.fields.1", "milestone"), "state.sections[2].fields[1]: 'milestone' is listed twice"),
    (_set("state.sections.2.fields.1", "target"), "type: goal needs field 'target:date' in section 'Milestones'"),
    (_set("state.sections.2.fields.2", "state"), "type: goal needs field 'status:text' in section 'Milestones'"),
    (_set("state.sections.2.id_prefix", "MT"), "type: goal needs an itemised section with prefix 'MS'"),
    (_set("ledgers.0.role", "people"), "ledgers[0].role: must be one of"),
    (_set("ledgers.0.fields", _DROP), "ledgers[0].fields: required with a role"),
    (_set("ledgers.0.id_prefix", "C"), "ledgers[0].id_prefix: a catalogue's prefix is at least two letters"),
    (_set("ledgers.0.fields.1", "alias"), "ledgers[0].fields: a catalogue registry needs 'aliases' of kind text"),
    (_set("ledgers.0.fields.2", "status:active|merged"), "ledgers[0].fields: 'status' of a catalogue registry "
     "needs the choices ['active', 'inactive', 'merged']"),
    (_set("ledgers.3.fields.0", "status"), "ledgers[3].fields: 'status' must be a choice of words"),
    (_set("ledgers.1.fields.1", "box"), "ledgers[1].fields: a review registry needs 'box' of kind int"),
    (_set("ledgers.1.colour", "red"), "ledgers[1].colour: unknown field"),
    (_set("ledgers.2", {"path": "notes.md", "id_prefix": "X"}), "ledgers[3].path: 'notes.md' is listed twice"),
    (_set("ledgers.1.role", "mistakes"), "ledgers[1].fields: a mistakes registry needs 'what'"),
    (_set("ledgers.2.role", "chronology"), "ledgers[2].fields: a chronology registry needs 'event_date'"),
])
def test_a_malformed_typed_field_is_refused_by_name(mutate, field):
    raw = copy.deepcopy(_typed())
    mutate(raw)
    with pytest.raises(TemplateError) as caught:
        parse_project_template(raw)
    assert str(caught.value).startswith(field), str(caught.value)


@pytest.mark.parametrize("project_type, message", [
    ("area", "type: area needs an itemised section with prefix 'T'"),
    ("case", "type: case needs an itemised section with prefix 'DL'"),
])
def test_a_type_needs_the_sections_its_code_reads(project_type, message):
    raw = _typed()
    raw["type"] = project_type
    with pytest.raises(TemplateError, match=f"^{message}"):
        parse_project_template(raw)


def test_an_area_needs_its_notes_folder_and_a_case_its_chronology():
    area = _typed()
    area["type"] = "area"
    area["state"]["sections"][2:2] = [
        {"heading": "Topics", "class": "itemised", "id_prefix": "T", "max_items": 9},
        {"heading": "Recurring checks", "class": "itemised", "id_prefix": "RC", "max_items": 9,
         "fields": ["what", "cadence:cadence", "last_done:date"]}]
    with pytest.raises(TemplateError, match="^type: area needs notes_folder"):
        parse_project_template(area)
    area["notes_folder"] = "topics"
    assert parse_project_template(area).notes_folder == "topics"
    case = _typed()
    case["type"] = "case"
    case["state"]["sections"][2] = {"heading": "Deadlines", "class": "itemised", "id_prefix": "DL", "max_items": 9,
                                    "fields": ["date:date", "what", "status"]}
    with pytest.raises(TemplateError, match="^type: case needs a chronology registry"):
        parse_project_template(case)


@pytest.mark.parametrize("view, roles", [("gaps", "chronology"), ("recurring_mistakes", "mistakes or review")])
def test_a_view_needs_the_registries_it_is_computed_from(view, roles):
    raw = _typed()
    raw["ledgers"] = raw["ledgers"][:1]
    raw["state"]["sections"][3]["view"] = view
    with pytest.raises(TemplateError, match=f"^state.sections\\[3\\].view: '{view}' needs a {roles} registry"):
        parse_project_template(raw)


def test_a_required_field_is_written_with_a_bang_and_refuses_an_empty_value():
    specs = [parse_field_spec(text, "f") for text in ("name!", "due:date!", "s:a|b!")]
    assert [s.required for s in specs] == [True, True, True]
    assert [s.spec_text() for s in specs] == ["name!", "due:date!", "s:a|b!"]
    assert not specs[1].accepts("") and specs[1].accepts("2026-11-02")
    assert parse_field_spec("note", "f").accepts("")


# Whether a field may be empty is the template's word only (`!`, beside the type's FOLD.md); a type adds none.
# The Area template marks its cadence required (owner, 2026-12-08), so the Area case is pinned on a raw template below.
@pytest.mark.parametrize("project_type, prefix, field_name", [("goal", "MS", "target"), ("case", "DL", "date")])
def test_a_type_never_makes_the_field_its_due_view_dates_items_by_required(project_type, prefix, field_name):
    template = {"goal": GOAL_TEMPLATE, "case": CASE_TEMPLATE}[project_type]
    section = template.section_with_prefix(prefix)
    assert section is not None and field_name in [f.name for f in section.fields]
    assert [f.name for f in section.fields if f.required] == []


def test_an_area_without_the_bang_leaves_its_cadence_optional():
    area = _typed()
    area["type"] = "area"
    area["notes_folder"] = "topics"
    area["state"]["sections"][2:2] = [
        {"heading": "Topics", "class": "itemised", "id_prefix": "T", "max_items": 9},
        {"heading": "Recurring checks", "class": "itemised", "id_prefix": "RC", "max_items": 9,
         "fields": ["what", "cadence:cadence", "last_done:date"]}]
    checks = parse_project_template(area).section_with_prefix("RC")
    assert checks is not None and [f.name for f in checks.fields if f.required] == []


def test_a_typed_template_keeps_every_bang_its_template_writes():
    raw = _typed()
    raw["state"]["sections"][2]["fields"] = ["milestone", "target:date!", "status"]
    milestones = parse_project_template(raw).section_with_prefix("MS")
    assert milestones is not None and [f.name for f in milestones.fields if f.required] == ["target"]
    checks = AREA_TEMPLATE.section_with_prefix("RC")
    assert checks is not None and [f.name for f in checks.fields if f.required] == ["cadence"]
    for template in (GOAL_TEMPLATE, AREA_TEMPLATE):
        agenda = template.section_with_prefix("AG")
        assert agenda is not None and [f.name for f in agenda.fields if f.required] == ["move", "trigger", "since"]


@pytest.mark.parametrize("text, canonical, is_canonical", [("D1", "D1", True), ("D01", "D1", False),
                                                           ("CH120", "CH120", True), ("MS007", "MS7", False),
                                                           ("D0", "D0", False), ("d1", "d1", False)])
def test_an_id_has_one_canonical_spelling(text, canonical, is_canonical):
    assert canonical_id(text) == canonical
    assert is_canonical_id(text) is is_canonical


def test_a_work_type_needs_no_particular_section():
    raw = _typed()
    raw["type"] = "work"
    assert parse_project_template(raw).project_type is ProjectType.WORK


_LEARNING_LEDGERS = [
    {"path": "words.md", "id_prefix": "W", "role": "words",
     "fields": ["word!", "added:date", "step:int", "due:date", "recheck:date", "lapses:int", "history"]},
    {"path": "journal.md", "id_prefix": "J", "role": "journal", "fields": ["date:date", "entry!"]},
    {"path": "profile.md", "id_prefix": "PR", "role": "profile",
     "fields": ["language!", "minutes_per_day:int", "window_start:time", "how_to_talk"]},
]


def test_a_learning_type_needs_one_registry_of_each_role_its_clock_and_tool_read():
    raw = _typed()
    raw["type"] = "learning"
    raw["state"]["sections"] = [s for s in raw["state"]["sections"] if s.get("view") != "recurring_mistakes"]
    raw["ledgers"] = copy.deepcopy(_LEARNING_LEDGERS)
    assert parse_project_template(raw).project_type is ProjectType.LEARNING
    for missing in ("words", "journal", "profile"):
        raw["ledgers"] = [entry for entry in copy.deepcopy(_LEARNING_LEDGERS) if entry["role"] != missing]
        with pytest.raises(TemplateError, match=f"^type: learning needs exactly one {missing} registry"):
            parse_project_template(raw)


@pytest.mark.parametrize("role, field_spec", [("words", "step:int"), ("words", "history"), ("profile", "window_start:time"),
                                              ("profile", "how_to_talk"), ("journal", "date:date")])
def test_a_learning_role_needs_the_fields_its_code_reads(role, field_spec):
    from src.domain.project_template import parse_ledger
    entry = copy.deepcopy(next(e for e in _LEARNING_LEDGERS if e["role"] == role))
    entry["fields"] = [f for f in entry["fields"] if f != field_spec]
    with pytest.raises(TemplateError, match=f"a {role} registry needs '{field_spec.split(':')[0]}'"):
        parse_ledger(entry, "ledgers[0]")


@pytest.mark.parametrize("value, accepted", [("07:30", True), ("00:00", True), ("23:59", True), ("24:00", False),
                                             ("7:30", False), ("07:60", False), ("0730", False), ("", True)])
def test_a_time_field_holds_hours_and_minutes(value, accepted):
    spec = parse_field_spec("window_start:time", "f")
    assert spec.kind is FieldKind.TIME and spec.spec_text() == "window_start:time"
    assert spec.accepts(value) is accepted


def test_the_shipped_learning_profile_keeps_the_modes_in_force():
    # The method's "active modes" (P18's return mode among them) are a profile field the model writes and code dates.
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    from src.domain.learner_record_texts import FIELD_MEANINGS
    from src.domain.project_template import ProjectType, RegistryRole
    template = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
    profile = template.ledgers_with_role(RegistryRole.PROFILE)[0]
    spec = profile.field("modes")
    assert spec is not None and spec.kind is FieldKind.TEXT and "modes" not in profile.code_fields
    assert "two weeks" in FIELD_MEANINGS["modes"] and "code dates" in FIELD_MEANINGS["modes"]


def test_a_registry_line_written_before_its_registry_grew_optional_fields_reads_them_as_empty():
    from src.domain.project_template import read_record_fields, record_values
    specs = (FieldSpec("name", required=True), FieldSpec("due", FieldKind.DATE), FieldSpec("plan", FieldKind.CHOICE,
                                                                                            ("open", "complete")))
    assert read_record_fields("· Name one", specs) == {"name": "Name one", "due": "", "plan": ""}
    assert record_values("· Name one · 2026-11-02", specs) == ["Name one", "2026-11-02", ""]
    assert read_record_fields("· Name one · soon", specs) is None                 # a value still checked
    assert read_record_fields("· Name one · - · open · more", specs) is None      # more values than fields
    assert read_record_fields("", specs) is None                                  # a required field never missing
    status = (FieldSpec("name"), FieldSpec("status", FieldKind.CHOICE, ("active", "inactive")))
    assert read_record_fields("· Name one", status) is None                       # nor a status
    assert read_fields("· Name one", specs) is None                               # the exact reader stays exact


def test_the_learning_type_declares_the_topic_blocks_registry():
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    template = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
    (blocks,) = template.ledgers_with_role(RegistryRole.BLOCKS)
    assert (blocks.path, blocks.id_prefix) == ("topics.md", "B")
    assert [s.spec_text() for s in blocks.fields] == ["topic!", "name!", "plan:open|complete|dropped"]
    (words,) = template.ledgers_with_role(RegistryRole.WORDS)
    assert [s.name for s in words.fields][-2:] == ["block", "origin"] and "origin" in words.code_fields


# --- a registry only a tool writes (`writer: tool`, COACHING_PLATFORM_RFC §5.7) ---------------------------------------

def test_a_registry_may_say_only_a_tool_writes_it():
    raw = _valid()
    raw["ledgers"] = [{"path": "records.md", "id_prefix": "P", "fields": ["name"], "writer": "tool"},
                      {"path": "review.md", "id_prefix": "Q", "fields": ["name"]}]
    tool_written, open_to_text = parse_project_template(raw).ledgers
    assert tool_written.writer == "tool" and tool_written.tool_written
    assert open_to_text.writer is None and not open_to_text.tool_written


@pytest.mark.parametrize("ledger, message", [
    ({"path": "records.md", "id_prefix": "P", "fields": ["name"], "writer": "model"}, "ledgers[0].writer: must be 'tool'"),
    ({"path": "records.md", "id_prefix": "P", "fields": ["name"], "writer": True}, "ledgers[0].writer: must be 'tool'"),
    ({"path": "records.md", "id_prefix": "P", "writer": "tool"}, "ledgers[0].writer: only a registry with fields"),
])
def test_a_writer_other_than_a_tool_or_on_a_registry_without_fields_is_refused(ledger, message):
    raw = _valid()
    raw["ledgers"] = [ledger]
    with pytest.raises(TemplateError) as caught:
        parse_project_template(raw)
    assert str(caught.value).startswith(message), str(caught.value)
