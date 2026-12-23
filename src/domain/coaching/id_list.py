"""Ids sent as one text: `G1, G2`, or a JSON list. Pure: stdlib only, so the record shapes' own modules may use it too.

Public interface:
    id_list(text) -> the ids it holds; ValueError for JSON that is no list
"""
from __future__ import annotations

import json
from typing import Any, Tuple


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
