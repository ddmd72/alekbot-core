"""When the learning clock offers a lesson (`domain/learning_lesson_offer.py`): a lesson owed (none added today, the
learner active within three days), an offer allowed only after the last clock message was answered, and the topics left
waiting (another topic with a block still open, a word in it and none added for seven days or more, grouped as the
record tool compares names, at most three)."""
from datetime import date, timedelta

import pytest

from src.domain.learning_lesson_offer import (
    WAITING_TOPICS_CAP,
    WaitingTopic,
    lesson_owed,
    offer_allowed,
    waiting_topics,
)
from src.domain.topic_map import Block, Phrase
from src.domain.word_schedule import WordClock

DAY = date(2026, 12, 10)
CAFE, PHARMACY, CLINIC, LIBRARY = "At Café Andorinha", "At Farmácia Exemplo", "At Clínica Ribeira", "At Example Library"


def _phrase(record_id: str, block: str, added: date, *, step: int = 1, origin: str = "") -> Phrase:
    clock = WordClock(added=added, step=step, due=added + timedelta(days=1), recheck=None, lapses=0, history=())
    return Phrase(record_id, f"phrase {record_id}", block, clock, origin)


@pytest.mark.parametrize("phrases, last_active, owed", [
    ([], DAY - timedelta(days=3), True),                                   # three days ago: still active enough
    ([], DAY - timedelta(days=4), False),                                  # four: not owed
    ([], DAY, True),
    ([], None, False),                                                      # no known activity
    ([_phrase("W1", "B1", DAY)], DAY, False),                               # a lesson phrase added today
    ([_phrase("W1", "", DAY, origin="lesson")], DAY, False),                # a chat word added today, no block
    ([_phrase("W1", "B1", DAY, origin="call")], DAY, True),                 # a call's word is no lesson
    ([_phrase("W1", "B1", DAY - timedelta(days=1))], DAY, True),            # yesterday's lesson
])
def test_a_lesson_is_owed_with_none_added_today_and_activity_within_three_days(phrases, last_active, owed):
    assert lesson_owed(phrases, last_active, DAY) is owed


@pytest.mark.parametrize("last_sent_on, last_active, allowed", [
    (None, None, True),                                                     # nothing sent yet
    (DAY - timedelta(days=1), DAY - timedelta(days=2), False),             # unanswered
    (DAY - timedelta(days=1), DAY - timedelta(days=1), True),              # answered on the day it went out
    (DAY - timedelta(days=1), DAY, True),
    (DAY - timedelta(days=1), None, False),
])
def test_an_offer_is_allowed_only_after_the_last_clock_message_was_answered(last_sent_on, last_active, allowed):
    assert offer_allowed(last_sent_on, last_active) is allowed


def _topic_blocks(*topics: str) -> list:
    return [Block(f"B{n}", topic, f"block {n}") for n, topic in enumerate(topics, start=1)]


@pytest.mark.parametrize("idle, listed", [(6, False), (7, True), (30, True)])
def test_a_topic_is_waiting_from_seven_days_without_a_word_added(idle, listed):
    blocks = _topic_blocks(CAFE, PHARMACY)
    phrases = [_phrase("W1", "B1", DAY), _phrase("W2", "B2", DAY - timedelta(days=idle))]
    expected = (WaitingTopic(PHARMACY, idle, "block 2"),) if listed else ()
    assert waiting_topics(blocks, phrases, DAY, CAFE) == expected


def test_the_offered_topic_is_never_listed_and_variants_of_one_name_are_one_topic():
    # B1 and B3 are one topic spelled two ways: the offered one, so neither is listed; B2 and B4 are one topic, listed
    # once, idle from its latest word, under its first block's name as written, with its first open block.
    blocks = [Block("B1", CAFE, "block 1"), Block("B2", PHARMACY, "block 2", plan="complete"),
              Block("B3", "  at  café ANDORINHA ", "block 3"), Block("B4", "at farmácia   exemplo", "block 4")]
    old = DAY - timedelta(days=20)
    phrases = [_phrase("W1", "B3", old), _phrase("W2", "B2", old), _phrase("W3", "B4", DAY - timedelta(days=9))]
    assert waiting_topics(blocks, phrases, DAY, CAFE) == (WaitingTopic(PHARMACY, 9, "block 4"),)


@pytest.mark.parametrize("plan, step, words", [
    ("complete", 1, True),          # no block a lesson may be for
    ("dropped", 1, True),
    ("open", 3, True),              # its one block held
    ("open", 1, False),             # no word in its blocks
])
def test_a_topic_without_an_open_block_or_without_words_is_not_waiting(plan, step, words):
    blocks = [Block("B1", CAFE, "block 1"), Block("B2", PHARMACY, "block 2", plan=plan)]
    phrases = [_phrase("W1", "B2", DAY - timedelta(days=10), step=step)] if words else []
    assert waiting_topics(blocks, phrases, DAY, CAFE) == ()


def test_at_most_three_topics_in_map_order():
    blocks = _topic_blocks(CAFE, PHARMACY, CLINIC, LIBRARY, "At Example School")
    old = DAY - timedelta(days=8)
    phrases = [_phrase(f"W{n}", f"B{n}", old) for n in range(2, 6)]
    found = waiting_topics(blocks, phrases, DAY, CAFE)
    assert len(found) == WAITING_TOPICS_CAP and [w.topic for w in found] == [PHARMACY, CLINIC, LIBRARY]

