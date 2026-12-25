"""The delegate tool of a project type with a room of its own (`infrastructure/hand_over_tool.py`,
decisions/course_own_room.md): it names every intent Smart can offer exactly once, ready to call or under one hand-over
text; the texts hold the manifest's own description of each specialist and exactly the `context` fields it takes; an
intent that is not offered is named nowhere."""
import copy
import re
from pathlib import Path

import pytest

from src.adapters.filesystem_skill_loader import load_system_skills
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS, SMART_RESPONSE, Intent
from src.infrastructure.agent_registry import AgentRegistry
from src.infrastructure.hand_over_tool import (
    HAND_OVER_SKILLS, build_hand_over_tool_declaration, hand_over_intents,
)

# The two internal intents Smart adds to its own offer (`_EXTERNAL_TASKS_OFFER`, `_PROJECTS_OFFER`).
ADDED = {Intent.WORK_WITH_EXTERNAL_TASKS, Intent.MANAGE_PROJECT}
# What a hand-over text says otherwise than the manifest: a course has no `propose_memory_facts`.
SAID_OTHERWISE = {Intent.WORK_WITH_DRIVE_FILES: (
    "(facts from a document go to memory only through propose_memory_facts, when the user asks)",
    "(facts from a document do not go to memory from this room)")}


def _registry() -> AgentRegistry:
    registry = AgentRegistry()
    for descriptor in ALL_DESCRIPTORS:
        registry.register(descriptor)
    return registry


REGISTRY = _registry()
OFFERED = {i["name"] for i in REGISTRY.get_available_intents_for(SMART_RESPONSE)} | ADDED
MANIFEST = {i["name"]: i for i in REGISTRY._describe(include_internal=True)}
SKILLS = {s.name: s for s in load_system_skills(Path(__file__).resolve().parents[3] / "src" / "skills" / "smart")
          if s.name in HAND_OVER_SKILLS}


def _families(description: str) -> dict:
    """{hand-over text: the intents its line names}, as the declaration's description lists them."""
    lines = re.findall(r"^- `([a-z-]+)`: (.*)$", description, re.MULTILINE)
    return {name: re.findall(r"(?:^|, )([a-z_]+)(?= \(|,|$)", re.sub(r"\([^)]*\)", "()", rest).replace(" ()", ""))
            for name, rest in lines}


def _ready(description: str) -> list:
    return [intent for heads in re.findall(r"^- ([a-z_][^:`]*): ", description, re.MULTILINE)
            for intent in re.sub(r" \([^)]*\)", "", heads).split(", ")]


FAMILIES = _families(build_hand_over_tool_declaration(OFFERED)["description"])
BRIEFED = [(name, intent) for name, intents in FAMILIES.items() for intent in intents]


def test_every_intent_smart_can_offer_is_named_exactly_once():
    ready = _ready(build_hand_over_tool_declaration(OFFERED)["description"])
    named = [*ready, *(intent for _, intent in BRIEFED)]
    assert sorted(named) == sorted(OFFERED) == sorted(hand_over_intents())
    assert len(ready) == 11 and len(BRIEFED) == 15


def test_each_family_has_its_text_among_the_skills_of_a_registered_course_alone():
    assert set(FAMILIES) == HAND_OVER_SKILLS == set(SKILLS)
    assert all(s.project_types == ["learning"] and s.programme for s in SKILLS.values())


@pytest.mark.parametrize("name, intent", BRIEFED)
def test_a_text_holds_the_manifests_description_of_its_specialist(name, intent):
    description = MANIFEST[intent]["description"]
    if intent in SAID_OTHERWISE:
        was, now = SAID_OTHERWISE[intent]
        assert description.count(was) == 1
        description = description.replace(was, now)
    assert f"**{intent}.** {description}" in SKILLS[name].body


@pytest.mark.parametrize("name", sorted(FAMILIES))
def test_a_text_names_exactly_the_fields_its_specialists_take(name):
    listed = re.findall(r"^- `(\w+)`:", SKILLS[name].body, re.MULTILINE)
    taken = {field for intent in FAMILIES[name] for field in MANIFEST[intent].get("context_schema", {})}
    assert sorted(listed) == sorted(taken)


def test_the_declared_fields_are_ones_the_ready_specialists_take():
    declaration = build_hand_over_tool_declaration(OFFERED)
    declared = declaration["parameters"]["properties"]["context"]["properties"]
    taken = {field for intent in _ready(declaration["description"])
             for field in MANIFEST[intent].get("context_schema", {})}
    assert set(declared) <= taken
    assert set(re.findall(r"`context\.(\w+)`", declaration["description"])) == set(declared)


def test_an_intent_that_is_not_offered_is_named_nowhere_and_an_empty_family_goes_whole():
    off = {Intent.GENERATE_VIDEO, Intent.EDIT_VIDEO, Intent.COMPUTE_MATH, *ADDED}
    description = build_hand_over_tool_declaration(OFFERED - off)["description"]
    assert not off & {*_ready(description), *(i for intents in _families(description).values() for i in intents)}
    assert "hand-over-projects" not in description and "hand-over-making" in description
    assert "- compute_finance, compute (statistics" in description


def test_with_nothing_offered_the_tool_says_so():
    description = build_hand_over_tool_declaration(())["description"]
    assert "every specialist is turned off" in description and "Ready to call" not in description


def test_a_declaration_is_its_callers_own():
    first = build_hand_over_tool_declaration(OFFERED)
    was = copy.deepcopy(first)
    first["parameters"]["properties"].clear()
    assert build_hand_over_tool_declaration(OFFERED) == was
