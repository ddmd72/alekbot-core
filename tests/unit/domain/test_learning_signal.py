"""The learning clock's signals (`domain/learning_signal.py`): the TurnEvent line that carries one, the table that places
its card (owner decision R1 (b): no ranking), and the cap of three a run by the table's priority."""
import pytest

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
from src.domain.learning_signal import (
    SIGNAL_CARDS,
    CodeSignal,
    SignalKind,
)
from src.domain.playbook import PLAYBOOK_ROOT


def test_a_fact_is_one_non_empty_line():
    for fact in ("", "  ", "two\nlines"):
        with pytest.raises(ValueError):
            CodeSignal(SignalKind.WORD_LEECH, fact)


def test_every_kind_places_one_card_of_its_own_by_the_table():
    assert set(SIGNAL_CARDS) == set(SignalKind)
    assert SIGNAL_CARDS[SignalKind.WORD_LEECH] == "playbook/moments/word-leech_by_code-signal_for_learning.md"


# --- the table: priority by the order of `SIGNAL_CARDS`, the cap, and the one place a kind is registered -------------


def test_every_code_signal_card_has_a_kind_and_every_kind_has_its_card_in_the_tree():
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    shipped = {PLAYBOOK_ROOT + path for path in files if path.startswith("moments/") and "_by_code-signal_" in path}
    assert shipped == set(SIGNAL_CARDS.values())                       # no dead card, no kind without its card
    for kind, card in SIGNAL_CARDS.items():
        assert card == f"{PLAYBOOK_ROOT}moments/{kind.value}_by_code-signal_for_learning.md"


