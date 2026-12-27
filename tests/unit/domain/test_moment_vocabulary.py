"""The moment-name vocabulary (`domain/moment_vocabulary.py`): the invariants the grammar relies on."""
import re

from src.domain.moment_vocabulary import (
    DIMENSIONS, INPUT_DIMENSION, INPUTS, MODE_DIMENSION, MODES, PROJECT_MODES, ContourType,
)

_WORDS = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _all_names() -> list[str]:
    return [*INPUTS, *MODES, *(t.value for t in ContourType)]


def test_values_and_type_names_are_unique_across_both_dimensions():
    names = _all_names()
    assert len(set(names)) == len(names)


def test_every_value_is_hyphenated_lowercase_words_without_an_or_part():
    for name in _all_names():
        assert _WORDS.fullmatch(name), name
        assert "or" not in name.split("-"), name


def test_every_mode_has_a_type_and_only_work_and_case_have_no_mode():
    # Owner decision (chain ranking S1, D6): `work` and `case` are contour types with no modes, on purpose; `learning`
    # has its four stage modes (alek-ops build plan learning_type_build_plan.md).
    with_modes = {m.type for m in MODES.values()}
    assert with_modes == {ContourType.GOAL, ContourType.AREA, ContourType.LEARNING}
    assert set(ContourType) - with_modes == {ContourType.WORK, ContourType.CASE}
    for value, mode in MODES.items():
        assert mode.value == value and mode.word and mode.meaning


def test_every_input_has_a_phrase_and_a_meaning():
    for value, entry in INPUTS.items():
        assert entry.value == value and entry.phrase and entry.meaning


def test_the_dimensions_in_role_order_with_their_role_words():
    assert [(d.name, d.only_word, d.not_word) for d in DIMENSIONS] == [
        ("input", "by", "not-by"), ("mode", "for", "not-for")]
    assert INPUT_DIMENSION.values == tuple(INPUTS) and not INPUT_DIMENSION.groups
    assert MODE_DIMENSION.values == tuple(MODES)


def test_a_type_group_holds_its_modes_in_vocabulary_order():
    assert dict(MODE_DIMENSION.groups) == {
        "goal": ("goal-dispatcher", "goal-engineer", "goal-shaping", "goal-mapping"),
        "area": ("area-standard", "area-topic"),
        "learning": ("learning-words", "learning-sentences", "learning-grammar", "learning-independent"),
    }


def test_contour_types_are_the_project_types():
    from src.domain.project_template import ProjectType
    assert {t.value for t in ContourType} == {t.value for t in ProjectType}


def test_only_types_with_modes_have_a_group_and_none_is_empty():
    assert set(MODE_DIMENSION.groups) == {m.type.value for m in MODES.values()} == {"goal", "area", "learning"}
    assert all(MODE_DIMENSION.groups.values())


def test_checkpoint_due_is_an_input_with_its_phrases():
    from src.domain.moment_index import INDEX_INPUT_PHRASES
    assert "checkpoint-due" in INPUTS and INPUTS["checkpoint-due"].phrase
    assert INDEX_INPUT_PHRASES["checkpoint-due"]


def test_a_types_name_stands_for_the_stages_and_never_for_a_mode_of_the_run_alone():
    of_run = [m.value for m in MODES.values() if m.of_run]
    assert of_run == ["learning-assessment"] and MODES["learning-assessment"].type is ContourType.LEARNING
    assert "learning-assessment" not in MODE_DIMENSION.groups["learning"]
    assert [*PROJECT_MODES] == [m for m in MODES if m not in of_run]
    assert {m for group in MODE_DIMENSION.groups.values() for m in group} == set(PROJECT_MODES)
