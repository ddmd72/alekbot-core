"""What composition gives a coaching type at startup and checks of it (COACHING_PLATFORM_RFC §4.1, §5.5.1, §5.5.10;
`src/composition/coaching_setup.py`): the package's own text to its descriptor factory, the system skills scoped to the
type as its assets, and its services against its vocabulary; with no type registered, nothing is read. With the toy,
except where the shipped packages and skills are the subject."""
from dataclasses import replace

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import (TypeEntry, build_coaching_kernel, coaching_kernel, coaching_run_hooks,
                                            type_assets)
from src.domain.coaching.api import parse_vocabulary
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.domain.project_packages import ProjectPackages, TypePackage
from src.domain.project_template import ProjectType, TemplateError
from src.domain.skill import Skill
from tests.fixtures.coaching_types import toy
from tests.support.shipped_coaching_types import shipped_descriptors

NO_PACKAGES = ProjectPackages(types={}, modules={})
ASSETS = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)
REGISTRY = CoachingRegistry.build([TypeRegistration(toy.descriptor(), ASSETS)])


def _package(**files):
    """A package's text as the loader carries it, under a type the host knows (the pack itself is not read here)."""
    return ProjectPackages(types={ProjectType.GOAL: TypePackage(pack=None, **files)}, modules={})


def test_the_factory_is_given_the_packages_own_text_and_the_yaml_loader():
    given = []

    def factory(data):
        given.append(data)
        parse_vocabulary(data.load(data.coaching["vocabulary.yaml"], "coaching/vocabulary.yaml"))
        return toy.descriptor()

    packages = _package(coaching_files={"vocabulary.yaml": "frame_values: [steady]"}, pack_files={"aa/list.md": "x"})
    coaching_setup._registration(TypeEntry("goal", factory), packages, ASSETS)
    assert given[0].coaching == {"vocabulary.yaml": "frame_values: [steady]"}
    assert given[0].packs == {"aa/list.md": "x"}
    coaching_setup._registration(TypeEntry(toy.PACKAGE, lambda data: given.append(data) or toy.descriptor()),
                                 packages, ASSETS)
    assert given[1].coaching == {} and given[1].packs == {}     # a package the host does not know has no text


@pytest.mark.parametrize("text", ["frame_values: steady", "frame_values: [a\n", "unheard_of: 1"])
def test_data_that_does_not_parse_refuses_startup_naming_the_type(monkeypatch, text):
    monkeypatch.setattr(coaching_setup, "type_assets", lambda *args: ASSETS)

    def factory(data):
        return replace(toy.descriptor(), vocabulary=parse_vocabulary(data.load(text, "coaching/vocabulary.yaml")))

    with pytest.raises(TemplateError, match="coaching types refused: toy: "):
        build_coaching_kernel(NO_PACKAGES, [TypeEntry(toy.PACKAGE, factory)])


def test_a_types_assets_are_the_skills_scoped_to_it_or_to_every_coaching_type():
    skills = [Skill(name="toy-any", description="d", body="b"),
              Skill(name="toy-own", description="d", body="b", project_types=["goal"]),
              Skill(name="toy-shared", description="d", body="b", project_types=["area", "coaching"]),
              Skill(name="toy-other", description="d", body="b", project_types=["area"])]
    own = frozenset({"toy-own"})
    assert type_assets("goal", coaching=False, skills=skills) == TypeAssets(own, own)
    both = own | {"toy-shared"}
    assert type_assets("goal", coaching=True, skills=skills) == TypeAssets(both, both)


def test_a_type_that_names_skills_the_host_does_not_serve_refuses_startup():
    # The toy's skills are not shipped, so the shipped catalog holds none of them.
    with pytest.raises(TemplateError) as refused:
        build_coaching_kernel(NO_PACKAGES, [TypeEntry(toy.PACKAGE, lambda data: toy.descriptor())])
    assert "toy: step intake: skill 'toy-intake' is not in the catalog for toy" in str(refused.value)
    assert "toy: box toy:session: text 'toy-session' does not exist" in str(refused.value)


def test_with_no_type_registered_startup_reads_no_skill(monkeypatch):
    def read(root):
        raise AssertionError("no type is registered, so no skill is read")
    monkeypatch.setattr(coaching_setup, "load_system_skills", read)
    registry = build_coaching_kernel(NO_PACKAGES, ())
    assert registry.descriptors() == () and registry.problems() == ()


@pytest.mark.parametrize("coaching_files", [{}, {"vocabulary.yaml": "attributes: ["}, {"vocabulary.yaml": ""}])
def test_with_no_type_registered_a_packages_coaching_data_cannot_refuse_startup(coaching_files):
    # Today's boot: the file is carried as text, and no factory reads it before its type is registered.
    learning = TypePackage(pack=None, coaching_files=coaching_files)
    packages = ProjectPackages(types={ProjectType.LEARNING: learning}, modules={})
    assert build_coaching_kernel(packages, ()).descriptors() == ()


def test_a_shipped_type_gets_its_box_texts_from_the_shipped_skills():
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    for descriptor in shipped_descriptors():
        entry = TypeEntry(descriptor.package, lambda data: descriptor)
        served = coaching_setup._host_assets(packages, [entry])[descriptor.package]
        assert {text for box in descriptor.boxes for text in box.texts} <= served.texts


def test_services_that_do_not_fit_the_descriptor_refuse_startup():
    odd = toy.ToyServices()
    odd.fact_names = ("toy:tempo",)
    with pytest.raises(TemplateError, match="toy: type fact 'toy:tempo' is not declared"):
        coaching_run_hooks(REGISTRY, store=None, services={toy.PACKAGE: odd})
    with pytest.raises(TemplateError, match="toy: services of a type that is not registered"):
        coaching_run_hooks(CoachingRegistry.build([]), store=None, services={toy.PACKAGE: toy.ToyServices()})
    assert coaching_kernel(REGISTRY, store=None, services={toy.PACKAGE: toy.ToyServices()}).hooks is not None
