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


def conversation_turns(messages: Iterable[Message]) -> Tuple[ConversationTurn, ...]:
    """The messages (oldest first) as finished turns, text parts only: a user message opens a turn (consecutive user
    messages join into one, a blank line between them), the next model message is its reply; a model message with no
    user message before it is a turn the user did not start (`user` ""). A user message no reply follows ends the
    result as a turn with an empty reply. Messages of any other role, and messages without text, are skipped."""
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
    if pending:
        turns.append(ConversationTurn("\n\n".join(pending), ""))
    return tuple(turns)
