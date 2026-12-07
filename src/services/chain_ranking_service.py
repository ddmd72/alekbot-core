"""ChainRankingService — at turn start, which playbook chains the owner's message calls for.

The cut (`domain/moment_cut.py`) lists every chain possible for the owner's message on the project's contours; one
`RankerPort.rank` call judges them all; the cutoff keeps the applicable ones, best first. When the engine is
unavailable nothing is chosen and the selection says why (the caller decides what to do then).

Public interface:
    ChainRankingService(ranker, playbook, cutoff)
    rank_turn_start(*, user_id, account_id, contours, purposes, history, owner_message) -> ChainSelection
"""
from __future__ import annotations

import time
from typing import Mapping, Sequence

from ..domain.chain_ranking_texts import (
    MOMENT_GRADES, MOMENTS_JUDGEMENT, PROJECT_TREE_TITLE, ROLE_TEXT, ROLE_TITLE, project_tree,
)
from ..domain.chain_selection import TURN_START_INPUT, ChainSelection, Cutoff
from ..domain.exceptions import RankingUnavailable
from ..domain.moment_cut import Contour, chain_item, cut
from ..domain.moment_playbook import MOMENT_TABLES, MomentPlaybook
from ..domain.moment_vocabulary import INPUTS
from ..domain.ranking import (
    ContextSection, ConversationTurn, RankingInput, RankingRequest, RankingTable, check_result,
)
from ..ports.ranker_port import RankerPort
from ..utils.logger import logger

_TABLE = "moments"


class ChainRankingService:

    def __init__(self, ranker: RankerPort, playbook: MomentPlaybook, cutoff: Cutoff) -> None:
        self._ranker = ranker
        self._playbook = playbook
        self._cutoff = cutoff

    async def rank_turn_start(
        self, *, user_id: str, account_id: str, contours: Sequence[Contour],
        purposes: Mapping[tuple[str, ...], str], history: Sequence[ConversationTurn], owner_message: str,
    ) -> ChainSelection:
        """Cut, rank once, keep the chains above the cutoff. No chain after the cut: an empty selection and no rank
        call. `RankingUnavailable`: an empty selection carrying the cause. Any other error propagates."""
        chains = cut(self._playbook, _TABLE, contours, TURN_START_INPUT)
        if not chains:
            return ChainSelection()
        request = RankingRequest(
            context=(
                ContextSection(ROLE_TITLE, ROLE_TEXT),
                ContextSection(PROJECT_TREE_TITLE, project_tree(contours, purposes)),
            ),
            history=tuple(history),
            open_turn="",
            input=RankingInput(kind=INPUTS[TURN_START_INPUT].phrase, text=owner_message),
            tables=(RankingTable(
                key=_TABLE, judgement=MOMENTS_JUDGEMENT, decision=MOMENT_TABLES[_TABLE], grades=MOMENT_GRADES,
                items=tuple(chain_item(chain, TURN_START_INPUT) for chain in chains),
            ),),
        )
        started = time.monotonic()
        try:
            result = await self._ranker.rank(user_id, account_id, request)
            check_result(request, result)
        except RankingUnavailable as e:
            logger.warning(f"[ChainRanking] unavailable user={user_id[:8]} chains={len(chains)}: {e}")
            return ChainSelection(unavailable=str(e))
        judged = result.judgements[_TABLE]
        cutoff = self._cutoff
        kept = [
            (chain, judged[chain.key].expected) for chain in chains
            if judged[chain.key].at_least(cutoff.outcome) >= cutoff.min_mass
        ]
        kept.sort(key=lambda pair: -pair[1])  # stable: ties keep cut order
        chosen = kept[:cutoff.max_chains]
        top = ", ".join(
            f"{chain.moment.tag}:{expected:.2f}/{judged[chain.key].at_least(cutoff.outcome):.2f}"
            for chain, expected in chosen
        )
        logger.info(
            f"[ChainRanking] user={user_id[:8]} chains={len(chains)} kept={len(chosen)} top={top} "
            f"ms={int((time.monotonic() - started) * 1000)}"
        )
        return ChainSelection(chains=tuple(chain for chain, _ in chosen))
