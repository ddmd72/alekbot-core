"""The kernel's stored names (COACHING_PLATFORM_RFC §5.1, §5.2.2, §5.2.3, §5.2.9, §5.3.7). Pure: stdlib only.

Every name here is stored for ever once the switch (P18) writes the first record: a readable token, never a design id
(I1, PP-1, R4 appear in docstrings only). A type's names are declared in its vocabulary and steps and carry its
package id and a colon (`<package>:<name>`); the kernel's carry none. `tests/unit/coaching/stored_names.golden` lists
every one of them by namespace, and its test fails on a changed or removed name.

Only names the RFC, or the kernel concept it follows, gives are here: where the RFC is silent the concept's step
contracts (its §3) and state model (its §4) name them, made readable tokens (the milestones, the typed fields, the exit
writes).

This module holds the closed enumerations, the open name sets and the exit-write shape of one concept, the stored
names, waiving the
one-public-class rule (RFC §4.1, as `word_schedule.py` does).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final, Mapping, Optional, Tuple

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
LAST_REPLAN, REPLAN_TRIGGER, PLAN_CHECK_ATTR = "last_replan", "replan_trigger", "plan_check"
FINDING, AGREED_DATES, PAUSES, LAST_RETURN, CHECK_PROGRESS = ("finding", "agreed_dates", "pauses", "last_return",
                                                              "check_progress")
LET_GO: Final[str] = "let_go"           # an open point let go (`open_points.py`), of the types that declare open points
PROJECT_CLOSED: Final[str] = "project_closed"   # the project's close and its opening again (`project_closing.py`), by code

BELIEF_ATTRIBUTES: Tuple[str, ...] = (PATTERNS, ENGAGEMENT)
GIVEN_ATTRIBUTES: Tuple[str, ...] = (RHYTHM, AVAILABILITY, TIME_OUTSIDE, EVENTS, SPAN, GROUND_RULES, HOW_COACHED,
                                     GOALS_ATTR, DIRECTION, SITUATIONS, REQUESTS, MATERIAL, INTERESTS, SELF_VIEW)
PROCESS_ATTRIBUTES: Tuple[str, ...] = (PHASE, BOUND_FOR, FRAME, SETTING, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR,
                                       UNIT_RESULT, LAST_REPLAN, REPLAN_TRIGGER, PLAN_CHECK_ATTR, FINDING,
                                       AGREED_DATES, PAUSES, LAST_RETURN, CHECK_PROGRESS, LET_GO, PROJECT_CLOSED)
KERNEL_ATTRIBUTES: Tuple[str, ...] = BELIEF_ATTRIBUTES + GIVEN_ATTRIBUTES + PROCESS_ATTRIBUTES
# Computed on every read, never stored: a type may not store a name of these either.
COMPUTED_NAMES: Tuple[str, ...] = ("status", "sittings_run", "review_due", "silence", "sitting_day", "break_effect",
                                   "agenda")

AVAILABILITY_PARTS: Tuple[str, ...] = ("sittings", "window", "daily_message", "limit")
# The agreed sitting days (`availability:sittings`, read by `sitting_day`, §5.4.6).
WEEKDAYS: Tuple[str, ...] = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# The entry id prefix of each kernel list attribute (§5.2.3: `goal-3`, `wish-5`, `trig-1`, `brk-1`, `date-4`,
# situations `situ-`; the open wishes are `how_coached` entries, §5.6.3). Events are a list too, each with its date and
# outcome (`date_passed` reads every event, §5.4.3; concept §3.14: "each passed or near date"), `evt-`. So are what the
# client asked to work on, brought and likes: each stands and ends alone, and a second one erases none.
LIST_PREFIXES: Mapping[str, str] = {
    GOALS_ATTR: "goal", HOW_COACHED: "wish", REPLAN_TRIGGER: "trig", PAUSES: "brk", AGREED_DATES: "date",
    SITUATIONS: "situ", EVENTS: "evt", LET_GO: "letgo", REQUESTS: "req", MATERIAL: "mat", INTERESTS: "like",
}

# The typed fields of a pause span, an entry of `pauses` (§5.2.3): both ends are the first active day.
SPAN_FIELDS: Tuple[str, ...] = ("start", "resumes_on", "ended_on", "break_kind", "practice", "contact", "span_kind")
UNDER_CHECK: Final[str] = "under_check"   # a unit plan in force while the programme plan's check is pending (§5.3.6)
UNCHECKED: Final[str] = "unchecked"       # a unit plan in force past a check that failed, until the check is made (§5.3.6)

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
SMALL_DOCUMENTS: Tuple[str, ...] = ("_latest_evidence", "_pointer", "_claims", "_mirror",   # under coaching_current/
                                    "_plan_run", "_talk_read")
ID_COUNTERS: Final[str] = "_ids"                                         # coaching_current/_ids/{kind}
ROOT_FIELDS: Tuple[str, ...] = ("package", "form_version", "created_at", "start_on")
CLIENT_DAY_FIELDS: Tuple[str, ...] = ("sent",)
CLAIMS_FIELDS: Tuple[str, ...] = ("last_claimed_on",)                    # _claims: the day tick's guard (§5.4.1)
MIRROR_FIELDS: Tuple[str, ...] = ("mode", "generation", "day")            # _mirror: the stage mirror's last write
PLAN_RUN_FIELDS: Tuple[str, ...] = ("state", "at", "task", "cause")      # _plan_run: the plan run's mark (§5.4.8)
TALK_READ_FIELDS: Tuple[str, ...] = ("state", "at", "task", "waiting", "read", "since")   # _talk_read: the talk to read (hook 10)

# The store's own documents (P10, §5.2.5, §5.2.6). The log collection of each record kind; a projection document's
# fields (one per attribute, or per key of a `keyed: open` attribute under `keys/`), its anchors, and the small
# documents' fields: the newest evidence per kind, the pointer, an id counter's next number. The record-kind
# exits (the plan record, a sitting's close, `EXIT_WRITES`) keep their anchors in a document each, so a plan write and a
# sitting's close never contend. An id counter is `_ids/counters/{counter}`: a record kind's value, a list
# attribute's key for its entry ids, or a plan's kind and `for` for its versions (P11).
RECORD_COLLECTIONS: Mapping[RecordKind, str] = {
    RecordKind.VALUE: "coaching_values", RecordKind.EVIDENCE: "coaching_evidence", RecordKind.NOTE: "coaching_notes",
    RecordKind.PLAN: "coaching_plans", RecordKind.SITTING: "coaching_sittings",
    RecordKind.PLAN_FINDING: "coaching_code_findings", RecordKind.PACK_COPY: "coaching_code_pack_copies",
    RecordKind.EPOCH: "coaching_code_epochs", RecordKind.DAY_CLAIM: "coaching_code_day_claims",
    RecordKind.RETURN_MARK: "coaching_code_return_marks", RecordKind.CONTACT_IN: "coaching_code_contacts_in",
}
PROGRAMME_COLLECTION, CURRENT_COLLECTION, CLIENT_DAYS_COLLECTION = ("coaching_programme", "coaching_current",
                                                                    "coaching_client_days")
KEYS_COLLECTION: Final[str] = "keys"                                     # coaching_current/{attribute}/keys/{key}
PARTS_COLLECTION: Final[str] = "parts"                                   # coaching_code_pack_copies/{pc-N}/parts/{part}
COUNTERS_COLLECTION: Final[str] = "counters"                             # coaching_current/_ids/counters/{counter}
# The record kinds' anchor documents, per step: the record-kind exits (the plan record, a sitting's close) and the
# newest note, a coaching call of its own the step at work follows (COACHING_PLATFORM_RFC §5.3.7 item 3).
EXIT_DOCUMENTS: Mapping[RecordKind, str] = {RecordKind.PLAN: "_exit_plan", RecordKind.SITTING: "_exit_sitting",
                                            RecordKind.NOTE: "_last_note"}
PROJECTION_FIELDS: Tuple[str, ...] = ("attribute", "key", "values", "anchors", "due")
ANCHORS_FIELDS: Tuple[str, ...] = ("by_step", "by_value")                # `anchors` of a projection or exit document
ANCHOR_FIELDS: Tuple[str, ...] = ("id", "on", "at")                      # one anchor (by_step: step -> anchor)
ANCHOR_VALUE_FIELDS: Tuple[str, ...] = ("field", "value", "id", "on", "at")   # one entry of `by_value`
EXIT_FIELDS: Tuple[str, ...] = ("anchors",)
LATEST_EVIDENCE_FIELDS: Tuple[str, ...] = ("by_kind",)                   # _latest_evidence: kind -> evidence record
# _pointer: the next line (null: none is left) with the unit plan, version and attempt it is a line of (P16c)
POINTER_FIELDS: Tuple[str, ...] = ("line", "plan", "version", "attempt")
COUNTER_FIELDS: Tuple[str, ...] = ("next",)                              # an id counter: the number the next id gets

# How each stored key is shaped (§5.2.2, §5.2.3, §5.4.6), for the golden file; `ids.py` makes them.
KEY_SHAPES: Mapping[str, str] = {
    "record_id": "<prefix>-<n>",
    "entry_id": "<attribute prefix>-<n>",
    "sitting": "<yyyy-mm-dd>:<box>:<seq>",
    "day_claim": "<yyyy-mm-dd>",
    "contact_in": "<yyyy-mm-dd>:<origin>",
    "client_day": "<user_id>:<yyyy-mm-dd>",
    "keyed_open": "<attribute>/keys/<key>",
    "pack_copy_part": "<pack copy id>/parts/<part>",
    "return_mark": "brk-<n> | silence:<yyyy-mm-dd> | sittings:<yyyy-mm-dd>",
    "id_counter": "_ids/counters/<counter>",
    # A plan's versions count per plan kind and `for` (§5.2.3), in a counter of their own (P11).
    "plan_version_counter": "<plan_kind>:<for>",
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
TURN, TURN_QUOTE, FILE_QUOTE = "turn", "turn_quote", "file_quote"
TURN_SOURCES: Tuple[str, ...] = (TURN, TURN_QUOTE)          # the client's words of a turn: they came in a modality
QUOTE_SOURCES: Tuple[str, ...] = (TURN_QUOTE, FILE_QUOTE)
FALLBACK: Final[str] = "fallback"        # a sitting code opened, because nobody had
KERNEL_ORIGINS: Tuple[str, ...] = ("chat", "call", "intake", FALLBACK)                     # an open set (§4.4)
TRIAL_LINE: Final[str] = "trial"     # the intake's trial sitting has no plan line
PACK_COPY_AT_START: Final[str] = "start"      # a copy point, and what the first copy `serves`
PACK_COPY_AT_FRAME: Final[str] = "frame"      # the other copy point: such a copy `serves` the frame's value
PACK_VERSION: Final[str] = "pack_version"     # the evidence field code fills from the pack copy in force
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


class PartStands(str, Enum):
    """How a part of a sitting's plan stands, as the coach says it (`sitting_state.py`)."""

    NOT_REACHED = "not_reached"
    IN_WORK = "in_work"
    FINISHED = "finished"


