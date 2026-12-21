"""A project's template composed from the shared core, one type pack and its modules (PROJECT_CHANNELS_RFC §5.7):
the core's order, where a pack and the modules go, the prefixes a catalogue takes, and every refusal with its reason."""
import copy
from typing import Any, Dict

import pytest

from src.domain.project_composition import (
    CORE_LOG_TAGS,
    NEXT_STEP_MAX_LINES,
    ModuleAttachment,
    ModuleParameter,
    TypePack,
    compose_template,
    ledger_mapping,
    parse_module_spec,
    parse_type_pack,
    section_mapping,
)
from src.domain.project_template import (
    CodeView,
    FieldKind,
    FieldSpec,
    ProjectType,
    RegistryRole,
    SectionClass,
    TemplateError,
    parse_project_template,
)
from tests.unit.domain.project_type_fixtures import (
    AREA,
    AREA_TEMPLATE,
    CASE,
    CASE_TEMPLATE,
    CATALOGUE,
    GOAL,
    GOAL_TEMPLATE,
    LEARNING,
    WORK,
    WORK_TEMPLATE,
    compose,
)

_CORE_TAIL = ("Decisions in force", "Open questions", "Next step")


@pytest.mark.parametrize("template, pack, after_due", [
    (GOAL_TEMPLATE, ("Milestones", "Progress", "Risks", "Waiting for", "Parked", "Lessons", "Notes", "Agenda"),
     ("Recurring mistakes",)),
    (AREA_TEMPLATE, ("Topics", "Recurring checks", "Ideas", "Spawned goals", "Agenda"), ()),
    (CASE_TEMPLATE, ("Current status", "Deadlines", "Issues", "Waiting for", "Missing documents", "Gaps"), ()),
])
def test_the_core_wraps_the_pack_and_the_modules_sections_go_before_handoff(template, pack, after_due):
    brief = "Standard" if template.project_type is ProjectType.AREA else "Brief"
    assert template.headings() == ("Passport", brief, "Focus", "Due", *pack, *_CORE_TAIL, *after_due, "Handoff")
    passport, _, focus, due = template.sections[:4]
    assert (passport.view, due.view) == (CodeView.PASSPORT, CodeView.DUE)
    assert template.sections[1].section_class is SectionClass.OWNER_ONLY and focus.view is None
    decisions = template.section_with_prefix("D")
    questions = template.section_with_prefix("OQ")
    assert decisions is not None and questions is not None
    assert template.sections[-1].heading == "Handoff" and template.sections[-1].section_class is SectionClass.REGENERATED


def test_a_work_has_no_due_unless_learning_brings_it():
    assert "Due" not in WORK_TEMPLATE.headings()
    with_learning = compose(WORK, ("learning", {}))
    assert with_learning.headings()[:4] == ("Passport", "Brief", "Focus", "Due")


def test_the_composed_template_carries_type_status_tags_settings_and_registries():
    template = GOAL_TEMPLATE
    assert template.name == "demo-project" and template.project_type is ProjectType.GOAL
    assert template.status_values == ("active", "paused", "reached", "dropped")
    assert template.log_tags == (*CORE_LOG_TAGS, "progress", "milestone", "risk", "waiting", "lesson")
    assert template.settings == {"review_window_days": 2, "leech_lapses": 4}
    assert [(r.path, r.id_prefix, r.role) for r in template.ledgers] == [
        ("characters.md", "CH", RegistryRole.CATALOGUE), ("review.md", "Q", RegistryRole.REVIEW),
        ("mistakes.md", "M", RegistryRole.MISTAKES)]
    characters = template.ledgers[0]
    assert [f.name for f in characters.fields] == ["name", "aliases", "role", "description", "status", "first_seen",
                                                   "last_updated", "provenance"]
    assert CASE_TEMPLATE.ledgers[0].append_only and AREA_TEMPLATE.notes_folder == "topics"


