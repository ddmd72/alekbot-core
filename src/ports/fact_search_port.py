from abc import ABC, abstractmethod
from typing import AbstractSet, List, Optional, Sequence

from ..domain.entities import FactEntity
from ..domain.fact_query import FactQuery
from ..domain.fact_search_result import PhraseSearchResult
from ..domain.search_moment import Moment


class FactSearchPort(ABC):
    """Port for the fact search (fact profile RFC §5): one query, or one to four phrases' queries, in; the facts that
    answer them in scored order out.

    The moment (MEMORY_SEARCH_RANKING_RFC §2, §3.2), on both searches: without one (None) the search is unchanged. With
    one, the search keeps more candidates, a ranker grades them for the moment, and the result is the candidates the
    moment's depth keeps, ordered for it, under the same caps (a set phrase's facts are kept whole). Any ranker failure
    (unavailable, over the time budget, a malformed answer) returns exactly what the same call without a moment returns.
    An implementation with no ranker returns that result for every call."""

    @abstractmethod
    async def search(
        self, account_id: str, query: FactQuery, *, exclude: AbstractSet[str] = frozenset(),
        moment: Optional[Moment] = None,
    ) -> List[FactEntity]:
        """Return the current facts of account `account_id` that answer `query` (one phrase), best first.

        Order: the query's candidates by score (RFC §5.3; ties by fact id), near-duplicates removed in that order;
            given a `moment`, ordered for it (class docstring).
        Count: at most 30 for `scope == "top"`; every kept fact for `"all"`; given a moment, at most that many, fewer
            when the depth keeps fewer.
        `exclude`: fact ids that are never candidates (the Router's baseline).
        Projection: the snapshot's (no vectors; profile fields present).
        Tenancy: only that account's facts.
        Errors: an embedding or store failure is logged and raised.
        """
        pass

    async def warm(self, account_id: str) -> None:
        """Load the account's search snapshot ahead of its first search. Optional: the default does nothing. A search
        that arrives during the load waits for it. Errors: raised to the caller."""
        return None

    @abstractmethod
    async def search_phrases(
        self, account_id: str, queries: Sequence[FactQuery], *, moment: Optional[Moment] = None,
    ) -> PhraseSearchResult:
        """Return the facts that answer one to four phrases' queries, given in the caller's priority order, each with
        the zero-based indices of the phrases whose own kept top-`CUT` list holds it (one phrase: every kept fact).

        Order: each query scored on its own candidates; the fused order of RFC §5.3 "Several phrases" (priority weight
            times σ of the score relative to that phrase's 30th kept score; a fact's best phrase counts); then
            near-duplicates removed in that order. One query is `search` with nothing excluded.
        Count: at most 30; every kept fact when any query has `scope == "all"`.
        `moment`: as `search` (the class docstring); a fact's phrase indices are then the phrases whose own kept
            candidate list (up to 100 deep, not 30) holds it.
        Errors: no query or more than four raise ValueError before any I/O; otherwise as `search`.
        Projection and tenancy: as `search`.
        """
        pass
