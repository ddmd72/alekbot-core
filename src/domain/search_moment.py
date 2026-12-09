"""The moment a memory search serves (MEMORY_SEARCH_RANKING_RFC §3.1): what the ranker reads to order the search's
candidates. Pure: stdlib and domain.

A caller that has a moment passes it to `FactSearchPort.search` / `search_phrases`; a caller without one passes None
and gets today's search order. The three paths fill it differently:

- the prefetch (`RouterAgent`): the owner's newest message and the conversation before it;
- `search_memory` (`MemorySearchAgent`): the need Smart wrote and the turn's latest user text;
- the connector (`get_user_context`): the need the outside assistant wrote.

`depth` is the setting `memory_search_subject_confidence` (50..100): how sure the ranker must be that a fact is on the
subject the moment implies before the result keeps it (MEMORY_SEARCH_RANKING_RFC §3.4).

Public interface:
    DEPTH_MIN, DEPTH_MAX
    Moment(need="", owner_message="", history=(), depth=80)
    conversation_turns(messages) -> tuple[ConversationTurn, ...]
    owner_moment(owner_message, before, depth) -> Moment

The ranker never sees a turn with an empty reply: an owner message no reply followed (two in a row, a failed turn)
joins the next owner message, and one left unanswered at the end of the conversation joins the moment's owner message.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Tuple

from .llm import Message
from .ranking import ConversationTurn

DEPTH_MIN = 50
DEPTH_MAX = 100
DEFAULT_DEPTH = 80


@dataclass(frozen=True)
class Moment:
    """`need`: what the searching assistant wrote the search is for ("" = none); `owner_message`: the owner's words of
    the turn the search serves ("" = none); `history`: the finished turns before them, oldest first; `depth`: the
    subject confidence in percent. At least one of `need` / `owner_message` is non-blank."""
    need: str = ""
    owner_message: str = ""
    history: Tuple[ConversationTurn, ...] = ()
    depth: int = DEFAULT_DEPTH

    def __post_init__(self) -> None:
        if not self.need.strip() and not self.owner_message.strip():
            raise ValueError("a moment needs a need or an owner message")
        if type(self.depth) is not int or not DEPTH_MIN <= self.depth <= DEPTH_MAX:
            raise ValueError(f"a moment's depth is a whole number from {DEPTH_MIN} to {DEPTH_MAX}, got {self.depth!r}")


def _text(message: Message) -> str:
    return "\n".join(part.text for part in message.parts if part.text).strip()


def _fold(messages: Iterable[Message]) -> Tuple[Tuple[ConversationTurn, ...], str]:
    """The answered turns, and the owner's text no reply has followed yet ("" when the last turn was answered)."""
    turns: List[ConversationTurn] = []
    pending: List[str] = []
    for message in messages:
        text = _text(message)
        if not text:
            continue
        if message.role == "user":
            pending.append(text)
        elif message.role == "model":
            turns.append(ConversationTurn("\n\n".join(pending), text))
            pending = []
    return tuple(turns), "\n\n".join(pending)


def conversation_turns(messages: Iterable[Message]) -> Tuple[ConversationTurn, ...]:
    """The messages (oldest first) as answered turns, text parts only: a user message opens a turn, and a user message
    no reply followed joins the next one (a blank line between them); the next model message is the turn's reply. A
    model message with no user message before it is a turn the user did not start (`user` ""). User text no reply
    follows at the end is left out: no turn has an empty reply (`owner_moment` hands that text to the owner message).
    Messages of any other role, and messages without text, are skipped."""
    return _fold(messages)[0]


def owner_moment(owner_message: str, before: Iterable[Message], depth: int = DEFAULT_DEPTH) -> Moment:
    """The moment of an owner's message and the conversation `before` it (oldest first, without the message itself):
    the answered turns as the history, and any owner text left unanswered at the end joined in front of the message
    (earlier text first, a blank line, then the message), so it is read as part of what the owner is asking now."""
    turns, unanswered = _fold(before)
    text = f"{unanswered}\n\n{owner_message}" if unanswered else owner_message
    return Moment(owner_message=text, history=turns, depth=depth)
