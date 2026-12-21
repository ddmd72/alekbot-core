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


def test_the_shipped_learning_type_is_a_coaching_type_and_no_programme_is_registered_so_it_is_refused():
    # COACHING_PLATFORM_RFC §6.3 P5a: Learning's template says `coaching: true`; composition registers no programme.
    from src.composition.project_setup import REGISTERED_COACHING_TYPES
    assert SHIPPED.coaching_types() == frozenset({"learning"}) and REGISTERED_COACHING_TYPES == frozenset()
    built = replace(SHIPPED, registered_coaching_types=REGISTERED_COACHING_TYPES)
    reason = built.coaching_refusal(ProjectType.LEARNING)
    assert reason is not None and "learning is a coaching type whose programme is not registered" in reason
    assert built.coaching_refusal("goal") is None and built.coaching_refusal("area") is None


def test_the_shipped_learning_type_keeps_its_mode_in_its_programme():
    # COACHING_PLATFORM_RFC §6.3 P5b2: Learning's template says `mode_owner: coaching`, so no command or proposal sets
    # a Learning project's mode; goal and area keep theirs as before.
    reason = SHIPPED.mode_refusal(ProjectType.LEARNING)
    assert reason is not None and "kept by its coaching programme" in reason
    assert SHIPPED.mode_refusal(ProjectType.GOAL) is None and SHIPPED.mode_refusal(ProjectType.AREA) is None