class PartMark(str, Enum):
    """How a finished part went: done without the coach, done with help, or tried and not come right."""

    ALONE = "alone"
    WITH_HELP = "with_help"
    NOT_DONE = "not_done"


class KernelCloser(str, Enum):
    """The kernel's own closers of a sitting (`closed_by`); a type adds its closer ids."""

    DAY_END = "day_end"
    PAUSE = "pause"


# What the kernel's rule of a line keeps in a sitting's record (`line_rule.py`, §5.5.5): the coach's word on whether the
# line was run to its end, and why a sitting that ended short stopped: too much for once, stuck on something, something
# from outside; or words of the coach's own, alone or beside one of these.
RAN_FIELD: Final[str] = "ran"
RAN: Tuple[str, ...] = ("yes", "cut_short")
RAN_YES: Final[str] = "yes"
STOPPED_FIELD: Final[str] = "stopped"
STOPPED: Tuple[str, ...] = ("too_much", "stuck", "outside")
STOPPED_WORDS_FIELD: Final[str] = "stopped_words"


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


class GoalOutcome(str, Enum):
    """A goal's outcome (kernel concept §3.3): `dropped` only by the client's word."""

    OPEN = "open"
    REACHED = "reached"
    PAST = "past"
    DROPPED = "dropped"


