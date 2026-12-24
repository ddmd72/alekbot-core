"""The texts and the small rules around a project led by a programme (a type whose template says `coaching: true` and
`mode_owner: coaching`), each beside the same text for a goal: what the specialist reads before the project exists, the
project block's word on the mode, the view of the project, the turn after a press."""
import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.moment_vocabulary import MODES
from src.domain.project_catalogue import programme_subject, render_catalogue
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult
from src.domain.project_draft_event_texts import render_event_header
from src.domain.project_mode import modes_of
from src.domain.project_prompt import render_project_block

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
COURSE, GOAL = "learning", "goal"


def _entry(project_type):
    """The catalogue's lines of one type."""
    return render_catalogue(PACKAGES).split(f"- type {project_type}:")[1].split("\n- ")[0].split("Modules (any")[0]


def test_a_coaching_type_is_proposed_by_the_first_field_of_its_brief():
    assert programme_subject(PACKAGES, COURSE) == "Language"
    assert "needs one thing from him, the language" in _entry(COURSE)
    assert programme_subject(PACKAGES, GOAL) is None and programme_subject(PACKAGES, "work") is None
    assert "begins with an acquaintance" not in _entry(GOAL)


def test_a_type_whose_programme_keeps_the_mode_shows_no_mode_to_choose():
    assert not any(mode in _entry(COURSE) for mode in modes_of(COURSE))
    assert all(f"mode {mode}: {MODES[mode].meaning}" in _entry(GOAL) for mode in modes_of(GOAL))


@pytest.mark.parametrize("project_type, mode, allowed", [
    (COURSE, None, True), (COURSE, "learning-words", True), (COURSE, "goal-dispatcher", False),
    (GOAL, None, False), (GOAL, "goal-dispatcher", True)])
def test_only_a_type_whose_programme_keeps_the_mode_starts_without_one(project_type, mode, allowed):
    assert (PACKAGES.starting_mode_problem(project_type, mode) is None) is allowed


def _block(mode, **kwargs):
    return render_project_block("toy-slug", "", "", "", "n0nce", generation=1, mode=mode, **kwargs)


def test_the_block_names_the_programme_as_the_modes_keeper_and_changes_nothing_else():
    course, owners = _block("learning-words", programme_mode=True), _block("learning-words")
    assert "The project's programme sets it" in course and "Only the owner changes it" not in course
    assert "Only the owner changes it" in owners
    differing = [line for line in course.split("\n") if line not in owners.split("\n")]
    assert len(differing) == 1 and differing[0].lstrip().startswith("// mode:")
    assert _block(None, programme_mode=True) == _block(None)


def test_the_turn_after_a_press_asks_nothing_of_a_programmes_owner():
    def header(result=DraftEventResult.DONE, **kwargs):
        return render_event_header(ProjectDraftKind.CREATE, "toy-slug", "ab12", result, **kwargs)
    course, goal = header(programme=True), header()
    assert "Ask nothing" in course and "next step the two of you agreed" not in course
    assert "Ask nothing" not in goal and "next step the two of you agreed" in goal
    refused = header(DraftEventResult.REFUSED, programme=True)
    assert refused == header(DraftEventResult.REFUSED) and "refused" in refused
