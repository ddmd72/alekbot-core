"""The tool with which Lelik changes the speed of his own voice (decisions/lelik_voice_modes.md § The speed of his
voice). Pure: stdlib and domain.

A model asked to speak slowly makes its sentences shorter; the voice keeps its speed, which only the provider's session
setting changes. So the tool is the one way from the caller's wish to that setting. It takes a move (a step slower or
faster, either end at once, back to usual), never a pace by name: the model does not know the present pace, code does.

The relay declares the tool on a call whose provider can change the speed, and answers it itself, once the provider has
answered the change. The answer says what really happened (`PaceOutcome`): a Lelik who says "slower now" in the same
voice is the fault the tool is there to end.

Public interface:
    SET_SPEAKING_PACE
    pace_tool_declaration() -> dict
    parse_pace_wish(arguments) -> Optional[PaceWish]
    step(pace, wish, usual=NATURAL) -> VoicePace
    pace_tool_answer(wish, after, outcome, interpreting=False) -> str;  PACE_TOOL_BAD
"""
import json
from typing import Any, Dict, Final, Optional

from .voice_call_pace import PaceOutcome, PaceWish
from .voice_pace import VoicePace
from .voice_tools_in_translation import with_translation

SET_SPEAKING_PACE: Final[str] = "set_speaking_pace"
CHANGE: Final[str] = "change"
_SCALE: Final = (VoicePace.VERY_SLOW, VoicePace.SLOW, VoicePace.UNHURRIED, VoicePace.NATURAL, VoicePace.QUICK)

_DESCRIPTION = (
    "Changes how fast your voice sounds on this call. The speed of your voice is set outside your words: when you only "
    "try to speak slowly, your sentences get shorter, but the voice runs as fast as before, and a caller who cannot "
    "follow it is not helped. This tool changes the voice itself. Call it as soon as the caller, in any words and any "
    "language, wants you to speak slower or clearer or cannot keep up with your voice, and when they let you know that "
    "you may speak faster or as usual again. A plain wish is enough: do not ask back and do not wait for a second one. "
    "It is only about how you speak, not about how someone else does, nor about taking the subject or an exercise more "
    "slowly. When you interpret between two people, either of them may ask, since it is your voice they both hear; you "
    "cannot always tell whether they meant you or each other, so call it then too, and translate their words as well. Call "
    "it before you say anything: only what you say after its answer has the new speed. Call it again as often as the "
    "caller wishes, in both directions. Then go straight on: the caller hears the change, so it is not a topic. Shorter "
    "sentences and simpler words are still yours to choose, and go with a slower voice. "
    "When they want time to finish or not to be interrupted, that is another matter: set_waiting_pause."
)
_CHANGE_DESCRIPTION = (
    "slower: one step slower than now, also for a wish to hear you more clearly. much_slower: the slowest at once, for "
    "a caller who is lost, asks for it strongly, or did not get enough from a step. faster: one step faster than now. "
    "full_speed: at once as fast as people talk in life, for a caller who wants no slowing down at all. usual: at once back "
    "to the speed this call is meant to have, for a caller who wants it as it was before."
)

PACE_TOOL_BAD = "Tool error: change must be slower, much_slower, faster, full_speed or usual. Nothing changed."
_DONE = "Tool note: done. From your next word on you speak {how}.{end}"
_GO_ON = (
    " Go on with what the caller is waiting for; if they could not follow your last words, say them again. A word or two "
    "about the change is enough."
)
_SLOWEST = " This is the slowest it goes; from here on only shorter sentences and simpler words make it easier."
_UNCHANGED = "Tool note: the speed of your voice did not change in this call."
_NEXT_CALL = (
    " It is kept for the next one, which opens {how}. Tell the caller so honestly in a few words: agree, and ask them to "
    "ring you again, you will then speak {how}."
)
_HELP = " Say so honestly in a few words, and help with what is yours: short sentences, simple words, a pause between them."
_AT_SLOWEST = (
    "Tool note: nothing changed: your voice is already as slow as it goes.",
    " Say so in a few words, and help with what is yours: shorter sentences, simpler words, a pause between them.")
_AT_USUAL = ("Tool note: nothing changed: your voice is already at its usual speed.", " Say so in a few words and go on.")
_AT_FULL_SPEED = (
    "Tool note: nothing changed: your voice is already as fast as people talk in life.",
    " Say so in a few words and go on; if the caller wants it faster still, call this again with faster.")
_AT_FASTEST = ("Tool note: nothing changed: your voice is already as fast as it goes.", " Say so in a few words and go on.")
_HOW = {PaceWish.SLOWER: "slower", PaceWish.MUCH_SLOWER: "much slower", PaceWish.FASTER: "faster",
        PaceWish.FULL_SPEED: "at full speed", PaceWish.USUAL: "at your usual speed"}
_AT_LIMIT = {PaceWish.SLOWER: _AT_SLOWEST, PaceWish.MUCH_SLOWER: _AT_SLOWEST, PaceWish.FASTER: _AT_FASTEST,
             PaceWish.FULL_SPEED: _AT_FULL_SPEED, PaceWish.USUAL: _AT_USUAL}


def pace_tool_declaration() -> Dict[str, Any]:
    """The tool in the neutral shape the realtime adapters wrap (the adapter adds `"type": "function"`)."""
    return {
        "name": SET_SPEAKING_PACE,
        "description": _DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {CHANGE: {"type": "string", "enum": [wish.value for wish in PaceWish],
                                    "description": _CHANGE_DESCRIPTION}},
            "required": [CHANGE],
        },
    }


def parse_pace_wish(arguments: Any) -> Optional[PaceWish]:
    """The wish a call's `arguments` JSON string carries; None when it carries none."""
    try:
        return PaceWish(json.loads(arguments)[CHANGE])
    except (KeyError, TypeError, ValueError):
        return None


def step(pace: VoicePace, wish: PaceWish, usual: VoicePace = VoicePace.NATURAL) -> VoicePace:
    """The pace after `wish`; `pace` itself where the wish leads no further. `usual`: what this call goes back to."""
    if wish is PaceWish.USUAL:
        return usual
    if wish is PaceWish.FULL_SPEED:
        return max(pace, VoicePace.NATURAL, key=_SCALE.index)
    if wish is PaceWish.MUCH_SLOWER:
        return _SCALE[0]
    at = _SCALE.index(pace) + (1 if wish is PaceWish.FASTER else -1)
    return _SCALE[min(max(at, 0), len(_SCALE) - 1)]


def pace_tool_answer(wish: PaceWish, after: VoicePace, outcome: PaceOutcome, interpreting: bool = False) -> str:
    """The function_call_output of a wish that was read: what happened, and what is left for Lelik to say."""
    if outcome is PaceOutcome.NOW:
        fact, rest = _DONE.format(how=_HOW[wish], end=_SLOWEST if after is _SCALE[0] else ""), _GO_ON
    elif outcome is PaceOutcome.NEXT_CALL:
        fact, rest = _UNCHANGED + _NEXT_CALL.format(how=_HOW[wish]), ""
    elif outcome is PaceOutcome.AT_LIMIT:
        fact, rest = _AT_LIMIT[wish]
    else:
        fact, rest = _UNCHANGED, _HELP
    return with_translation(fact, outcome is PaceOutcome.NOW) if interpreting else fact + rest
