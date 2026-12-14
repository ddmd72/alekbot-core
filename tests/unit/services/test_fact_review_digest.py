"""`FactReviewService.run`: the weekly digest and the `undigested_since` mark that makes it due (Facts S4 · T8d2, plan §3.11,
§3.17; S4-D8).

The plain service on the review world with the scripted consolidation agent of the T8b tests: the real review store,
repository, counters, session store, `FactAnswerService`, texts and owner zone over one evaluating Firestore fake. The digest
goes out through the world's recording channel (`notify_raw`); assertions are on the text it received, the stored state,
the stored claim documents and the session history. NOW is 2026-10-23 07:30 UTC (a Friday, ISO week 43), 08:30 in Lisbon."""
from datetime import datetime, timedelta
from typing import Any, List

import pytest

from src.domain.entities import FactState
from src.domain.fact_review_answer_kind import AnswerKind
from src.domain.fact_review_question import QuestionStatus
from src.domain.fact_review_task import FactReviewTask
from src.domain.ui_messages import UIMessage
from src.infrastructure.fact_review_scope import FactReviewScope
from tests.support.fact_kit import ACC, USER as ANSWERER
from tests.support.fact_lifecycle_world import NOW
from tests.support.fact_review_world import ReviewWorld
from tests.unit.services.test_fact_answer_service import question_on, service as answer_service, stale_fact
from tests.unit.services.test_fact_review_selection import (
    PT_LABELS, USER, Rig, asked, current, evidence, on, stale,
)
from tests.unit.services.test_fact_review_timeouts import timing_out

DAY = timedelta(days=1)
EN_FOOTER = "To bring one back, tell me in chat that it is still true."
EN_HEADER = "Facts I put aside this week:"
PT = {
    **PT_LABELS,
    UIMessage.MEMORY_DIGEST_ARCHIVED.value: "já não é verdade",
    UIMessage.MEMORY_DIGEST_INVALIDATED.value: "nunca foi verdade",
}


def event(at: datetime, actor: str, to: str = "archived") -> dict:
    return {"at": at, "from": "current", "to": to, "actor": actor, "reason": "code-built reason"}


async def closed(world: ReviewWorld, text: str, actor: str = "review", days_ago: float = 1,
                 state: FactState = FactState.ARCHIVED, **over: Any) -> str:
    """A fact set aside `days_ago` days before the world's now, its last trail entry under `actor`."""
    at = world.now - timedelta(days=days_ago)
    return await world.seed(text, state=state, valid_to=at, lifecycle_events=[event(at, actor, state.value)], **over)


async def due_world(**state: Any) -> ReviewWorld:
    """A world whose owner has a channel and an account due for a digest: something was set aside three days ago."""
    world = ReviewWorld()
    await world.notification_state.save_primary(USER, "slack", "D1")
    state.setdefault("undigested_since", NOW - 3 * DAY)
    state.setdefault("last_digest_at", NOW - 8 * DAY)
    await world.seed_state(account_id=ACC, **state)
    return world


def digests(world: ReviewWorld) -> List[str]:
    return [text for _, _, text in world.channels.sent]


def lines_of(text: str) -> List[str]:
    return text.split("\n")


# ------------------------------------------------------------------------------------------------ the weekly digest

class TestUndigestedSince:
    """Whatever sets a fact aside marks the account, once: the first instant stays until a digest clears it."""

    async def _state(self, world: ReviewWorld):
        return await world.review_store.get_state(ACC)

    async def test_a_review_pass_that_sets_a_fact_aside_marks_the_account(self):
        # P2 revised (P2-2): evidence backs no archive; the pass sets the fact aside by an invalidation it backs, which
        # marks the account the same way (pass_set_aside)
        world = ReviewWorld()
        await world.seed_state(account_id=ACC)
        fact = await stale(world, "Alex keeps a weight log", NOW - timedelta(days=3))
        proof = await evidence(world, "Alex returned the last library book and closed the card")
        r = Rig(world)

        async def play(task: FactReviewTask, scope: FactReviewScope) -> None:
            result = await scope.update_fact({"fact_id": fact, "updates": {"state": "invalidated"}, "basis": on(proof)})
            assert result["status"] == "updated", result

        r.agent.play = play
        await r.run()

        assert world.docs[fact]["state"] == "invalidated"
        assert (await self._state(world)).undigested_since == NOW

    async def test_a_review_pass_that_only_revives_marks_nothing(self):
        world = ReviewWorld()
        await world.seed_state(account_id=ACC)
        fact = await stale(world, "Alex keeps a weight log", NOW - timedelta(days=3))
        proof = await evidence(world, "Alex weighed in at the Iron Temple gym this morning")
        r = Rig(world)

        async def play(task: FactReviewTask, scope: FactReviewScope) -> None:
            await scope.update_fact({"fact_id": fact, "updates": {"state": "current", "expiry": {"kind": "horizon", "days": 30}},
                                     "basis": on(proof)})

        r.agent.play = play
        await r.run()

        assert world.docs[fact]["state"] == "current" and (await self._state(world)).undigested_since is None

    async def test_a_timeout_that_archives_marks_the_account_and_one_that_revives_does_not(self):
        world = ReviewWorld()
        await world.seed_state(account_id=ACC)
        keep = await current(world, "Alex reads at the Example Library")
        drop = await current(world, "Alex plans a weekend in Coimbra")
        await timing_out(world, "q-keep", keep, status=QuestionStatus.ASKED, fallback="revive")
        await Rig(world).run()
        assert (await self._state(world)).undigested_since is None

        await timing_out(world, "q-drop", drop, status=QuestionStatus.ASKED, fallback="archive")
        await Rig(world).run()

        assert world.docs[drop]["state"] == "archived"
        assert (await self._state(world)).undigested_since == NOW

    @pytest.mark.parametrize("kind, marks", [
        (AnswerKind.ENDED, True), (AnswerKind.NEVER, True), (AnswerKind.STILL_TRUE, False), (AnswerKind.DONT_KNOW, False),
    ])
    async def test_an_owner_answer_marks_the_account_when_it_sets_the_fact_aside(self, kind, marks):
        world = ReviewWorld()
        await world.seed_state(account_id=ACC)
        fact = await stale_fact(world)
        await question_on(world, fact)

        await answer_service(world).apply(ACC, ANSWERER, "q1", kind, "digit", NOW)

        assert ((await self._state(world)).undigested_since == NOW) is marks

    async def test_a_dont_know_answer_on_a_question_that_archives_marks_the_account(self):
        world = ReviewWorld()
        await world.seed_state(account_id=ACC)
        fact = await stale_fact(world)
        await asked(world, "q1", fact, fallback="archive")

        await answer_service(world).apply(ACC, USER, "q1", AnswerKind.DONT_KNOW, "digit", NOW)

        assert world.docs[fact]["state"] == "archived" and (await self._state(world)).undigested_since == NOW

    async def test_a_second_close_keeps_the_first_instant(self):
        world = ReviewWorld()
        await world.seed_state(account_id=ACC)
        first = await stale_fact(world, "Alex keeps a weight log")
        second = await stale_fact(world, "Alex plans a weekend in Coimbra")
        await question_on(world, first, question_id="q1")
        await question_on(world, second, question_id="q2")
        at = NOW + timedelta(hours=5)

        await answer_service(world).apply(ACC, ANSWERER, "q1", AnswerKind.NEVER, "digit", NOW)
        await answer_service(world).apply(ACC, ANSWERER, "q2", AnswerKind.ENDED, "button", at)

        assert (await self._state(world)).undigested_since == NOW

