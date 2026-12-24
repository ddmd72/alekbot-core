"""The catalogue the projects specialist proposes from (`domain/project_catalogue.py`): built from the shipped packages,
each type and module with its purpose and its parameters, and the types not built named as such."""
import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_catalogue import package_purpose, render_catalogue, section_text

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)


def test_the_shipped_catalogue_lists_every_built_type_and_module_with_its_purpose_and_parameters():
    text = render_catalogue(PACKAGES)
    assert ("- type goal: How to work in a Goal project channel - work toward one result, with the plan kept honest "
            "against progress.") in text
    assert "Its owner-only section is 'Brief', which starts as: Purpose: - | Done when: - | Starting point: - | " \
           "Resources: - | Out of scope: - | Constraints: -." in text
    assert "- module catalogue: A catalogue is a registry file of this project" in text
    assert "It takes parameters: kind (required), fields (a list of values), prefix." in text
    assert "- module learning: Learning is attached to this project because" in text
    assert "It takes no parameters." in text
    assert text.splitlines()[-1] == "Not built yet, so never proposed: the types case, work."


@pytest.mark.parametrize("raw, purpose", [
    ("---\nname: x\ndescription: Keeps a thing.\n---\n# Title\n\nBody.", "Keeps a thing."),
    ("---\nname: x\n---\n# Title\n\nBody.", ""),
    ("# Title\n\nFirst line\nsecond line.\n\nNext paragraph.", "First line second line."),
    ("# Title\n# Sub\n\nOnly one.", "Only one."),
    ("", ""),
])
def test_the_purpose_is_the_front_matter_description_or_the_first_paragraph(raw, purpose):
    assert package_purpose(raw) == purpose


def test_a_section_is_read_up_to_the_next_heading_and_a_missing_one_is_none():
    text = "## Brief\n\nPurpose: -\n\n## Focus\nx"
    assert section_text(text, "Brief") == "Purpose: -"
    assert section_text(text, "Focus") == "x"
    assert section_text(text, "Due") is None


def test_the_catalogue_names_the_modules_a_new_project_starts_with_and_suggests_only_the_other_kinds():
    text = render_catalogue(PACKAGES)
    started = ("  A new project of this type is created with these modules already attached, so a proposal of a new "
               "one leaves them out: catalogue (kind materials; fields ref, use).")
    assert text.count(started) == 2          # Goal and Area
    assert ("its ids then take the fixed prefix: glossary: GL.") in text
    assert "sources: SR" not in text and "materials: MA" not in text


@pytest.mark.parametrize("heading", ["Brief", "Standard"])
def test_the_one_line_shape_says_each_field_starts_its_own_line_in_the_owners_text(heading):
    """The shape is joined with ' | ' to fit one catalogue line; a Brief proposed in that layout was unreadable."""
    lines = render_catalogue(PACKAGES).splitlines()
    shape = next(i for i, line in enumerate(lines) if line.startswith(f"  Its owner-only section is '{heading}'"))
    assert lines[shape + 1] == (f"  ' | ' only separates the fields here. In the {heading} each field starts its own "
                                "line with its name, in this order, and its content may run over several lines, "
                                "several items listed one per line.")


def test_a_type_with_modes_lists_each_of_them_with_its_meaning():
    from src.domain.moment_vocabulary import MODES
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    text = render_catalogue(packages)
    for value in ("goal-dispatcher", "goal-engineer", "goal-shaping", "goal-mapping", "area-standard", "area-topic"):
        assert f"  mode {value}: {MODES[value].meaning}" in text


def test_every_type_with_modes_gives_its_tests_for_choosing_one():
    """A mode-having type with no tests text would fail at render: the catalogue explains why a mode matters and how
    to choose it for each type before listing the modes. A type whose programme keeps the mode has none to choose, so
    it has no such text and its entry offers no mode."""
    from src.domain.moment_vocabulary import MODE_DIMENSION
    from src.domain.project_catalogue import _MODE_TESTS
    kept = {t for t in MODE_DIMENSION.groups if PACKAGES.keeps_mode(t)}
    assert kept == {"learning"} and set(_MODE_TESTS) == set(MODE_DIMENSION.groups) - kept
    text = render_catalogue(PACKAGES)
    assert not any(f"  mode {mode}: " in text for t in kept for mode in MODE_DIMENSION.groups[t])
    for tests in _MODE_TESTS.values():
        assert f"{tests} Its modes:" in text
