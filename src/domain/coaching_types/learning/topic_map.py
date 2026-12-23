"""A Learning project's topic map (alek-ops `designs/learning_topics_lessons_plan.md` §2.2-2.4). Pure: stdlib and domain.

A topic is an area of everyday life the learner works through, learnt as a map of blocks, one moment of it each;
`topics.md` holds one line per block (its topic, its name and its plan, the model's words). A block's status is never
stored: code computes it here from words.md, so it cannot drift from the review the first time a held phrase fails.

The rules:
- a phrase of a block is a word of words.md whose `block` names it and that is not dropped;
- a phrase is held when it was recalled on two later days after its lesson (owner decision: recalled after two
  pauses): its step is `HELD_STEP` or more and no recheck is pending. A word added and recalled on its lesson's day is
  on step 1 (`word_schedule`: a pass at step 0 on a due word raises the step), the next day's pass puts it on step 2
  and the pass after the next pause on step 3; a fail sets a recheck;
- a block is dropped when its plan says so; else not started with no phrase; held when every phrase holds; else in
  progress. Its plan (open, complete, dropped) is shown beside the status: it is the one part the model decides;
- a lesson is the phrases of one block added on one day in this chat (`origin` lesson, or none on a line written
  before code kept it); there is no lesson record. A phrase the voice tutor's call review added (`origin` call) belongs
  to its block but never opens, joins or counts toward a lesson. The latest lesson is the group of the lesson phrase
  added last (by day, then by the highest id);
- a lesson brings at most `LESSON_NEW_PHRASES` new phrases of a block a day (`lesson_phrases_added` counts them; the
  record tool refuses a fourth unless the learner asked for more). Not once Learning is a registered coaching type: the
  plan the tutor opens each lesson with then says how much it brings;
- the next block a lesson is for (`next_block`, which the learning clock names): the latest lesson's block while it is
  open by its plan and not held; else the first block in map order open by its plan and not held; else none (a map
  whose every block is held, complete or dropped owes no lesson).

The module holds the block, the phrase, the block's state and the lesson on purpose (one concept), waiving the
one-public-class rule.

Public interface:
    LESSON_NEW_PHRASES, HELD_STEP, BlockStatus, Block, Phrase, BlockState, Lesson
    read_blocks(ledger, text) -> tuple[Block, ...], read_phrases(ledger, text) -> tuple[Phrase, ...]
    phrase_of(record_id, fields) -> Optional[Phrase]
    block_id_of(value) -> str
    name_key(text) -> str
    is_held(clock) -> bool
    lesson_phrases_added(phrases, block_id, day) -> int
    block_states(blocks, phrases) -> tuple[BlockState, ...]
    latest_lesson(phrases) -> Optional[Lesson]
    open_blocks(blocks, phrases) -> tuple[Block, ...], next_block(blocks, phrases) -> Optional[Block]
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Final, Mapping, Optional, Sequence, Tuple

from ...project_registry import read_registry
from ...project_template import BLOCK_NAME_FIELD, BLOCK_PLAN_FIELD, BLOCK_TOPIC_FIELD, LedgerFile, canonical_id
from .word_schedule import ORIGIN, ORIGIN_CALL, WordClock, clock_from_fields

LESSON_NEW_PHRASES: Final[int] = 3
HELD_STEP: Final[int] = 3          # the lesson day's pass, then two later days' passes
BLOCK_FIELD: Final[str] = "block"           # a word's block: the id of its topics.md line
OPEN_PLAN, DROPPED_PLAN = "open", "dropped"
_WORD_FIELD = "word"


class BlockStatus(str, Enum):
    """A block's status as code computes it from words.md."""

    NOT_STARTED = "not started"
    IN_PROGRESS = "in progress"
    HELD = "held"
    DROPPED = "dropped"


@dataclass(frozen=True)
class Block:
    """One line of topics.md: the block's id, its topic, its name and its plan (an empty plan reads as open)."""

    record_id: str
    topic: str
    name: str
    plan: str = OPEN_PLAN


@dataclass(frozen=True)
class Phrase:
    """A word of words.md with a readable clock: its id, its text, its block id ("" when none), its clock and its
    origin ("" on a line written before code kept it, read as a lesson's)."""

    record_id: str
    word: str
    block: str
    clock: WordClock
    origin: str = ""

    @property
    def of_lesson(self) -> bool:
        """Whether the phrase was added in a chat lesson, not by a call review."""
        return self.origin != ORIGIN_CALL


@dataclass(frozen=True)
class BlockState:
    """A block with its computed status, its phrases held and its phrases taught (dropped ones excluded)."""

    block: Block
    status: BlockStatus
    held: int
    taught: int


@dataclass(frozen=True)
class Lesson:
    """The phrases of one block added on one day, in id order (dropped ones excluded)."""

    block_id: str
    day: date
    phrases: Tuple[Phrase, ...]


