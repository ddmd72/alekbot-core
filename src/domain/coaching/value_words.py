"""A value record's typed fields in words, for the summary, the progress section and the pages. Pure: stdlib and
domain.

Free text the coach or the client wrote is data, never text a reader could take for an instruction: in the summary
and the progress section (system-voice parts) it is collapsed to one line, cut at `signal_value`'s cap and
JSON-quoted; a line of the unit plan in force is quoted whole (`quoted_whole`: the coach acts on all of it); a page
(`uncut`) shows it whole on one line, since a page's lines each carry their record's id.

Public interface:
    quoted(text, uncut=False) -> str
    quoted_whole(text) -> str
    whole_words(value, uncut=False) -> str
    value_words(value, descriptor, uncut=False) -> str
    clock_words(at, zone) -> str                    the time of day in the client's zone; one in UTC says so
"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from ..code_signal import signal_value
from ..local_time import local_moment
from .descriptor import TypeDescriptor
from .extension.vocabulary import FieldKind
from .kernel_vocabulary import KERNEL_VOCABULARY
from .records import ValueRecord


def _one_line(text: Any) -> str:
    """A value on one line; the entries of a list (a plan line's ids) joined by a comma."""
    words = ", ".join(map(str, text)) if isinstance(text, (list, tuple)) else str(text)
    return " ".join(words.split())


def quoted(text: Any, uncut: bool = False) -> str:
    """Free text as a summary line carries it (capped, quoted) or as a page does (`uncut`: whole, unquoted)."""
    return _one_line(text) if uncut else signal_value(_one_line(text))


def quoted_whole(text: Any) -> str:
    """Free text on one line, JSON-quoted, uncut."""
    return json.dumps(_one_line(text), ensure_ascii=False)


def whole_words(value: Any, uncut: bool = False) -> str:
    """A field the coach acts on all of (a line of the plan, a trigger): a text or a list never capped, another kind as
    stored."""
    if isinstance(value, (int, float, bool, date)):
        return str(value)
    return quoted(value, uncut=True) if uncut else quoted_whole(value)


def clock_words(at: datetime, zone: str) -> str:
    """`19:05` on the client's clock. Where their zone is not known it is read in UTC and says so."""
    local = local_moment(at, zone)
    return f"{local:%H:%M}" + (" UTC" if local.tzname() == "UTC" else "")


def value_words(value: ValueRecord, descriptor: TypeDescriptor, uncut: bool = False) -> str:
    """A value's typed fields in words: free text quoted (`quoted`), every other kind as stored."""
    attribute = KERNEL_VOCABULARY.attribute(value.attribute) or descriptor.vocabulary.attribute(value.attribute)
    specs = {s.name: s for s in (attribute.fields_for(value.key if attribute and attribute.parts else None)
                                 if attribute else ())}
    parts = []
    for name, raw in value.fields.items():
        if raw is None:
            continue
        spec = specs.get(name)
        if spec is None or spec.kind is FieldKind.TEXT:
            shown = quoted(raw, uncut)
        elif isinstance(raw, (list, tuple)):
            shown = ", ".join(quoted(r, uncut) if isinstance(r, str) else str(r) for r in raw)
        else:
            shown = str(raw)
        parts.append(shown if name in ("value", "text") and len(value.fields) == 1 else f"{name}: {shown}")
    if value.standing:
        parts.append(f"standing {value.standing}")
    return " · ".join(parts)
