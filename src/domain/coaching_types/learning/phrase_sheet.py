"""A Learning project's phrase sheet (alek-ops `designs/learning_topics_lessons_plan.md` §3). Pure: stdlib and domain.

The sheet is the file of phrases the learner keeps: a cheat sheet they reread during the day and open before a real
visit, each phrase on its line and its meaning under it (owner decision: a sheet to reread, not a self-test). Code
renders it from words.md, never the model, so it cannot differ from what the review asks: each phrase and each meaning
is the field's value as words.md holds it, character for character. A dropped word is never on a sheet.

The scopes:
- `lesson`: the phrases of the latest lesson (`topic_map.latest_lesson`: lesson phrases of one block added on one
  day), or of the latest lesson of a block when one is named; the sheet carries the lesson, which the record tool closes.
  With no block named a course hands in the words on the record of today's lessons (`held`), and the sheet has those
  too: a phrase that mends a mistake carries no block, and is of the lesson all the same. When no block was taught that
  day they make the sheet alone;
- `block`: every phrase of a block, whatever added it;
- `topic`: every phrase of the topic's blocks, grouped by block in id order;
- `ids`: the words named, in id order.

The title line is `<topic> · <block name> · <day>` for a lesson, `<topic> · <block name>` for a block, `<topic>` for a
topic; a set of words takes the title of the block or topic they share, else `Phrases · <day>`.

The module holds the sheet, its phrase and its scope on purpose (one concept), waiving the one-public-class rule.

Public interface:
    SheetScope, SHEET_SCOPES, SheetPhrase, PhraseSheet
    read_sheet_phrases(words, text) -> tuple[SheetPhrase, ...]
    lesson_sheet(phrases, words_phrases, blocks, block_id="", held=()) -> Optional[PhraseSheet]
    block_sheet(block, phrases) -> Optional[PhraseSheet]
    topic_sheet(blocks, phrases) -> Optional[PhraseSheet]
    ids_sheet(ids, phrases, blocks, today) -> Optional[PhraseSheet]
    sheet_delivery_item(sheet) -> DeliveryItem
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Collection, Dict, Final, List, Optional, Sequence, Tuple

from ...agent import DeliveryItem
from ...project_registry import read_registry
from ...project_template import LedgerFile
from .topic_map import Block, Lesson, Phrase, latest_lesson, read_phrases

_MEANING_FIELD = "meaning"
_TITLE_JOIN = " · "
UNNAMED_TITLE: Final[str] = "Phrases"   # a set of words that share no block: `Phrases · <day>`


class SheetScope(str, Enum):
    """What a sheet holds."""

    LESSON = "lesson"
    BLOCK = "block"
    TOPIC = "topic"
    IDS = "ids"


SHEET_SCOPES: Final[Tuple[str, ...]] = tuple(s.value for s in SheetScope)


@dataclass(frozen=True)
class SheetPhrase:
    """A word not dropped: its id, its word and its meaning as words.md holds them, and its block id ("" when none)."""

    record_id: str
    word: str
    meaning: str
    block: str


@dataclass(frozen=True)
class PhraseSheet:
    """A rendered sheet: its title, its file name, its text and its phrases; `lesson` is the lesson a lesson sheet
    carries (None for every other scope)."""

    title: str
    filename: str
    content: str
    phrases: Tuple[SheetPhrase, ...]
    lesson: Optional[Lesson] = None


def read_sheet_phrases(words: LedgerFile, text: str) -> Tuple[SheetPhrase, ...]:
    """Every word of words.md whose clock reads and that is not dropped, in id order, with its meaning."""
    meanings = {r.record_id: r.fields.get(_MEANING_FIELD, "") for r in read_registry(text, words) if r.fields is not None}
    return tuple(SheetPhrase(p.record_id, p.word, meanings.get(p.record_id, ""), p.block)
                 for p in read_phrases(words, text) if p.clock.dropped is None)


def _render(title: str, groups: Sequence[Tuple[str, Sequence[SheetPhrase]]]) -> str:
    """The sheet's text: the title line, then per phrase its word on one line and its meaning under it, a blank line
    after each; a named group (a topic's block) opens with its name."""
    lines: List[str] = [f"# {title}", ""]
    for name, phrases in groups:
        if name:
            lines.extend([f"## {name}", ""])
        for phrase in phrases:
            lines.append(phrase.word)
            if phrase.meaning:
                lines.append(phrase.meaning)
            lines.append("")
    return "\n".join(lines)


def _block_title(block: Optional[Block], block_id: str) -> str:
    return _TITLE_JOIN.join(p for p in (block.topic, block.name) if p) if block is not None else block_id


def _sheet(title: str, filename: str, groups: Sequence[Tuple[str, Sequence[SheetPhrase]]],
           lesson: Optional[Lesson] = None) -> Optional[PhraseSheet]:
    phrases = tuple(p for _, group in groups for p in group)
    if not phrases:
        return None
    return PhraseSheet(title, filename, _render(title, groups), phrases, lesson)


def lesson_sheet(phrases: Sequence[SheetPhrase], words_phrases: Sequence[Phrase], blocks: Sequence[Block],
                 block_id: str = "", held: Collection[str] = ()) -> Optional[PhraseSheet]:
    """The sheet of the latest lesson (of `block_id`'s latest lesson when given); None when there is none.
    `words_phrases`: words.md's phrases with their clocks (`topic_map.read_phrases`), which a lesson is read from;
    `held`: the words on the record of today's lessons (module docstring)."""
    pool = [p for p in words_phrases if p.block == block_id] if block_id else list(words_phrases)
    lesson = latest_lesson(pool)
    own = [] if block_id else [p for p in words_phrases if p.record_id in held and p.clock.dropped is None]
    last = max((p.clock.added for p in own), default=None)
    if last is not None and (lesson is None or lesson.day < last):
        lesson = Lesson("", last, tuple(own))
    if lesson is None:
        return None
    ids = {p.record_id for p in (*lesson.phrases, *own)}
    block = next((b for b in blocks if b.record_id == lesson.block_id), None)
    day = lesson.day.isoformat()
    title = _block_title(block, lesson.block_id) or UNNAMED_TITLE
    return _sheet(_TITLE_JOIN.join((title, day)), "-".join(filter(None, ("phrases", lesson.block_id, day))) + ".md",
                  [("", [p for p in phrases if p.record_id in ids])], lesson)


def block_sheet(block: Block, phrases: Sequence[SheetPhrase]) -> Optional[PhraseSheet]:
    """Every phrase of `block`; None when it has none."""
    return _sheet(_block_title(block, block.record_id), f"phrases-{block.record_id}.md",
                  [("", [p for p in phrases if p.block == block.record_id])])


def topic_sheet(blocks: Sequence[Block], phrases: Sequence[SheetPhrase]) -> Optional[PhraseSheet]:
    """Every phrase of the topic's `blocks` (one topic, in id order), grouped by block; None when they have none."""
    if not blocks:
        return None
    groups = [(b.name or b.record_id, [p for p in phrases if p.block == b.record_id]) for b in blocks]
    return _sheet(blocks[0].topic, f"phrases-topic-{blocks[0].record_id}.md", [g for g in groups if g[1]])


def ids_sheet(ids: Sequence[str], phrases: Sequence[SheetPhrase], blocks: Sequence[Block],
              today: date) -> Optional[PhraseSheet]:
    """The words named in `ids` that are not dropped, in id order; None when none is left."""
    wanted = set(ids)
    chosen = [p for p in phrases if p.record_id in wanted]
    by_id: Dict[str, Block] = {b.record_id: b for b in blocks}
    own = {p.block for p in chosen}
    topics = {by_id[b].topic for b in own if b in by_id}
    if len(own) == 1 and next(iter(own)) in by_id:
        title = _block_title(by_id[next(iter(own))], next(iter(own)))
    elif topics and len(topics) == 1 and own <= set(by_id):
        title = next(iter(topics))
    else:
        title = _TITLE_JOIN.join((UNNAMED_TITLE, today.isoformat()))
    return _sheet(title, f"phrases-{today.isoformat()}.md", [("", chosen)])


def sheet_delivery_item(sheet: PhraseSheet) -> DeliveryItem:
    """The sheet as the file the chat handler uploads after the reply (`rich_content` of type file: its file name, its
    title and its text)."""
    return DeliveryItem(type="rich_content", data={
        "content_type": "file",
        "data": {"filename": sheet.filename, "title": sheet.title, "content": sheet.content},
        "fallback": sheet.title,
    })
