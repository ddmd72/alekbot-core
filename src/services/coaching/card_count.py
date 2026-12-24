"""Counting a type's card kinds on facts already read (COACHING_PLATFORM_RFC §5.5.4): one kind at a time, each apart, in a
thread and for `CARD_SECONDS` at most, so that one that fails or is slow holds up neither the loop nor its caller: it is
logged and left out. Hook 1 counts the kinds of its run's kind, the fold every kind of the type.

Public interface:
    CARD_SECONDS
    count_cards(kinds, facts, user_id, seconds=CARD_SECONDS) -> (what each kind found, the ids of those left out)
"""
import asyncio
from typing import Iterable, List, Tuple

from ...domain.coaching.cards import Found, found_in
from ...domain.coaching.extension.dues import CardKind
from ...domain.coaching.facts import Facts
from ...utils.logger import logger

CARD_SECONDS = 1.0              # the longest a caller waits for one card kind; it computes over facts already read


async def count_cards(kinds: Iterable[CardKind], facts: Facts, user_id: str,
                      seconds: float = CARD_SECONDS) -> Tuple[List[Found], Tuple[str, ...]]:
    found: List[Found] = []
    failed: List[str] = []
    for card in kinds:
        try:
            found.append(await asyncio.wait_for(asyncio.to_thread(found_in, card, facts), seconds))
        except Exception as e:      # a card is a hint: the caller goes on without it
            logger.error("[CoachingHooks] %s: card %s not evaluated: %s: %s", user_id[:8], card.id, type(e).__name__, e,
                         exc_info=True)
            failed.append(card.id)
    return found, tuple(failed)