@pytest.mark.parametrize("pack, params, path, prefix", [
    (WORK, {"kind": "characters"}, "characters.md", "CH"),   # the pack's fixed prefix
    (AREA, {"kind": "sources"}, "sources.md", "SR"),
    (CASE, {"kind": "parties"}, "parties.md", "PA"),
    (GOAL, {"kind": "events"}, "events.md", "EV"),            # derived: its first two letters
    (GOAL, {"kind": "people", "prefix": "PPL"}, "people.md", "PPL"),  # given
])
def test_a_catalogue_takes_the_given_fixed_or_derived_prefix(pack, params, path, prefix):
    template = compose(pack, ("catalogue", params))
    ledger = template.ledgers_with_role(RegistryRole.CATALOGUE)[0]
    assert (ledger.path, ledger.id_prefix) == (path, prefix)


def test_several_catalogues_attach_under_their_own_prefixes_and_own_fields():
    template = compose(GOAL, ("catalogue", {"kind": "people", "fields": ("role", "contact")}),
                       ("catalogue", {"kind": "events", "fields": ("event_date:date",)}))
    people, events = template.ledgers_with_role(RegistryRole.CATALOGUE)
    assert [f.name for f in people.fields][2:4] == ["role", "contact"]
    assert events.field("event_date") == FieldSpec("event_date", FieldKind.DATE)


@pytest.mark.parametrize("pack, params, message", [
    (CASE, {"kind": "events"}, "ledgers[1].id_prefix: 'EV' is already the prefix of ledgers[0]"),  # the chronology
    (GOAL, {"kind": "risks", "prefix": "RK"}, "ledgers[0].id_prefix: 'RK' is already the prefix of state.sections"),
    (GOAL, {"kind": "decisions", "prefix": "OQ"}, "ledgers[0].id_prefix: 'OQ' is already the prefix of state.sections"),
])
def test_a_colliding_prefix_is_refused_with_the_reason(pack, params, message):
    with pytest.raises(TemplateError) as caught:
        compose(pack, ("catalogue", params))
    assert str(caught.value).startswith(message), str(caught.value)


@pytest.mark.parametrize("modules, message", [
    ([("catalogue", {})], "modules[0] (catalogue): parameter 'kind' is required"),
    ([("catalogue", {"kind": "people", "colour": "red"})], "modules[0] (catalogue): unknown parameter 'colour'"),
    ([("catalogue", {"kind": ("people",)})], "modules[0] (catalogue): parameter 'kind' must be one value"),
    ([("catalogue", {"kind": "people", "fields": "role"})], "modules[0] (catalogue): parameter 'fields' must be a list"),
    ([("catalogue", {"kind": "people", "fields": ("role", "")})], "modules[0] (catalogue): parameter 'fields' must hold one-line ASCII"),
    ([("catalogue", {"kind": "peoplé"})], "modules[0] (catalogue): parameter 'kind' must hold one-line ASCII"),
    ([("catalogue", {"kind": "people", "prefix": "P"})], "ledgers[0].id_prefix: a catalogue's prefix is at least"),
    ([("catalogue", {"kind": "people"}), ("catalogue", {"kind": "people", "prefix": "PE2"})],
     "ledgers[1].id_prefix:"),
    ([("catalogue", {"kind": "people"}), ("catalogue", {"kind": "people", "prefix": "PX"})],
     "ledgers[1].path: 'people.md' is listed twice"),
    ([("learning", {}), ("learning", {})], "state.sections[16].heading: 'Recurring mistakes' is already a section"),
])
def test_a_bad_attachment_is_refused_with_the_reason(modules, message):
    with pytest.raises(TemplateError) as caught:
        compose(GOAL, *modules)
    assert str(caught.value).startswith(message), str(caught.value)


