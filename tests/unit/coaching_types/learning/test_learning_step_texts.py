"""The step texts of a Learning course and its lesson's (COACHING_PLATFORM_RFC §5.6.1, §5.6.3; `src/skills/smart/coach-*/SKILL.md`): each
ships, is served in a Learning project and nowhere else, and not before Learning is registered, stays within its size,
and names only what the code declares.

A text tells the model what to write by its stored name, and a name no code declares is refused in a live turn, so the
names are read out of the texts and looked up in the registry: a rename in code fails here. In a text, code font means
a name of the code (an attribute, a kind, a value, a page, an op, a skill) and nothing else. The lookup is by name
alone; that a value belongs to the attribute beside it is not checked. The wording is pinned nowhere."""
import re
from importlib.util import find_spec
from unittest.mock import AsyncMock

import pytest

from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.domain.coaching import coaching_tool_texts
from src.domain.coaching.kernel_vocabulary import KERNEL_PAGES, KERNEL_VOCABULARY
from src.domain.coaching.names import CONFIRMED, NOT_SHOWN, PROVISIONAL, PlanKind
from src.domain.coaching.switches import resolve
from src.domain.coaching.write_rules import registered_sets
from src.domain.coaching_types.learning import learner_record_texts as record_tool
from src.domain.coaching_types.learning.descriptor import POLICY_OVERRIDES
from src.domain.coaching_types.learning.pack import PACK_PARTS
from src.ports.security_port import SecurityPort
from src.ports.skill_repository import SkillRepository
from src.services.skill_service import SkillService
from tests.unit.coaching_types.learning.test_learning_descriptor import LEARNING

# The most a text may weigh, in characters (about four to a token). A text stays in the conversation from the turn it
# is loaded to the next fold, so each has the room its step needs and a little to spare: the intake runs four steps of a
# first week, the unit plan, the checks and the lesson hold a method, the others answer one question. What every step
# shares is not in them: it is the kernel's common text (`test_coaching_common_text.py`).
SIZE = {
    "coach-intake": 11_500,
    "coach-unit-map": 7_000,
    "coach-plan-check": 4_500,
    "coach-unit-plan": 9_500,
    "coach-unit-end": 5_500,
    "coach-block-check": 9_000,
    "coach-review": 5_500,
    "coach-pause-return": 5_000,
    "coach-lesson": 10_500,
}
TEXTS = {skill.name: skill for skill in load_system_skills(SYSTEM_SKILLS_ROOT) if skill.name in SIZE}

# Fields of an outline line that no vocabulary declares: `what` (the next line in the summary and the reminders),
# `lineage` (`unit_end.lineage_of`), and a unit's `size` and `success`, kept as given and read by the coach.
OUTLINE_FIELDS = {"what", "lineage", "size", "success"}
# Learning's own pages and the pack part with the order inside a half-level: they arrive with P16e's `pages.py`; once
# the descriptor registers the pages, each named here must be one of them.
ARRIVING_PAGES = {"levels.md", "words.md", "can-dos.md", "programme-items/"}
ARRIVING_PARTS = {"order-<half>"}
# The op `lesson` of `learner_record`: `coach-lesson` names its action and fields, which arrive with P16f. Once its module
# is there, `test_the_lesson_op_is_still_awaited` fails: delete this set and take the names from that module.
AWAITED_LESSON = {"close", "report", "line_ran", "cut_short", "day", "line", "homework"}
CODE = re.compile(r"`([^`]+)`")


def test_every_text_a_step_or_the_lesson_is_run_by_ships_and_no_other_is_held_to_a_size():
    named = {use.skill for use in LEARNING.steps.uses} | {text for box in LEARNING.boxes if box.held for text in box.texts}
    assert set(TEXTS) == {name for name in named if name.startswith("coach-")} == set(SIZE)


def test_the_lesson_op_is_still_awaited():
    assert find_spec("src.domain.coaching_types.learning.lesson_ops") is None


@pytest.mark.parametrize("registered, project_type, served", [
    (["learning"], "learning", set(SIZE)), (["learning"], "goal", set()), (["learning"], "area", set()),
    (["learning"], "case", set()), (["learning"], None, set()), ([], "learning", set())])
async def test_the_texts_are_served_in_a_learning_project_once_it_is_registered_and_nowhere_else(
        registered, project_type, served):
    repo = AsyncMock(spec=SkillRepository)
    repo.list_current.return_value = []
    service = SkillService(repo, AsyncMock(spec=SecurityPort), load_system_skills(SYSTEM_SKILLS_ROOT),
                           coaching_types=frozenset({"learning"}), registered_coaching_types=registered)
    listed = {skill.name for skill in await service.list_skills("user-1", project_type)}
    assert listed & set(SIZE) == served


