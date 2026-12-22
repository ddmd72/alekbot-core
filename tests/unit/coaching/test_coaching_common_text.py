"""The kernel's common text (COACHING_PLATFORM_RFC §5.3.7, §5.5.6; `src/skills/projects/coaching/SKILL.md`): what every
step of every coaching type shares. It stands in the project block of every turn, so it is held to a size; it is read
under any type, so it names only what the kernel declares and nothing of one type. The wording is pinned nowhere.

Nothing composes it yet: `test_nothing_serves_the_text_yet` fails once the loader does, and goes then."""
import re

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import COACHING_TYPES
from src.composition.project_setup import REGISTERED_COACHING_TYPES
from src.domain.agent_note import ABOUT_PROJECT_FIELD
from src.domain.coaching import coaching_tool_texts
from src.domain.coaching.kernel_vocabulary import KERNEL_PAGES, KERNEL_VOCABULARY
from src.domain.coaching.names import KERNEL_STEPS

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


def test_nothing_serves_the_text_yet():
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    assert not any(TEXT.strip() in packages.skill_text(name) for name in packages.types)


def test_no_type_is_registered_before_its_turns_carry_the_text():
    """The step texts no longer say what this one holds, so a type registered without it would be coached by half."""
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    registered = {project_type.value for project_type in REGISTERED_COACHING_TYPES} | {t.package for t in COACHING_TYPES}
    assert not {name for name in registered if TEXT.strip() not in packages.skill_text(name)}
