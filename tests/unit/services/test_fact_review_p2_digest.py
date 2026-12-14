"""Facts P2 · card B: the weekly digest's two new blocks (P2-3, C10): facts the silence wrote as history, and the open invoice
questions that wait for the Cabinet. The plain service on the review world; the digest goes out through the world's
recording channel."""
from datetime import timedelta

from src.domain.entities import ExpiryKind
from src.domain.fact_review_question import ClosedBy, QuestionStatus
from tests.support.fact_kit import ACC
from tests.support.fact_lifecycle_world import NOW
from tests.support.fact_review_world import ReviewWorld
from tests.unit.services.test_fact_review_digest import digests
from tests.unit.services.test_fact_review_selection import USER, Rig

TEXTS = {"happened": "Gave a talk at the Hamburg conference", "not_happened": "Did not give the talk",
         "unknown": "Planned a talk at the Hamburg conference; unknown whether it took place"}
UNKNOWN_UK = "Планував доповідь на конференції в Гамбурзі; невідомо, чи вона відбулася"
CABINET = "https://cabinet.example/cabinet?tab=memory"
HISTORY_HEADER = "Recorded as history without your answer:"
INVOICES_HEADER = "Invoices with no payment confirmation:"
CABINET_LINE = "Mark the paid ones in the Cabinet:"


async def silent_history(world: ReviewWorld, closed_days_ago: float = 1, question_id: str = "qh",
                         closed_by: ClosedBy = ClosedBy.TIMEOUT):
    """A `happened` question whose silence closed it `closed_days_ago` days before now (its fact written as history)."""
    fact = await world.seed("Alex gives a talk at the Hamburg conference", expiry_kind=ExpiryKind.NONE)
    asked = await world.seed_question(
        QuestionStatus.ASKED, question_id=question_id, account_id=ACC, user_id=USER, fact_id=fact,
        quoted_text="Alex gives a talk at the Hamburg conference", question="happened", texts=TEXTS,
        fallback="history", asked_at=NOW - timedelta(days=20))
    return await world.put_question(asked.closed(closed_by, NOW - timedelta(days=closed_days_ago)))


async def invoice_question(world: ReviewWorld, text: str, question_id: str, queued_days_ago: float):
    fact = await world.seed(text, expiry_kind=ExpiryKind.NONE)
    return await world.seed_question(
        QuestionStatus.QUEUED, question_id=question_id, account_id=ACC, user_id=USER, fact_id=fact, quoted_text=text,
        question="paid", delivery="digest", fallback="history", texts={"paid": "paid", "not_paid": "not paid"},
        queue_key=NOW - timedelta(days=queued_days_ago), queued_at=NOW - timedelta(days=queued_days_ago))


async def test_an_open_invoice_question_alone_does_not_make_a_digest_due():
    world = ReviewWorld()
    await world.notification_state.save_primary(USER, "slack", "D1")
    await world.seed_state(account_id=ACC)                                     # nothing undigested
    await invoice_question(world, "The phone bill of October arrived", "qi1", 3)

    await Rig(world).run()

    assert digests(world) == []
