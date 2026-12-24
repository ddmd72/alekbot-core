"""The kernel's records (COACHING_PLATFORM_RFC §5.2.3): what the store keeps, never updated or deleted (I3), except a
sitting record's code transitions (`open` → `closed`) and its added amendments. Pure: stdlib and domain.

Free text is content in named fields only (a why, their words, a note, a plan's prose): no count, gate or code
decision reads wording (§5.2.1). `client` is never a stored key: the client's words are `answer_text`, the coach's
`asked_text`. A field whose stored name is a Python keyword (`for`) carries it in its metadata (`stored_name`).

This module holds the frozen shapes of one concept, the stored records, waiving the one-public-class rule (RFC §4.1).

Public interface:
    ValueRecord, EvidenceSource, EvidenceRecord, NoteRecord, PlanRecord        the coach's kinds, through the tool
    SittingLine, Amendment, SittingRecord                                      sittings, written by code (a sitting's
                                                                               plan: `sitting_plan.py`, how its
                                                                               parts stand: `sitting_state.py`)
    PlanFinding, PackCopy, EpochRecord, DayClaim, ReturnMark, ContactIn        the code kinds
    PackPart                                                                   a pack copy's part, a document under it
    ProgrammeRoot                                                              `coaching_programme/root`
    stored_fields(cls) -> tuple                                                a record's stored field names
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date, datetime
from typing import Any, Mapping, Optional, Tuple, Union

from .envelope import Envelope
from .names import FALLBACK, Actor, KernelCloser, Outcome, SittingStatus
from .sitting_plan import SittingPlan
from .sitting_state import SittingState

_FOR = {"stored_name": "for"}


@dataclass(frozen=True)
class ValueRecord:
    """A value of an attribute (`kind: value`): `key` is a part, an entry id or a keyed attribute's key; `fields`
    are the attribute's typed fields (a text attribute has one field `text`)."""

    envelope: Envelope
    attribute: str
    fields: Mapping[str, Any]
    key: Optional[str] = None
    standing: Optional[str] = None
    status: Optional[str] = None
    epoch: Optional[str] = None
    supersedes: Optional[str] = None
    cites: Tuple[str, ...] = ()


@dataclass(frozen=True)
class EvidenceSource:
    kind: str
    modality: Optional[str] = None
    turn_ids: Tuple[str, ...] = ()
    file: Optional[str] = None
    span: Optional[Tuple[int, int]] = None


@dataclass(frozen=True)
class EvidenceRecord:
    envelope: Envelope
    evidence_kind: str
    fields: Mapping[str, Any]
    source: EvidenceSource
    asked_text: str = ""
    answer_text: str = ""
    about: Tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class NoteRecord:
    envelope: Envelope
    topic: str
    text: str
    about: Tuple[str, ...] = ()


@dataclass(frozen=True)
class PlanRecord:
    """A plan version, never in force by itself: coming into force is a value of `programme_plan` or `unit_plan`."""

    envelope: Envelope
    plan_kind: str
    for_: str = field(metadata=_FOR)
    version: int
    outline: Tuple[Mapping[str, Any], ...]
    text: str = ""
    derived_from: Optional[str] = None
    cites: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SittingLine:
    """The plan line a sitting runs, stamped with the plan version and the unit's attempt; the intake's trial has
    none (`SittingRecord.line` is then `TRIAL_LINE`)."""

    plan: str
    version: int
    unit: str
    attempt: int
    line: str


@dataclass(frozen=True)
class Amendment:
    """A later addition to a sitting's "what was done" (§5.2.3, §5.3.2): the client day and instant it was added (the
    instant orders a sitting's amendments), who added it (`actor`: the coach's re-runs the box's outcome rule, which
    ends a `sitting_outcome_unknown` due), the reason (required of the coach, I10), the fields, in the box's record
    fields (`sittings.amendment_problems`), and the id of the turn it was made in (empty: no turn's): what the client
    reports in that turn is recorded as evidence of the sitting, and a later amendment judges it again."""

    on: date
    at: datetime
    actor: Actor
    record: Mapping[str, Any]
    why: str = ""
    turn: str = ""


@dataclass(frozen=True)
class SittingRecord:
    """One sitting of one box (key `<day>:<box>:<seq>`, the envelope's id). `record` holds the type's "what was
    done", in its box's record fields; `amendments` the later additions, each dated. `closed_turn` is the id of the turn
    that closed it (empty when no turn did: the day's end), since the evidence that turn writes after its close is
    still the sitting's when a later amendment judges it again. `plan` is what the coach meant to do in it, None for a
    sitting nobody planned: of a box that keeps no plan, opened by code, reported afterwards, or older than plans.
    `state` is how the plan's parts stand, as the coach last said it: it may come after the close, which is not judged
    again for it."""

    envelope: Envelope
    box: str
    seq: int
    line: Union[SittingLine, str]     # a SittingLine, or TRIAL_LINE
    origin: str
    performed_on: date
    recorded_on: date
    opened_at: datetime
    status: SittingStatus = SittingStatus.OPEN
    closed_at: Optional[datetime] = None
    closed_by: Optional[str] = None
    outcome: Optional[Outcome] = None
    record: Mapping[str, Any] = field(default_factory=dict)
    amendments: Tuple[Amendment, ...] = ()
    closed_turn: str = ""
    plan: Optional[SittingPlan] = None
    state: Optional[SittingState] = None

    @property
    def closed_by_code(self) -> bool:
        """Whether the kernel closed it, at the day's end or for a pause: nobody said how it ended."""
        return self.closed_by in {closer.value for closer in KernelCloser}

    @property
    def by_code_alone(self) -> bool:
        """Whether code opened it because nobody had (a phrase saved at noon) and nobody planned or closed it since: a
        place to keep what was recorded, which says nothing of whether the client sat down with the coach that day. One
        closed by the coach or by a closer of the type was held, though nobody opened it."""
        return (self.origin == FALLBACK and self.plan is None
                and (self.closed_by is None or self.closed_by_code))


@dataclass(frozen=True)
class PlanFinding:
    envelope: Envelope
    plan: str
    version: int
    milestone: str
    part: str
    criterion: str
    text: str


@dataclass(frozen=True)
class PackCopy:
    envelope: Envelope
    pack: str
    pack_version: int
    serves: str
    parts: Tuple[str, ...]


@dataclass(frozen=True)
class PackPart:
    """One part of a pack copy, a document of its own under the copy's: its records as the type gave them, each a map
    the kernel never reads into."""

    part: str
    records: Tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class EpochRecord:
    envelope: Envelope
    opened_by: str


@dataclass(frozen=True)
class DayClaim:
    envelope: Envelope
    day: date
    state: str
    attempt: int
    task: str = ""
    invited: bool = False       # the day's message reached the client and offered the sitting


@dataclass(frozen=True)
class ReturnMark:
    envelope: Envelope
    entry: str
    days_away: int
    band: str


@dataclass(frozen=True)
class ContactIn:
    envelope: Envelope
    day: date
    origin: str
    turn_id: str = ""


@dataclass(frozen=True)
class ProgrammeRoot:
    package: str
    form_version: int
    created_at: datetime
    start_on: date


def stored_fields(cls: type) -> Tuple[str, ...]:
    """The stored field names of a record class, in declaration order (the envelope is its own namespace)."""
    return tuple(f.metadata.get("stored_name", f.name) for f in fields(cls) if f.name != "envelope")
