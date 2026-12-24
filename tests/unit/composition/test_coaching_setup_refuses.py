"""Composition refuses to start on any problem in the coaching types (COACHING_PLATFORM_RFC §7.5,
`src/composition/coaching_setup.py::build_coaching_kernel`, called by `project_setup.build_project_basis`): the toy
registers clean, and each negative fixture of the kernel's validation test refuses startup naming its problem."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition import coaching_setup
from src.composition.coaching_setup import COACHING_TYPES, TypeEntry, build_coaching_kernel
from src.composition.project_setup import build_project_basis
from src.config.environment import EnvironmentConfig
from src.domain.coaching.validation import TypeAssets
from src.domain.project_packages import ProjectPackages
from src.domain.project_template import TemplateError
from tests.fixtures.coaching_types import toy
from tests.support.firestore_eval import EvalDb
from tests.unit.coaching.test_coaching_descriptors_validate import NEGATIVE

ASSETS = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)
NO_PACKAGES = ProjectPackages(types={}, modules={})


@pytest.fixture(autouse=True)
def toy_assets(monkeypatch):
    # The host computes a type's assets from the shipped system skills; the toy ships none.
    monkeypatch.setattr(coaching_setup, "type_assets", lambda package, coaching, skills: ASSETS)


def _entry(descriptor=None):
    made = descriptor if descriptor is not None else toy.descriptor()
    return TypeEntry(toy.PACKAGE, lambda data: made)


def test_learning_is_the_one_registered_type_and_registers_clean(monkeypatch):
    # COACHING_PLATFORM_RFC §6.3 P18: over the shipped packages and skills, not the toy's assets.
    monkeypatch.undo()
    assert [entry.package for entry in COACHING_TYPES] == ["learning"]
    registry = build_coaching_kernel(load_project_packages(PROJECT_PACKAGES_ROOT))
    assert registry.problems() == () and registry.is_coaching("learning")
    assert [d.package for d in registry.descriptors()] == ["learning"]


def test_with_the_registration_taken_back_nothing_is_a_coaching_type_and_startup_has_no_problem():
    registry = build_coaching_kernel(NO_PACKAGES, ())
    assert registry.problems() == () and not registry.is_coaching("learning")


def test_the_toy_registers_clean_with_its_resolved_switches():
    given = []
    entry = TypeEntry(toy.PACKAGE, lambda data: given.append(data) or toy.descriptor())
    registry = build_coaching_kernel(NO_PACKAGES, [entry])
    assert registry.is_coaching("toy") and registry.entry("toy").switches.day_ladder == (3, 9)
    assert [(data.coaching, data.packs) for data in given] == [({}, {})]    # no `ProjectType` member: no package data


@pytest.mark.parametrize("name, descriptor, problem", NEGATIVE, ids=[n for n, _, _ in NEGATIVE])
def test_each_bad_registration_refuses_startup_naming_the_problem(name, descriptor, problem):
    with pytest.raises(TemplateError) as refused:
        build_coaching_kernel(NO_PACKAGES, [_entry(descriptor)])
    assert problem in str(refused.value)


def test_a_type_registered_twice_or_an_unknown_override_refuses_startup():
    with pytest.raises(TemplateError, match="toy: registered twice"):
        build_coaching_kernel(NO_PACKAGES, [_entry(), _entry()])
    bad = replace(toy.descriptor(), policies={"review_due": 3})
    with pytest.raises(TemplateError, match="toy: policy override refused"):
        build_coaching_kernel(NO_PACKAGES, [_entry(bad)])


def test_the_project_basis_refuses_to_start_on_a_bad_coaching_type(monkeypatch):
    bad = replace(toy.descriptor(), views=replace(toy.descriptor().views, pages=()))
    monkeypatch.setattr(coaching_setup, "COACHING_TYPES", (_entry(bad),))
    with pytest.raises(TemplateError, match="page 'gear.md' does not exist"):
        build_project_basis(EvalDb(), EnvironmentConfig())
