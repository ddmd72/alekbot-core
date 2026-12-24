"""The loaded packages' coaching rules (`src/domain/project_packages.py`, COACHING_PLATFORM_RFC §5.7): which types are
coaching types, why one is refused at creation and at reopen until its programme is registered, and why a type whose
programme keeps the mode refuses a mode change. Over the shipped packages with one synthetic coaching type."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_packages import ProjectPackages
from src.domain.project_template import ProjectType

SHIPPED = load_project_packages(PROJECT_PACKAGES_ROOT)


def _with_coaching_area(*, mode_owner=None, registered=frozenset()) -> ProjectPackages:
    """The shipped packages with the area pack marked a coaching type (no shipped template sets the flag yet)."""
    area = SHIPPED.types[ProjectType.AREA]
    coaching_area = replace(area, pack=replace(area.pack, coaching=True, mode_owner=mode_owner))
    return replace(SHIPPED, types={**SHIPPED.types, ProjectType.AREA: coaching_area},
                   registered_coaching_types=registered)


def test_an_unregistered_coaching_type_is_refused_and_a_registered_one_is_not():
    packages = _with_coaching_area()
    assert packages.coaching_types() == SHIPPED.coaching_types() | {"area"}
    reason = packages.coaching_refusal("area")
    assert reason is not None and "area is a coaching type whose programme is not registered" in reason
    assert packages.coaching_refusal(ProjectType.GOAL) is None
    assert _with_coaching_area(registered=frozenset({ProjectType.AREA})).coaching_refusal("area") is None


@pytest.mark.parametrize("project_type", ["novel", ""])
def test_an_unknown_type_gets_no_coaching_or_mode_refusal_here(project_type):
    packages = _with_coaching_area(mode_owner="coaching")
    assert packages.coaching_refusal(project_type) is None and packages.mode_refusal(project_type) is None


def test_a_type_whose_programme_keeps_the_mode_refuses_a_mode_change():
    reason = _with_coaching_area(mode_owner="coaching").mode_refusal("area")
    assert reason is not None and "kept by its coaching programme" in reason
    assert _with_coaching_area().mode_refusal("area") is None


def test_the_shipped_learning_type_is_a_registered_coaching_type_and_is_refused_where_it_is_not_registered():
    # COACHING_PLATFORM_RFC §6.3 P18: Learning's template says `coaching: true` and composition registers its programme.
    # Where it does not (the way back, §8.2), a create and a reopen are refused with the reason.
    from src.composition.project_setup import REGISTERED_COACHING_TYPES
    assert SHIPPED.coaching_types() == REGISTERED_COACHING_TYPES == frozenset({ProjectType.LEARNING})
    live = replace(SHIPPED, registered_coaching_types=REGISTERED_COACHING_TYPES)
    assert live.coaching_refusal(ProjectType.LEARNING) is None
    built = replace(SHIPPED, registered_coaching_types=frozenset())
    reason = built.coaching_refusal(ProjectType.LEARNING)
    assert reason is not None and "learning is a coaching type whose programme is not registered" in reason
    assert built.coaching_refusal("goal") is None and built.coaching_refusal("area") is None


def test_the_shipped_learning_type_keeps_its_mode_in_its_programme():
    # COACHING_PLATFORM_RFC §6.3 P5b2: Learning's template says `mode_owner: coaching`, so no command or proposal sets
    # a Learning project's mode; goal and area keep theirs as before.
    reason = SHIPPED.mode_refusal(ProjectType.LEARNING)
    assert reason is not None and "kept by its coaching programme" in reason
    assert SHIPPED.mode_refusal(ProjectType.GOAL) is None and SHIPPED.mode_refusal(ProjectType.AREA) is None


# --- a type's own record tools (COACHING_PLATFORM_RFC §6.2 row 9: the host names no type's tool) ---------------------

def test_the_shipped_learning_package_declares_its_record_tool_and_its_composed_ledgers_carry_it():
    from src.domain.project_catalogue_write import CATALOGUE_TOOL, LEARNING_TOOL, record_tool_for
    from src.domain.project_template import RegistryRole
    assert SHIPPED.types[ProjectType.LEARNING].tool_roles == {
        "learner_record": frozenset({RegistryRole.WORDS, RegistryRole.BLOCKS})}
    assert SHIPPED.type_tool_roles() == {RegistryRole.WORDS: "learner_record", RegistryRole.BLOCKS: "learner_record"}
    learning = SHIPPED.compose("demo", ProjectType.LEARNING, [])
    assert {r.path: record_tool_for(r) for r in learning.registries()} == {
        "words.md": "learner_record", "topics.md": "learner_record"}
    goal = SHIPPED.compose("demo", ProjectType.GOAL, [("catalogue", {"kind": "items"}), ("learning", {})])
    assert {r.tool for r in goal.ledgers} == {None}
    assert {record_tool_for(r) for r in goal.registries()} == {CATALOGUE_TOOL, LEARNING_TOOL}


def _with_area_tools(tool_roles) -> ProjectPackages:
    area = SHIPPED.types[ProjectType.AREA]
    return replace(SHIPPED, types={**SHIPPED.types, ProjectType.AREA: replace(area, tool_roles=tool_roles)})


@pytest.mark.parametrize("tool_roles, message", [
    ({"catalogue": frozenset({"chronology"})}, "'catalogue' is a general record tool"),
    ({"area_record": frozenset({"catalogue"})}, "the catalogue tool writes 'catalogue'"),
    ({"area_record": frozenset({"words"})}, "tool writes 'words' already"),
], ids=["a general tool's name", "a general tool's role", "a role another type's tool writes"])
def test_a_type_tool_that_clashes_is_refused(tool_roles, message):
    from src.domain.project_template import RegistryRole, TemplateError
    roles = {tool: frozenset(RegistryRole(r) for r in rs) for tool, rs in tool_roles.items()}
    packages = _with_area_tools(roles)
    with pytest.raises(TemplateError, match=message):
        packages.type_tool_roles()
    with pytest.raises(TemplateError, match=message):
        packages.compose("demo", ProjectType.GOAL, [])


@pytest.mark.parametrize("raw, message", [
    ([], "a mapping of a record tool's name"),
    ({"Bad-Name": ["words"]}, "a tool's name in lower-case letters"),
    ({"toy_record": []}, "a list of the registry roles"),
    ({"toy_record": "words"}, "a list of the registry roles"),
    ({"toy_record": ["sentences"]}, "roles are"),
])
def test_a_tools_declaration_that_does_not_parse_is_refused_naming_the_field(raw, message):
    from src.domain.project_packages import parse_tool_roles
    from src.domain.project_template import TemplateError
    with pytest.raises(TemplateError, match=f"pack.tools.*{message}"):
        parse_tool_roles(raw)
    assert parse_tool_roles(None) == {}
