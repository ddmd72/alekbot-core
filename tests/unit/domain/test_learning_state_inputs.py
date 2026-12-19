"""The Learning state's frozen core (alek-ops `designs/learning_state_layer.md` §9.1): the renderer's input value and
the ranker's section name are what the later units build on, so a change to either is a design change and fails here
first. The renderer itself and its lines are tested with it."""
from dataclasses import fields

from src.domain.chain_ranking_texts import LEARNING_STATE_TITLE
from src.domain.learning_state_inputs import LearningStateInputs, LearningStateSource


def test_the_section_name_and_the_renderers_inputs_are_frozen():
    assert LEARNING_STATE_TITLE == "LEARNING STATE"
    assert [f.name for f in fields(LearningStateInputs)] == [
        "now", "today", "stage_level", "modes_in_force", "course_map", "targets", "blocks", "phrases", "words",
        "round_cap", "round_sent_today", "session", "pause", "note", "unread"]
    assert {s.value for s in LearningStateSource} == {
        "project record", "course_map.md", "targets.md", "topics.md", "words.md", "profile.md"}