def test_a_placeholder_without_a_value_and_conflicting_settings_are_refused():
    module = parse_module_spec({"name": "notes", "ledgers": [{"path": "{topic}.md", "id_prefix": "NT"}]})
    with pytest.raises(TemplateError, match=r"^modules\[0\] \(notes\)\.ledgers\[0\]\.path: \{topic\} has no value"):
        compose_template("demo", parse_type_pack(GOAL), [ModuleAttachment(module)])
    learning = parse_module_spec(LEARNING)
    other = parse_module_spec({"name": "drill", "settings": {"leech_lapses": 8}})
    with pytest.raises(TemplateError, match="^settings.leech_lapses: modules set it to 4 and 8"):
        compose_template("demo", parse_type_pack(GOAL), [ModuleAttachment(learning), ModuleAttachment(other)])


@pytest.mark.parametrize("ledger, message", [
    ({"path": "notes.md", "id_prefix": "{prefix}"}, "modules[0] (notes).ledgers[0].id_prefix: {prefix} has no value"),
    ({"path": "notes.md", "id_prefix": 5}, "ledgers[0].id_prefix: must be non-empty text"),
])
def test_a_prefix_without_a_kind_or_a_value_that_is_not_text_is_refused(ledger, message):
    module = parse_module_spec({"name": "notes", "ledgers": [ledger]})
    with pytest.raises(TemplateError) as caught:
        compose_template("demo", parse_type_pack(GOAL), [ModuleAttachment(module)])
    assert str(caught.value).startswith(message), str(caught.value)


def test_a_module_brings_its_own_tags_once_and_keeps_non_text_entries():
    module = parse_module_spec({"name": "drill", "log_tags": ["drill", "progress"], "ledgers": [
        {"path": "drills.md", "id_prefix": "DR", "fields": ["what", "{extra}"]}],
        "parameters": [{"name": "extra", "list": True}]})
    template = compose_template("demo", parse_type_pack(GOAL), [ModuleAttachment(module)])
    assert template.log_tags.count("progress") == 1 and template.log_tags[-1] == "drill"
    assert [f.name for f in template.ledgers[0].fields] == ["what"]  # an absent list parameter splices nothing


@pytest.mark.parametrize("template", [GOAL_TEMPLATE, AREA_TEMPLATE, CASE_TEMPLATE, WORK_TEMPLATE])
def test_the_cores_next_step_holds_a_now_list_of_three_lines_and_no_other_section_is_capped(template):
    capped = {s.heading: s.max_lines for s in template.sections if s.max_lines is not None}
    assert capped == {"Next step": NEXT_STEP_MAX_LINES} and NEXT_STEP_MAX_LINES == 3


def test_sections_and_ledgers_map_back_to_what_the_parser_reads():
    ledgers = [ledger_mapping(ledger) for ledger in GOAL_TEMPLATE.ledgers]
    for section in GOAL_TEMPLATE.sections:
        assert parse_project_template({
            "name": "x", "state": {"max_chars": 10, "sections": [section_mapping(section)]},
            "log": {"tags": ["retired"], "line_format": "- {date} [{tag}] {text}"},
            "ledgers": ledgers}).sections == (section,)
    for ledger in CASE_TEMPLATE.ledgers + GOAL_TEMPLATE.ledgers:
        assert ledger_mapping(ledger)["path"] == ledger.path
    assert ledger_mapping(parse_project_template({
        "name": "x", "state": {"max_chars": 10, "sections": [{"heading": "A", "class": "owner_only"}]},
        "log": {"tags": ["a"], "line_format": "- {date} [{tag}] {text}"},
        "ledgers": [{"path": "records.md", "id_prefix": "P"}]}).ledgers[0]) == {"path": "records.md", "id_prefix": "P"}


