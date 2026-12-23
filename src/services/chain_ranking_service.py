"""ChainRankingService — at turn start, which playbook chains the owner's message calls for.

The cut (`domain/moment_cut.py`) lists every chain possible for the owner's message on the project's contours; one
`RankerPort.rank` call judges them all; the cutoff keeps the applicable ones, best first. When the engine is
unavailable nothing is chosen and the selection says why (the caller decides what to do then).

A piece's ranking keeps the chains that pass the cutoff's mass bar; the rank cut over moment files (`Cutoff`,
`cut_moments`) applies once per ranking: at run start on the merged chains of all pieces, in a run per call.

Card lists (`Moment.card_list`; Learning's own cards). All cards of a run stand in the one table and are judged in the
one call; the selection then takes the best card of each list on its own (`ListCutoff`), and the cards without a list by
the ordinary cutoff. One cutoff for run start and in a run; the fallback has its own (`fallback_list_cutoff`). A playbook
that holds a listed card needs a `list_cutoff`: without one the service is not built.

Code signals (`code_signal`). A run's pending signals ride every ranker call of the run as the `CODE SIGNALS` context
section (after PROJECT STATE, never the input), and each pending kind's card is one more chain of the same moments
table on the project's own contour (its input part the code-signal phrase), judged and cut like any other chain; a kind
with no pending signal has no chain, and a chain the run already pointed is left out (`exclude`). A call whose cut of
the piece is empty is still made when a signal chain is there. The kinds and their cards are the open registry
composition hands in (`signal_cards`, `code_signal.SignalCards`: the card kinds the registered coaching types declare); a
signal whose kind the registry does not hold is dropped, from the block and from the chains alike, so a service built
without a registry ranks no signal.

The Learning state (`learning_state`). The summary hook 1 made of a course at the run's start (the leading model's,
without what it is told of an older project block) rides every call as the `LEARNING STATE` section after `CODE
SIGNALS`, and ROLE names it in one sentence.

An optional fallback engine takes over for one piece when the primary raises `RankingUnavailable` (or its answer fails
`check_result`): the identical request goes to the fallback, whose answers are judged on its own cutoffs
(`fallback_cutoff`, `fallback_in_run_cutoff`), because a different engine scores on a different scale. Only
`RankingUnavailable` switches; any other error propagates. When both fail, nothing is placed for that piece.

Public interface:
    ChainRankingService(ranker, playbook, cutoff, in_run_cutoff=None, *, fallback=None, fallback_cutoff=None,
                        fallback_in_run_cutoff=None, signal_cards=None, list_cutoff=None,
                        fallback_list_cutoff=None)
    rank_run_start(*, user_id, account_id, contours, purposes, history, pieces, signals=(),
                   learning_state=()) -> ChainSelection
    rank_in_run(*, user_id, account_id, contours, purposes, history, piece, open_turn, alongside, exclude, signals=(),
                learning_state=()) -> ChainSelection
"""
from __future__ import annotations

import asyncio
import time
from typing import AbstractSet, Mapping, Optional, Sequence

from ..domain.chain_ranking_texts import (
    CODE_SIGNALS_TITLE, LEARNING_STATE_TITLE, MOMENT_GRADES, MOMENTS_JUDGEMENT, PROJECT_STATE_TITLE,
    PROJECT_TREE_TITLE, ROLE_TITLE, ContourState, code_signals_text, project_state, project_tree, role_text,
)
from ..domain.chain_selection import (
    ChainSelection, Cutoff, ListCutoff, RankedChain, chain_identity, merge_ranked,
)
from ..domain.exceptions import RankingUnavailable
from ..domain.code_signal import CodeSignal, SignalCards
from ..domain.moment_cut import Chain, Contour, chain_item_with, cut
from ..domain.moment_vocabulary import INPUTS
from ..domain.run_inputs import InputShape, RunInput
from ..domain.moment_playbook import MOMENT_TABLES, MomentPlaybook
from ..domain.ranking import (
    ContextSection, ConversationTurn, RankingInput, RankingRequest, RankingTable, check_result,
)
from ..ports.ranker_port import RankerPort
from ..utils.logger import logger

_TABLE = "moments"
_SIGNAL_INPUT = "code-signal"

_Engine = tuple[str, RankerPort, Cutoff, Optional[ListCutoff]]


