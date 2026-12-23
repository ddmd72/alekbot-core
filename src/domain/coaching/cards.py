"""The cards whose moment code counts, from their declaration to the host's code signals (COACHING_PLATFORM_RFC §5.5.4,
§5.7). Pure.

A type declares its card kinds (`extension/dues.CardKind`); the kernel evaluates those of the run's kind on the facts it
has read (`kernel_hooks`) and hands the host one `CodeSignal` per fact found: its kind is the card kind's id, its fact the
kind's sentence with the values found in it. What the host does with them is the host's: this module knows of no ranking.

Public interface:
    kinds_of(descriptor, run_kind) -> the card kinds counted in such a run
    signals_of(kind, facts) -> tuple of CodeSignal          () while nothing is found; raises on a declaration that does
                                                            not fit what its evaluation gave
"""
from __future__ import annotations

from typing import Tuple

from ..code_signal import CodeSignal
from .descriptor import TypeDescriptor
from .extension.dues import CardKind, RankedCard
from .facts import Facts
from .run_kind import RunKind


def kinds_of(descriptor: TypeDescriptor, run_kind: RunKind) -> Tuple[CardKind, ...]:
    return tuple(kind for kind in descriptor.dues.cards if run_kind in kind.runs)


def signals_of(kind: CardKind, facts: Facts) -> Tuple[CodeSignal, ...]:
    found = kind.evaluate(facts)
    cards = () if found is None else (found,) if isinstance(found, RankedCard) else tuple(found)
    for card in cards:
        if (card.kind, card.card_file) != (kind.id, kind.card_file):
            raise ValueError(f"card kind {kind.id!r} gave a card of {card.kind!r}, {card.card_file!r}")
    return tuple(CodeSignal(kind.id, kind.fact.format(**card.fields), card.subject) for card in cards)
