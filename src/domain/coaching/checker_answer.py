"""The plan checker's answer (COACHING_PLATFORM_RFC §5.3.6 item 3): one JSON object holding its findings, read strictly.
Pure: stdlib and domain. Its shape is described to the model by the token `OUTPUT_FORMAT_COACHING_PLAN_CHECKER` and by
`RESPONSE_SCHEMA`; what a finding must hold is enforced here, whatever the model was told: an answer that is not this
shape raises `ValueError`, whose text the agent sends back in its retry, and nothing of it is kept.

A finding names the plan's part, the criterion that part does not meet, and what is wrong, each in words. No finding is
a full answer: the plan stands as it is.

Public interface:
    RESPONSE_SCHEMA
    read_checker_answer(data) -> tuple of CheckFinding      ValueError for any other shape
"""
from __future__ import annotations

from typing import Any, Dict, Final, List, Tuple

from .check_run import CheckFinding

FINDINGS: Final[str] = "findings"
FIELDS: Final[Tuple[str, ...]] = ("part", "criterion", "text")

RESPONSE_SCHEMA: Final[Dict[str, Any]] = {
    "type": "object",
    "properties": {
        FINDINGS: {
            "type": "array",
            "description": ("What in the plan does not hold, one object per finding; empty when the plan holds as it "
                            "is."),
            "items": {
                "type": "object",
                "properties": {
                    "part": {"type": "string", "description": "The part of the plan the finding is about, named as "
                                                              "the plan names it."},
                    "criterion": {"type": "string", "description": "What that part was held against: a named piece "
                                                                   "of the input, or a demand of the text the plan "
                                                                   "was made by."},
                    "text": {"type": "string", "description": "What is wrong and what it leads to for the client, in "
                                                              "plain sentences the coach can act on."},
                },
                "required": list(FIELDS),
            },
        },
    },
    "required": [FINDINGS],
}


def read_checker_answer(data: Any) -> Tuple[CheckFinding, ...]:
    if not isinstance(data, dict) or set(data) != {FINDINGS} or not isinstance(data[FINDINGS], list):
        raise ValueError(f"the answer is one JSON object with the single key {FINDINGS}, a list")
    found: List[CheckFinding] = []
    for n, item in enumerate(data[FINDINGS], start=1):
        if not isinstance(item, dict) or set(item) != set(FIELDS):
            raise ValueError(f"finding {n} is an object with exactly the fields {', '.join(FIELDS)}")
        empty = [f for f in FIELDS if not isinstance(item[f], str) or not item[f].strip()]
        if empty:
            raise ValueError(f"finding {n} holds no text in {', '.join(empty)}")
        found.append(CheckFinding(*(item[f].strip() for f in FIELDS)))
    return tuple(found)
