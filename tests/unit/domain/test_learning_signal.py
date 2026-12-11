"""The learning clock's signals (`domain/learning_signal.py`): the TurnEvent line that carries one, the table that places
its card (owner decision R1 (b): no ranking), and the cap of three a run by the table's priority."""
import pytest

from src.domain.learning_signal import (
    MAX_SIGNALS_PER_TURN,
    SIGNAL_CARDS,
    CodeSignal,
    SignalKind,
    parse_signal_line,
    take_signals,
)

LEECH = CodeSignal(SignalKind.WORD_LEECH, "word W3 'die Tür': the third fail after its first pass")


def test_a_signal_rides_one_line_and_reads_back():
    assert LEECH.line() == "signal word-leech: word W3 'die Tür': the third fail after its first pass"
    assert parse_signal_line(LEECH.line()) == LEECH


@pytest.mark.parametrize("line", ["W1 · das Haus", "signal word-leech:", "signal unknown-kind: a fact",
                                  "signals word-leech: a fact", ""])
def test_any_other_line_is_no_signal(line):
    assert parse_signal_line(line) is None


def test_a_fact_is_one_non_empty_line():
    for fact in ("", "  ", "two\nlines"):
        with pytest.raises(ValueError):
            CodeSignal(SignalKind.WORD_LEECH, fact)


def test_every_kind_places_one_card_of_its_own_by_the_table():
    assert set(SIGNAL_CARDS) == set(SignalKind)
    assert SIGNAL_CARDS[SignalKind.WORD_LEECH] == "playbook/moments/word-leech_by_code-signal_for_learning.md"


def test_a_run_takes_at_most_three_and_the_rest_waits_for_a_later_tick():
    signals = [CodeSignal(SignalKind.WORD_LEECH, f"word W{n}") for n in range(1, 6)]
    taken, rest = take_signals(signals)
    assert MAX_SIGNALS_PER_TURN == 3
    assert [s.fact for s in taken] == ["word W1", "word W2", "word W3"] and [s.fact for s in rest] == ["word W4",
                                                                                                    "word W5"]
