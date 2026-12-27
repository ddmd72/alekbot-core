from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.domain.project_mode import (
    ProjectModeEntry,
    mode_line,
    mode_problem,
    modes_of,
    modes_problem,
    split_type_word,
)

T0 = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
GOAL_MODES = ("goal-dispatcher", "goal-engineer", "goal-shaping", "goal-mapping")
LEARNING_MODES = ("learning-words", "learning-sentences", "learning-grammar", "learning-independent")
ALL_MODES = GOAL_MODES + ("area-standard", "area-topic") + LEARNING_MODES


@pytest.mark.parametrize("project_type, mode, problem", [
    ("goal", "goal-shaping", None),
    ("area", "area-topic", None),
    ("work", None, None),
    ("goal", None, "a goal needs its mode: one of " + ", ".join(GOAL_MODES)),
    ("goal", "area-topic", "area-topic is a mode of an area, not of a goal"),     # the article per type
    ("work", "goal-shaping", "a work has no modes"),
    ("goal", "tinkering", "'tinkering' is not a mode; one of " + ", ".join(GOAL_MODES)),
    ("work", "tinkering", "'tinkering' is not a mode; one of " + ", ".join(ALL_MODES)),
])
def test_mode_problem(project_type, mode, problem):
    assert mode_problem(project_type, mode) == problem


@pytest.mark.parametrize("project_type, modes", [
    ("goal", GOAL_MODES), ("area", ("area-standard", "area-topic")), ("work", ()), ("case", ()), ("nonsense", ()),
])
def test_modes_of_each_type(project_type, modes):
    assert modes_of(project_type) == modes


@pytest.mark.parametrize("word, expected", [
    ("goal-shaping", ("goal", "goal-shaping")),
    ("area-topic", ("area", "area-topic")),
    ("goal", ("goal", None)),
    ("garden", ("garden", None)),
])
def test_split_type_word(word, expected):
    assert split_type_word(word) == expected


def test_mode_line():
    entry = ProjectModeEntry(mode="goal-engineer", since=T0, generation=1, proposal="K7")
    # No draft code in the line (the owner may be quoted it), and a first mode is "the project's first mode".
    assert mode_line(entry, "goal-shaping") == (
        "goal-engineer (was goal-shaping), confirmed by the owner's press of a proposal")
    assert mode_line(entry, None) == (
        "goal-engineer (the project's first mode), confirmed by the owner's press of a proposal")
    own = ProjectModeEntry(mode="goal-engineer", since=T0, generation=1)
    assert mode_line(own, None) == "goal-engineer (the project's first mode), confirmed by the owner's command"


def test_entry_refuses_an_unknown_mode_and_a_negative_generation():
    with pytest.raises(ValidationError):
        ProjectModeEntry(mode="tinkering", since=T0, generation=0)
    with pytest.raises(ValidationError):
        ProjectModeEntry(mode="goal-shaping", since=T0, generation=-1)


@pytest.mark.parametrize("project_type, mode, problem", [
    ("area", None, "an area needs its mode: one of area-standard, area-topic"),
    ("goal", "area-topic", "area-topic is a mode of an area, not of a goal"),
    ("area", "goal-shaping", "goal-shaping is a mode of a goal, not of an area"),
])
def test_the_refusal_takes_the_article_of_each_type(project_type, mode, problem):
    assert mode_problem(project_type, mode) == problem


@pytest.mark.parametrize("proposal, previous, line", [
    ("K7", "goal-shaping", "goal-engineer (was goal-shaping), confirmed by the owner's press of a proposal"),
    (None, None, "goal-engineer (the project's first mode), confirmed by the owner's command"),
])
def test_the_mode_line_names_no_draft_code_and_no_mode_none(proposal, previous, line):
    """The owner may be quoted a log line: it carries no draft code, and a first mode is said as such."""
    entry = ProjectModeEntry(mode="goal-engineer", since=T0, generation=1, proposal=proposal)
    assert mode_line(entry, previous) == line


@pytest.mark.parametrize("project_type, history, problem", [
    ("goal", [], None),
    ("case", [], None),
    ("goal", [("goal-shaping", 0), ("goal-dispatcher", 2), ("goal-engineer", 2)], None),
    ("goal", [("area-topic", 0)], "mode area-topic is not a mode of a goal"),
    ("goal", [("goal-shaping", 0), ("area-topic", 1)], "mode area-topic is not a mode of a goal"),
    ("case", [("goal-shaping", 0)], "mode goal-shaping is not a mode of a case"),
    ("goal", [("goal-shaping", 3), ("goal-dispatcher", 2)], "the generations of the mode history never decrease"),
])
def test_modes_problem(project_type, history, problem):
    """The mode-history rule a project's record and a subproject's entry share."""
    entries = [ProjectModeEntry(mode=mode, since=T0, generation=generation) for mode, generation in history]
    assert modes_problem(project_type, entries) == problem


def test_no_project_is_kept_in_a_mode_of_the_run_alone():
    assert modes_of("learning") == LEARNING_MODES
    assert mode_problem("learning", "learning-assessment").startswith("'learning-assessment' is not a mode; one of ")
    with pytest.raises(ValidationError):
        ProjectModeEntry(mode="learning-assessment", since=T0, generation=1)
