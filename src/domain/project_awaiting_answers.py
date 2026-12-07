"""A project's awaiting-answers list: the bot's short-term memory (RAM) of what it started and is waiting on.

The boundary: the list holds what the bot itself put in motion and that comes back in a later run: a question put to the
owner in the chat, an async call (a worker task, a deep research, a video, any delegated call whose result arrives in a
later run). It never holds project records (plan steps, what
others will deliver, deadlines, decisions): those are the project's long-term memory (HDD), the fold's state.md and log.md.
Smart is the only writer, through the `awaiting_answers` tool; the bot never closes an entry; only the project's fold sweeps the
list, by content, and code applies its outcome.

One module on purpose (waives one-class-per-file): one concept with its enums, the entry and the verdict. Pure: no I/O.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timezone, tzinfo
from enum import Enum
from typing import Any, Final, Mapping, Optional, Union
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict

ASK_ID_PREFIX: Final[str] = "A"            # A1, A2… per project, never reused
MAX_OPEN_ENTRIES: Final[int] = 20          # per project
TEXT_MAX_CHARS: Final[int] = 200           # question, why, note
CHECK_HOUR_LOCAL: Final[int] = 9           # a check fires at 09:00 in the owner's zone

REFUSAL_NOTHING_GIVEN: Final[str] = ("awaiting_answers only adds an entry; the open ones are already listed in this run under "
                                    "\"What you asked and are waiting on\".")

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Asked(str, Enum):
    OWNER = "owner"
    ASYNC_CALL = "async-call"


class AskOutcome(str, Enum):
    ANSWERED = "answered"
    NOT_NEEDED = "not-needed"


class AskState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class AskDraft(BaseModel):
    """A checked record call (`draft_from_args`)."""
    asked: Asked
    question: str
    why: str
    check_on: Optional[date] = None


class AskEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    slug: str
    entry_id: str                                      # "A3"
    number: int                                        # 3: the order and the counter
    asked: Asked
    question: str
    why: str
    since: date                                        # the owner-local day it was recorded
    check_on: Optional[date] = None
    reminder_note_id: Optional[str] = None             # the AgentNote that checks it; set after the create
    state: AskState = AskState.OPEN
    created_at: datetime
    outcome: Optional[AskOutcome] = None
    note: Optional[str] = None
    closed_at: Optional[datetime] = None
    closed_by_fold: Optional[str] = None               # the fold_id that swept it


@dataclass(frozen=True)
class AskVerdict:
    """One fold outcome, parsed by the fold and applied by the service."""
    entry_id: str
    outcome: AskOutcome
    note: Optional[str] = None


def entry_id(number: int) -> str:
    return f"{ASK_ID_PREFIX}{number}"


def _line(value: Any) -> Optional[str]:
    """One line: every run of whitespace, line breaks included, becomes one space. None when not a string."""
    if not isinstance(value, str):
        return None
    return " ".join(value.split())


def _text_refusal(args: Mapping[str, Any], name: str) -> Optional[str]:
    """The refusal reason for a missing, blank or over-long text, else None."""
    text = _line(args.get(name))
    if not text:
        return f"{name} is missing or blank"
    if len(text) > TEXT_MAX_CHARS:
        return f"{name} is over {TEXT_MAX_CHARS} characters"
    return None


def draft_from_args(args: Mapping[str, Any], today: date) -> Union[AskDraft, str]:
    """The checked draft of a record call, or the refusal reason (a `Tool error:` tail). Never raises on model input."""
    if not any(_line(args.get(name)) for name in ("asked", "question", "why")):
        return REFUSAL_NOTHING_GIVEN
    try:
        asked = Asked(args.get("asked"))
    except ValueError:
        return "asked must be one of owner, async-call"
    for name in ("question", "why"):
        reason = _text_refusal(args, name)
        if reason:
            return reason
    check_on: Optional[date] = None
    raw = args.get("check_on")
    if raw is not None and not (isinstance(raw, str) and not raw.strip()):
        if not isinstance(raw, str) or not _DAY.match(raw.strip()):
            return "check_on must be a day as YYYY-MM-DD"
        try:
            check_on = date.fromisoformat(raw.strip())
        except ValueError:
            return "check_on must be a day as YYYY-MM-DD"
        if check_on <= today:
            return "check_on must be later than today"
    return AskDraft(asked=asked, question=_line(args.get("question")) or "", why=_line(args.get("why")) or "",
                    check_on=check_on)


def _zone(zone: str) -> tzinfo:
    try:
        return ZoneInfo(zone)
    except Exception:  # an unknown or malformed zone name: UTC
        return timezone.utc


def reminder_due(check_on: date, zone: str) -> datetime:
    """`CHECK_HOUR_LOCAL` on `check_on` in `zone`, as an aware UTC instant; a zone that does not load is UTC."""
    local = datetime.combine(check_on, time(CHECK_HOUR_LOCAL), tzinfo=_zone(zone))
    return local.astimezone(timezone.utc)


def local_today(now: datetime, zone: str) -> date:
    return now.astimezone(_zone(zone)).date()


def entry_line(entry: AskEntry) -> str:
    check = f" · check on {entry.check_on.isoformat()}" if entry.check_on else ""
    return (f"{entry.entry_id} · asked {entry.asked.value} · since {entry.since.isoformat()}{check}"
            f" — {entry.question} — why: {entry.why}")