def test_packs_and_modules_parse_into_their_fields():
    goal = parse_type_pack(GOAL)
    assert isinstance(goal, TypePack) and goal.project_type is ProjectType.GOAL and goal.has_due
    assert goal.brief_heading == "Brief" and goal.catalogues == {"materials": "MA"} and goal.notes_folder == "notes"
    bare = parse_type_pack({k: v for k, v in GOAL.items() if k not in ("catalogues", "notes_folder", "start_modules")})
    assert bare.catalogues == {} and bare.notes_folder is None and bare.start_modules == ()
    work = parse_type_pack(WORK)
    assert not work.has_due and work.catalogues == {"characters": "CH", "places": "PL", "terms": "GL"}
    assert parse_type_pack(AREA).brief_heading == "Standard"
    catalogue = parse_module_spec(CATALOGUE)
    assert catalogue.parameters == (ModuleParameter("kind", required=True), ModuleParameter("fields", is_list=True),
                                    ModuleParameter("prefix"))
    assert parse_module_spec(LEARNING).brings_due


def _pack(**changes: Any) -> Dict[str, Any]:
    raw = copy.deepcopy(GOAL)
    raw.update(changes)
    return raw


@pytest.mark.parametrize("raw, message", [
    ("goal", "pack: must be a mapping"),
    ({k: v for k, v in GOAL.items() if k != "type"}, "pack.type: required"),
    (_pack(colour="red"), "pack.colour: unknown field"),
    (_pack(type="novel"), "pack.type: must be one of"),
    (_pack(max_chars=0), "pack.max_chars: must be a positive integer"),
    (_pack(max_chars=True), "pack.max_chars: must be a positive integer"),
    (_pack(status_values="active"), "pack.status_values: must be a list"),
    (_pack(status_values=[1]), "pack.status_values: must be a list of text values"),
    (_pack(sections=[{"heading": "X", "class": "rewritten"}]), "pack.sections[0].class: must be one of"),
    (_pack(ledgers=[{"path": "x.txt", "id_prefix": "XX"}]), "pack.ledgers[0].path:"),
    (_pack(catalogues=["people"]), "pack.catalogues: must be a mapping"),
    (_pack(catalogues={"People": "PE"}), "pack.catalogues: 'People' is not a kind"),
    (_pack(catalogues={"people": "P"}), "pack.catalogues.people: a catalogue's prefix is two or three"),
    (_pack(brief_heading=""), "pack.brief_heading: must be one line of ASCII"),
    (_pack(notes_folder="Topics"), "pack.notes_folder: must be lower-case"),
    (_pack(has_due="yes"), "pack.has_due: must be true or false"),
    (_pack(retired_catalogues={"sources": "S"}), "pack.retired_catalogues.sources: a catalogue's prefix is two"),
    (_pack(catalogues={"sources": "SR"}, retired_catalogues={"sources": "SR"}),
     "pack.retired_catalogues.sources: the kind is also suggested in pack.catalogues"),
    (_pack(start_modules={"name": "catalogue"}), "pack.start_modules: must be a list"),
    (_pack(start_modules=[{"params": {}}]), "pack.start_modules[0].name: required"),
    (_pack(start_modules=[{"name": "Catalogue"}]), "pack.start_modules[0].name: must be lower-case"),
    (_pack(start_modules=[{"name": "catalogue", "kind": "x"}]), "pack.start_modules[0].kind: unknown field"),
    (_pack(start_modules=[{"name": "catalogue", "params": {"fields": [1]}}]),
     "pack.start_modules[0].params.fields: must be text or a list of text values"),
])
def test_a_malformed_pack_is_refused_by_field(raw, message):
    with pytest.raises(TemplateError) as caught:
        parse_type_pack(raw)
    assert str(caught.value).startswith(message), str(caught.value)


