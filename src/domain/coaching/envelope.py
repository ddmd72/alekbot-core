"""The envelope every record carries (COACHING_PLATFORM_RFC §5.2.3). Pure: stdlib and domain.

Code writes the envelope: the id, the kind, the shape's version, the client day (`on`, from `client_day`), the instant
(`at`, which orders the records of one day), the step it was written by (`by`: a kernel step, a type step, or
`engine`; for a coach write the call's required `step` field, §5.3.7), the actor and, for a coach write, its reason.

Public interface:
    TurnRef(id, generation, seq, attempt)   the turn a coach write came from
    FORM_VERSION                            the shapes' version this build writes
    Envelope(...)                           the fields above
    envelope_problem(envelope, steps)       why the envelope cannot be stored, or None
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import date, datetime
from typing import Collection, Optional, Tuple

from .names import ENGINE, Actor, Flag

ROLE_AGENT_PREFIX = f"{Actor.ROLE_AGENT.value}:"
FORM_VERSION = 1      # the version of the record shapes this build writes (`form_version`)


@dataclass(frozen=True)
class TurnRef:
    id: str
    generation: int
    seq: int
    attempt: int


@dataclass(frozen=True)
class Envelope:
    id: str
    kind: str
    form_version: int
    on: date
    at: datetime
    by: str
    actor: str
    why: str = ""
    turn: Optional[TurnRef] = None
    flags: Tuple[str, ...] = ()


ENVELOPE_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(Envelope))
TURN_FIELDS: Tuple[str, ...] = tuple(f.name for f in fields(TurnRef))
_FLAGS = frozenset(f.value for f in Flag)


def envelope_problem(envelope: Envelope, steps: Collection[str]) -> Optional[str]:
    """Why `envelope` cannot be stored, or None: an unknown actor, a step outside `steps` (the kernel's and the
    type's), an unread flag, an instant without a zone, or a coach write without a reason (I10, ruling 24)."""
    actor = envelope.actor
    if actor not in (Actor.COACH_TURN.value, Actor.CODE.value) and not (
            actor.startswith(ROLE_AGENT_PREFIX) and len(actor) > len(ROLE_AGENT_PREFIX)):
        return f"unknown actor {actor!r}"
    if envelope.by != ENGINE and envelope.by not in steps:
        return f"unknown step {envelope.by!r}"
    unknown = [flag for flag in envelope.flags if flag not in _FLAGS]
    if unknown:
        return f"unknown flags {unknown}"
    if envelope.at.tzinfo is None:
        return "the instant has no zone"
    if actor == Actor.COACH_TURN.value and not envelope.why.strip():
        return "a coach write needs a reason (why)"
    return None
