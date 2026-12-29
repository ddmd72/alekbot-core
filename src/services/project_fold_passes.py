"""Runs the passes of a project fold (`domain/project_fold_pass.py`;
docs/04_solution_strategy/decisions/project_fold_passes.md), between the fold's own writes and its archive and cut.

The passes of a project are those its type's policy names, in that order (`Gardener.passes`, `domain/project_policy.py`); the requests of one side by side, since each reads the prefix the fold's call has just read or
written and waits for no other. What a pass asks is stored with the pending fold before it is asked, and each answer as it comes:
once a part of a pass is written, the records no longer tell what had been asked, and a process that died must not pay for an
answer it had. A request without an answer is settled too, so a delivery after this one goes on to the cut. What is written twice
is the pass's own to refuse (`FoldPass.write`).

A pass is never worth a fold: whatever it raises, or takes too long over, is logged and the next one runs. One that a single
request can no longer be made for in the time left asks nothing, and its log line says so. Two things alone end the delivery:
the fold is not the pending one any more (`FoldOvertaken`: another delivery has cut it), and the process going down.

Public interface:
    AskPass                     (user id, account id, slug, seqs, call) -> the answer; raises when there is none
    ProjectFoldPasses(store, passes, ask, call_timeout_s, policy_of)          `passes`: all the program has
        .run(fold)
"""
from __future__ import annotations

import asyncio
from functools import partial
from typing import Any, Awaitable, Callable, List, Mapping, Optional, Sequence

from ..domain.project_fold_pass import Answered, FoldOvertaken, FoldPass, PassCall, PassedFold
from ..domain.project_policy import PolicyOf
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger

# The longest a pass may take over what it asks, and over what it writes: as long as the records of the fold's own answer.
PASS_STEP_TIMEOUT_S = 120.0

AskPass = Callable[[str, Optional[str], str, Sequence[int], PassCall], Awaitable[Mapping[str, Any]]]


class ProjectFoldPasses:
    def __init__(self, store: ProjectStorePort, passes: Sequence[FoldPass], ask: AskPass, call_timeout_s: float,
                 policy_of: PolicyOf) -> None:
        self._store = store
        self._passes = tuple(passes)
        self._ask = ask
        self._call_timeout_s = call_timeout_s
        self._policy_of = policy_of

    async def run(self, fold: PassedFold) -> None:
        had = {one.name: one for one in self._passes}
        for name in self._policy_of(fold.project.template).gardener.passes:
            try:
                await self._one(fold, had[name])
            except FoldOvertaken:
                raise
            except Exception as e:
                logger.error("[ProjectFold] %s: pass %s came to nothing, or not to all: %s: %s", fold.project.slug, name,
                             type(e).__name__, e, exc_info=True)

    async def _one(self, fold: PassedFold, one: FoldPass) -> None:
        where = (fold.user_id, fold.project.slug, fold.fold_id, one.name)
        asked = await self._store.fold_requests(*where)
        if not asked:
            requests = await asyncio.wait_for(one.requests(fold.user_id, fold.project, fold.moment), PASS_STEP_TIMEOUT_S)
            if not requests:
                return
            if not await self._store.save_fold_requests(*where, requests):
                raise FoldOvertaken()
            asked = await self._store.fold_requests(*where)     # as stored: another delivery may have been first
        left = fold.left()
        fits = left >= self._call_timeout_s
        if not fits and not all(a.settled for a in asked):
            logger.error("[ProjectFold] %s: pass %s asks no more, %ds left are under one call", fold.project.slug, one.name, int(left))

        async def answer(place: int) -> Optional[Mapping[str, Any]]:
            held = asked[place]
            if held.settled or not fits:
                return held.answer
            found: Optional[Mapping[str, Any]] = None
            try:
                found = await asyncio.wait_for(self._ask(
                    fold.user_id, fold.account_id, fold.project.slug, fold.seqs,
                    PassCall(held.request.text, partial(one.read, fold.project), one.spend, left)), left)
            except Exception as e:
                logger.error("[ProjectFold] %s: pass %s, request %s has no answer: %s: %s", fold.project.slug, one.name,
                             held.request.name or place + 1, type(e).__name__, e)
            try:
                pending = await self._store.settle_fold_request(*where, place, found)
            except Exception as e:      # the answer is at hand; only a delivery after this one would ask for it again
                logger.warning("[ProjectFold] %s: pass %s, an answer is not stored: %s: %s", fold.project.slug, one.name,
                               type(e).__name__, e)
                return found
            if not pending:
                raise FoldOvertaken()
            return found

        # every one is waited for, so that no call goes on behind the cut
        answers = await asyncio.gather(*(answer(place) for place in range(len(asked))), return_exceptions=True)
        answered: List[Answered] = []
        for held, found in zip(asked, answers):
            if isinstance(found, BaseException):
                raise found
            if found is not None:
                answered.append((held.request, found))
        if not answered:
            logger.error("[ProjectFold] %s: pass %s has no answer; nothing of it is written", fold.project.slug, one.name)
            return
        done = await asyncio.wait_for(one.write(fold.user_id, fold.project, fold.moment, tuple(answered)), PASS_STEP_TIMEOUT_S)
        logger.info("[ProjectFold] %s: pass %s asked=%d answered=%d written=%d already=%d refused=%d broken=%d", fold.project.slug,
                    one.name, len(asked), len(answered), done.written, done.already, done.refused, done.broken)
