"""What a programme gives the fold of its project's conversation, and the day on what the fold leaves (COACHING_PLATFORM_RFC
§5.7 hook 8). Pure: the texts are code's, shipped by deploy.

The fold reads the whole session once more and writes, in the section Handoff of `state.md`, where the sitting stands for
the coach of the next session, who comes in with none of the talk. The talk alone does not tell it what the record made of
it, and it saw code's counts as they stood under each message, never as they stand now. So code gives it, read at the
moment of the fold (`fold_text`):

- whether a sitting was held in the session, since what the fold writes is stored by that (below);
- the sitting held last with its plan and how each part stands; an open one stands in the records' own form, below;
- what the records show, as `client/now.md` holds it (`summary.render_summary`, uncut);
- the places to look (`places`), when the type writes its records at the fold: what its half found in the talk with nothing on
  record (`extension/fold.py`), in its own words;
- every fact the type counts for a hint that holds now, of all kinds of runs. A run hands the host only the kinds whose
  facts began last (`cards.foremost`), so a fact may hold for weeks and never be shown; here none waits.

What the fold is to make of it is the type's to say, in its `FOLD.md`.

**The day on the section** (`handoff`). The next session reads it at every message, for days, so it must say as of when it
is true, and the fold itself cannot be trusted with that: a fold with no sitting in its session would put its own day on
an old status, or drop it. So code writes the head line and keeps the parts apart:

| The session | What is stored |
|---|---|
| a sitting was held in it | `status_head` with the day of this fold, then what the fold wrote; whatever stood there before is replaced |
| none was held; the section opens with a dated status | that status as it stands, under its own day, then `later_head` with the day of this fold and what the fold wrote, in place of what stood there |
| the record could not be read; the same | the same, under a head that says it is not known whether one was held |
| the same, and there is no dated status | `plain_head` with the day of this fold, then what the fold wrote |

So a status lives until the fold after the next sitting, and its day never moves. The day is the client's, by the type's
cutoff hour, as every other day they and the coach go by; the fold's own date is UTC's.

**Held in the session** (`held_since`): something of the sitting was written since the fold before: its record, its plan,
how its parts stand, or a close that was not the kernel's own. A sitting code opened to keep a phrase, and one that the
day's end closed, are none. Code goes by the record alone, so a talk that ran as a sitting whose opening was refused counts
as none, and the heads say no more than that.

Public interface:
    fold_text(inp, day, held, found, word, failed=(), places="") -> str   the block's text; `failed`: the kinds that were not counted
    unread_text(day, word) -> str                           the same when the records could not be read
    held_since(inp, since) -> bool                          whether one was held since then
    last_sitting(inp) -> Optional[SittingRecord]             the one held last, open or closed
    sitting_word(descriptor) -> str                         what the type calls a sitting
    handoff(day, held, word) -> (former, written) -> str    how the section is stored; `held` None: not known; "" for an
                                                            answer that says nothing, which the host refuses
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Callable, Final, Iterable, List, Optional, Sequence, Tuple

from . import strands
from .cards import Found
from .descriptor import TypeDescriptor
from .names import KernelCloser
from .records import SittingRecord
from .run_kind import RunKind
from .summary import SummaryInput, render_summary

_OPENING: Final[str] = (
    "What the record of this programme holds at this fold, on {day}, read by code a moment ago. It is no part of the "
    "conversation above and newer than all of it; nobody speaks here. What was once recorded in words (a plan, its reason, "
    "a wish) stands as you or the client put it then, and everything counted is code's count of now.")
_HELD: Final[str] = (
    "The record has a {word} held in this session. Code puts what you write in Handoff under the heading of a {word}'s status, with "
    "this day, in place of everything that stands there now.")
_NOT_HELD: Final[str] = (
    "The record has no {word} held in this session. {keeps}")
_KEEPS: Final[str] = (
    "If Handoff opens with a dated status of a {word}, code keeps that status word for word under its own day, and puts "
    "what you write beneath it with this day, in place of what stood beneath it before.")
_UNREAD: Final[str] = (
    "The record of this programme could not be read at this fold, on {day}, so nothing of it is shown and code cannot tell "
    "whether a {word} was held in this session: go by the conversation for that. {keeps}")
_FACTS: Final[str] = (
    "EVERY FACT CODE COUNTS FOR A HINT AND THAT HOLDS NOW, whether or not a hint on it ever stood in the conversation:")
_NO_FACTS: Final[str] = "none"
_NOT_COUNTED: Final[str] = "These could not be counted at this fold, so the list below says nothing of them: {kinds}"

_AS_OF: Final[str] = r"\d{4}-\d{2}-\d{2} \([A-Z][a-z]{2}\)"
_STATUS: Final[str] = ("Status of the {word} as of {day}, written when the conversation of that day was condensed. What was "
                       "said or recorded since goes before it.")
_LATER: Final[str] = "Since then, with no {word} on record, as of {day}:"
_LATER_UNREAD: Final[str] = (
    "Since then, as of {day}; the record could not be read then, so it is not known whether a {word} was held:")
_PLAIN: Final[str] = "As of {day}, when the conversation was condensed:"


def _head(form: str) -> "re.Pattern[str]":
    return re.compile(re.escape(form).replace(re.escape("{word}"), r"[^\n]{1,40}?").replace(re.escape("{day}"), _AS_OF))


_STATUS_LINE, _PLAIN_LINE = _head(_STATUS), _head(_PLAIN)
_LATER_LINES = (_head(_LATER), _head(_LATER_UNREAD))


def _day(day: date) -> str:
    return f"{day.isoformat()} ({day:%a})"


def sitting_word(descriptor: TypeDescriptor) -> str:
    return next((b.plan.word for b in descriptor.boxes if b.makes_sittings and b.plan is not None), "sitting")


# ----------------------------------------------------------------------------- the sitting


def _touched(sitting: SittingRecord, since: Optional[datetime]) -> bool:
    if since is None:
        return True
    by_kernel = sitting.closed_by in {closer.value for closer in KernelCloser}
    plan, state = sitting.plan, sitting.state
    written = (sitting.envelope.at, sitting.opened_at, None if by_kernel else sitting.closed_at,
               *((plan.at, *(change.at for change in plan.changes)) if plan is not None else ()),
               state.at if state is not None else None)
    return any(at is not None and at >= since for at in written)


def _sittings(inp: SummaryInput) -> Tuple[SittingRecord, ...]:
    standing = inp.facts.standing
    read = (*inp.facts.recent_sittings, *(standing.sittings if standing is not None else ()), *inp.open_sittings)
    return tuple({s.envelope.id: s for s in read if not s.by_code_alone}.values())


def held_since(inp: SummaryInput, since: Optional[datetime]) -> bool:
    return any(_touched(s, since) for s in _sittings(inp))


def last_sitting(inp: SummaryInput) -> Optional[SittingRecord]:
    if inp.open_sittings:
        return inp.open_sittings[-1]
    return max(_sittings(inp), key=lambda s: (s.performed_on, s.opened_at, s.seq), default=None)


# ----------------------------------------------------------------------------- the block


def _keeps(word: str) -> str:
    return _KEEPS.format(word=word)


def fold_text(inp: SummaryInput, day: date, held: bool, found: Iterable[Found], word: str,
              failed: Sequence[str] = (), places: str = "") -> str:
    last = last_sitting(inp)
    parts: List[str] = [_OPENING.format(day=_day(day)),
                        _HELD.format(word=word) if held else _NOT_HELD.format(word=word, keeps=_keeps(word))]
    if last is not None and not inp.open_sittings:
        parts.append("\n".join(line for strand in strands.last_held(inp.descriptor, last, True, inp.zone)
                               for line in strand.lines))
    parts.append(render_summary(inp, RunKind.CHAT, uncut=True, line_state=False).text)
    if places.strip():
        parts.append(places.strip())
    if failed:
        parts.append(_NOT_COUNTED.format(kinds=", ".join(failed)))
    facts = [f"- {signal.line()}" for f in found for signal in f.signals]
    parts.append("\n".join([_FACTS, *(facts or [_NO_FACTS])]))
    return "\n\n".join(parts)


def unread_text(day: date, word: str) -> str:
    return _UNREAD.format(day=_day(day), word=word, keeps=_keeps(word))


# ----------------------------------------------------------------------------- the day on the section


def _is_head(line: str) -> bool:
    return any(head.fullmatch(line.strip()) for head in (_STATUS_LINE, *_LATER_LINES, _PLAIN_LINE))


def _status_of(section: str) -> str:
    """The dated status the section opens with, its head line included; "" when it opens with none."""
    lines = section.strip().split("\n")
    if not _STATUS_LINE.fullmatch(lines[0].strip()):
        return ""
    end = next((n for n, line in enumerate(lines) if any(head.fullmatch(line.strip()) for head in _LATER_LINES)),
               len(lines))
    return "\n".join(lines[:end]).strip()


def handoff(day: date, held: Optional[bool], word: str) -> Callable[[str, str], str]:
    """How the section is stored (module docstring). A head line the fold copied from the section as it stood is taken out
    of what it wrote, and so is the kept status itself when its answer opens with it: neither may stand twice.
    An answer with nothing else in it gets no head line: a day over no words would pass the host's check for an empty
    section and put an empty status in the place of the one that stood."""
    def stored(former: str, written: str) -> str:
        status = "" if held else _status_of(former)
        if status and written.strip().startswith(status):
            written = written.strip()[len(status):]
        said = "\n".join(line for line in written.strip().split("\n") if not _is_head(line)).strip()
        if not said:
            return status
        if held:
            return "\n".join((_STATUS.format(word=word, day=_day(day)), said))
        if status:
            body = status.split("\n", 1)[-1].strip()
            said = said.removeprefix(body).strip()
            later = _LATER_UNREAD if held is None else _LATER
            return "\n\n".join((status, "\n".join((later.format(word=word, day=_day(day)), said)))) if said else status
        return "\n".join((_PLAIN.format(day=_day(day)), said))
    return stored