def block_id_of(value: str) -> str:
    """A block id as code keeps it: upper case, canonical (`b03` -> `B3`); "" for no value."""
    text = value.strip().upper()
    return canonical_id(text) if text else ""


def name_key(text: str) -> str:
    """A name as the records compare it: whitespace collapsed, case folded (a word, a topic, a block's name, a journal
    entry: `learner_record_write` refuses a second add of one, and a topic's blocks are grouped by it)."""
    return " ".join(text.split()).casefold()


def _id_number(record_id: str) -> int:
    digits = "".join(c for c in record_id if c.isdigit())
    return int(digits) if digits else 0


def read_blocks(ledger: LedgerFile, text: str) -> Tuple[Block, ...]:
    """The readable blocks of topics.md, in id order."""
    blocks = [Block(r.record_id, r.fields.get(BLOCK_TOPIC_FIELD, ""), r.fields.get(BLOCK_NAME_FIELD, ""),
                    r.fields.get(BLOCK_PLAN_FIELD, "") or OPEN_PLAN)
              for r in read_registry(text, ledger) if r.fields is not None]
    return tuple(sorted(blocks, key=lambda b: _id_number(b.record_id)))


def phrase_of(record_id: str, fields: Mapping[str, str]) -> Optional[Phrase]:
    """The word of one line of words.md, None when its clock does not read."""
    clock = clock_from_fields(fields)
    return None if clock is None else Phrase(record_id, fields.get(_WORD_FIELD, ""),
                                             block_id_of(fields.get(BLOCK_FIELD, "")), clock, fields.get(ORIGIN, ""))


def read_phrases(ledger: LedgerFile, text: str) -> Tuple[Phrase, ...]:
    """The words of words.md whose clock reads, each with its block id, in id order."""
    phrases = [phrase for r in read_registry(text, ledger)
               if r.fields is not None and (phrase := phrase_of(r.record_id, r.fields)) is not None]
    return tuple(sorted(phrases, key=lambda p: _id_number(p.record_id)))


def is_held(clock: WordClock) -> bool:
    """Whether a phrase holds: recalled on two later days after its lesson, no recheck pending."""
    return clock.step >= HELD_STEP and clock.recheck is None


def _in_block(phrases: Sequence[Phrase], block_id: str) -> Tuple[Phrase, ...]:
    return tuple(p for p in phrases if p.block == block_id and p.clock.dropped is None)


def lesson_phrases_added(phrases: Sequence[Phrase], block_id: str, day: date) -> int:
    """The lesson phrases of `block_id` added on `day` and not dropped: the lesson's count the cap is held on."""
    return sum(1 for p in _in_block(phrases, block_id) if p.clock.added == day and p.of_lesson)


def block_states(blocks: Sequence[Block], phrases: Sequence[Phrase]) -> Tuple[BlockState, ...]:
    """Each block's status, in the order given."""
    states = []
    for block in blocks:
        own = _in_block(phrases, block.record_id)
        held = sum(1 for p in own if is_held(p.clock))
        if block.plan == DROPPED_PLAN:
            status = BlockStatus.DROPPED
        elif not own:
            status = BlockStatus.NOT_STARTED
        elif held == len(own):
            status = BlockStatus.HELD
        else:
            status = BlockStatus.IN_PROGRESS
        states.append(BlockState(block, status, held, len(own)))
    return tuple(states)


def latest_lesson(phrases: Sequence[Phrase]) -> Optional[Lesson]:
    """The group (block, day added) of the lesson phrase added last, by day and then by the highest id; None when no
    lesson phrase carries a block."""
    taught = [p for p in phrases if p.block and p.clock.dropped is None and p.of_lesson]
    if not taught:
        return None
    last = max(taught, key=lambda p: (p.clock.added, _id_number(p.record_id)))
    group = sorted((p for p in taught if p.block == last.block and p.clock.added == last.clock.added),
                   key=lambda p: _id_number(p.record_id))
    return Lesson(last.block, last.clock.added, tuple(group))


def next_block(blocks: Sequence[Block], phrases: Sequence[Phrase]) -> Optional[Block]:
    """The block the next lesson is for (module rules): the latest lesson's block while its plan is open and it is not
    held, else the first such block of `blocks` in their order; None when no block is open and not held."""
    still_open = open_blocks(blocks, phrases)
    lesson = latest_lesson(phrases)
    if lesson is not None:
        current = next((b for b in still_open if b.record_id == lesson.block_id), None)
        if current is not None:
            return current
    return still_open[0] if still_open else None


def open_blocks(blocks: Sequence[Block], phrases: Sequence[Phrase]) -> Tuple[Block, ...]:
    """The blocks a lesson may still be for, in the order given: open by their plan and not held."""
    return tuple(s.block for s in block_states(blocks, phrases)
                 if s.block.plan == OPEN_PLAN and s.status not in (BlockStatus.HELD, BlockStatus.DROPPED))