@pytest.mark.parametrize("raw, message", [
    ([], "module: must be a mapping"),
    ({"name": "Notes"}, "module.name: must be lower-case"),
    ({"name": "notes", "kind": "x"}, "module.kind: unknown field"),
    ({"name": "notes", "parameters": [{"name": "Kind"}]}, "module.parameters[0].name: must be lower-case"),
    ({"name": "notes", "parameters": [{"name": "kind"}, {"name": "kind"}]}, "module.parameters[1].name: 'kind' is"),
    ({"name": "notes", "parameters": [{"name": "kind", "list": "no"}]}, "module.parameters[0].list: must be true"),
    ({"name": "notes", "parameters": [{"name": "kind", "default": "x"}]}, "module.parameters[0].default: unknown"),
    ({"name": "notes", "ledgers": ["x.md"]}, "module.ledgers[0]: must be a mapping"),
    ({"name": "notes", "settings": {"leech_lapses": "4"}}, "module.settings.leech_lapses: must be an integer"),
    ({"name": "notes", "sections": [{"heading": "X"}]}, "module.sections[0].class: required"),
    ({"name": "notes", "brings_due": 1}, "module.brings_due: must be true or false"),
])
def test_a_malformed_module_is_refused_by_field(raw, message):
    with pytest.raises(TemplateError) as caught:
        parse_module_spec(raw)
    assert str(caught.value).startswith(message), str(caught.value)


def test_a_module_setting_is_checked_against_the_template_at_composition():
    module = parse_module_spec({"name": "drill", "settings": {"leech_lapses": 0}})
    with pytest.raises(TemplateError, match="^settings.leech_lapses: must be an integer of at least 1"):
        compose_template("demo", parse_type_pack(GOAL), [ModuleAttachment(module)])


def test_a_retired_catalogue_kind_keeps_its_prefix_and_start_modules_parse_with_their_parameters():
    pack = parse_type_pack(_pack(catalogues={"materials": "MA"}, retired_catalogues={"sources": "SR"},
                                 start_modules=[{"name": "catalogue",
                                                 "params": {"kind": "materials", "fields": ["ref", "use"]}}]))
    assert pack.start_modules == (("catalogue", {"kind": "materials", "fields": ("ref", "use")}),)
    assert pack.fixed_prefix("sources") == "SR" and pack.fixed_prefix("materials") == "MA"
    assert pack.fixed_prefix("glossary") is None
    catalogue = parse_module_spec(CATALOGUE)
    template = compose_template("demo", pack, [ModuleAttachment(catalogue, {"kind": "sources"}),
                                               ModuleAttachment(catalogue, {"kind": "materials"})])
    assert [(ledger.path, ledger.id_prefix) for ledger in template.registries()] == [("sources.md", "SR"),
                                                                                     ("materials.md", "MA")]


# --- the closing statuses (the owner's close of a project) -----------------------------------------------------------

def test_a_pack_lists_the_statuses_a_close_records_after_its_live_one():
    pack = parse_type_pack({**copy.deepcopy(GOAL), "close_statuses": ["reached", "dropped"]})
    assert pack.close_statuses == ("reached", "dropped")
    without = {k: v for k, v in copy.deepcopy(GOAL).items() if k != "close_statuses"}
    assert parse_type_pack(without).close_statuses == ()      # a type without them is never closed


@pytest.mark.parametrize("close", [["finished"], ["active"], "reached"],
                         ids=["not-a-status", "the-live-status", "not-a-list"])
def test_a_closing_status_outside_the_types_own_words_after_the_first_is_refused(close):
    with pytest.raises(TemplateError, match="pack.close_statuses"):
        parse_type_pack({**copy.deepcopy(GOAL), "close_statuses": close})


# --- the child template and extra log tags (SP3) -----------------------------------------------------------------------

def test_the_child_template_of_a_goal_has_no_whole_project_sections_and_a_smaller_cap():
    from src.domain.project_composition import compose_child_template, parse_type_pack
    from src.domain.subproject import SUBPROJECT_STATE_MAX_CHARS
    pack = parse_type_pack(GOAL)
    child = compose_child_template("garden-shed", pack)
    assert child.headings() == ("Passport", "Brief", "Focus", "Due", "Milestones", "Progress", "Risks", "Waiting for",
                                "Parked", "Lessons", "Notes", "Agenda", "Next step")
    assert not {"Decisions in force", "Open questions", "Handoff"} & set(child.headings())
    assert child.state_max_chars == SUBPROJECT_STATE_MAX_CHARS == 6000
    assert child.ledgers == () and child.notes_folder == "notes" and child.close_statuses == ("reached", "dropped")
    assert child.status_values == ("active", "paused", "reached", "dropped")
    assert child.log_tags == (*CORE_LOG_TAGS, "progress", "milestone", "risk", "waiting", "lesson")
    assert next(s for s in child.sections if s.heading == "Next step").max_lines == NEXT_STEP_MAX_LINES


