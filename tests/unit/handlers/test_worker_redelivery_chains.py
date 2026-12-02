"""Chains delivered more than once (P15 part 2, card G): the Telegram intake (G2) and
an owner's click on a review question (G3). The email-indexing chain (G4) is in `test_worker_redelivery_email_indexing.py`
(it builds the production graph, so it is `slow`).

Every delivery goes through the redelivery world (`tests/support/redelivery_world.py`): the real `WorkerHandler` and its
claim store on an `EvalDb`, two names the claim does not merge (`t-1`, `t-2`), one after the other or under
`asyncio.gather`. The service under test sits on a second `EvalDb` (the review world's in G3):
the world builds its own database inside `RedeliveryWorld.__init__`, before the service can be built on it. Two
databases are harmless here: the claims and the service's data never meet in one transaction.

Defects pinned as strict xfails (arbiter-confirmed): P15-D12 (a concurrent double click applies the
answer twice: a second owner-trail entry on the fact and doubled answer counters; the message the owner sees is
correct). Every strict xfail checks its precondition with `require` (a failed one reports FAILED, never the expected
failure); only its outcome is a bare `assert`.
"""
from datetime import timedelta
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch


from src.adapters.telegram.webhook_adapter import TelegramWebhookAdapter
from src.domain.auth import IAMDecision
from src.domain.entities import ExpiryKind
from src.domain.fact_review_answer_kind import AnswerKind
from src.domain.fact_review_answers import option_id
from src.domain.fact_review_language import fact_question_message
from src.domain.fact_review_question import FACT_QUESTION_KIND, FactReviewQuestion, QuestionStatus
from src.domain.fact_review_reasons import answer_reason
from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.language import LanguageCode
from src.domain.messaging import MessageRef
from src.domain.owner_timezone import ResolvedOwnerZone
from src.domain.user import UserProfile
from src.ports.platform_auth_port import PlatformAuthPort
from src.services.fact_answer_service import FactAnswerService
from src.services.fact_question_texts import FactQuestionTexts
from src.services.interactive_choice_service import InteractiveChoiceService
from tests.support.fact_kit import ACC, USER as REVIEW_USER
from tests.support.fact_lifecycle_world import NOW
from tests.support.fact_review_world import ReviewWorld
from tests.support.recording_task_queue import make_task_queue
from tests.support.redelivery_world import (
    RedeliveryWorld, Rendezvous, deliver, deliver_twice, require,
)

D12 = ("P15-D12: a concurrent double click applies the answer twice (a second owner-trail entry, doubled answer "
       "counters); owner decision")


# ================================================================================================ G2: Telegram intake

TELEGRAM_UPDATE = {"update_id": 611, "message": {"message_id": 31, "date": 1700000000,
                   "chat": {"id": 1, "type": "private"}, "from": {"id": 1, "is_bot": False, "first_name": "U"},
                   "text": "call dad"}}


class TestTelegramIntakeTwice:
    async def test_the_same_telegram_update_twice_is_one_queued_task(self):
        """Telegram delivers one update twice (its own retry): the webhook names the `telegram_update` task after the
        update id (`webhook_adapter.py:146-156`, `dedup_key=f"telegram::{update_id}"` at `:154`), Cloud Tasks refuses the
        second create (`ALREADY_EXISTS` → `None`), and both answers are 200. Nothing runs inline.

        Regression: `dedup_key=` dropped (no test pinned it): every Telegram retry becomes a second chat turn. The
        gathered case is the same: Cloud Tasks refuses a used name whatever the timing (`recording_task_queue.py:1-10`
        models it, under a lock). The adapter is built as `tests/unit/adapters/test_telegram_queued_updates.py:23-48`
        builds it (`request` / `jsonify` patched: Quart's context-locals); its constructor fillers are never read."""
        queue, client = make_task_queue()
        dedup = MagicMock()
        dedup.try_mark_processed = AsyncMock(return_value=True)
        adapter = TelegramWebhookAdapter(token="1:abc", webhook_secret="s", dedup_store=dedup,
                                         session_store=MagicMock(), conversation_handler=AsyncMock(),
                                         iam_service=AsyncMock(), task_queue=queue)
        adapter._verify_webhook_signature = AsyncMock(return_value=True)  # type: ignore[method-assign]
        inline: List[Any] = []

        async def process(message: Any, update_id: Optional[int] = None) -> None:
            inline.append(update_id)

        adapter._process_message = process  # type: ignore[method-assign]
        req = MagicMock()
        req.get_json = AsyncMock(return_value=TELEGRAM_UPDATE)

        with patch("src.adapters.telegram.webhook_adapter.request", new=req), \
                patch("src.adapters.telegram.webhook_adapter.jsonify", side_effect=lambda x: x):
            first = await adapter._handle_telegram_update()
            second = await adapter._handle_telegram_update()

        assert first == second == ({"ok": True}, 200)
        assert client.worker_tasks() == [("telegram_update", {"task_type": "telegram_update", "update": TELEGRAM_UPDATE})]
        assert inline == []


