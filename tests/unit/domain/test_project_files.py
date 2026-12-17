"""The files a project starts with and a module adds (`src/domain/project_files.py`), and the project block's
procedure (`ProjectPackages.skill_text`), over the shipped packages and synthetic ones."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project import AttachedModule
from src.domain.project_composition import ModuleSpec
from src.domain.project_files import (
    CODE_VIEW_PLACEHOLDER,
    REGENERATED_PLACEHOLDER,
    creation_files,
    creation_modules,
    insert_module_sections,
    module_skeleton_files,
)
from src.domain.project_packages import ModulePackage, ProjectPackages
from src.domain.project_template import CodeView, ProjectType, SectionClass, StateSection, TemplateError

SHIPPED = load_project_packages(PROJECT_PACKAGES_ROOT)
CATALOGUE = SHIPPED.modules["catalogue"]


def _template(project_type="goal", **catalogue):
    return SHIPPED.compose("demo-project", project_type, [("catalogue", catalogue)])


@pytest.mark.parametrize("params, project_type, heading", [
    ({"kind": "people", "fields": ["role"]}, "goal",
     "# PE<n> · name · aliases · role · description · status · first_seen · last_updated · provenance"),
    ({"kind": "people", "fields": ["role", "due:date"]}, "goal",
     "# PE<n> · name · aliases · role · due · description · status · first_seen · last_updated · provenance"),
    ({"kind": "people"}, "goal",
     "# PE<n> · name · aliases · description · status · first_seen · last_updated · provenance"),
    ({"kind": "people", "prefix": "PP"}, "goal",
     "# PP<n> · name · aliases · description · status · first_seen · last_updated · provenance"),
    ({"kind": "sources"}, "area",
     "# SR<n> · name · aliases · description · status · first_seen · last_updated · provenance"),
])
def test_a_catalogue_skeleton_takes_its_kind_prefix_and_fields(params, project_type, heading):
    composition = {k: tuple(v) if isinstance(v, list) else v for k, v in params.items()}
    files = module_skeleton_files(CATALOGUE, params, _template(project_type, **composition))
    assert files == {f"{params['kind']}.md": heading + "\n"}


def test_a_placeholder_left_unfilled_is_refused():
    package = replace(CATALOGUE, skeleton={"{kind}.md": "# {prefix}<n> · name · {colour}\n"})
    with pytest.raises(TemplateError, match=r"\{colour\}"):
        module_skeleton_files(package, {"kind": "people"}, _template(kind="people"))


def test_a_registry_the_template_does_not_hold_is_refused():
    with pytest.raises(TemplateError, match="no registry"):
        module_skeleton_files(CATALOGUE, {"kind": "sources"}, _template(kind="people"))


def test_a_kind_placeholder_without_a_kind_is_refused():
    with pytest.raises(TemplateError, match="kind"):
        module_skeleton_files(CATALOGUE, {}, _template(kind="people"))


STATE = "## Passport\nx\n\n## Next step\nNot set yet.\n\n## Handoff\nNothing in flight yet.\n"
VIEW = StateSection("Recurring mistakes", SectionClass.REGENERATED, view=CodeView.RECURRING_MISTAKES)
PLAIN = StateSection("Practice", SectionClass.REGENERATED)
ITEMS = StateSection("Drills", SectionClass.ITEMISED, id_prefix="DR", max_items=5)
OWNER = StateSection("Voice", SectionClass.OWNER_ONLY)


def test_sections_go_before_handoff_with_a_body_per_class():
    assert insert_module_sections(STATE, [VIEW, PLAIN, ITEMS, OWNER]) == (
        "## Passport\nx\n\n## Next step\nNot set yet.\n\n"
        f"## Recurring mistakes\n{CODE_VIEW_PLACEHOLDER}\n\n## Practice\n{REGENERATED_PLACEHOLDER}\n\n"
        "## Drills\n\n## Voice\n\n"
        "## Handoff\nNothing in flight yet.\n")


def test_without_a_handoff_the_sections_are_appended_after_a_blank_line():
    assert insert_module_sections("## Passport\nx\n", [ITEMS]) == "## Passport\nx\n\n## Drills\n"
    assert insert_module_sections("", [ITEMS]) == "## Drills\n"


def test_a_heading_already_present_is_skipped_and_no_change_returns_the_text():
    text = insert_module_sections(STATE, [VIEW])
    assert insert_module_sections(text, [VIEW]) == text


def test_a_malformed_handoff_heading_is_not_matched():
    state = "## Next step\nGo.\n\n### Handoff\nx\n"
    assert insert_module_sections(state, [ITEMS]) == state + "\n## Drills\n"


def test_creation_files_skip_the_owner_file_and_put_module_sections_in_the_snapshot():
    modules = [AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role"]}),
               AttachedModule(name="learning")]
    template = SHIPPED.compose("demo-project", "goal", [(m.name, m.composition_params()) for m in modules])
    files = creation_files(SHIPPED, "demo-project", "goal", modules, template)
    assert sorted(files) == ["projects/demo-project/log.md", "projects/demo-project/mistakes.md",
                             "projects/demo-project/people.md", "projects/demo-project/review.md",
                             "projects/demo-project/state.md"]
    state = files["projects/demo-project/state.md"]
    assert state.index("## Recurring mistakes") < state.index("## Handoff")
    assert f"## Recurring mistakes\n{CODE_VIEW_PLACEHOLDER}\n" in state


def test_a_state_that_fails_its_check_is_refused_with_the_first_violation():
    broken_type = replace(SHIPPED.types[ProjectType.GOAL],
                          skeleton={**SHIPPED.types[ProjectType.GOAL].skeleton, "state.md": "## Passport\n"})
    packages = ProjectPackages(types={**SHIPPED.types, ProjectType.GOAL: broken_type}, modules=SHIPPED.modules)
    with pytest.raises(TemplateError, match="is missing"):
        creation_files(packages, "demo-project", "goal", [], packages.compose("demo-project", "goal"))


def _packages(skill="Skill text.", agents=None) -> ProjectPackages:
    goal = replace(SHIPPED.types[ProjectType.GOAL], skill_text=skill)
    modules = {name: ModulePackage(ModuleSpec(name), agent_text=text) for name, text in (agents or {}).items()}
    return ProjectPackages(types={ProjectType.GOAL: goal}, modules=modules)


def test_skill_text_is_the_type_then_each_distinct_module_in_first_attach_order():
    packages = _packages(agents={"catalogue": "Catalogue rules.", "learning": "Learning rules.", "empty": "  "})
    assert packages.skill_text("goal", ["learning", "catalogue", "learning", "empty", "catalogue"]) == (
        "Skill text.\n\nLearning rules.\n\nCatalogue rules.")
    assert _packages(skill="").skill_text("goal") == ""


def test_skill_text_puts_the_common_text_after_the_type_and_before_the_modules():
    packages = replace(_packages(agents={"learning": "Learning rules."}), common_text="Common rules.")
    assert packages.skill_text("goal", ["learning"]) == "Skill text.\n\nCommon rules.\n\nLearning rules."
    assert packages.skill_text("goal") == "Skill text.\n\nCommon rules."
    assert replace(packages, common_text=" \n").skill_text("goal") == "Skill text."


def test_the_shipped_procedure_is_the_same_text_on_every_load():
    again = load_project_packages(PROJECT_PACKAGES_ROOT)
    for project_type in ("goal", "area"):
        modules = ["catalogue", "learning"]
        assert again.skill_text(project_type, modules) == SHIPPED.skill_text(project_type, modules)


@pytest.mark.parametrize("project_type, modules", [("work", []), ("goal", ["missing"])])
def test_skill_text_refuses_an_unknown_type_or_module(project_type, modules):
    with pytest.raises(TemplateError):
        _packages().skill_text(project_type, modules)


# --- a project created from a proposal starts with its Brief (design project_conversational_management.md) ----------

def test_with_brief_replaces_only_the_owner_only_section():
    from src.domain.project_files import with_brief
    template = SHIPPED.compose("demo-project", "area")
    files = creation_files(SHIPPED, "demo-project", "area", [], template)
    state = files["projects/demo-project/state.md"]
    new = with_brief(state, template, "Standard: the beds weeded weekly.")
    heading = SHIPPED.type_package("area").pack.brief_heading
    assert f"## {heading}\nStandard: the beds weeded weekly.\n\n" in new
    assert new.replace("Standard: the beds weeded weekly.", "") != state     # the old body is gone, the rest kept
    assert new.split(f"## {heading}")[0] == state.split(f"## {heading}")[0]


def test_with_brief_refuses_a_state_without_the_section():
    from src.domain.project_files import with_brief
    with pytest.raises(TemplateError, match="no owner-only section"):
        with_brief("## Focus\nx\n", _template(kind="people"), "Purpose: x")


MATERIALS = AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use"]})


@pytest.mark.parametrize("project_type", ["goal", "area"])
def test_a_new_goal_or_area_starts_with_its_materials_ahead_of_the_chosen_modules(project_type):
    learning = AttachedModule(name="learning")
    glossary = AttachedModule(name="catalogue", params={"kind": "glossary"})
    assert creation_modules(SHIPPED, project_type, []) == [MATERIALS]
    assert creation_modules(SHIPPED, project_type, [learning, glossary]) == [MATERIALS, learning, glossary]
    chosen = AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use", "owner"]})
    assert creation_modules(SHIPPED, project_type, [chosen]) == [chosen]     # the owner's own is never doubled


def test_the_materials_registry_is_among_the_creation_files_with_its_fields():
    modules = creation_modules(SHIPPED, "goal", [])
    template = SHIPPED.compose("demo-project", "goal", [(m.name, m.composition_params()) for m in modules])
    files = creation_files(SHIPPED, "demo-project", "goal", modules, template)
    assert files["projects/demo-project/materials.md"] == (
        "# MA<n> · name · aliases · ref · use · description · status · first_seen · last_updated · provenance\n")
    assert "Starting point: -" in files["projects/demo-project/state.md"]


def test_an_unknown_type_has_no_creation_modules():
    with pytest.raises(TemplateError):
        creation_modules(SHIPPED, "novel", [])


def test_registry_paths_are_the_types_own_then_each_modules_in_attach_order():
    from src.domain.project_template import LedgerFile
    goal = SHIPPED.types[ProjectType.GOAL]
    with_own = replace(goal, pack=replace(goal.pack, ledgers=(LedgerFile(path="timeline.md", id_prefix="TL"),)))
    packages = ProjectPackages(types={**SHIPPED.types, ProjectType.GOAL: with_own}, modules=SHIPPED.modules)
    own, per_module = packages.registry_paths("goal", [("catalogue", {"kind": "bugs"}), ("learning", {}),
                                                       ("catalogue", {"kind": "parts", "prefix": "PT"})])
    assert own == ("timeline.md",)
    assert per_module == (("bugs.md",), ("review.md", "mistakes.md"), ("parts.md",))
    assert SHIPPED.registry_paths("goal") == ((), ())
    with pytest.raises(TemplateError):
        SHIPPED.registry_paths("goal", [("no-such-module", {})])


def test_type_skill_text_drops_a_leading_frontmatter_block_and_the_blank_lines_after_it():
    text = "\ufeff---\nname: goal\ndescription: x\n---\n\n# Heading\n\nBody.\n"
    assert _packages(skill=text).type_skill_text("goal") == "# Heading\n\nBody.\n"


def test_type_skill_text_without_frontmatter_is_returned_unchanged():
    text = "# Heading\n\n---\nnot a block\n---\n"
    assert _packages(skill=text).type_skill_text("goal") == text