def test_a_child_template_of_a_pack_without_due_has_no_due_section():
    from src.domain.project_composition import compose_child_template, parse_type_pack
    assert "Due" not in compose_child_template("a-work", parse_type_pack(WORK)).headings()


def test_extra_log_tags_reach_the_parents_tags_once_each():
    from src.domain.project_composition import parse_type_pack
    pack = parse_type_pack(AREA)
    template = compose_template("oak-street", pack, extra_log_tags=("milestone", "note", "milestone"))
    assert template.log_tags == (*CORE_LOG_TAGS, "note", "check", "idea", "spawn", "milestone")
    assert compose_template("oak-street", pack).log_tags == (*CORE_LOG_TAGS, "note", "check", "idea", "spawn")


# --- the Learning type (owner decisions R7: its own tool, never the Learning module) ----------------------------------

def _shipped():
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    return load_project_packages(PROJECT_PACKAGES_ROOT)


def test_the_learning_module_is_refused_on_a_learning_project_and_still_attaches_to_a_goal():
    packages = _shipped()
    with pytest.raises(TemplateError, match="the learning module is never attached to a learning project"):
        packages.compose("vokabeln", ProjectType.LEARNING, [("learning", {})])
    with pytest.raises(TemplateError, match="never attached"):
        packages.compose("vokabeln", ProjectType.LEARNING, [("catalogue", {"kind": "materials"}), ("learning", {})])
    goal = packages.compose("garden-plan", ProjectType.GOAL, [("learning", {})])
    assert {r.role for r in goal.registries()} >= {RegistryRole.REVIEW, RegistryRole.MISTAKES}


def test_a_learning_project_holds_its_words_topics_journal_profile_and_targets_and_no_due():
    template = _shipped().compose("vokabeln", ProjectType.LEARNING, [])
    assert [(r.path, r.role) for r in template.registries()] == [
        ("words.md", RegistryRole.WORDS), ("topics.md", RegistryRole.BLOCKS), ("journal.md", RegistryRole.JOURNAL),
        ("profile.md", RegistryRole.PROFILE), ("targets.md", RegistryRole.TARGETS)]
    words, topics, journal, _, _ = template.registries()
    # code owns the clock and the measures' effect (parked_until, dropped); the model sets only `measure` itself;
    # a word's origin (lesson or call) is code's too, set from the run that adds it
    assert words.code_fields == ("added", "step", "due", "recheck", "lapses", "history", "parked_until", "dropped",
                                 "origin") \
        and not words.append_only
    # a block's status is computed from the words, never stored: the model writes topic, name and plan only
    assert topics.code_fields == () and not topics.append_only
    assert journal.code_fields == ("date",) and journal.append_only
    assert "Due" not in template.headings()


# --- the stage table (alek-ops designs/learning_state_layer.md §2.1: what each Learning stage corrects) ----------------

_STAGES = {"learning-words": "A1", "learning-sentences": "A2", "learning-grammar": "B1", "learning-independent": "B2"}


def _learning_pack(**changes: Any) -> Dict[str, Any]:
    raw: Dict[str, Any] = {"type": "learning", "max_chars": 12000, "has_due": False,
                           "status_values": ["active", "paused", "stopped"], "stage_corrects": dict(_STAGES)}
    raw.update(changes)
    return {k: v for k, v in raw.items() if v is not None}


