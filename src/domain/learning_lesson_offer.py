"""When the learning clock offers a lesson on a day with no words due (owner decision 2026-12-17). Pure: stdlib and
domain.

What it is for: a learner who keeps coming back but has no words due that day would hear nothing from the clock, and
the next lesson would wait until they thought of it. On such a day the clock sends one line offering the next lesson;
the run never starts the lesson, which starts when the learner answers (the type skill's "accepts the next step").

The rules, on the learner's day D with the last active day L (`learning_silence.project_last_active_day`: owner turns
and calls, facts code saw, never a record a model wrote):
- a lesson is owed when no phrase of a chat lesson was added on D (words.md `added`, origin lesson or none, as
  `topic_map.Phrase.of_lesson` reads it) and the learner was active within the last `OFFER_ACTIVE_DAYS` days
  (D - L <= 3); no known activity owes nothing. The project's pause and the topic map (`topic_map.next_block`: no
  map, the start assessment whose plan waits for the learner, or a map whose blocks are all closed owes nothing) are
  the clock's to check. "Owed" is code's name for the condition only; the model is told the lesson can be offered;
- an offer is allowed only when the clock's last message (a round or an offer, `LearningClockState.last_sent_on`) was
  answered: the learner was active on or after its day. An unanswered message gets no offer after it, and a round's
  line then names no next lesson either, so the learner hears no proposal until they come back. Activity is counted in days, so activity earlier on the day a message went out
  counts as its answer;
- the topics left waiting (`waiting_topics`), counted facts the offer and the round's next step carry so the model can
  choose to bring the learner back to one: every topic other than the offered block's that has a block a lesson may
  still be for (`topic_map.open_blocks`), at least one word in its blocks and no word added to them for
  `WAITING_TOPIC_DAYS` days or more (D - A >= 7, A the latest `added` of its words, any origin, dropped ones too: the
  day a word was added stays true). Topics are grouped by `topic_map.name_key`, as the record tool compares them, and
  named as their first block in map order writes them; at most `WAITING_TOPICS_CAP`, in map order. Nothing is stored
  per topic: the offer's silence above and the silence ladder keep the repeats down.

The module holds the rules and the waiting topic on purpose (one concept), waiving the one-public-class rule.

Public interface:
    OFFER_ACTIVE_DAYS, WAITING_TOPIC_DAYS, WAITING_TOPICS_CAP
    WaitingTopic(topic, idle_days, next_block)
    waiting_topics(blocks, phrases, day, offered_topic) -> tuple[WaitingTopic, ...]
    lesson_added_on(phrases, day) -> bool
    lesson_owed(phrases, last_active, day) -> bool
    offer_allowed(last_sent_on, last_active) -> bool
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, Final, List, Optional, Sequence, Tuple

from .topic_map import Block, Phrase, name_key, open_blocks

OFFER_ACTIVE_DAYS: Final[int] = 3
WAITING_TOPIC_DAYS: Final[int] = 7
WAITING_TOPICS_CAP: Final[int] = 3


@dataclass(frozen=True)
class WaitingTopic:
    """A topic left waiting: its name as the map writes it, the days since a word was last added to its blocks and the
    name of its next block a lesson may be for."""

    topic: str
    idle_days: int
    next_block: str


def lesson_added_on(phrases: Sequence[Phrase], day: date) -> bool:
    """Whether a phrase of a chat lesson was added on `day`."""
    return any(p.of_lesson and p.clock.added == day for p in phrases)


def lesson_owed(phrases: Sequence[Phrase], last_active: Optional[date], day: date) -> bool:
    """Whether a lesson is owed on `day` (module rules): none added that day, and activity within `OFFER_ACTIVE_DAYS`."""
    if last_active is None or (day - last_active).days > OFFER_ACTIVE_DAYS:
        return False
    return not lesson_added_on(phrases, day)


def offer_allowed(last_sent_on: Optional[date], last_active: Optional[date]) -> bool:
    """Whether the clock's last message was answered: none sent yet, or activity on or after its day."""
    return last_sent_on is None or (last_active is not None and last_active >= last_sent_on)


def waiting_topics(blocks: Sequence[Block], phrases: Sequence[Phrase], day: date,
                   offered_topic: str) -> Tuple[WaitingTopic, ...]:
    """The topics left waiting on `day` (module rules), the offered block's topic `offered_topic` excluded."""
    by_topic: Dict[str, List[Block]] = {}
    for block in blocks:
        by_topic.setdefault(name_key(block.topic), []).append(block)
    still_open = open_blocks(blocks, phrases)
    found: List[WaitingTopic] = []
    for key, own in by_topic.items():
        if key == name_key(offered_topic):
            continue
        ids = {b.record_id for b in own}
        candidates = [b for b in still_open if b.record_id in ids]
        added = [p.clock.added for p in phrases if p.block in ids]
        if not candidates or not added:
            continue
        idle = (day - max(added)).days
        if idle >= WAITING_TOPIC_DAYS:
            found.append(WaitingTopic(own[0].topic, idle, candidates[0].name))
        if len(found) == WAITING_TOPICS_CAP:
            break
    return tuple(found)
