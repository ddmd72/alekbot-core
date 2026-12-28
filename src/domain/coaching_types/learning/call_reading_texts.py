"""What the reader of a sent call is asked (COACHING_PLATFORM_RFC §5.6.2): its instruction and the shape of its answer.
Pure: stdlib only. Model-read text that ships with the code, as every `*_texts.py`; the reader has no other instruction.

What the reader marks, and what code makes of it: `call_marks.py`.

Public interface:
    FOLLOWED, SAID, HELPED                  the values an answer may take
    call_reading_instruction(language) -> str       `language`: the course's, by its English name
    RESPONSE_SCHEMA
"""
from __future__ import annotations

from typing import Any, Dict, Final, Tuple

FOLLOWED: Final[Tuple[str, ...]] = ("yes", "after_help", "no", "cannot_tell")
SAID: Final[Tuple[str, ...]] = ("alone", "with_help", "broke_off", "nothing")
HELPED: Final[Tuple[str, ...]] = ("repeated", "simpler", "own_language", "nothing")
_NO_LANGUAGE: Final[str] = "a language"

_INSTRUCTION: Final[str] = """\
A learner of {language} has had a voice call with a tutor. The marks you make go to the learner's record, and the next \
lessons are planned from them, so mark only what the words show; where they do not show it, say cannot_tell. The words \
come from speech recognition: what sounds alike may be its slip, and full stops and capitals are never the learner's.
For every answer of the learner, by its number:
followed: did they follow what the tutor had just said? yes | after_help (it was repeated, made simpler or translated \
first) | no (they say so, or answer beside the question) | cannot_tell
helped: where followed is no, what the tutor did after that answer that helped them follow: repeated | simpler | \
own_language | nothing; for every other answer nothing
said: alone | with_help (the tutor had given the word or form in this call before) | broke_off | nothing
mistakes: a list of [their words, the right words], only real mistakes of grammar or word choice in this one answer; an \
empty list is the usual case. A form the tutor had said before in this call is no mistake of the learner's.
Answer with one JSON object only: {{"answers": [{{"n": 1, "followed": "...", "helped": "...", "said": "...", "mistakes": \
[]}}, ...]}}"""


def _object(properties: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(properties)}


RESPONSE_SCHEMA: Final[Dict[str, Any]] = _object({"answers": {"type": "array", "items": _object({
    "n": {"type": "integer", "description": "The number of the learner's answer."},
    "followed": {"type": "string", "enum": list(FOLLOWED)},
    "helped": {"type": "string", "enum": list(HELPED)},
    "said": {"type": "string", "enum": list(SAID)},
    "mistakes": {"type": "array", "items": {"type": "array", "items": {"type": "string"}},
                 "description": "Pairs: their words, the right words."},
})}})


def call_reading_instruction(language: str) -> str:
    return _INSTRUCTION.format(language=" ".join(language.split()) or _NO_LANGUAGE)
