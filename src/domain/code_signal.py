"""A code signal: a fact code counted in a project's records, shown to the ranker and placed under its kind's card, and
the open registry of those cards (COACHING_PLATFORM_RFC §6.2 rows 6, 7, 15, 22). Pure: stdlib only.

A signal is worked out at the start of a run, never carried: a type's reader runs its finders over the project's files
and hands the pending signals to the playbook pilot as a typed argument. Nothing stores a pending list. What the
signals do in the run:
- every ranker call of the run reads them as one `CODE SIGNALS` context section, one line per fact (`CodeSignal.line`:
  `<kind>: <fact>`), background like the conversation history (`chain_ranking_texts.code_signals_text`);
- each pending kind's card is one more chain of the ordinary moments table, ranked under the ordinary judgement and
  cutoff; a kind with no pending signal, or with no card in the registry, has no chain;
- only a card the ranker kept carries its facts to the chat model, written under its heading (`moment_pointer`).

A fact quotes every value it takes from the project's records through `signal_value` (JSON-quoted, one line, capped at
`SIGNAL_VALUE_MAX` characters): the files are written by a model and the owner, so a value is data in quotes, never
text a reader could take for an instruction.

The registry is open: the host names no kind. A kind is a plain string (a type's enum of `str` values passes as one),
and composition builds `SignalCards` from the kinds and cards each type registers; its order is the order of the lines
in the block. The kind's own vocabulary and finders stay with the type.

The module holds a signal and the registry of its cards on purpose (one concept), waiving the one-public-class rule.

Public interface:
    SIGNAL_VALUE_MAX
    CodeSignal(kind, fact, subject="")      .kind_name() -> str, .line() -> str
    signal_value(text, cap=SIGNAL_VALUE_MAX) -> str
    cut_at_word(text, cap) -> str           one line, at most `cap` characters, no word cut in two
    SignalCards(cards=())                   the open registry: (kind, card) pairs in block order
        .card_of(kind) -> Optional[str], .kind_of(path) -> Optional[str], .in_order(signals) -> tuple
        .kinds() -> tuple, .cards() -> tuple, len(), `kind in cards`
    card_kind(path, cards) -> Optional[str] the kind whose card `path` is, in a kind -> card mapping
    in_card_order(signals, cards) -> tuple  the signals by the order of a kind -> card mapping
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Final, Iterable, Mapping, Optional, Sequence, Tuple, TypeVar

SIGNAL_VALUE_MAX: Final[int] = 80

_KIND_END: Final[str] = ": "

_Kind = TypeVar("_Kind", bound=str)


def signal_value(text: str, cap: int = SIGNAL_VALUE_MAX) -> str:
    """A value from the project's records as a fact carries it: whitespace collapsed to one line, cut at `cap`
    characters, JSON-quoted."""
    return json.dumps(" ".join(str(text).split())[:cap], ensure_ascii=False)


def cut_at_word(text: str, cap: int) -> str:
    """`text` on one line, at most `cap` characters, ending at the end of a word: half a word reads as another word, or
    as an invented one. Only a word longer than all the room is cut inside."""
    line = " ".join(str(text).split())
    return line if len(line) <= cap else line[:cap + 1].rsplit(" ", 1)[0][:cap]


def _kind_name(kind: str) -> str:
    """The kind's own string. `str.__str__` reads the string a `str` subclass holds, so an enum member of `str` values
    gives its value, never its `Class.MEMBER` name."""
    return str.__str__(kind)


@dataclass(frozen=True)
class CodeSignal:
    """One pending fact: its kind, the sentence the models read (one line, never empty) and what it is about (a record
    id)."""

    kind: str
    fact: str
    subject: str = ""

    def __post_init__(self) -> None:
        if not self.fact.strip() or "\n" in self.fact or "\r" in self.fact:
            raise ValueError("a signal's fact is one non-empty line")

    def kind_name(self) -> str:
        """The kind as the block and the trace write it."""
        return _kind_name(self.kind)

    def line(self) -> str:
        """The line the block and a placed card show: `<kind>: <fact>`."""
        return f"{self.kind_name()}{_KIND_END}{self.fact.strip()}"


def card_kind(path: str, cards: Mapping[_Kind, str]) -> Optional[_Kind]:
    """The kind whose card is `path` in `cards`, or None for any other card."""
    return next((kind for kind, card in cards.items() if card == path), None)


def in_card_order(signals: Sequence[CodeSignal], cards: Mapping[_Kind, str]) -> Tuple[CodeSignal, ...]:
    """`signals` by the order of `cards` (a kind `cards` does not register is left out); one kind keeps its order."""
    order = {_kind_name(kind): index for index, kind in enumerate(cards)}
    return tuple(sorted((s for s in signals if s.kind_name() in order), key=lambda s: order[s.kind_name()]))


class SignalCards:
    """The open card registry: each registered kind's card, in the order the kinds were registered (the order of the
    lines in the `CODE SIGNALS` block). Built once by composition from what each type registers; immutable after. A
    kind registered twice, or one card under two kinds, is refused (`ValueError`), so a path names one kind."""

    def __init__(self, cards: Iterable[Tuple[str, str]] = ()) -> None:
        by_kind: dict[str, str] = {}
        for kind, card in cards:
            name = _kind_name(kind)
            if not name or not card:
                raise ValueError("a signal card needs a kind and a card path")
            if name in by_kind:
                raise ValueError(f"signal kind {name!r} registered twice")
            if card in by_kind.values():
                raise ValueError(f"signal card {card!r} registered under two kinds")
            by_kind[name] = card
        self._cards: Tuple[Tuple[str, str], ...] = tuple(by_kind.items())
        self._by_kind = by_kind

    def card_of(self, kind: str) -> Optional[str]:
        """The card of `kind`, or None when no type registered it."""
        return self._by_kind.get(_kind_name(kind))

    def kind_of(self, path: str) -> Optional[str]:
        """The kind whose card is `path`, or None for any other card."""
        return card_kind(path, self._by_kind)

    def in_order(self, signals: Sequence[CodeSignal]) -> Tuple[CodeSignal, ...]:
        """`signals` by the registry's order; a kind with no card is left out; one kind keeps its order."""
        return in_card_order(signals, self._by_kind)

    def kinds(self) -> Tuple[str, ...]:
        return tuple(kind for kind, _ in self._cards)

    def cards(self) -> Tuple[str, ...]:
        return tuple(card for _, card in self._cards)

    def __contains__(self, kind: object) -> bool:
        return isinstance(kind, str) and _kind_name(kind) in self._by_kind

    def __len__(self) -> int:
        return len(self._cards)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SignalCards) and self._cards == other._cards

    def __hash__(self) -> int:
        return hash(self._cards)

    def __repr__(self) -> str:
        return f"SignalCards({list(self._cards)!r})"
