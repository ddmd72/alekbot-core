from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .memory_inbox import Basis, SubmissionDraft
from .memory_inbox_items import normalize_items

# Marks the delivered call note in chat and in history; PROTOCOL_VOICE_PARTNER names it.
CALL_NOTE_PREFIX = "📞 "

# Heads a kept call note in the memory inbox, so the triage that reads the item knows its source from the item itself:
# the note is a model's retelling, written to the owner, and may be wrong (decisions/lelik_call_summary_keep.md).
CALL_NOTE_SUBMISSION_HEAD = (
    "An AI-written summary of the owner's call with Lelik, the owner's voice assistant, made right after the call and "
    "addressed to the owner as \"you\"; it may misremember or merge what was said."
)


def caller_spoke(turns: List[Dict[str, Any]]) -> bool:
    """True when at least one turn holds words of the caller. A call leaves a note only for what the caller
    brought into it (decisions/lelik_call_summary_keep.md), so a call where only Lelik spoke has nothing to note."""
    return any(str(turn.get("request_text") or "").strip() for turn in turns)


def call_note_submission(summary: str, call_place: Optional[str], turns: List[Dict[str, Any]],
                         timezone: str) -> SubmissionDraft:
    """A kept call note as one memory-inbox item (decisions/lelik_call_summary_keep.md): the note, an AI retelling of
    the owner's call written to the owner, headed by `CALL_NOTE_SUBMISSION_HEAD` and followed by where the owner called
    from when the relay knew it; basis `said`, since the retelling reports what the owner said; `said_when` the call's
    start on the owner's clock. Normalised and capped as every tool item is (`normalize_items`), so the inbox's limits
    hold here too."""
    note = f"{CALL_NOTE_SUBMISSION_HEAD}\n\n{summary}"
    information = f"{note}\n\nWhere you called from: {call_place}" if call_place else note
    starts = [datetime.fromisoformat(t["started_at"]) for t in turns if t.get("started_at")]
    said_when = ""
    if starts:
        try:
            zone = ZoneInfo(timezone or "UTC")
        except (ZoneInfoNotFoundError, KeyError):
            zone = ZoneInfo("UTC")
        said_when = f"{min(starts).astimezone(zone):%Y-%m-%d %H:%M}"
    [draft] = normalize_items([{"information": information, "basis": Basis.SAID.value, "said_when": said_when}]).drafts
    return draft


def late_answer_text(request: str, output: str) -> str:
    """Chat text for an answer the relay stopped waiting for. `request` is the relay's
    "intent: query" label; the query alone heads the note (whole label if it has no ": ")."""
    _, sep, query = request.partition(": ")
    return f"{CALL_NOTE_PREFIX}{query if sep else request}\n\n{output}"


def _call_label(call_kind: str) -> str:
    return "web call" if call_kind == "web" else "phone call"


def call_event_text(started_at: Optional[datetime], ended_at: Optional[datetime], timezone: str,
                    call_kind: str = "phone") -> str:
    """The system half of a call's history pair: an unmistakable event, so Alek never
    mistakes the note that follows for a reply of his own. Times in the user's zone."""
    label = _call_label(call_kind)
    if started_at is None or ended_at is None:
        return f"[System: {label} with Lelik ended. The note below is the call's record; it was not posted to the user's chat.]"
    try:
        tz = ZoneInfo(timezone or "UTC")
    except (ZoneInfoNotFoundError, KeyError):
        tz = ZoneInfo("UTC")
    minutes = max((ended_at - started_at).total_seconds(), 0) / 60
    duration = "under 1 min" if minutes < 1 else f"{round(minutes)} min"
    window = f"{started_at.astimezone(tz):%H:%M}–{ended_at.astimezone(tz):%H:%M}"
    return (
        f"[System: {label} with Lelik, {window} ({duration}). "
        "The note below is the call's record; it was not posted to the user's chat.]"
    )


def call_event_from_turns(turns: List[Dict[str, Any]], timezone: str, call_kind: str = "phone") -> str:
    """Same event, windowed by the relay's turn segments (ISO `started_at`/`ended_at`)."""
    starts = [datetime.fromisoformat(t["started_at"]) for t in turns if t.get("started_at")]
    ends = [datetime.fromisoformat(t["ended_at"]) for t in turns if t.get("ended_at")]
    return call_event_text(min(starts) if starts else None, max(ends) if ends else None, timezone, call_kind)