def test_a_learning_pack_maps_every_mode_to_the_level_it_corrects_and_other_types_carry_none():
    assert dict(parse_type_pack(_learning_pack()).stage_corrects) == _STAGES
    assert dict(parse_type_pack(GOAL).stage_corrects) == {}


@pytest.mark.parametrize("raw, message", [
    (_learning_pack(stage_corrects=None), "pack.stage_corrects: required for a learning pack"),
    (_learning_pack(stage_corrects={k: v for k, v in _STAGES.items() if k != "learning-grammar"}),
     "pack.stage_corrects: every mode of the type needs its level; missing: ['learning-grammar']"),
    (_learning_pack(stage_corrects={**_STAGES, "goal-engineer": "A1"}),
     "pack.stage_corrects.goal-engineer: not a mode of the learning type"),
    (_learning_pack(stage_corrects={**_STAGES, "learning-words": "A1-A2"}),
     "pack.stage_corrects.learning-words: must be one level, A1 to C2"),
    (_learning_pack(stage_corrects={**_STAGES, "learning-words": 1}),
     "pack.stage_corrects.learning-words: must be one level, A1 to C2"),
    (_learning_pack(stage_corrects=["A1"]), "pack.stage_corrects: must be a mapping"),
    (_pack(stage_corrects={"goal-engineer": "A1"}), "pack.stage_corrects: only a learning pack carries it"),
], ids=["missing", "a-mode-missing", "another-types-mode", "a-range", "not-text", "not-a-mapping", "on-a-goal"])
def test_a_stage_table_that_is_missing_incomplete_or_malformed_is_refused(raw, message):
    with pytest.raises(TemplateError) as caught:
        parse_type_pack(raw)
    assert str(caught.value).startswith(message), str(caught.value)


# --- the coaching flags (COACHING_PLATFORM_RFC §5.7) ------------------------------------------------------------------

def test_a_coaching_pack_carries_its_flags_and_any_other_pack_carries_none():
    coaching = parse_type_pack(_pack(coaching=True, mode_owner="coaching"))
    assert coaching.coaching and coaching.mode_owner == "coaching"
    plain = parse_type_pack(GOAL)
    assert not plain.coaching and plain.mode_owner is None
    assert parse_type_pack(_pack(coaching=True)).mode_owner is None


@pytest.mark.parametrize("raw, message", [
    (_pack(coaching="yes"), "pack.coaching: must be true or false"),
    (_pack(mode_owner="coaching"), "pack.mode_owner: only 'coaching', on a pack that says coaching: true"),
    (_pack(coaching=True, mode_owner="kernel"), "pack.mode_owner: only 'coaching'"),
])
def test_a_malformed_coaching_flag_is_refused_by_field(raw, message):
    with pytest.raises(TemplateError) as caught:
        parse_type_pack(raw)
    assert str(caught.value).startswith(message), str(caught.value)


def test_a_coaching_type_is_never_a_subprojects_type():
    from src.domain.project_composition import compose_child_template
    with pytest.raises(TemplateError, match="a goal project is a coaching programme, never a subproject"):
        compose_child_template("garden-plan-s1", parse_type_pack(_pack(coaching=True)))
    # The project itself still composes: only the child is refused.
    assert compose_template("garden-plan", parse_type_pack(_pack(coaching=True))).project_type is ProjectType.GOAL


def test_a_tool_only_registry_keeps_its_writer_through_composition():
    tool_only = {"path": "records.md", "id_prefix": "RE", "fields": ["name"], "writer": "tool"}
    pack = parse_type_pack(_pack(ledgers=[tool_only]))
    assert ledger_mapping(pack.ledgers[0]) == tool_only
    module = parse_module_spec({"name": "tally", "ledgers": [{**tool_only, "path": "tally.md", "id_prefix": "TL"}]})
    template = compose_template("garden-plan", pack, [ModuleAttachment(module)])
    assert [(ledger.path, ledger.tool_written) for ledger in template.ledgers] == [("records.md", True),
                                                                                  ("tally.md", True)]
