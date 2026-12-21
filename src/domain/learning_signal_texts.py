"""The fact lines of the Learning code signals (`learning_signal`). Model-read text. Pure: stdlib and domain.

A fact states counted values (the record's id, counts) and quotes the one value it takes from the learner's records,
the word, through `signal_value`: the words ledger is written by a model and the learner. The record id is code's
canonical form, held to its pattern by the record parser, so it goes unquoted.

Public interface:
    leech_fact(record_id, word, reason, fails) -> str
"""
from __future__ import annotations

from typing import Final, Mapping

from .learning_signal import signal_value
from .word_leech import RECENT_WINDOW, LeechReason

_LEECH_FACTS: Final[Mapping[LeechReason, str]] = {
    LeechReason.FAILS_AFTER_PASS: "has failed {fails} times since its first right answer after a pause",
    LeechReason.RECENT_FAILS: "failed {fails} times among its most recent answers, the last " + str(RECENT_WINDOW)
                              + " at most",
    LeechReason.FAILED_AGAIN: "has failed {fails} more times since its last measure",
}


def leech_fact(record_id: str, word: str, reason: LeechReason, fails: int) -> str:
    """The one-line fact of a leech signal: the record id (code's canonical form, which the record parser already holds
    to its pattern), the word quoted by `signal_value`, and the fails counted."""
    return f"word {record_id} {signal_value(word)} " + _LEECH_FACTS[reason].format(fails=fails)
