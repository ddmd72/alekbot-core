"""Ids as a model sends them: several in one text (`G1, G2`, or a JSON list), and one that is not known. Pure: stdlib
only, so the record shapes' own modules may use it too.

Public interface:
    id_list(text) -> the ids it holds; ValueError for JSON that is no list
    closest(strange, known) -> of the ids known, those a refusal names: at most IDS_NAMED
"""
from __future__ import annotations

import json
from difflib import SequenceMatcher
from itertools import chain
from typing import Any, Final, Iterable, List, Tuple

IDS_NAMED: Final[int] = 30                          # of the ids known, in a refusal, the closest first
_IDS_COMPARED: Final[int] = 10                      # of the unknown ones, to find those


def id_list(text: str) -> Tuple[Any, ...]:
    text = text.strip()
    if text.startswith("["):
        try:
            ids = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(str(e)) from e
        if not isinstance(ids, list):
            raise ValueError(f"not a list of ids: {text!r}")
        return tuple(ids)
    return tuple(part.strip() for part in text.split(",") if part.strip())


def closest(strange: Iterable[str], known: Iterable[str]) -> Tuple[str, ...]:
    """The ids known, the closest to each unknown one first, by turns."""
    ids = tuple(dict.fromkeys(known))

    def ranked(said: str) -> List[str]:
        return sorted(ids, key=lambda i: -SequenceMatcher(None, said.casefold(), i.casefold()).ratio())

    by_turns = zip(*(ranked(said) for said in tuple(dict.fromkeys(strange))[:_IDS_COMPARED]))
    return tuple(dict.fromkeys(chain.from_iterable(by_turns)))[:IDS_NAMED]
