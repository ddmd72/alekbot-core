"""One call of the `coaching` write tool, parsed, and its answers (COACHING_PLATFORM_RFC §5.3.1, §5.3.7 item 1).
Pure: stdlib and domain.

A call is always `records: [ … ]` with a required `step`, the step every item of the call is written by (`by`). A call
without its step, or naming a step the programme does not run, is refused whole and writes nothing: the refusal names
the steps the programme may name and its `bound_for`, so one repair round can fix it. Otherwise each item is its own
write and its own answer: an item that is not an object, has an unknown op or repeats an earlier item's label is
refused alone, and the items after it still run.

This module holds the call's shapes and their parse, one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    Op                                                       the five ops, and `amend`, a role agent's alone (it is
                                                             offered to no coach, and refused from one)
    WriteItem(index, op, label, args), WriteCall(step, items)
    ItemAnswer(index, op, text, written, refused), WriteAnswer(text, failed, written)
    parse_call(args, steps) -> WriteCall | CallRefusal       `CallRefusal(reason, step_missing)`
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional, Tuple, Union

from . import coaching_tool_texts as texts

LABEL_PREFIX = "$"


class Op(str, Enum):
    SET = "set"
    ADD = "add"
    OBSERVE = "observe"
    NOTE = "note"
    PLAN = "plan"
    AMEND = "amend"


@dataclass(frozen=True)
class WriteItem:
    """One item of a call: its place (from 1), its op (None: unknown, or the item is no object), its label and its
    arguments as sent; `problem` is why the parse already refuses it."""

    index: int
    op: Optional[Op]
    label: str = ""
    args: Mapping[str, Any] = field(default_factory=dict)
    problem: str = ""


@dataclass(frozen=True)
class WriteCall:
    step: str
    items: Tuple[WriteItem, ...]


@dataclass(frozen=True)
class CallRefusal:
    reason: str
    step_missing: bool = False
    step: str = ""


@dataclass(frozen=True)
class ItemAnswer:
    """One item's answer: its line, the ids it wrote (none for a refusal or a no-op), and whether it was refused."""

    index: int
    op: str
    text: str
    written: Tuple[str, ...] = ()
    refused: bool = False


@dataclass(frozen=True)
class WriteAnswer:
    """The tool's answer to one call: its text, whether the call failed (refused whole, or any item refused), every
    id written, in order, and the counts the run line records (COACHING_PLATFORM_RFC §5.4.7): items refused, records
    written with a flag, same-day corrections (a value that supersedes with `why: correction`) and references by name
    that resolved to no record (kept as written, §5.3.1). `bound`: it wrote where the programme goes next (`bound_for`) or a
    `replan_trigger`, which may ask for a plan (`plan_due.py`). `broken`: an item is refused because the store failed, not for
    what it says: the same call may be taken later."""

    text: str
    failed: bool
    written: Tuple[str, ...] = ()
    refused: int = 0
    flagged: int = 0
    corrected: int = 0
    unresolved: int = 0
    bound: bool = False
    broken: bool = False


def _op(value: Any) -> Optional[Op]:
    try:
        return Op(str(value or "").strip().lower())
    except ValueError:
        return None


def parse_call(args: Mapping[str, Any], steps: Tuple[str, ...]) -> Union[WriteCall, CallRefusal]:
    """The call (module docstring), or why it is refused whole."""
    step = str(args.get("step") or "").strip()
    if not step:
        return CallRefusal("", step_missing=True)
    if step not in steps:
        return CallRefusal("", step=step)
    records = args.get("records")
    if not isinstance(records, list):
        # Text opening like JSON is a list an adapter could not read (`domain/text_arguments.py`), not prose.
        unread = isinstance(records, str) and records.lstrip().startswith(("[", "{"))
        return CallRefusal(texts.RECORDS_NOT_JSON if unread else texts.RECORDS_NOT_LIST, step=step)
    if not records:
        return CallRefusal(texts.RECORDS_EMPTY, step=step)
    items = []
    labels = set()
    for index, raw in enumerate(records, start=1):
        if not isinstance(raw, dict):
            items.append(WriteItem(index, None, problem=texts.ITEM_NOT_OBJECT))
            continue
        op = _op(raw.get("op"))
        label = str(raw.get("as") or "").strip().lstrip(LABEL_PREFIX)
        problem = "" if op is not None else texts.OP_UNKNOWN
        if not problem and label and label in labels:
            problem = texts.label_taken(label)
        if label and not problem:
            labels.add(label)
        items.append(WriteItem(index, op, label, dict(raw), problem))
    return WriteCall(step=step, items=tuple(items))
