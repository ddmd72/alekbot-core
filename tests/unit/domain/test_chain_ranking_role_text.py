import itertools

import pytest

from src.domain.chain_ranking_texts import ROLE_TEXT, _CHAINS_EXPLAINED, _OWNER_JUDGED, role_text
from src.domain.ranking_texts import ALONGSIDE_HEADING, OPEN_TURN_HEADING
from src.domain.run_inputs import InputShape


def test_role_text_is_its_two_parts():
    assert ROLE_TEXT == _CHAINS_EXPLAINED + " " + _OWNER_JUDGED


def test_owner_text_without_alongside_is_the_s1_text():
    assert role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False) == ROLE_TEXT


@pytest.mark.parametrize("shape, open_turn, alongside", [
    (s, o, a) for s in InputShape for o, a in itertools.product([False, True], repeat=2)
])
def test_headings_appear_only_when_the_request_has_the_section(shape, open_turn, alongside):
    text = role_text(shape, open_turn=open_turn, alongside=alongside)
    if shape is InputShape.OWNER_TEXT:
        assert (ALONGSIDE_HEADING in text) == alongside
        assert OPEN_TURN_HEADING not in text
        return
    assert (OPEN_TURN_HEADING in text) == open_turn
    assert (ALONGSIDE_HEADING in text) == alongside
    assert text.startswith(_CHAINS_EXPLAINED + " ") and text.endswith("`PROJECT TREE`.")


def _text(shape, open_turn=False, alongside=False):
    return role_text(shape, open_turn=open_turn, alongside=alongside)


@pytest.mark.parametrize("open_turn, alongside", list(itertools.product([False, True], repeat=2)))
def test_the_checkpoint_is_a_reminder_the_leading_model_set_and_denies_no_writer(open_turn, alongside):
    text = _text(InputShape.CHECKPOINT, open_turn=open_turn, alongside=alongside)
    assert "is a reminder the leading model set for itself" in text
    assert "no one wrote" not in text.lower()
    assert "written by no one" not in text.lower()


def test_the_four_draft_texts_differ_by_act_and_outcome():
    texts = {s: _text(s) for s in (InputShape.DRAFT_PRESS, InputShape.DRAFT_PRESS_REFUSED,
                                   InputShape.DRAFT_COMMAND, InputShape.DRAFT_COMMAND_REFUSED)}
    assert len(set(texts.values())) == 4
    for shape in (InputShape.DRAFT_PRESS, InputShape.DRAFT_PRESS_REFUSED):
        assert "pressing a button" in texts[shape] and "`$project` command" not in texts[shape]
    for shape in (InputShape.DRAFT_COMMAND, InputShape.DRAFT_COMMAND_REFUSED):
        assert "`$project` command he typed" in texts[shape] and "pressing a button" not in texts[shape]
    for shape in (InputShape.DRAFT_PRESS, InputShape.DRAFT_COMMAND):
        assert "the change it saved" in texts[shape] and "refused" not in texts[shape]
        assert "beyond that change" in texts[shape]
    for shape in (InputShape.DRAFT_PRESS_REFUSED, InputShape.DRAFT_COMMAND_REFUSED):
        assert "the save was refused and nothing changed" in texts[shape]
        assert "the change it saved" not in texts[shape]


def test_the_tool_result_judges_what_the_step_did_not_look_for():
    text = _text(InputShape.TOOL_RESULT)
    assert "beyond what the step was taken to find" in text and "did not have before" not in text
    assert "only answers what was asked" not in text


def test_the_tool_result_names_the_other_input_by_whether_the_owner_message_is_there():
    with_message = _text(InputShape.TOOL_RESULT, open_turn=True, alongside=True)
    without = _text(InputShape.TOOL_RESULT, open_turn=False, alongside=True)
    assert "is what started the run besides that message" in with_message
    assert "is what started the run." in without and "besides" not in without


@pytest.mark.parametrize("shape", list(InputShape))
def test_the_mode_is_explained_only_when_a_part_has_one(shape):
    """With no mode anywhere ROLE stays the S1 text byte for byte; with one, only the chains paragraph changes."""
    without = role_text(shape, open_turn=True, alongside=True, with_state=True)
    moded = role_text(shape, open_turn=True, alongside=True, with_state=True, with_mode=True)
    assert "<mode>" not in without and "is its mode" not in without
    assert "(<type>[, <mode>])" in moded and "is its mode: how the work on that part is run now" in moded
    assert moded.endswith(without[len(_CHAINS_EXPLAINED):])


# --- the CODE SIGNALS sentence: what a signal chain's input part names and how its grades read (U3 rework) -----------

from src.domain.chain_ranking_texts import CODE_SIGNALS_TITLE, _SIGNALS_SENTENCE  # noqa: E402
from src.domain.moment_vocabulary import INPUTS  # noqa: E402
from src.domain.ranking_texts import INPUT_HEADING  # noqa: E402


@pytest.mark.parametrize("shape", list(InputShape))
def test_the_signals_sentence_closes_role_only_when_the_block_is_there(shape):
    plain = role_text(shape, open_turn=True, alongside=True, with_state=True)
    with_signals = role_text(shape, open_turn=True, alongside=True, with_state=True, with_signals=True)
    assert CODE_SIGNALS_TITLE not in plain and with_signals == plain + _SIGNALS_SENTENCE


def test_a_signal_chains_input_part_names_the_blocks_line_not_the_turns_input_and_its_grades_read_as_fit():
    assert INPUTS["code-signal"].phrase == "fact code counted"
    assert f"input part is `{INPUTS['code-signal'].phrase}` names a line of that section, not `{INPUT_HEADING}`" in (
        _SIGNALS_SENTENCE)
    assert "the input does not have to bring it" in _SIGNALS_SENTENCE
    assert "read the grades for it as how well the moment fits" in _SIGNALS_SENTENCE
