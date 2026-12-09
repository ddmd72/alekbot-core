"""
RankerPort — an engine that, given a conversation and one new input, judges every item of one or more tables
(`domain/ranking.py`). The engine sees text only: it never learns what an item stands for in our system. Implemented
by a Decisions API adapter and an LLM adapter with a strict schema; `tests/support/fake_ranker.py` is the in-memory fake.
"""
from abc import ABC, abstractmethod

from src.domain.ranking import RankingRequest, RankingResult


class RankerPort(ABC):

    @abstractmethod
    async def rank(self, user_id: str, account_id: str, request: RankingRequest) -> RankingResult:
        """Judge every item of every table of `request`, billed to `user_id` / `account_id`. Returns a judgement for
        every item or raises `RankingUnavailable` (never a partial result)."""

    async def warm(self) -> None:
        """Make one minimal call ahead of the first ranking, so a new instance's cold first call is not paid inside a
        search. Optional: the default does nothing. Errors: never raised (a failed warm-up is logged)."""
        return None