# ================================================================================================ G3: interactive choice

ZONE = "Europe/Berlin"
FACT = "User plays tennis on Sundays."
REVIEW_CHANNEL = "C1"
CLICK = NOW + timedelta(hours=1)
INTERACTIVE = "interactive_choice"


class FixedZones:
    """The owner-zone resolver's answer for every account."""

    async def resolve(self, account_id: str) -> ResolvedOwnerZone:
        return ResolvedOwnerZone(REVIEW_USER, ZONE)


class AllowU1(PlatformAuthPort):
    """The identity check (fake shape of `tests/unit/services/test_interactive_choice_service.py:36-48`): Slack user `U1`
    is the review world's user; anyone else is rejected."""

    async def authorize(self, platform: str, platform_user_id: Optional[str] = None) -> IAMDecision:
        if (platform, platform_user_id) == ("slack", "U1"):
            return IAMDecision(action="allow", user=UserProfile(user_id=REVIEW_USER, account_id=ACC))
        return IAMDecision(action="reject", message="Register first")


class Click:
    """A stale fact, its question `q1` asked on Slack at `ref` and current in the review state, and the services that
    answer a click: `FactAnswerService` as `tests/unit/services/test_fact_answer_service.py:98-105` builds it (zone
    Europe/Berlin) under `InteractiveChoiceService`, handed to the redelivery world's handler (module docstring: claims on
    `world.db`, review data on `review.store.db`)."""

    def __init__(self, review: ReviewWorld, fact_id: str, ref: MessageRef) -> None:
        self.review = review
        self.fact_id = fact_id
        self.ref = ref
        texts = FactQuestionTexts(review.language, review.localization, review.review_store, review.counters,
                                  LanguageCode.EN, clock=review.clock)
        self.answers = FactAnswerService(
            fact_updates=review.store.adapter, repo=review.repo, review_store=review.review_store,
            counters=review.counters, task_queue=review.queue, session_store=review.session_store, texts=texts,
            interactive=review.interactive, owner_zones=FixedZones(), clock=review.clock,
            bio_cache=review.bio,
        )
        self.world = RedeliveryWorld(interactive_choice=InteractiveChoiceService(
            AllowU1(), {self.answers.kind: self.answers}, review.interactive))
        self.payload = self.world.payload(INTERACTIVE, **InteractiveChoice(
            binding=InteractiveBinding(kind=FACT_QUESTION_KIND, id="q1"), option_id=option_id(AnswerKind.STILL_TRUE),
            platform="slack", platform_user_id="U1", message_ref=ref, at=CLICK,
        ).to_payload())

    @property
    def fact(self) -> dict:
        return dict(self.review.docs[self.fact_id])

    @property
    def question(self) -> dict:
        return dict(self.review.question_docs["q1"])

    def next_tasks(self) -> List[dict]:
        return [body for task_type, body in self.review.enqueued if task_type == "fact_review"]

    async def button_answers(self) -> int:
        """The account's `answered_by_button` count on the click's (UTC) day."""
        rows = [row for row in await self.review.counters.for_day(CLICK.date()) if row.account_id == ACC]
        return sum(row.answered_by_button for row in rows)

    def owner_sees_one_answer(self, answers: List[Any]) -> bool:
        """What the owner sees after two deliveries: both `shown`, the question closed at the click, one next question
        released, the message showing the chosen option without its controls."""
        shown = self.review.interactive.shown.get(self.ref)
        return (answers == [({"status": "shown"}, 200)] * 2
                and (self.question["status"], self.question["closed_at"]) == ("closed", CLICK)
                and [t["mode"] for t in self.next_tasks()] == ["next"]
                and shown is not None
                and (shown.chosen_option_id, shown.keep_options) == (option_id(AnswerKind.STILL_TRUE), False))



async def _click() -> Click:
    """As `question_on` (`test_fact_answer_service.py:108-127`, re-declared): the question was posted on Slack first, at
    the ref stored on it."""
    review = ReviewWorld()
    fact_id = await review.seed_stale(FACT, expiry_kind=ExpiryKind.HORIZON, ttl_days=14,
                                      reported_date=NOW - timedelta(days=60))
    await review.seed_state(account_id=ACC, current_question_id="q1", sent=1, sent_on=NOW.date())
    fields: Dict[str, Any] = dict(question_id="q1", account_id=ACC, user_id=REVIEW_USER, fact_id=fact_id,
                                  quoted_text=review.docs[fact_id]["text"])
    draft = FactReviewQuestion(queue_key=NOW, queued_at=NOW, fallback="revive", **fields)
    texts = FactQuestionTexts(review.language, review.localization, review.review_store, review.counters,
                              LanguageCode.EN, clock=review.clock)
    labels = await texts.labels_for(REVIEW_USER, ACC)
    ref = await review.interactive.post("slack", REVIEW_CHANNEL, fact_question_message(draft, labels))
    await review.seed_question(QuestionStatus.ASKED, message_ref=ref, **fields)
    return Click(review, fact_id, ref)