class UnitResult(str, Enum):
    """`unit_result`'s result (kernel concept §3.8): `not_met` names the failing part, `unscored` the part not run."""

    MET = "met"
    NOT_MET = "not_met"
    UNSCORED = "unscored"


class ReplanMode(str, Enum):
    """`last_replan`'s mode (kernel concept §3.11): only review mode closes the review due."""

    REVIEW = "review"
    TRIGGERED = "triggered"


class DailyMessage(str, Enum):
    """`availability`'s daily-message part (kernel concept §4.1, PP-40, `day.daily_message`): every active day, only
    on a sitting day or with the provider's `content_due`, or never."""

    ON = "on"
    LIGHTER = "lighter"
    OFF = "off"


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
CONFIRMED: Final[str] = "confirmed"   # `patterns`' one level above provisional (kernel concept §4.1)

# The kernel's plan-check milestones (kernel concept §3.5, AK CH3; `plan_check.milestones`, all on): the first plan
# for a frame value, the plan after a re-intake, a setting change, the plateau option. A type turns one off in its
# `steps` (`milestones_off`) and adds its own.
KERNEL_MILESTONES: Tuple[str, ...] = ("first_plan", "after_reintake", "setting_change", "plateau_option")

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


@dataclass(frozen=True)
class KernelExitWrite:
    """A kernel step's exit write: the attribute, or the record kind, whose write by that step is the step's exit, read
    through that step's anchor on it (so an interim write, a `bound_for` included, never takes a due off the agenda);
    `every_entry` when the exit is every entry answered. An attribute's anchors are on its projection document
    (§5.2.5); a record kind's exit is anchored by the store (P10)."""

    attribute: str = ""
    record_kind: Optional[RecordKind] = None
    every_entry: bool = False

    @property
    def target(self) -> str:
        """The exit's target by name: the attribute (whose projection keeps the anchors), or the record kind's value
        (anchored by the store, P10)."""
        return self.record_kind.value if self.record_kind is not None else self.attribute


