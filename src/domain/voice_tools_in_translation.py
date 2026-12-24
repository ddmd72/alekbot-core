"""What an interpreter call adds to the two tools with which Lelik changes his own voice, the pace and the pause
(decisions/lelik_voice_modes.md § Interpreter behaviour). Pure: stdlib.

An interpreter never loses a sentence of the talk: "slower, please" may be meant for the other person, and Lelik cannot
be sure. So the tool is used beside the translation, not instead of it: a voice that slows without need harms nobody, a
sentence the other side never hears does. Only what is plainly said to Lelik himself is not translated.

Public interface:
    WISH_IN_TRANSLATION
    with_translation(fact, done) -> str
"""
from typing import Final

# Closes every translate note, which alone ("for translation only") would keep the model from the tools. It goes in
# before every utterance, so it stays one sentence; the rest is in the tools' descriptions, sent once.
WISH_IN_TRANSLATION: Final[str] = (
    " If they ask to go slower or faster or not to be cut off, call the tool for it first, then translate them all the "
    "same, unless they name you, Lelik, or can be meant for nobody else."
)
_DONE = (
    " The words that asked for it are still to be translated: say them now, whole, to the other person, and nothing about "
    "the change. Only if you have said them already, or they were for you alone, tell the one who asked in a word or two "
    "of their language."
)
_NOT_DONE = (
    " The words that asked for it are still to be translated, unless you have said them already or they were for you "
    "alone: say them now, whole, to the other person. Then tell the one who asked, in a few words of their language, that "
    "nothing changed."
)


def with_translation(fact: str, done: bool) -> str:
    """A tool's answer in an interpreter call: `fact`, what came of the wish, and what is left to say."""
    return fact + (_DONE if done else _NOT_DONE)
