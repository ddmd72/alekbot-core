"""Which tone and role Lelik takes next on a companion call (decisions/lelik_manner.md): the ranker grades every one of
them against the talk so far, the best pair wins, and the persona texts of that pair go back to the relay."""
from typing import Optional, Sequence

from ..domain.request_context import RequestContext
from ..domain.voice_manner import Manner, MannerSlots, MannerTexts, MannerTurn, manner_request, manner_texts, pick_manner
from ..ports.quota_service import QuotaService
from ..ports.ranker_port import RankerPort
from ..utils.billed_scope import billed_scope


class LelikMannerService:

    def __init__(self, ranker: RankerPort, quota: Optional[QuotaService]) -> None:
        self._ranker = ranker
        self._quota = quota

    async def next_manner(self, user_id: str, account_id: str, turns: Sequence[MannerTurn], current: Manner,
                          slots: MannerSlots) -> tuple[Manner, MannerTexts]:
        """The manner after `turns` (the last one with the caller's words) and its texts for the call's `slots`.
        The ranking is billed to the account. Raises `RankingUnavailable` when the ranker cannot answer."""
        request = manner_request(turns, current)
        # The billed scope holds the ledger the ranker meters on; RequestContext alone opens none.
        async with RequestContext(user_id=user_id, account_id=account_id), billed_scope(
                self._quota, account_id, "lelik manner"):
            result = await self._ranker.rank(user_id, account_id, request)
        manner = pick_manner(result, current)
        return manner, manner_texts(manner, slots)