# Every kernel step, with its exit write, or None for a step that has none (a client message ends by its send). The
# RFC names intake's, plan_check's and the return's (§5.3.7, §5.4.3); the others follow the concept's step contracts
# (§3): the plan step's exit is the plan record itself, a sitting's its record's close, `unit_plan`'s the unit,
# `check`'s its check progress, `plateau`'s and `review`'s the last re-plan, `unit_end`'s the unit result, a pause and
# the finish a span of `pauses`.
EXIT_WRITES: Mapping[str, Optional[KernelExitWrite]] = {
    START: KernelExitWrite(BOUND_FOR),
    INTAKE: KernelExitWrite(BOUND_FOR),
    GOALS: KernelExitWrite(BOUND_FOR),
    PLAN: KernelExitWrite(record_kind=RecordKind.PLAN),
    PLAN_CHECK: KernelExitWrite(FINDING, every_entry=True),
    UNIT_PLAN: KernelExitWrite(UNIT),        # P11: the unit a unit plan's coming into force opens is written by=unit_plan
    # Its record's close; lesson writes carry by=sitting. P10: the exit reads the record's `closed_at`, not its creation.
    SITTING: KernelExitWrite(record_kind=RecordKind.SITTING),
    UNIT_END: KernelExitWrite(UNIT_RESULT),
    CHECK: KernelExitWrite(CHECK_PROGRESS),
    PLATEAU: KernelExitWrite(LAST_REPLAN),
    REVIEW: KernelExitWrite(LAST_REPLAN),
    CLIENT_MESSAGE: None,
    PAUSE: KernelExitWrite(PAUSES),
    RETURN_ENTRY: KernelExitWrite(LAST_RETURN),
    RETURN_END: KernelExitWrite(LAST_RETURN),
    FINISH: KernelExitWrite(PAUSES),
}
