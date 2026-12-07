import itertools

import pytest

from src.domain.chain_ranking_texts import ROLE_TEXT, _CHAINS_EXPLAINED, _OWNER_JUDGED, role_text
from src.domain.ranking_texts import ALONGSIDE_HEADING, OPEN_TURN_HEADING
from src.domain.run_inputs import InputShape

_NAMES_OPEN = (InputShape.RELAYED_WORDS, InputShape.SENDER_NOTE, InputShape.TOOL_RESULT)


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
    assert (OPEN_TURN_HEADING in text) == (open_turn and shape in _NAMES_OPEN)
    assert (ALONGSIDE_HEADING in text) == (alongside and shape in _NAMES_OPEN)
    assert text.startswith(_CHAINS_EXPLAINED + " ") and text.endswith("`PROJECT TREE`.")
