"""Which results of a specialist are a decision input of the ranking. Pure: stdlib and domain.

The ranker is needed where the bot has to make a decision; what the bot only performed or had acknowledged is
mechanical and brings no ranking call. A result's nature (`result_nature`, declared by the registry) maps here to its
word in the input vocabulary, or to None for no input.
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Mapping, Optional

from .result_nature import ResultNature

RESULT_INPUT_VALUES: Mapping[ResultNature, Optional[str]] = MappingProxyType({
    ResultNature.WEB_CONTENT: "web-search",
    ResultNature.FILE_CONTENT: "file-read",
    ResultNature.FINDINGS: "specialist-answer",
    ResultNature.ACTION_DONE: None,
    # What the bot looks up for its own reference (memory, maps) is context it holds or can fetch again, not news that
    # asks for a decision (owner, 2026-12-07).
    ResultNature.REFERENCE: None,
})


def input_value_of(nature: ResultNature) -> Optional[str]:
    """The input vocabulary word of a result of this nature; None when the result is mechanical."""
    return RESULT_INPUT_VALUES[nature]
