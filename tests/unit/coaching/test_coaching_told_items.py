"""What only the client can say, as a checklist item of any type (`ChecklistKind.TOLD`): startup takes a list or a single
value with words for it, and the first two steps are the ones it holds. The values are toys."""
from dataclasses import replace

import pytest

from src.domain.coaching.extension.steps import ChecklistItem, ChecklistKind, StepUse
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.domain.coaching.write_rules import ending_steps, held_at_end
from tests.fixtures.coaching_types import toy


def _with(step, *items):
    d = toy.descriptor()
    uses = tuple(u for u in d.steps.uses if u.step != step) + (StepUse(step, "common", checklist=items),)
    return replace(d, steps=replace(d.steps, uses=uses))


def _told(name, words="toy words", key=None):
    return ChecklistItem(ChecklistKind.TOLD, name, key, words=words)


@pytest.mark.parametrize("item, problem", [
    (_told("goals"), ""), (_told("self_view"), ""), (_told("goals", words=""), "has no words for what it is"),
    (_told("availability", key="window"), "no list or single value"), (_told("toy:nothing"), "no list or single value")])
def test_a_told_item_names_a_list_or_a_single_value_and_says_what_it_is(item, problem):
    found = [p for p in descriptor_problems(_with("start", item), TypeAssets(toy.SKILLS, toy.TEXTS)) if "tell" in p or "to be told" in p]
    assert bool(found) == bool(problem) and all(problem in p for p in found)


def test_only_the_start_and_the_intake_are_held():
    item = _told("goals")
    assert held_at_end(_with("start", item), "start") == (item,) == held_at_end(_with("intake", item), "intake")
    assert held_at_end(_with("goals", item), "goals") == ()


@pytest.mark.parametrize("step, to, held, ended, ends", [
    ("start", "intake", None, False, ("start",)), ("start", "start", None, False, ()),
    ("start", "plan", None, False, ("start", "intake")), ("start", "plan", "sitting", True, ("start",)),
    ("intake", "intake", None, False, ("start",)), ("intake", "goals", None, False, ("start", "intake")),
    ("intake", "goals", "intake", False, ("intake",)), ("intake", "intake", "intake", False, ()),
    ("goals", "plan", "intake", False, ("intake",)), ("return_entry", "intake", "intake", True, ()),
    ("review", "intake", "sitting", True, ()), ("review", "plan", "sitting", True, ()), ("sitting", "goals", "plan", False, ())])
def test_who_leaves_a_step_of_the_acquaintance(step, to, held, ended, ends):
    assert ending_steps(step, to, held, ended) == ends
