"""The fact lines of the Learning code signals that read the course map (`learning_signal`). Model-read text. Pure:
stdlib and domain.

A fact states counted values (the item's id, counts, days) and quotes the one value it takes from the learner's records,
the item's name, through `signal_value`: the map is written by a model and the learner. The id is held to the map's id
pattern by the parser, so it goes unquoted. The leech's fact stays in `learning_clock_texts` (`leech_fact`).

Public interface:
    target_stuck_fact(item_id, item_text, finding) -> str
"""
from __future__ import annotations

from typing import Final, Mapping

from .course_map import STATE_SEPARATOR
from .learning_signal import signal_value
from .target_stuck import ROUND_STATE, ItemKind, StuckFinding

_KIND_NAMES: Final[Mapping[ItemKind, str]] = {ItemKind.FORM: "a grammar form", ItemKind.SOUND: "a sound"}


def target_stuck_fact(item_id: str, item_text: str, finding: StuckFinding) -> str:
    """The one-line fact of a target-stuck signal: the item's id, its name (the item text before its first
    `STATE_SEPARATOR`, quoted by `signal_value`) and kind, the rounds counted and the days of the first and last."""
    name = item_text.split(STATE_SEPARATOR, 1)[0]
    return (f"item {item_id} {signal_value(name)} ({_KIND_NAMES[finding.kind]}): {finding.rounds} rounds in a row "
            f"ended {ROUND_STATE}, the first on {finding.first_day.isoformat()} and the last on "
            f"{finding.last_day.isoformat()}, and nothing was recorded on the item after the last")
