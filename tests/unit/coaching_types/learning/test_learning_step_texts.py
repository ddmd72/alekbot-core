"""The step texts of a Learning course and its lesson's (COACHING_PLATFORM_RFC §5.6.1, §5.6.3; `src/skills/smart/coach-*/SKILL.md`): each
ships, is served in a Learning project and nowhere else, and not before Learning is registered, stays within its size,
and names only what the code declares.

A text tells the model what to write by its stored name, and a name no code declares is refused in a live turn, so the
names are read out of the texts and looked up in the registry: a rename in code fails here. In a text, code font means
a name of the code (an attribute, a kind, a value, a page, an op, a skill) and nothing else. The lookup is by name
alone; that a value belongs to the attribute beside it is not checked. The wording is pinned nowhere."""
import re
from unittest.mock import AsyncMock

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.adapters.filesystem_skill_loader import SYSTEM_SKILLS_ROOT, load_system_skills
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.coaching import coaching_tool_texts
from src.domain.coaching.kernel_vocabulary import KERNEL_PAGES, KERNEL_VOCABULARY
from src.domain.coaching.names import CONFIRMED, NOT_SHOWN, PROVISIONAL, PartMark, PlanKind
from src.domain.coaching.sitting_plan import plan_schema
from src.domain.coaching.switches import resolve
from src.domain.coaching.write_rules import registered_sets
from src.domain.coaching_hooks import CLIENT_ROOT
from src.domain.coaching_types.learning import learner_record_texts as record_tool
from src.domain.coaching_types.learning.boxes import LESSON_BOX, LESSON_WORD
from src.domain.coaching_types.learning.descriptor import POLICY_OVERRIDES
from src.domain.coaching_types.learning.fold_writes import KINDS
from src.domain.coaching_types.learning.lesson_ops import ACTIONS, LESSON_OP
from src.domain.coaching_types.learning.lesson_rule import CUT_SHORT
from src.domain.coaching_types.learning.lesson_sheet import sheet_schema
from src.domain.coaching_types.learning.lesson_texts import LESSON_PARAMS
from src.domain.coaching_types.learning.pack import PACK_PARTS
from src.domain.coaching_types.learning.word_schedule import WordResult
from src.domain.llm import LLMResponse, ToolCall, build_tool_turn
from src.domain.project_fold import _TYPE_WRITE_KEYS, TYPE_WRITES
from src.domain.skill import USE_SKILL_TOOL, render_course_catalog
from src.domain.workspace import WORKSPACE_TOOL
from src.infrastructure.hand_over_tool import HAND_OVER_SKILLS, hand_over_intents
from src.infrastructure.workspace_tools import build_workspace_tool_declaration
from src.ports.security_port import SecurityPort
from src.ports.skill_repository import SkillRepository
from src.services.skill_service import SkillService
from tests.unit.coaching_types.learning.test_learning_descriptor import LEARNING

# The most a text may weigh, in characters (about four to a token). A text stays in the conversation from the turn it
# is loaded to the next fold, so each has the room its step needs and a little to spare: the intake runs four steps of a
# first week, the unit plan, the checks and the lesson hold a method, the brief of a call holds two, a lesson's call and an
# assessment's, the others answer one question. What every step
# shares is not in them: it is the kernel's common text (`test_coaching_common_text.py`). Which pages it is done from, and
# when they are read, is: the prompt holds none of them (`decisions/coaching_texts_read_from_pages.md`).
SIZE = {
    "coach-intake": 11_600,
    "coach-unit-map": 7_600,
    "coach-plan-check": 4_500,
    "coach-unit-plan": 12_700,
    "coach-unit-end": 5_500,
    "coach-block-check": 9_000,
    "coach-review": 5_600,
    "coach-pause-return": 5_000,
    "coach-lesson": 11_600,
    "coach-call-brief": 9_000,
}
TEXTS = {skill.name: skill for skill in load_system_skills(SYSTEM_SKILLS_ROOT) if skill.name in SIZE}

# Fields of an outline line that no vocabulary declares: `what` (the next line in the summary and the reminders),
# `lineage` (`unit_end.lineage_of`), and a unit's `size` and `success`, kept as given and read by the coach.
OUTLINE_FIELDS = {"what", "lineage", "size", "success"}
ORDER_PART = "order-<half>"              # the pack's parts with the order inside a half-level
CODE = re.compile(r"`([^`]+)`")


def test_every_text_a_step_or_the_lesson_is_run_by_ships_and_no_other_is_held_to_a_size():
    named = {use.skill for use in LEARNING.steps.uses} | {text for box in LEARNING.boxes if box.held for text in box.texts}
    assert set(TEXTS) == {name for name in named if name.startswith("coach-")} == set(SIZE)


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


def _sheet_names():
    """The parts of the sheet a lesson's call is played from, and what an entry of its lists has."""
    parts = sheet_schema()["properties"]
    return set(parts).union(*(part["items"]["properties"] for part in parts.values() if "items" in part))


def _names():
    """Every name a text may set in code font, but for the pages."""
    names = {coaching_tool_texts.COACHING_TOOL, USE_SKILL_TOOL, *hand_over_intents(), "history", *coaching_tool_texts.OPS,
             *coaching_tool_texts.PARAMS, *(k.value for k in PlanKind), CONFIRMED, NOT_SHOWN, PROVISIONAL,
             *OUTLINE_FIELDS, *PACK_PARTS, ORDER_PART, *ACTIONS, *LESSON_PARAMS, CUT_SHORT, "<item>:<skill>",
             record_tool.LEARNER_RECORD_TOOL, *record_tool.LEARNER_OPS, LESSON_OP, *record_tool.LEARNER_PARAMS,
             *record_tool.FIELD_MEANINGS, *_sheet_names()}
    names |= set(plan_schema(LESSON_WORD, LESSON_BOX.plan.turns)["properties"]["parts"]["items"]["required"])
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
PAGES = set(KERNEL_PAGES) | REGISTERED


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


