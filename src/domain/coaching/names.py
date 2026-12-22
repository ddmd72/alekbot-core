"""The kernel's stored names (COACHING_PLATFORM_RFC §5.1, §5.2.2, §5.2.3, §5.2.9, §5.3.7). Pure: stdlib only.

Every name here is stored for ever once the switch (P18) writes the first record: a readable token, never a design id
(I1, PP-1, R4 appear in docstrings only). A type's names are declared in its vocabulary and steps and carry its
package id and a colon (`<package>:<name>`); the kernel's carry none. `tests/unit/coaching/stored_names.golden` lists
every one of them by namespace, and its test fails on a changed or removed name.

Only names the RFC (or the kernel concept it follows) gives as tokens are here. Where neither names a token (the
kernel milestones, most kernel attributes' typed fields, the exit writes of eleven kernel steps), nothing is invented:
those names wait for the owner's word (`docs/05_building_blocks/coaching/ENGINEERING.md`, "Held").

This module holds the closed enumerations and the open name sets of one concept, the stored names, waiving the
one-public-class rule (RFC §4.1, as `word_schedule.py` does).
"""
from __future__ import annotations

from enum import Enum
from typing import Final, Mapping, Tuple

PACKAGE_SEPARATOR: Final[str] = ":"
ENGINE: Final[str] = "engine"          # the `by` of a record code writes on its own (a span's end day, a copy)
COMMON_TEXT: Final[str] = "common"     # a step run on the kernel's common text alone has no skill (§5.3.7 item 4)

# ----------------------------------------------------------------------------- steps (§5.1)

START: Final[str] = "start"
INTAKE: Final[str] = "intake"
GOALS: Final[str] = "goals"
PLAN: Final[str] = "plan"
PLAN_CHECK: Final[str] = "plan_check"
UNIT_PLAN: Final[str] = "unit_plan"
SITTING: Final[str] = "sitting"
UNIT_END: Final[str] = "unit_end"
CHECK: Final[str] = "check"
PLATEAU: Final[str] = "plateau"
REVIEW: Final[str] = "review"
CLIENT_MESSAGE: Final[str] = "client_message"
PAUSE: Final[str] = "pause"
RETURN_ENTRY: Final[str] = "return_entry"
RETURN_END: Final[str] = "return_end"
FINISH: Final[str] = "finish"
RESTRICTION: Final[str] = "restriction"   # reserved for the deferred safety hold (D5, §5.5.9); no step runs it

KERNEL_STEPS: Tuple[str, ...] = (START, INTAKE, GOALS, PLAN, PLAN_CHECK, UNIT_PLAN, SITTING, UNIT_END, CHECK, PLATEAU,
                                 REVIEW, CLIENT_MESSAGE, PAUSE, RETURN_ENTRY, RETURN_END, FINISH)
RESERVED_STEPS: Tuple[str, ...] = (RESTRICTION,)

# ----------------------------------------------------------------------------- attributes (§5.2.9)

PATTERNS, ENGAGEMENT = "patterns", "engagement"
RHYTHM, AVAILABILITY, TIME_OUTSIDE, EVENTS, SPAN = "rhythm", "availability", "time_outside", "events", "span"
GROUND_RULES, HOW_COACHED, GOALS_ATTR, DIRECTION = "ground_rules", "how_coached", "goals", "direction"
SITUATIONS, REQUESTS, MATERIAL, INTERESTS, SELF_VIEW = "situations", "requests", "material", "interests", "self_view"
PHASE, BOUND_FOR, FRAME, SETTING = "phase", "bound_for", "frame", "setting"
PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT = "programme_plan", "unit", "unit_plan", "unit_result"
LAST_SITTING, LAST_REPLAN, REPLAN_TRIGGER, PLAN_CHECK_ATTR = "last_sitting", "last_replan", "replan_trigger", "plan_check"
FINDING, AGREED_DATES, PAUSES, LAST_RETURN, CHECK_PROGRESS = ("finding", "agreed_dates", "pauses", "last_return",
                                                              "check_progress")

BELIEF_ATTRIBUTES: Tuple[str, ...] = (PATTERNS, ENGAGEMENT)
GIVEN_ATTRIBUTES: Tuple[str, ...] = (RHYTHM, AVAILABILITY, TIME_OUTSIDE, EVENTS, SPAN, GROUND_RULES, HOW_COACHED,
                                     GOALS_ATTR, DIRECTION, SITUATIONS, REQUESTS, MATERIAL, INTERESTS, SELF_VIEW)
PROCESS_ATTRIBUTES: Tuple[str, ...] = (PHASE, BOUND_FOR, FRAME, SETTING, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR,
                                       UNIT_RESULT, LAST_SITTING, LAST_REPLAN, REPLAN_TRIGGER, PLAN_CHECK_ATTR, FINDING,
                                       AGREED_DATES, PAUSES, LAST_RETURN, CHECK_PROGRESS)