class ChainRankingService:

    def __init__(self, ranker: RankerPort, playbook: MomentPlaybook, cutoff: Cutoff,
                 in_run_cutoff: Optional[Cutoff] = None, *, fallback: Optional[RankerPort] = None,
                 fallback_cutoff: Optional[Cutoff] = None,
                 fallback_in_run_cutoff: Optional[Cutoff] = None,
                 signal_cards: Optional[SignalCards] = None, list_cutoff: Optional[ListCutoff] = None,
                 fallback_list_cutoff: Optional[ListCutoff] = None) -> None:
        if fallback is not None and fallback_cutoff is None:
            raise ValueError("a fallback ranker needs its own fallback_cutoff")
        if any(moment.card_list is not None for moment in playbook.tables[_TABLE]):
            if list_cutoff is None:
                raise ValueError("a playbook with listed cards needs a list_cutoff")
            if fallback is not None and fallback_list_cutoff is None:
                raise ValueError("a fallback ranker needs its own fallback_list_cutoff for listed cards")
        self._ranker = ranker
        self._playbook = playbook
        self._cutoff = cutoff
        self._in_run_cutoff = in_run_cutoff or cutoff
        self._fallback = fallback
        self._fallback_cutoff = fallback_cutoff
        self._fallback_in_run_cutoff = fallback_in_run_cutoff or fallback_cutoff
        self._signal_cards = signal_cards if signal_cards is not None else SignalCards()
        self._list_cutoff = list_cutoff
        self._fallback_list_cutoff = fallback_list_cutoff

    def _engines(self, primary_cutoff: Cutoff, fallback_cutoff: Optional[Cutoff]) -> list[_Engine]:
        engines: list[_Engine] = [("primary", self._ranker, primary_cutoff, self._list_cutoff)]
        if self._fallback is not None and fallback_cutoff is not None:
            engines.append(("fallback", self._fallback, fallback_cutoff, self._fallback_list_cutoff))
        return engines

    async def rank_run_start(
        self, *, user_id: str, account_id: str, contours: Sequence[Contour],
        purposes: Mapping[tuple[str, ...], str], history: Sequence[ConversationTurn], pieces: Sequence[RunInput],
        states: Optional[Mapping[tuple[str, ...], ContourState]] = None, kept_lead: bool = False,
        signals: Sequence[CodeSignal] = (), learning_state: Sequence[str] = (),
    ) -> ChainSelection:
        """Rank each start piece whose chains (its cut and the pending signals' chains) are not empty, all calls at once, and merge the chains (one per contour
        and moment, the best score) under one rank cut: the fallback's cutoff when every ranked piece was ranked by the
        fallback, else the primary's. The owner's text, when present, is the open turn of every other piece and is not
        among their alongside inputs. A failed call leaves the chains of the others and sets `unavailable`; any other
        error propagates."""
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
                self._engines(self._cutoff, self._fallback_cutoff), states or {}, kept_lead, signals,
                learning_state,
            ))
        results = await asyncio.gather(*calls)
        causes = [cause for _, cause, _, _ in results if cause is not None]
        engines = {engine for _, _, _, engine in results if engine is not None}
        fallback = engines == {"fallback"}
        cutoff = self._fallback_cutoff if fallback and self._fallback_cutoff else self._cutoff
        selection = merge_ranked([group for group, _, _, _ in results], cutoff,
                                 self._fallback_list_cutoff if fallback else self._list_cutoff)
        logger.info(
            f"[ChainRanking] run user={user_id[:8]} pieces={len(pieces)} "
            f"calls={sum(1 for _, _, called, _ in results if called)} kept={len(selection.chains)}"
        )
        return ChainSelection(
            chains=selection.chains, kinds=selection.kinds, unavailable="; ".join(causes) if causes else None,
        )

    async def rank_in_run(
        self, *, user_id: str, account_id: str, contours: Sequence[Contour],
        purposes: Mapping[tuple[str, ...], str], history: Sequence[ConversationTurn], piece: RunInput,
        open_turn: str, alongside: Sequence[RunInput], exclude: AbstractSet[tuple[tuple[str, ...], str]],
        states: Optional[Mapping[tuple[str, ...], ContourState]] = None, kept_lead: bool = False,
        signals: Sequence[CodeSignal] = (), learning_state: Sequence[str] = (),
    ) -> ChainSelection:
        """Rank one tool result inside a run, leaving out the chains `exclude` names (already pointed in the run); the
        rank cut is the in-run cutoff of the engine that ranked it."""
        group, cause, _, engine = await self._rank_piece(
            user_id, account_id, contours, purposes, history, piece, open_turn, alongside, exclude,
            self._engines(self._in_run_cutoff, self._fallback_in_run_cutoff), states or {}, kept_lead, signals,
            learning_state,
        )
        fallback = self._fallback_in_run_cutoff
        cutoff = fallback if engine == "fallback" and fallback else self._in_run_cutoff
        selection = merge_ranked([group], cutoff,
                                 self._fallback_list_cutoff if engine == "fallback" else self._list_cutoff)
        return ChainSelection(chains=selection.chains, kinds=selection.kinds, unavailable=cause)

    async def _rank_piece(
        self, user_id: str, account_id: str, contours: Sequence[Contour], purposes: Mapping[tuple[str, ...], str],
        history: Sequence[ConversationTurn], piece: RunInput, open_turn: str, alongside: Sequence[RunInput],
        exclude: AbstractSet[tuple[tuple[str, ...], str]], engines: Sequence[_Engine],
        states: Mapping[tuple[str, ...], ContourState], kept_lead: bool, signals: Sequence[CodeSignal] = (),
        learning_state: Sequence[str] = (),
    ) -> tuple[list[RankedChain], Optional[str], bool, Optional[str]]:
        """(the chains past the engine cutoff's mass bar, best first by mass; the failure cause or None; whether a
        rank call was made; the engine whose answer was judged, None when none was). The rank cut is the caller's."""
        label = f"{piece.shape.value}:{piece.value or '-'}"
        signals = self._signal_cards.in_order(signals)
        own = [c for c in cut(self._playbook, _TABLE, contours, piece.value) if chain_identity(c) not in exclude]
        signal_chains = [c for c in self._signal_chains(contours, signals)
                         if chain_identity(c) not in exclude and c.key not in {o.key for o in own}]
        chains = own + signal_chains
        if not chains:
            logger.info(f"[ChainRanking] no chains user={user_id[:8]} input={label}")
            return [], None, False, None
        state_text = project_state(contours, states)
        role = role_text(piece.shape, open_turn=bool(open_turn), alongside=bool(alongside),
                         with_state=bool(state_text), kept_lead=kept_lead,
                         with_mode=any(c.mode is not None for c in contours),
                         with_children=any(len(c.path) > 1 for c in contours), with_signals=bool(signals),
                         with_learning_state=bool(learning_state))
        context = [
            ContextSection(ROLE_TITLE, role),
            ContextSection(PROJECT_TREE_TITLE, project_tree(contours, purposes)),
        ]
        if state_text:
            context.append(ContextSection(PROJECT_STATE_TITLE, state_text))
        if signals:
            context.append(ContextSection(CODE_SIGNALS_TITLE, code_signals_text(signals)))
        if learning_state:
            context.append(ContextSection(LEARNING_STATE_TITLE, "\n".join(learning_state)))
        kinds = {c.key: piece.kind for c in own} | {c.key: INPUTS[_SIGNAL_INPUT].phrase for c in signal_chains}
        request = RankingRequest(
            context=tuple(context),
            history=tuple(history),
            open_turn=open_turn,
            input=RankingInput(kind=piece.kind, text=piece.text),
            tables=(RankingTable(
                key=_TABLE, judgement=MOMENTS_JUDGEMENT, decision=MOMENT_TABLES[_TABLE], grades=MOMENT_GRADES,
                items=tuple(chain_item_with(chain, kinds[chain.key]) for chain in chains),
            ),),
            alongside=tuple(RankingInput(p.kind, p.text) for p in alongside),
        )
        started = time.monotonic()
        causes: list[str] = []
        result = None
        for position, (engine, ranker, cutoff, lists) in enumerate(engines):
            try:
                result = await ranker.rank(user_id, account_id, request)
                check_result(request, result)
                break
            except RankingUnavailable as e:
                result = None
                causes.append(f"{engine}: {e}")
                if position + 1 < len(engines):
                    logger.warning(
                        f"[ChainRanking] {engine} unavailable user={user_id[:8]} chains={len(chains)} "
                        f"input={piece.shape.value}: {e}; trying the {engines[position + 1][0]}"
                    )
                    continue
                cause = "; ".join(causes) if len(engines) > 1 else str(e)
                logger.warning(
                    f"[ChainRanking] unavailable user={user_id[:8]} chains={len(chains)} "
                    f"input={piece.shape.value}: {cause}"
                )
                return [], cause, True, None
        if result is None:
            raise RuntimeError("no ranking engine configured")
        judged = result.judgements[_TABLE]
        passed = []
        for chain in chains:
            bar = lists.in_list if lists is not None and chain.moment.card_list is not None else cutoff
            judgement = judged[chain.key]
            mass = judgement.at_least(bar.outcome)
            if mass >= bar.min_mass:
                passed.append(RankedChain(chain, judgement.expected, kinds[chain.key], mass))
        passed.sort(key=lambda r: (-r.mass, -r.expected))
        top = ", ".join(f"{r.chain.moment.tag}:{r.expected:.2f}/{r.mass:.2f}" for r in passed)
        logger.info(
            f"[ChainRanking] user={user_id[:8]} input={piece.shape.value} chains={len(chains)} passed={len(passed)} "
            f"top={top} state_chars={len(state_text)} signals={len(signals)} "
            f"ms={int((time.monotonic() - started) * 1000)} "
            f"engine={engine}"
        )
        return passed, None, True, engine

    def _signal_chains(self, contours: Sequence[Contour], signals: Sequence[CodeSignal]) -> list[Chain]:
        """The chains of the pending kinds' cards on the project's own contour (the first): the cut of the code-signal
        input, kept to the cards of the kinds `signals` holds. None without a signal or a contour."""
        if not signals or not contours:
            return []
        cards = {card for card in (self._signal_cards.card_of(s.kind) for s in signals) if card is not None}
        return [c for c in cut(self._playbook, _TABLE, contours[:1], _SIGNAL_INPUT) if c.moment.path in cards]