# `coach-block-check` gives `help` three meanings. The lookup by name would not miss the third on these two kinds, since
# `learning:can_do` has a value of the same name.
@pytest.mark.parametrize("kind", ["learning:can_do_attempt", "learning:task_step"])
def test_the_help_the_checks_text_explains_is_what_the_kind_declares(kind):
    [fields] = [k.fields for k in LEARNING.vocabulary.evidence_kinds if k.id == kind]
    [declared] = [set(spec.values) for spec in fields if spec.name == "help"]
    assert declared == {"alone", "with_help", "not_done"}


# The marks of a plan's finished part are the kernel's, and `help` in the evidence has the same words: were one renamed,
# the lookup by name would still find the other.
def test_the_marks_the_lessons_text_explains_are_the_ones_a_part_takes():
    explained = re.findall(r"^- `(\w+)`: ", TEXTS["coach-lesson"].body, re.MULTILINE)
    assert set(explained) == {mark.value for mark in PartMark}


# ----------------------------------------------------------------------------- the type's own texts and the box texts

# Read beside the step texts: the page and the fold rules of the type, the texts of its two boxes without a lesson, and
# the one on talks with real people.
# The most each may weigh, in characters; the page is in the prompt of every run and stands there for the rules of a led
# project too, which a course's prompt has not (`decisions/course_own_room.md`); the fold rules are in one request a fold.
OWN_SIZE = {"SKILL.md": 6_500, "FOLD.md": 14_200, "lang-word-review": 2_300, "lang-call-review": 4_350,
            "lang-local-contacts": 1_800}
_PACKAGE = load_project_packages(PROJECT_PACKAGES_ROOT).type_package("learning")
OWN_TEXTS = {"SKILL.md": _PACKAGE.skill_text.split("---\n", 2)[2], "FOLD.md": _PACKAGE.fold_text,
             **{skill.name: skill.body for skill in load_system_skills(SYSTEM_SKILLS_ROOT) if skill.name in OWN_SIZE}}
HOST_NAMES = {"status", "keep", "thread", "type_records"}       # the host's: keys of the fold's answer, a block


def _room_names():
    """What the type's page may name of the room itself, each from what the host sends: the pages' root, the workspace tool
    with its parameters, the catalogue of the step texts, and the field code adds beside a tool's result."""
    catalogue = render_course_catalog(load_system_skills(SYSTEM_SKILLS_ROOT), HAND_OVER_SKILLS).split(" {", 1)[0]
    call = ToolCall(name="toy", args={})
    [_, answer] = build_tool_turn(LLMResponse(text=None, tool_calls=[call]), [(call, "toy result", None, "toy hint")])
    [part] = answer.parts
    beside = set(part.tool_response["response"]) - {"result"}
    return {CLIENT_ROOT, WORKSPACE_TOOL, *build_workspace_tool_declaration()["parameters"]["properties"], catalogue, *beside}


# The part on what the fold writes: the key, what each object has, its kinds and their values. That code reads exactly these
# is held by `test_fold_text_type_writes.py`; here they are only known to be no name of the course.
FOLD_WRITES = {TYPE_WRITES, "sections", "items", *_TYPE_WRITE_KEYS, *KINDS, *(r.value for r in WordResult), "right", "wrong",
               "alone", "with_help", "word", "meaning"}


@pytest.mark.parametrize("name", sorted(OWN_SIZE))
def test_a_text_of_the_type_stays_small_and_names_only_what_the_code_declares(name):
    text = OWN_TEXTS[name]
    assert len(text) <= OWN_SIZE[name]
    known = NAMES | HOST_NAMES | {"FOLD.md": FOLD_WRITES, "SKILL.md": _room_names()}.get(name, set())
    assert not {token for token in CODE.findall(text) if token not in known
                and not (token.startswith("client/") and _is_page(token))}


@pytest.mark.parametrize("name", sorted(OWN_SIZE))
def test_a_text_of_the_type_speaks_of_no_file_field_or_skill_the_course_no_longer_has(name):
    gone = r"journal|profile|targets?\.md|course_map\.md|how_to_talk|item_state|learning state"
    assert not re.findall(gone, OWN_TEXTS[name])


async def test_a_course_is_offered_one_text_for_a_lesson():
    repo = AsyncMock(spec=SkillRepository)
    repo.list_current.return_value = []
    service = SkillService(repo, AsyncMock(spec=SecurityPort), load_system_skills(SYSTEM_SKILLS_ROOT),
                           coaching_types=frozenset({"learning"}), registered_coaching_types=["learning"])
    listed = {skill.name for skill in await service.list_skills("user-1", "learning")}
    assert {name for name in listed if name.startswith("lang-")} == set(OWN_SIZE) - {"SKILL.md", "FOLD.md"}
    assert {text for box in LEARNING.boxes for text in box.texts} <= listed


# How the tutor sounds is the user's: the persona tokens, and what the learner asks for in the course (`how_coached`).
@pytest.mark.parametrize("name", sorted(OWN_SIZE))
def test_a_text_of_the_type_prescribes_no_tone(name):
    tone = r"\b(?:warm\w*|kind(?:ly|ness)|gentl[ey]|friendly|cheerful\w*|patient\w*|humou?r|jok(?:e|es|ing)|encourag\w+)\b"
    assert not re.findall(tone, OWN_TEXTS[name], re.IGNORECASE)
