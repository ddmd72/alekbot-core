"""Kills fact_answer_service mutant 3a70781a (except-success): a profile store that raises while `answer_by_review`
records the review model's answer is a failure (False, nothing closed), never a recorded answer."""
import logging

from src.domain.fact_review_question import QuestionStatus
from src.services.fact_answer_service import FactAnswerService
from tests.support.fact_review_world import ReviewWorld
from tests.support.profile_question_builders import NOW, profile_question
from tests.unit.services.test_fact_answer_service import FixedZones, no_clock, texts_of


class BrokenAnswers:
    async def apply_option(self, question, option_id, at):
        raise RuntimeError("store down")

    async def apply_words(self, question, text, at):
        raise RuntimeError("store down")


async def test_a_failing_profile_store_makes_the_review_answer_a_failure(caplog):
    world = ReviewWorld()
    svc = FactAnswerService(
        fact_updates=world.store.adapter, repo=world.repo, review_store=world.review_store, counters=world.counters,
        task_queue=world.queue, session_store=world.session_store, texts=texts_of(world),
        interactive=world.interactive, owner_zones=FixedZones(), clock=no_clock,
        profile_answers=BrokenAnswers(), bio_cache=world.bio)
    question = profile_question("place", QuestionStatus.ASKED, reply_text="Rome, Italy", reply_at=NOW)

    with caplog.at_level(logging.WARNING):
        recorded = await svc.answer_by_review(question, "pick1", NOW)

    assert recorded is False
    assert "RuntimeError" in caplog.text
