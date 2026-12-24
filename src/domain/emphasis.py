"""A message as it is read: without the marks a chat turns into italics, bold, a strike or code. Pure: stdlib only.

What the bot stores of an answer is the text it sent, with the marks in it (`_por favor?_`). Whoever looks for words in it,
or keeps some of them, means the words on the screen. So the marks go, and nothing else does: a mark goes where it stands
at the edge of a word, or round letters inside one (`com**o**`). An underscore between letters is a part of the name it
stands in (`uno_dos`), three in a row are a gap to fill, and a sign with a space on both sides is a sign (`5 * 3`).

Public interface:
    as_read(text) -> str
"""
from __future__ import annotations

import re
from typing import Final

_INSIDE: Final = re.compile(r"(\*{1,3}|~{1,2}|`+)([^\W\d_]+)\1")
_OPENING: Final = re.compile(r"(?<![^\W_])(?:[*~`]+|(?<!_)_{1,2}(?!_))(?=\S)")
_CLOSING: Final = re.compile(r"(?<=\S)(?:[*~`]+|(?<!_)_{1,2}(?!_))(?![^\W_])")


def as_read(text: str) -> str:
    return _CLOSING.sub("", _OPENING.sub("", _INSIDE.sub(r"\2", text)))
