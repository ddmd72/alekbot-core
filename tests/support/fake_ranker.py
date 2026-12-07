"""FakeRanker — the in-memory `RankerPort` (`src/ports/ranker_port.py`).

Answers from preset judgements by (table key, item key); an item without a preset gets all mass on outcome 0 (the
lowest grade for GRADE_EACH, "no" for YES_NO) or, in a ONE_OF table, a one-hot on the table's first item (so a ONE_OF
preset covers the whole table). Like a real engine it never returns a partial or malformed answer: every answer goes
through `check_result`, so a preset that breaks it raises `RankingUnavailable`. `fail=True` raises
`RankingUnavailable` on every call. Every call is recorded as (user_id, account_id, request), failed ones included.
"""
from __future__ import annotations

from typing import Mapping

from src.domain.exceptions import RankingUnavailable
from src.domain.ranking import (
    Decision, Judgement, RankingItem, RankingRequest, RankingResult, RankingTable, check_result,
)
from src.ports.ranker_port import RankerPort


class FakeRanker(RankerPort):

    def __init__(self, presets: Mapping[tuple[str, str], Judgement] | None = None, fail: bool = False) -> None:
        self.presets: dict[tuple[str, str], Judgement] = dict(presets or {})
        self.fail = fail
        self.calls: list[tuple[str, str, RankingRequest]] = []

    async def rank(self, user_id: str, account_id: str, request: RankingRequest) -> RankingResult:
        self.calls.append((user_id, account_id, request))
        if self.fail:
            raise RankingUnavailable("the fake ranker is set to fail")
        result = RankingResult.of({
            table.key: {item.key: self._judge(table, item) for item in table.items} for table in request.tables
        })
        check_result(request, result)
        return result

    def _judge(self, table: RankingTable, item: RankingItem) -> Judgement:
        preset = self.presets.get((table.key, item.key))
        if preset is not None:
            return preset
        outcome = 1 if table.decision is Decision.ONE_OF and item is table.items[0] else 0
        return Judgement(tuple(1.0 if i == outcome else 0.0 for i in range(table.outcome_count)))