def _still_true_once(click: Click, before: dict) -> None:
    """The fact after one `still_true` (`fact_review_answers.py:146,165`): current again in place (no new version), the
    stale mark cleared, `reported_date` the click, a horizon ending after the click, one more trail entry, under the
    owner with the button's reason. (The horizon's length is the write path's to count, from its own clock: pinned by
    `test_fact_answer_service.py::test_still_true_uses_the_answers_moment_for_the_evidence_the_horizon_and_the_close`.)"""
    fact = click.fact
    assert set(click.review.docs) == {click.fact_id}
    assert (fact["state"], fact["stale_since"], fact["reported_date"]) == ("current", None, CLICK)
    assert fact["expiry_kind"] == "horizon" and fact["expires_at"] > CLICK
    assert len(fact["lifecycle_events"]) == len(before["lifecycle_events"]) + 1
    event = fact["lifecycle_events"][-1]
    assert (event["actor"], event["reason"]) == ("owner", answer_reason(AnswerKind.STILL_TRUE, "q1", "button"))


class TestInteractiveChoiceTwice:
    """`_handle_interactive_choice` (`worker_handler.py:1339-1353`) → `InteractiveChoiceService.handle`
    (`interactive_choice_service.py:35-49`) → `FactAnswerService.handle` (`fact_answer_service.py:228-272`): an open
    question takes `apply` (`:92-158`; the question read through `_question` → `review_store.get_questions`
    `:396-397`, the fact through `_asked_fact`, a preconditioned write, `close_question`); a closed one shows its answer."""

    async def test_the_same_click_delivered_twice_applies_the_answer_once(self):
        """`t-1` applies `still_true` and closes q1; `t-2` finds q1 closed and shows its answer again, writing nothing.

        Regression: a closed question answered again (a second version or trail entry, a second release of the next
        question), or a redelivery that wipes the shown answer."""
        click = await _click()
        before = click.fact

        first = await deliver(click.world.handler, click.payload, "t-1")
        fact_after_first, question_after_first = click.fact, click.question
        second = await deliver(click.world.handler, click.payload, "t-2")

        assert first == second == ({"status": "shown"}, 200)
        _still_true_once(click, before)
        assert click.fact == fact_after_first
        assert click.question == question_after_first
        assert (click.question["status"], click.question["closed_at"], click.question["answer"]) == (
            "closed", CLICK, AnswerKind.STILL_TRUE.value)
        assert [t["mode"] for t in click.next_tasks()] == ["next"]
        assert await click.button_answers() == 1
        shown = click.review.interactive.shown[click.ref]
        assert (shown.chosen_option_id, shown.keep_options) == (option_id(AnswerKind.STILL_TRUE), False)

    async def test_the_same_click_delivered_twice_concurrently_applies_the_answer_once(self):
        """Both deliveries read q1 open and the fact stale, then both write: the second `apply_fact_update` is accepted
        (a second owner-trail entry, `current→current`), its close is refused (`fact_answer_service.py:149`), and `apply`
        still refreshes the cache, counts the answer and returns APPLIED (`:150-153`). What the owner sees is right.

        Interleaving: `Rendezvous.wrap(answers, "_asked_fact")`, right after `is_open` (the question read is a
        `get_all`, which `EvalDb` never yields on). Preconditions (today and after the fix): both applies held an open
        question at once (`rv.met`, no stall), and the owner sees one answer (both `shown`, q1 closed at the click, one
        next question, the chosen option without controls). Outcome: one trail entry more than before, one button
        answer counted. Control: the sequential double click above. Flipping fix: close the question before the fact
        write (or make the fact write conditional on the question still being open, in the same transaction) and stop
        when the close is refused."""
        click = await _click()
        before = click.fact
        rv = Rendezvous()
        rv.wrap(click.answers, "_asked_fact")

        twice = await deliver_twice(click.world.handler, click.payload, gathered=True, rendezvous=rv)

        twice.reraise()
        require(twice.overlapped and rv.met and not rv.stalled, "both applies held an open question at once")
        require(click.owner_sees_one_answer(twice.answers), "the owner sees one answer, shown twice")
        assert len(click.fact["lifecycle_events"]) == len(before["lifecycle_events"]) + 1
        assert await click.button_answers() == 1