@pytest.mark.parametrize("name", sorted(SIZE))
def test_a_text_stays_within_its_size(name):
    assert len(TEXTS[name].body) <= SIZE[name]


def _specs(vocabulary):
    for attribute in vocabulary.attributes:
        yield from attribute.fields
        for _, specs in attribute.part_fields:
            yield from specs
    for kind in vocabulary.evidence_kinds:
        yield from kind.fields
    if vocabulary.plan_fields is not None:
        yield from vocabulary.plan_fields.line_fields


def _names():
    """Every name a text may set in code font, but for the pages."""
    names = {coaching_tool_texts.COACHING_TOOL, "use_skill", "history", *coaching_tool_texts.OPS,
             *coaching_tool_texts.PARAMS, *(k.value for k in PlanKind), CONFIRMED, NOT_SHOWN, PROVISIONAL,
             *OUTLINE_FIELDS, *PACK_PARTS, *ARRIVING_PARTS, *AWAITED_LESSON, "<item>:<skill>",
             record_tool.LEARNER_RECORD_TOOL, *record_tool.LEARNER_OPS, *record_tool.LEARNER_PARAMS,
             *record_tool.FIELD_MEANINGS}
    names |= {skill.name for skill in load_system_skills(SYSTEM_SKILLS_ROOT) if "learning" in skill.project_types}
    names |= {value for values in registered_sets(LEARNING).values() for value in values}
    for vocabulary in (KERNEL_VOCABULARY, LEARNING.vocabulary):
        for attribute in vocabulary.attributes:
            names |= {attribute.key, *attribute.parts, *(attribute.standing.levels if attribute.standing else ())}
        names |= {kind.id for kind in vocabulary.evidence_kinds}
        for spec in _specs(vocabulary):
            names |= {spec.name, *spec.values}
    return names


NAMES = _names()
REGISTERED = {re.sub("/.*", "/", page.name) for page in LEARNING.views.pages}     # a page, or the folder it is in
PAGES = set(KERNEL_PAGES) | (REGISTERED or ARRIVING_PAGES)


def _is_page(token):
    folder, slash, rest = token.removeprefix("client/").partition("/")
    return folder + slash in PAGES and (folder != "programme-items" or not rest or rest in NAMES)


@pytest.mark.parametrize("name", sorted(SIZE))
def test_a_text_names_in_code_font_only_what_the_code_declares(name):
    unknown = {token for token in CODE.findall(TEXTS[name].body)
               if not (_is_page(token) if token.startswith("client/") else token in NAMES)}
    assert not unknown


@pytest.mark.parametrize("name", sorted(SIZE))
def test_a_stored_name_outside_code_font_is_one_too(name):
    """`bound_for` is followed by a step in plain words: a token with an underscore or a colon inside is a name."""
    plain = CODE.sub(" ", TEXTS[name].body)
    assert not {token for token in re.findall(r"\b[a-z]+(?:[_:][a-z]+)+\b", plain)} - NAMES


# A number that stands both in a text and in code, with the code's value the words come from: a change on either side
# fails here. A PR that gives code a number a text already states adds its row.
SWITCHES = resolve(POLICY_OVERRIDES)
NUMBERS = [
    # The switch is the first day on the far side of four whole weeks.
    ("coach-pause-return", "about four weeks or more", (SWITCHES.return_line_only_below - 1) / 7, 4),
    ("coach-review", "a break of four weeks or more", (SWITCHES.return_line_only_below - 1) / 7, 4),
    ("coach-block-check", "a break of four weeks or more", (SWITCHES.return_line_only_below - 1) / 7, 4),
]


@pytest.mark.parametrize("name, words, in_code, in_words", NUMBERS)
def test_a_number_in_a_text_is_the_one_in_code(name, words, in_code, in_words):
    assert words in " ".join(TEXTS[name].body.split())
    assert in_code == in_words


# `coach-block-check` gives `help` three meanings. The third is awaited from P16f on these two kinds; the lookup by name
# does not miss it, since `learning:can_do` has a value of the same name. When P16f declares it, `declared` fails here:
# delete AWAITED_HELP and compare with the three.
AWAITED_HELP = {"not_done"}


@pytest.mark.parametrize("kind", ["learning:can_do_attempt", "learning:task_step"])
def test_the_help_the_checks_text_explains_is_what_the_kind_declares(kind):
    [fields] = [k.fields for k in LEARNING.vocabulary.evidence_kinds if k.id == kind]
    [declared] = [set(spec.values) for spec in fields if spec.name == "help"]
    assert declared == {"alone", "with_help", "not_done"} - AWAITED_HELP
