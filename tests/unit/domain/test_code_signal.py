"""The general code signal and its open card registry (`domain/code_signal.py`, COACHING_PLATFORM_RFC §6.2 rows 6, 7,
15, 22): a kind is a plain string any type registers, the registry keeps the block's order, refuses a kind or a card
twice, and drops a signal whose kind it does not hold. Kinds and cards here are invented; none is a type's."""
from enum import Enum

import pytest

from src.domain.code_signal import CodeSignal, SignalCards, card_kind, cut_at_word, in_card_order, signal_value

_DUE = "playbook/moments/bill-due_by_code-signal_for_area.md"
_LATE = "playbook/moments/reply-late_by_code-signal_for_area.md"


class _Kind(str, Enum):
    BILL_DUE = "bill-due"
    REPLY_LATE = "reply-late"


def test_a_signal_line_is_its_kind_then_its_fact_for_a_string_kind_and_an_enum_kind_alike():
    assert CodeSignal("bill-due", "the phone bill is due in 3 days").line() == "bill-due: the phone bill is due in 3 days"
    assert CodeSignal(_Kind.BILL_DUE, "the phone bill is due in 3 days").line() == "bill-due: the phone bill is due in 3 days"
    assert CodeSignal(_Kind.REPLY_LATE, "x").kind_name() == "reply-late"


@pytest.mark.parametrize("fact", ["", "  ", "two\nlines", "a\rb"])
def test_a_fact_is_one_non_empty_line(fact):
    with pytest.raises(ValueError):
        CodeSignal("bill-due", fact)


def test_a_record_value_is_quoted_on_one_line_and_capped():
    assert signal_value("Phone\n bill") == '"Phone bill"'
    assert signal_value("y" * 300, cap=5) == '"yyyyy"'


@pytest.mark.parametrize("text, cap, cut", [
    ("Phone\n bill", 20, "Phone bill"), ("Phone bill due", 10, "Phone bill"), ("Phone bill due", 12, "Phone bill"),
    ("Phonebill", 5, "Phone"), ("", 5, "")],
    ids=["fits", "ends-at-a-word", "inside-a-word", "one-long-word", "empty"])
def test_a_text_is_cut_between_words(text, cap, cut):
    assert cut_at_word(text, cap) == cut == cut_at_word(cut, cap)


def test_the_registry_keeps_registration_order_and_answers_both_ways():
    cards = SignalCards([("reply-late", _LATE), (_Kind.BILL_DUE, _DUE)])
    assert cards.kinds() == ("reply-late", "bill-due") and cards.cards() == (_LATE, _DUE) and len(cards) == 2
    assert cards.card_of("bill-due") == _DUE == cards.card_of(_Kind.BILL_DUE)
    assert cards.kind_of(_LATE) == "reply-late" and cards.kind_of("playbook/moments/other.md") is None
    assert "bill-due" in cards and _Kind.REPLY_LATE in cards and "rent-due" not in cards and 3 not in cards
    assert cards.card_of("rent-due") is None


def test_signals_come_in_the_registrys_order_and_a_kind_with_no_card_is_dropped():
    late, due_one, due_two = (CodeSignal("reply-late", "r"), CodeSignal("bill-due", "one"),
                              CodeSignal(_Kind.BILL_DUE, "two"))
    stray = CodeSignal("rent-due", "never registered")
    cards = SignalCards([("bill-due", _DUE), ("reply-late", _LATE)])
    assert cards.in_order([late, stray, due_one, due_two]) == (due_one, due_two, late)
    assert SignalCards().in_order([late, due_one]) == ()            # a service built without a registry ranks none


@pytest.mark.parametrize("pairs", [
    [("bill-due", _DUE), ("bill-due", _LATE)],            # one kind twice
    [("bill-due", _DUE), ("reply-late", _DUE)],           # one card under two kinds
    [(_Kind.BILL_DUE, _DUE), ("bill-due", _LATE)],        # an enum kind and its string are one kind
    [("", _DUE)],
    [("bill-due", "")],
])
def test_the_registry_refuses_a_kind_or_a_card_twice_and_an_empty_name(pairs):
    with pytest.raises(ValueError):
        SignalCards(pairs)


def test_the_mapping_helpers_answer_by_the_table_they_are_given():
    table = {_Kind.BILL_DUE: _DUE, _Kind.REPLY_LATE: _LATE}
    assert card_kind(_LATE, table) is _Kind.REPLY_LATE and card_kind("x", table) is None
    late, due = CodeSignal(_Kind.REPLY_LATE, "r"), CodeSignal(_Kind.BILL_DUE, "d")
    assert in_card_order([late, due], table) == (due, late) and in_card_order([due], {}) == ()


def test_registries_compare_by_their_pairs():
    assert SignalCards([("bill-due", _DUE)]) == SignalCards([(_Kind.BILL_DUE, _DUE)])
    assert SignalCards([("bill-due", _DUE)]) != SignalCards([("reply-late", _LATE)])
