"""A Learning project's topic map (`domain/coaching_types/learning/topic_map.py`): a block's status computed from its
phrases (held = step 3 or
more with no recheck pending: the lesson day's pass, then two later days' passes), the latest lesson (block, day added; ties by the highest id; call-review words never a
lesson's) and the lesson's count the cap is held on."""
from datetime import date, timedelta
from typing import Optional

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.coaching_types.learning.topic_map import (
    Block,
    BlockStatus,
    Phrase,
    block_states,
    latest_lesson,
    lesson_phrases_added,
    name_key,
    next_block,
    open_blocks,
    read_blocks,
    read_phrases,
)
from src.domain.coaching_types.learning.word_schedule import WordClock

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]
BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]


def _phrase(record_id: str, block: str = "B1", *, step: int = 0, recheck: Optional[date] = None,
            added: date = DAY, dropped: Optional[date] = None, origin: str = "") -> Phrase:
    clock = WordClock(added=added, step=step, due=recheck or added, recheck=recheck, lapses=0, history=(),
                      dropped=dropped)
    return Phrase(record_id, f"phrase {record_id}", block, clock, origin)


BLOCK = Block("B1", "Topic one", "Block one")


@pytest.mark.parametrize("phrases, status, held, taught", [
    ([], BlockStatus.NOT_STARTED, 0, 0),
    ([_phrase("W1", step=1)], BlockStatus.IN_PROGRESS, 0, 1),
    # the step-3 boundary: step 2 is one pause after the lesson day's recall, not held; step 3 is two, held
    ([_phrase("W1", step=2)], BlockStatus.IN_PROGRESS, 0, 1),
    ([_phrase("W1", step=3)], BlockStatus.HELD, 1, 1),
    ([_phrase("W1", step=3, recheck=DAY)], BlockStatus.IN_PROGRESS, 0, 1),              # a recheck pending
    ([_phrase("W1", step=3), _phrase("W2", step=1)], BlockStatus.IN_PROGRESS, 1, 2),
    ([_phrase("W1", step=3), _phrase("W2", step=0, dropped=DAY)], BlockStatus.HELD, 1, 1),   # a dropped one is out
    ([_phrase("W1", step=3), _phrase("W2", block="B2", step=0)], BlockStatus.HELD, 1, 1),   # another block's
    ([_phrase("W1", step=3, origin="call")], BlockStatus.HELD, 1, 1),                   # a call's phrase is the block's
])
def test_a_blocks_status_is_computed_from_its_phrases(phrases, status, held, taught):
    state = block_states([BLOCK], phrases)[0]
    assert (state.status, state.held, state.taught) == (status, held, taught)


def test_a_dropped_plan_makes_the_block_dropped_whatever_its_phrases():
    dropped = Block("B1", "Topic one", "Block one", plan="dropped")
    assert block_states([dropped], [_phrase("W1", step=3)])[0].status is BlockStatus.DROPPED   # even held


def test_the_latest_lesson_is_the_group_of_the_phrase_added_last_ties_by_the_highest_id():
    phrases = [_phrase("W1", "B1"), _phrase("W2", "B1"), _phrase("W3", "B2"), _phrase("W4", "B1")]
    lesson = latest_lesson(phrases)
    assert lesson is not None and (lesson.block_id, lesson.day) == ("B1", DAY)
    assert [p.record_id for p in lesson.phrases] == ["W1", "W2", "W4"]
    later = latest_lesson([*phrases, _phrase("W0", "B2", added=DAY + timedelta(days=1))])
    assert later is not None and (later.block_id, [p.record_id for p in later.phrases]) == ("B2", ["W0"])


def test_the_latest_lesson_skips_call_words_dropped_words_and_words_without_a_block():
    phrases = [_phrase("W1", "B1"), _phrase("W2", "B2", origin="call"), _phrase("W3", "B2", dropped=DAY),
               _phrase("W4", "")]
    lesson = latest_lesson(phrases)
    assert lesson is not None and (lesson.block_id, [p.record_id for p in lesson.phrases]) == ("B1", ["W1"])
    assert latest_lesson([_phrase("W1", "B1", origin="call")]) is None


def test_the_lesson_count_takes_the_days_lesson_phrases_of_the_block_only():
    phrases = [_phrase("W1"), _phrase("W2", dropped=DAY), _phrase("W3", origin="call"),
               _phrase("W4", added=DAY - timedelta(days=1)), _phrase("W5", "B2"), _phrase("W6", origin="lesson")]
    assert lesson_phrases_added(phrases, "B1", DAY) == 2


def test_an_old_word_line_without_block_or_origin_reads_as_a_lesson_word_of_no_block():
    old = "W1 · phrase one · meaning one · say · - · 2026-03-01 · 0 · 2026-03-01 · - · 0 · - · - · -"
    phrase = read_phrases(WORDS, old)[0]
    assert (phrase.record_id, phrase.block, phrase.origin, phrase.of_lesson) == ("W1", "", "", True)


def test_blocks_read_in_id_order_and_an_empty_plan_reads_open():
    text = "B2 · Topic one · Block two · complete\nB1 · Topic one · Block one · -"
    assert [(b.record_id, b.plan) for b in read_blocks(BLOCKS, text)] == [("B1", "open"), ("B2", "complete")]


def test_name_key_folds_case_and_collapses_spaces():
    assert name_key("  At  Farmácia\tExemplo ") == name_key("at farmácia exemplo") == "at farmácia exemplo"


def test_the_next_block_is_the_latest_lessons_while_open_else_the_first_open_in_map_order():
    # B1 is closed (complete), B2 the latest lesson's and open, B3 open: B2 is next.
    blocks = [Block("B1", "At Café Andorinha", "Ordering a coffee", plan="complete"),
              Block("B2", "At Café Andorinha", "Paying the bill"),
              Block("B3", "At Farmácia Exemplo", "Asking for vitamin C")]
    assert next_block(blocks, [_phrase("W1", "B2", step=1)]) == blocks[1]
    # The latest lesson's block held: the first open block in map order that is not held (B1 is complete).
    assert next_block(blocks, [_phrase("W1", "B2", step=3)]) == blocks[2]
    # Dropped by its plan: skipped the same way.
    dropped = [blocks[0], Block("B2", "At Café Andorinha", "Paying the bill", plan="dropped"), blocks[2]]
    assert next_block(dropped, [_phrase("W1", "B2", step=1)]) == blocks[2]
    # No lesson yet: the first open block.
    assert next_block(blocks, []) == blocks[1]
    # Every block closed: none.
    assert next_block([blocks[0]], [_phrase("W1", "B2", step=1)]) is None
    assert open_blocks(blocks, [_phrase("W1", "B2", step=3)]) == (blocks[2],)
