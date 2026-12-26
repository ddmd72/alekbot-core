"""The request and result types of the ranker port (`ports/ranker_port.py`). Pure: stdlib and domain.

A ranker judges every item of one or more **tables** against one new input read in a conversation. A table is a list
of named items, each with a line saying when it fits, plus the table's own judgement (what is judged of each item) and
its decision kind. The types are generic: nothing here names a project, a contour, a moment or a playbook; a caller
writes its own items (a contour x moment chain is one `RankingItem` whose `name` the caller wrote).

Every judgement is a distribution over the item's outcomes, whatever the decision kind, so a reader treats every table
the same way: `Judgement.expected` for order, `Judgement.at_least` for applicability. `check_result` is the one check
that an engine's answer is whole and well formed; the service runs it on every answer, the adapters' contract tests too.

This module holds several small public classes on purpose (one request vocabulary: the decision kind, an item, a table,
the request's parts, a judgement and the result), waiving the one-public-class rule: they are read and built together.

Public interface:
    PROBABILITY_TOLERANCE
    Decision                                          GRADE_EACH / ONE_OF / YES_NO
    RankingItem(key, name, fits_when, question="")
    RankingTable(key, judgement, decision, grades, items)    .outcome_count
    ContextSection(title, text), ConversationTurn(user, reply), RankingInput(kind, text)
    RankingRequest(context, history, open_turn, input, tables, alongside=())
    Judgement(probabilities)                          .expected, .at_least(outcome)
    RankingResult(judgements)                         RankingResult.of(judgements)
    check_result(request, result)                     raises RankingUnavailable
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .exceptions import RankingUnavailable

# How far a distribution's sum (and a ONE_OF table's shares) may stray from 1 before the answer is refused: engines
# return rounded floats, so an exact sum is never required.
PROBABILITY_TOLERANCE = 1e-3
# The outcomes of the decision kinds without grades: (not this, this) for ONE_OF, (no, yes) for YES_NO.
_FIXED_OUTCOMES = 2


class Decision(str, Enum):
    """A table's decision kind, in our words; each adapter maps it to its engine's own form."""
    GRADE_EACH = "grade_each"   # every item graded on its own on the table's grades; several may rise
    ONE_OF = "one_of"           # exactly one item fits; the shares sum to one across the table
    YES_NO = "yes_no"           # every item is a condition, judged true or false on its own


@dataclass(frozen=True)
class RankingItem:
    """One item of a table. `key` is opaque and unique within its table: the caller's handle, never shown to the
    engine's model. `name` is the item as the engine reads it; `fits_when` is one line saying what the item holds or
    when it fits. `question`, when given, is the whole question asked of the item in place of the table's judgement and
    its name: it says all there is to say of it, so the item stands in no list."""
    key: str
    name: str
    fits_when: str
    question: str = ""


@dataclass(frozen=True)
class RankingTable:
    """One table: `key` unique within the request; `judgement` is what is judged of each item against the input (the
    table's own question); `grades` the meaning of each grade, lowest (0) first, for GRADE_EACH (at least two), empty
    for ONE_OF and YES_NO (their outcomes are fixed); `items` non-empty, at least two for ONE_OF."""
    key: str
    judgement: str
    decision: Decision
    grades: tuple[str, ...]
    items: tuple[RankingItem, ...]

    def __post_init__(self) -> None:
        if not self.items:
            raise ValueError(f"table {self.key!r} has no items")
        keys = [item.key for item in self.items]
        if len(set(keys)) != len(keys):
            raise ValueError(f"table {self.key!r} repeats an item key")
        if self.decision is Decision.GRADE_EACH:
            if len(self.grades) < 2:
                raise ValueError(f"table {self.key!r} grades each item but has fewer than two grades")
        elif self.grades:
            raise ValueError(f"table {self.key!r} decides {self.decision.value} and takes no grades")
        if self.decision is Decision.ONE_OF and len(self.items) < 2:
            raise ValueError(f"table {self.key!r} decides one_of with fewer than two items")

    @property
    def outcome_count(self) -> int:
        """How many outcomes each item's judgement spreads over: the grades for GRADE_EACH, two otherwise."""
        return len(self.grades) if self.decision is Decision.GRADE_EACH else _FIXED_OUTCOMES


@dataclass(frozen=True)
class ContextSection:
    """A titled piece of context the engine reads before the conversation (what the ranking is for, the project tree)."""
    title: str
    text: str


@dataclass(frozen=True)
class ConversationTurn:
    """One finished turn: the user's words ("" for a turn the user did not start) and the assistant's answer.
    `note`: what the assistant noted for itself on that answer, "" for none or when the engine is not to read it."""
    user: str
    reply: str
    note: str = ""


@dataclass(frozen=True)
class RankingInput:
    """The new input: what it is, as the engine reads it (`kind`), and the input itself (`text`, possibly untrusted:
    no word of it reaches the conversation)."""
    kind: str
    text: str


@dataclass(frozen=True)
class RankingRequest:
    """One ranking: the context sections, the finished turns oldest first (the last reply is the last bot reply), the
    user's words of the turn being answered when `input` arrived inside it (`open_turn`; "" at turn start, where `input`
    is those words, and on a turn no user message started), the input, and the tables (non-empty, keys unique), which
    share one reading of the input. `alongside`: the other new inputs that arrived with this one in the same run; read
    as context, never judged."""
    context: tuple[ContextSection, ...]
    history: tuple[ConversationTurn, ...]
    open_turn: str
    input: RankingInput
    tables: tuple[RankingTable, ...]
    alongside: tuple[RankingInput, ...] = ()

    def __post_init__(self) -> None:
        if not self.tables:
            raise ValueError("a ranking request has no tables")
        keys = [table.key for table in self.tables]
        if len(set(keys)) != len(keys):
            raise ValueError("a ranking request repeats a table key")


@dataclass(frozen=True)
class Judgement:
    """One item's distribution over its outcomes: its table's grades for GRADE_EACH, (no, yes) for YES_NO, (not this,
    this) for ONE_OF."""
    probabilities: tuple[float, ...]

    @property
    def expected(self) -> float:
        """The sum of outcome x probability: the expected grade, P(yes), or this item's share."""
        return sum(i * p for i, p in enumerate(self.probabilities))

    def at_least(self, outcome: int) -> float:
        """The probability mass at `outcome` and above (P(2) + P(3) for `at_least(2)` on four grades)."""
        if not 0 <= outcome < len(self.probabilities):
            raise ValueError(f"outcome {outcome} is outside 0..{len(self.probabilities) - 1}")
        return sum(self.probabilities[outcome:])


@dataclass(frozen=True)
class RankingResult:
    """The judgements, table key -> item key -> judgement; read-only when built by `RankingResult.of`."""
    judgements: Mapping[str, Mapping[str, Judgement]]

    @classmethod
    def of(cls, judgements: Mapping[str, Mapping[str, Judgement]]) -> RankingResult:
        """A result over read-only copies of `judgements` (later changes to the argument do not reach it)."""
        return cls(MappingProxyType({table: MappingProxyType(dict(items)) for table, items in judgements.items()}))


def check_result(request: RankingRequest, result: RankingResult) -> None:
    """Raises RankingUnavailable unless every item of every table has a judgement, nothing extra is present, each
    distribution has its outcome count, lies in [0, 1] and sums to 1 (within PROBABILITY_TOLERANCE), and a ONE_OF
    table's shares sum to 1. The service runs it on every engine's answer; the adapters' contract tests run it too."""
    _same_keys("table", {table.key for table in request.tables}, set(result.judgements), "the request")
    for table in request.tables:
        judged = result.judgements[table.key]
        _same_keys("item", {item.key for item in table.items}, set(judged), f"table {table.key!r}")
        for item in table.items:
            _check_distribution(table, item.key, judged[item.key])
        if table.decision is Decision.ONE_OF:
            shares = sum(judged[item.key].expected for item in table.items)
            if abs(shares - 1.0) > PROBABILITY_TOLERANCE:
                raise RankingUnavailable(f"the shares of table {table.key!r} sum to {shares}, not 1")


def _same_keys(what: str, wanted: set[str], answered: set[str], where: str) -> None:
    if missing := wanted - answered:
        raise RankingUnavailable(f"no judgement for {what} {sorted(missing)} of {where}")
    if extra := answered - wanted:
        raise RankingUnavailable(f"a judgement for {what} {sorted(extra)} not in {where}")


def _check_distribution(table: RankingTable, item: str, judgement: Judgement) -> None:
    where = f"item {item!r} of table {table.key!r}"
    probabilities = judgement.probabilities
    if len(probabilities) != table.outcome_count:
        raise RankingUnavailable(f"{where} has {len(probabilities)} outcomes, not {table.outcome_count}")
    if not all(0.0 <= p <= 1.0 for p in probabilities):
        raise RankingUnavailable(f"{where} has a probability outside [0, 1]")
    if abs(sum(probabilities) - 1.0) > PROBABILITY_TOLERANCE:
        raise RankingUnavailable(f"{where} sums to {sum(probabilities)}, not 1")
