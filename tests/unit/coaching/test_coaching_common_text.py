"""The kernel's common text (COACHING_PLATFORM_RFC §5.3.7, §5.5.6; `src/skills/projects/coaching/SKILL.md`): what every
step of every coaching type shares. It stands in the project block of every turn, so it is held to a size; it is read
under any type, so it names only what the kernel declares and nothing of one type. The wording is pinned nowhere.

Only a registered coaching type carries it, in the whole procedure and in the type's text alone (the playbook pilot's
path); every other type's text is what it is without the file."""
import re
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import COACHING_TYPES
from src.composition.project_setup import REGISTERED_COACHING_TYPES, build_project_basis
from src.config.environment import EnvironmentConfig
from src.domain.agent_note import ABOUT_PROJECT_FIELD
from src.domain.coaching import coaching_tool_texts
from src.domain.coaching.kernel_vocabulary import KERNEL_PAGES, KERNEL_VOCABULARY
from src.domain.coaching.names import KERNEL_STEPS
from src.domain.project_template import ProjectType
from tests.support.firestore_eval import EvalDb

TEXT = (PROJECT_PACKAGES_ROOT / "coaching" / "SKILL.md").read_text(encoding="utf-8")
SIZE = 5_500          # characters, about four to a token: the text is sent on every turn of a programme
_CODE = re.compile(r"`([^`]+)`")


def _names():
    names = {ABOUT_PROJECT_FIELD, "client/", *(f"client/{page}" for page in KERNEL_PAGES), *KERNEL_STEPS,
             *coaching_tool_texts.OPS, *coaching_tool_texts.PARAMS}
    for attribute in KERNEL_VOCABULARY.attributes:
        specs = [*attribute.fields, *(s for _, part in attribute.part_fields for s in part)]
        names |= {attribute.key, *attribute.parts, *(s.name for s in specs), *(v for s in specs for v in s.values)}
    return names | {kind.id for kind in KERNEL_VOCABULARY.break_kinds}


def test_the_text_stays_within_its_size_and_opens_as_a_text_not_as_a_catalogue_skill():
    assert len(TEXT) <= SIZE and TEXT.startswith("## ")


def test_the_text_names_in_code_font_only_what_the_kernel_declares():
    assert not set(_CODE.findall(TEXT)) - _names()


def test_a_stored_name_outside_code_font_is_one_too():
    plain = _CODE.sub(" ", TEXT)
    assert not {token for token in re.findall(r"\b[a-z]+(?:[_:][a-z]+)+\b", plain)} - _names()


def test_the_text_speaks_of_no_one_type():
    assert not re.findall(r"\b(?:learn\w*|lesson\w*|tutor\w*|language pack\w*|phrase\w*)\b", TEXT, re.IGNORECASE)


PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
REGISTERED = replace(PACKAGES, registered_coaching_types=frozenset({ProjectType.LEARNING, ProjectType.GOAL}))


def test_a_registered_coaching_type_carries_it_after_its_own_text_and_before_the_common_one():
    own = PACKAGES.types[ProjectType.LEARNING].skill_text
    assert REGISTERED.skill_text("learning") == "\n\n".join([own, TEXT, PACKAGES.common_text])
    assert REGISTERED.type_skill_text("learning") == "\n\n".join([PACKAGES.type_skill_text("learning"), TEXT])


@pytest.mark.parametrize("packages, untouched", [
    (PACKAGES, [t for t in ProjectType if t in PACKAGES.types]),
    (REGISTERED, [t for t in ProjectType if t in PACKAGES.types and t is not ProjectType.LEARNING])])   # goal: no coaching
def test_every_other_type_reads_as_it_does_without_the_file(packages, untouched):
    without = replace(packages, coaching_text="")
    for project_type in untouched:
        assert packages.skill_text(project_type) == without.skill_text(project_type)
        assert packages.type_skill_text(project_type) == without.type_skill_text(project_type)


def test_no_type_is_registered_before_its_turns_carry_the_text():
    """The step texts no longer say what this one holds, so a type coached without it would be coached by half. Read as
    composition serves it, under the registered set, on both paths; a type wired for its tool alone counts too."""
    served = build_project_basis(EvalDb(), EnvironmentConfig()).packages
    coached = {project_type.value for project_type in REGISTERED_COACHING_TYPES} | {t.package for t in COACHING_TYPES}
    assert not {name for name in coached for text in (served.skill_text(name), served.type_skill_text(name))
                if TEXT.strip() not in text}
