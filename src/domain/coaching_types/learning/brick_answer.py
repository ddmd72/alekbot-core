"""The one shape in which a model answers what the learner's words show of the bricks, after a sitting (`talk_brick_texts.py`) as after a call
(`call_brick_texts.py`): `{"bricks": [{"id", "mark", "covers", "missing", "quotes": [{"m", "text", "shows", "copied"}]}]}`, an empty list
when they show nothing. Pure: stdlib.

It is enforced here, whatever the model was told: an answer in which any entry is not this shape is refused whole, never read in
part, and is then asked for again. Whether an id is on the list and a quote is in its message is for the code that stores the marks
(`talk_answer.py` and what follows it).

Public interface:
    RESPONSE_SCHEMA                        the same as a JSON schema, for a call that has one of its own
    read_talk_answer(data) -> dict         the answer, trimmed; ValueError for any other shape
"""
from __future__ import annotations

from typing import Any, Dict, Final, List, Tuple

BRICKS: Final[str] = "bricks"
MARKS: Final[Tuple[str, ...]] = ("right", "wrong", "doubtful")
COVERS: Final[Tuple[str, ...]] = ("whole", "part")
SHOWS: Final[Tuple[str, ...]] = ("right", "wrong")
ENTRY_FIELDS: Final[Tuple[str, ...]] = ("id", "mark", "covers", "missing", "quotes")
QUOTE_FIELDS: Final[Tuple[str, ...]] = ("m", "text", "shows", "copied")


def _object(properties: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(properties)}


RESPONSE_SCHEMA: Final[Dict[str, Any]] = _object({BRICKS: {"type": "array", "items": _object({
    "id": {"type": "string", "description": "The brick's id as the list gives it."},
    "mark": {"type": "string", "enum": list(MARKS)},
    "covers": {"type": "string", "enum": list(COVERS)},
    "missing": {"type": "string", "description": "The main corner not seen yet; empty when whole."},
    "quotes": {"type": "array", "items": _object({
        "m": {"type": "integer", "description": "The number of the message the words stand in."},
        "text": {"type": "string", "description": "The learner's exact words, mistakes included."},
        "shows": {"type": "string", "enum": list(SHOWS)},
        "copied": {"type": "boolean"},
    })},
})}})


def read_talk_answer(data: Any) -> Dict[str, Any]:
    """The answer, checked entry by entry. The error names an entry and a field, never the learner's words."""
    if not isinstance(data, dict) or set(data) != {BRICKS} or not isinstance(data[BRICKS], list):
        raise ValueError(f"the answer is one JSON object with the single key {BRICKS}, a list")
    return {BRICKS: [_read_entry(n, item) for n, item in enumerate(data[BRICKS], start=1)]}


def _read_entry(n: int, item: Any) -> Dict[str, Any]:
    where = f"entry {n}"
    if not isinstance(item, dict) or set(item) != set(ENTRY_FIELDS):
        raise ValueError(f"{where} is an object with exactly the fields {', '.join(ENTRY_FIELDS)}")
    if not isinstance(item["id"], str) or not item["id"].strip():
        raise ValueError(f"{where} holds no text in id")
    for field, allowed in (("mark", MARKS), ("covers", COVERS)):
        if item[field] not in allowed:
            raise ValueError(f"{where}: {field} is one of {', '.join(allowed)}")
    if not isinstance(item["missing"], str):
        raise ValueError(f"{where}: missing is a string, empty when whole")
    if not isinstance(item["quotes"], list):
        raise ValueError(f"{where}: quotes is a list")
    quotes: List[Dict[str, Any]] = [_read_quote(f"{where}, quote {k}", q) for k, q in enumerate(item["quotes"], start=1)]
    return {"id": item["id"].strip(), "mark": item["mark"], "covers": item["covers"],
            "missing": item["missing"].strip(), "quotes": quotes}


def _read_quote(where: str, quote: Any) -> Dict[str, Any]:
    if not isinstance(quote, dict) or set(quote) != set(QUOTE_FIELDS):
        raise ValueError(f"{where} is an object with exactly the fields {', '.join(QUOTE_FIELDS)}")
    if type(quote["m"]) is not int:     # bool is an int and no message number
        raise ValueError(f"{where}: m is the message's number")
    if not isinstance(quote["text"], str) or not quote["text"].strip():
        raise ValueError(f"{where} holds no text in text")
    if quote["shows"] not in SHOWS:
        raise ValueError(f"{where}: shows is one of {', '.join(SHOWS)}")
    if not isinstance(quote["copied"], bool):
        raise ValueError(f"{where}: copied is true or false")
    return {f: quote[f] for f in QUOTE_FIELDS}