KERNEL_ATTRIBUTES: Tuple[str, ...] = BELIEF_ATTRIBUTES + GIVEN_ATTRIBUTES + PROCESS_ATTRIBUTES
# Computed on every read, never stored: a type may not store a name of these either.
COMPUTED_NAMES: Tuple[str, ...] = ("status", "sittings_run", "review_due", "silence", "sitting_day", "break_effect",
                                   "agenda")

AVAILABILITY_PARTS: Tuple[str, ...] = ("sittings", "window", "daily_message", "limit")

# The entry id prefix of each kernel list attribute (§5.2.3: `goal-3`, `wish-5`, `trig-1`, `brk-1`, `date-4`,
# situations `situ-`; the open wishes are `how_coached` entries, §5.6.3).
LIST_PREFIXES: Mapping[str, str] = {
    GOALS_ATTR: "goal", HOW_COACHED: "wish", REPLAN_TRIGGER: "trig", PAUSES: "brk", AGREED_DATES: "date",
    SITUATIONS: "situ",
}

# The typed fields of a pause span, an entry of `pauses` (§5.2.3): both ends are the first active day.
SPAN_FIELDS: Tuple[str, ...] = ("start", "resumes_on", "ended_on", "break_kind", "practice", "contact", "span_kind")
UNDER_CHECK: Final[str] = "under_check"   # a unit plan in force while the programme plan's check is pending (§5.3.6)

# ----------------------------------------------------------------------------- record kinds and their records


class RecordKind(str, Enum):
    """The kind of a stored record (§5.2.3; namespace `record_kind`). The last six are code kinds: only code
    writes them, and the coach's tool refuses each."""

    VALUE = "value"
    EVIDENCE = "evidence"
    NOTE = "note"
    PLAN = "plan"
    SITTING = "sitting"
    PLAN_FINDING = "plan_finding"
    PACK_COPY = "pack_copy"
    EPOCH = "epoch"
    DAY_CLAIM = "day_claim"
    RETURN_MARK = "return_mark"
    CONTACT_IN = "contact_in"


CODE_KINDS: Tuple[RecordKind, ...] = (RecordKind.PLAN_FINDING, RecordKind.PACK_COPY, RecordKind.EPOCH,
                                      RecordKind.DAY_CLAIM, RecordKind.RETURN_MARK, RecordKind.CONTACT_IN)

# The Firestore layout (§5.2.2): subcollections of the project record, and one per client.
COLLECTIONS: Tuple[str, ...] = (
    "coaching_programme", "coaching_values", "coaching_evidence", "coaching_notes", "coaching_plans",
    "coaching_sittings", "coaching_current", "coaching_code_findings", "coaching_code_pack_copies",
    "coaching_code_epochs", "coaching_code_day_claims", "coaching_code_return_marks", "coaching_code_contacts_in",
    "coaching_client_days",
)
ROOT_DOCUMENT: Final[str] = "root"                                       # coaching_programme/root
SMALL_DOCUMENTS: Tuple[str, ...] = ("_latest_evidence", "_pointer", "_claims", "_mirror")   # under coaching_current/
ID_COUNTERS: Final[str] = "_ids"                                         # coaching_current/_ids/{kind}
ROOT_FIELDS: Tuple[str, ...] = ("package", "form_version", "created_at", "start_on")
CLIENT_DAY_FIELDS: Tuple[str, ...] = ("sent",)

# How each stored key is shaped (§5.2.2, §5.2.3, §5.4.6), for the golden file; `ids.py` makes them.
KEY_SHAPES: Mapping[str, str] = {
    "record_id": "<prefix>-<n>",
    "entry_id": "<attribute prefix>-<n>",
    "sitting": "<yyyy-mm-dd>:<box>:<seq>",
    "day_claim": "<yyyy-mm-dd>",
    "contact_in": "<yyyy-mm-dd>:<origin>",
    "client_day": "<user_id>:<yyyy-mm-dd>",
    "keyed_open": "<attribute>/keys/<key>",
    "return_mark": "brk-<n> | silence:<yyyy-mm-dd> | sittings:<yyyy-mm-dd>",
}

# ----------------------------------------------------------------------------- the envelope's values


class Actor(str, Enum):
    """Who wrote a record (§5.2.3 `actor`): a coach turn, code, or a role agent (`role_agent:<role>`)."""

    COACH_TURN = "coach_turn"
    CODE = "code"
    ROLE_AGENT = "role_agent"


class Flag(str, Enum):
    """The flags a page or a due kind reads (§5.2.3); telemetry goes to the run line, never here."""

    UNCITED_CONCLUSION = "uncited_conclusion"
    YES_KEPT_PARTIAL = "yes_kept_partial"
    FALLBACK_OPEN = "fallback_open"


