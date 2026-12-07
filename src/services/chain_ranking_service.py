"""ChainRankingService — at turn start, which playbook chains the owner's message calls for.

The cut (`domain/moment_cut.py`) lists every chain possible for the owner's message on the project's contours; one
`RankerPort.rank` call judges them all; the cutoff keeps the applicable ones, best first. When the engine is
unavailable nothing is chosen and the selection says why (the caller decides what to do then).

Public interface:
    ChainRankingService(ranker, playbook, cutoff)
    rank_turn_start(*, user_id, account_id, contours, purposes, history, owner_message) -> ChainSelection
    rank_run_start(*, user_id, account_id, contours, purposes, history, pieces) -> ChainSelection
    rank_in_run(*, user_id, account_id, contours, purposes, history, piece, open_turn, alongside, exclude)
        -> ChainSelection
"""
from __future__ import annotations

import asyncio
import time
from typing import AbstractSet, Mapping, Optional, Sequence

from ..domain.chain_ranking_texts import (
    MOMENT_GRADES, MOMENTS_JUDGEMENT, PROJECT_TREE_TITLE, ROLE_TEXT, ROLE_TITLE, project_tree, role_text,
)
from ..domain.chain_selection import (
    TURN_START_INPUT, ChainSelection, Cutoff, RankedChain, chain_identity, merge_ranked,
)
from ..domain.exceptions import RankingUnavailable
from ..domain.moment_cut import Contour, chain_item, chain_item_with, cut
from ..domain.run_inputs import InputShape, RunInput
from ..domain.moment_playbook import MOMENT_TABLES, MomentPlaybook
from ..domain.moment_vocabulary import INPUTS
from ..domain.ranking import (
    ContextSection, ConversationTurn, RankingInput, RankingRequest, RankingTable, check_result,
)
from ..ports.ranker_port import RankerPort
from ..utils.logger import logger

_TABLE = "moments"


class ChainRankingService:

    def __init__(self, ranker: RankerPort, playbook: MomentPlaybook, cutoff: Cutoff,
                 in_run_cutoff: Optional[Cutoff] = None) -> None:
        self._ranker = ranker
        self._playbook = playbook
        self._cutoff = cutoff
        self._in_run_cutoff = in_run_cutoff or cutoff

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

    async def rank_run_start(
        self, *, user_id: str, account_id: str, contours: Sequence[Contour],
        purposes: Mapping[tuple[str, ...], str], history: Sequence[ConversationTurn], pieces: Sequence[RunInput],
    ) -> ChainSelection:
        """Rank each start piece whose cut is not empty, all calls at once, and merge the chains (one per contour
        and moment, the best score, one cap). The owner's text, when present, is the open turn of every other piece
        and is not among their alongside inputs. A failed call leaves the chains of the others and sets
        `unavailable`; any other error propagates."""
        owner = next((p for p in pieces if p.shape is InputShape.OWNER_TEXT), None)
        others = [p for p in pieces if p is not owner]
        calls = []
        for piece in pieces:
            if piece is owner:
                open_turn, alongside = "", others
            else:
                open_turn = owner.text if owner else ""
                alongside = [p for p in others if p is not piece]
            calls.append(self._rank_piece(
                user_id, account_id, contours, purposes, history, piece, open_turn, alongside, frozenset(),
                self._cutoff,
            ))
        results = await asyncio.gather(*calls)
        causes = [cause for _, cause, _ in results if cause is not None]
        selection = merge_ranked([group for group, _, _ in results], self._cutoff.max_chains)
        logger.info(
            f"[ChainRanking] run user={user_id[:8]} pieces={len(pieces)} "
            f"calls={sum(1 for _, _, called in results if called)} kept={len(selection.chains)}"
        )
        return ChainSelection(
            chains=selection.chains, kinds=selection.kinds, unavailable="; ".join(causes) if causes else None,
        )

    async def rank_in_run(
        self, *, user_id: str, account_id: str, contours: Sequence[Contour],
        purposes: Mapping[tuple[str, ...], str], history: Sequence[ConversationTurn], piece: RunInput,
        open_turn: str, alongside: Sequence[RunInput], exclude: AbstractSet[tuple[tuple[str, ...], str]],
    ) -> ChainSelection:
        """Rank one tool result inside a run, leaving out the chains `exclude` names (already pointed in the run)."""
        group, cause, _ = await self._rank_piece(
            user_id, account_id, contours, purposes, history, piece, open_turn, alongside, exclude,
            self._in_run_cutoff,
        )
        selection = merge_ranked([group], self._in_run_cutoff.max_chains)
        return ChainSelection(chains=selection.chains, kinds=selection.kinds, unavailable=cause)

    async def _rank_piece(
        self, user_id: str, account_id: str, contours: Sequence[Contour], purposes: Mapping[tuple[str, ...], str],
        history: Sequence[ConversationTurn], piece: RunInput, open_turn: str, alongside: Sequence[RunInput],
        exclude: AbstractSet[tuple[tuple[str, ...], str]], cutoff: Cutoff,
    ) -> tuple[list[RankedChain], Optional[str], bool]:
        """(kept chains, the failure cause or None, whether a rank call was made)."""
        label = f"{piece.shape.value}:{piece.value or '-'}"
        chains = [c for c in cut(self._playbook, _TABLE, contours, piece.value) if chain_identity(c) not in exclude]
        if not chains:
            logger.info(f"[ChainRanking] no chains user={user_id[:8]} input={label}")
            return [], None, False
        role = role_text(piece.shape, open_turn=bool(open_turn), alongside=bool(alongside))
        request = RankingRequest(
            context=(
                ContextSection(ROLE_TITLE, role),
                ContextSection(PROJECT_TREE_TITLE, project_tree(contours, purposes)),
            ),
            history=tuple(history),
            open_turn=open_turn,
            input=RankingInput(kind=piece.kind, text=piece.text),
            tables=(RankingTable(
                key=_TABLE, judgement=MOMENTS_JUDGEMENT, decision=MOMENT_TABLES[_TABLE], grades=MOMENT_GRADES,
                items=tuple(chain_item_with(chain, piece.kind) for chain in chains),
            ),),
            alongside=tuple(RankingInput(p.kind, p.text) for p in alongside),
        )
        started = time.monotonic()
        try:
            result = await self._ranker.rank(user_id, account_id, request)
            check_result(request, result)
        except RankingUnavailable as e:
            logger.warning(
                f"[ChainRanking] unavailable user={user_id[:8]} chains={len(chains)} input={piece.shape.value}: {e}"
            )
            return [], str(e), True
        judged = result.judgements[_TABLE]
        kept = [
            (chain, judged[chain.key].expected) for chain in chains
            if judged[chain.key].at_least(cutoff.outcome) >= cutoff.min_mass
        ]
        kept.sort(key=lambda pair: -pair[1])
        chosen = kept[:cutoff.max_chains]
        top = ", ".join(
            f"{chain.moment.tag}:{expected:.2f}/{judged[chain.key].at_least(cutoff.outcome):.2f}"
            for chain, expected in chosen
        )
        logger.info(
            f"[ChainRanking] user={user_id[:8]} input={piece.shape.value} chains={len(chains)} kept={len(chosen)} "
            f"top={top} ms={int((time.monotonic() - started) * 1000)}"
        )
        return [RankedChain(chain, expected, piece.kind) for chain, expected in chosen], None, True
