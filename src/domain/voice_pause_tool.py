"""The tool with which Lelik lengthens the pause before he answers (decisions/lelik_voice_modes.md § The pause before he
answers). Pure: stdlib and domain.

A caller looking for a word falls silent in the middle of a sentence, and a short silence is what ends their turn; no
promise of Lelik's not to interrupt changes that, since he does not decide when he is made to speak. So the tool is the
way from the caller's wish to that setting. It takes a move, as the pace tool does, and is answered by the relay with
what really happened (`PaceOutcome`; nothing is kept for a next call).

Public interface:
    SET_WAITING_PAUSE;  PauseWish
    pause_tool_declaration() -> dict
    parse_pause_wish(arguments) -> Optional[PauseWish]
    pause_step(pause, wish) -> WaitingPause
    pause_tool_answer(wish, outcome, interpreting=False) -> str;  PAUSE_TOOL_BAD
"""
import json
from enum import Enum
from typing import Any, Dict, Final, Optional

from .voice_call_pace import PaceOutcome
from .voice_pause import WaitingPause
from .voice_tools_in_translation import with_translation

SET_WAITING_PAUSE: Final[str] = "set_waiting_pause"
CHANGE: Final[str] = "change"
_SCALE: Final = (WaitingPause.USUAL, WaitingPause.LONG, WaitingPause.VERY_LONG)


class PauseWish(str, Enum):
    LONGER = "longer"
    MUCH_LONGER = "much_longer"
    SHORTER = "shorter"
    USUAL = "usual"


_DESCRIPTION = (
    "Changes how long you wait, once the caller falls silent, before you answer on this call. You do not decide that "
    "moment yourself: a short silence is taken for the end of their words, so somebody who stops to think or looks for a "
    "word is cut off, however much you mean to let them finish. This tool changes the wait itself. Call it as soon as the "
    "caller, in any words and any language, asks you not to interrupt, to hear them out or to give them time to think, and "
    "when they let you know that you answer too late now. A plain wish is enough: do not ask back. It has a price: every "
    "answer of yours then comes later by as much, so do not call it unasked. It does not change how fast you speak; a wish "
    "for slower speech is set_speaking_pace, and neither helps with the other. When you interpret between two "
    "people, either of them may ask, you or each other: call it then too, and translate their words as well. Call it again "
    "as often as the caller wishes, in both directions. Then go straight on: the caller notices the wait, so it is not a topic."
)
_CHANGE_DESCRIPTION = (
    "longer: one step longer than now. much_longer: the longest at once, for a caller who is cut off again and again or "
    "asks for it strongly. shorter: one step shorter than now. usual: back to your usual wait at once."
)

PAUSE_TOOL_BAD = "Tool error: change must be longer, much_longer, shorter or usual. Nothing changed."
_NOW_LONGER = (
    "Tool note: done. From now on you wait longer once the other side falls silent, and every answer of yours comes later "
    "by as much.", " A word or two of assent is enough; leave them the floor.")
_NOW_SHORTER = (
    "Tool note: done. From now on you answer sooner once the other side falls silent.", " A word or two is enough.")
_NOT_POSSIBLE = (
    "Tool note: your wait did not change in this call.",
    " Say so honestly in a few words, and help with what is yours: when you cut them off, stop at once, ask them to go on, "
    "and keep your own turns short.")
_AT_LONGEST = (
    "Tool note: nothing changed: you already wait as long as you can.", " Say so in a few words and leave them the floor.")
_AT_USUAL = ("Tool note: nothing changed: you already wait no longer than usual.", " Say so in a few words and go on.")


def pause_tool_declaration() -> Dict[str, Any]:
    """The tool in the neutral shape the realtime adapters wrap."""
    return {
        "name": SET_WAITING_PAUSE,
        "description": _DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {CHANGE: {"type": "string", "enum": [wish.value for wish in PauseWish],
                                    "description": _CHANGE_DESCRIPTION}},
            "required": [CHANGE],
        },
    }


def parse_pause_wish(arguments: Any) -> Optional[PauseWish]:
    """The wish a call's `arguments` JSON string carries; None when it carries none."""
    try:
        return PauseWish(json.loads(arguments)[CHANGE])
    except (KeyError, TypeError, ValueError):
        return None


def pause_step(pause: WaitingPause, wish: PauseWish) -> WaitingPause:
    """The pause after `wish`; `pause` itself where the wish leads no further."""
    if wish is PauseWish.USUAL:
        return WaitingPause.USUAL
    if wish is PauseWish.MUCH_LONGER:
        return _SCALE[-1]
    at = _SCALE.index(pause) + (1 if wish is PauseWish.LONGER else -1)
    return _SCALE[min(max(at, 0), len(_SCALE) - 1)]


def pause_tool_answer(wish: PauseWish, outcome: PaceOutcome, interpreting: bool = False) -> str:
    """The function_call_output of a wish that was read: what happened, and what is left for Lelik to say."""
    lengthens = wish in (PauseWish.LONGER, PauseWish.MUCH_LONGER)
    if outcome is PaceOutcome.NOW:
        fact, rest = _NOW_LONGER if lengthens else _NOW_SHORTER
    elif outcome is PaceOutcome.AT_LIMIT:
        fact, rest = _AT_LONGEST if lengthens else _AT_USUAL
    else:
        fact, rest = _NOT_POSSIBLE
    return with_translation(fact, outcome is PaceOutcome.NOW) if interpreting else fact + rest