class EntryStatus(str, Enum):
    """A value record's `status` (§5.2.3): a list entry is `open` or `ended`; a re-plan trigger `open` or `taken`."""

    OPEN = "open"
    ENDED = "ended"
    TAKEN = "taken"


# ----------------------------------------------------------------------------- evidence, sittings, plans, spans

SOURCE_KINDS: Tuple[str, ...] = ("turn", "turn_quote", "file_quote", "code", "role_agent")   # an open set (§4.3)
QUOTE_SOURCES: Tuple[str, ...] = ("turn_quote", "file_quote")
KERNEL_ORIGINS: Tuple[str, ...] = ("chat", "call", "intake", "fallback")                     # an open set (§4.4)
TRIAL_LINE: Final[str] = "trial"     # the intake's trial sitting has no plan line
PACK_COPY_AT_START: Final[str] = "start"
MAX_QUOTED_TEXT: Final[int] = 2000   # `asked_text`, `answer_text`
MAX_EVIDENCE_NOTE: Final[int] = 240
MAX_NOTE_TEXT: Final[int] = 1500


class Modality(str, Enum):
    TYPED = "typed"
    SPOKEN = "spoken"


class PlanKind(str, Enum):
    PROGRAMME_PLAN = "programme_plan"
    UNIT_PLAN = "unit_plan"


class SittingStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class Outcome(str, Enum):
    """A closed sitting's outcome, decided by the box's rule (§5.3.2)."""

    DONE = "done"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


class KernelCloser(str, Enum):
    """The kernel's own closers of a sitting (`closed_by`); a type adds its closer ids."""

    DAY_END = "day_end"
    PAUSE = "pause"


class ClaimState(str, Enum):
    """The day claim's states (§5.4.1): forward-only, a released claim may be taken again."""

    CLAIMED = "claimed"
    STARTED = "started"
    SENT = "sent"
    RELEASED = "released"


class SpanKind(str, Enum):
    PAUSE = "pause"
    END = "end"


class Practice(str, Enum):
    """What a pause span keeps of the work (§5.2.3)."""

    NONE = "none"
    A_LITTLE = "a_little"


class Contact(str, Enum):
    """The client's word on being written to during a span (§5.2.3)."""

    UNSAID = "unsaid"
    MAY_WRITE = "may_write"
    DO_NOT_WRITE = "do_not_write"


class CheckProgress(str, Enum):
    """`check_progress`: how a concluding check's result counts toward a plateau (§5.5.3)."""

    GAINED = "gained"
    NO_GAIN = "no_gain"
    NOT_COUNTED = "not_counted"


class FindingAnswer(str, Enum):
    """The coach's answer to one plan finding (`set attribute=finding key=find-2 status=…`, §5.3.6)."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"


class PlanCheckStatus(str, Enum):
    """`plan_check`'s status (kernel concept §3.5; `retry`, the coach's re-queue after a failure, X11)."""

    PENDING = "pending"
    FINDINGS_IN = "findings_in"
    ANSWERED = "answered"
    FAILED = "failed"
    RETRY = "retry"


# The two ends of every standing scheme (kernel concept §4.3): a non-concluder's write, and a conclusion with no
# evidence. A type's ordered levels sit between them.
PROVISIONAL: Final[str] = "provisional"
NOT_SHOWN: Final[str] = "not_shown"

# ----------------------------------------------------------------------------- break kinds, due kinds

ORDINARY: Final[str] = "ordinary"
ILLNESS_OR_LOSS: Final[str] = "illness_or_loss"
KERNEL_BREAK_KINDS: Tuple[str, ...] = (ORDINARY, ILLNESS_OR_LOSS)
# Fitness-only break-kind fields, reserved and not built (ruling 18, §5.4.5): adding one later is an enumeration value
# and a reader, with no stored shape changed.
RESERVED_BREAK_KIND_FIELDS: Tuple[str, ...] = ("check_ons", "ends_on", "return")

KERNEL_DUE_KINDS: Tuple[str, ...] = (
    "plan_pending", "unit_plan_pending", "unit_end_pending", "reintake", "type_step_pending", "plan_check_answers",
    "plan_check_failed", "sitting_outcome_unknown", "date_passed", "replan", "review", "return_entry", "return_check",
    "return_end",
)

# ----------------------------------------------------------------------------- exit writes (§5.3.7 item 2)

# Each kernel step's exit write: the attribute its contract names, read through that step's anchor (so an interim
# write never takes a due off the agenda), and whether the exit is every entry answered. The RFC names these four;
# the exit writes of the other kernel steps wait for the owner's word ("Held", coaching ENGINEERING.md).
EXIT_WRITES: Mapping[str, Tuple[str, bool]] = {
    INTAKE: (BOUND_FOR, False),
    PLAN_CHECK: (FINDING, True),
    RETURN_ENTRY: (LAST_RETURN, False),
    RETURN_END: (LAST_RETURN, False),
}
