"""How fast Lelik spoke on one call: the pace it started at and every change asked for, as facts code writes (the relay,
where the pace tool is answered, `voice_pace_tool.py`). Pure: stdlib and domain.

The relay keeps it for the call's life and reports it with the transcript (`pace` in the body of
`/voice/submit-transcript`). The main service remembers the last pace for the next ordinary tutor call, gives it to a
re-dial that continues a dropped call, and hands a bound tutor call's record on with the call (`CallHandoff.call_ended`),
so the coach can read that the learner had to be spoken to slower than the block asked. A record may be absent: an older
relay, or a call at the natural pace in which nothing was asked.

A second public class on purpose: a change exists only inside a call's pace.

Public interface:
    PACE_CONFIG_FIELD, PACE_REMEMBERED_FIELD, PACE_REPORT_FIELD
    PaceWish, PaceOutcome
    PaceChange(at, wish, before, after, outcome, by_caller)
    CallPace(started, changes);  .last;  .to_record();  CallPace.from_record(raw) -> Optional[CallPace]
    pace_of(value) -> Optional[VoicePace]
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Final, Optional, Tuple

from .voice_pace import VoicePace

# In the session config: {"start": <VoicePace value> | None, "remembered": bool}, in a call whose block named its pace also
# "usual", that pace, which "as before" goes back to; absent when there is neither.
PACE_CONFIG_FIELD: Final[str] = "voice_pace"
# On the call-kind record of such a call: its end report keeps a changed pace for the next one.
PACE_REMEMBERED_FIELD: Final[str] = "pace_remembered"
# In the end-of-call report: `CallPace.to_record()`.
PACE_REPORT_FIELD: Final[str] = "pace"


class PaceWish(str, Enum):
    """What the caller asked for: a step from the present pace, either end at once (the fast one is how people
    talk, never above), or back to the call's usual pace: the one its block named, else natural."""

    SLOWER = "slower"
    MUCH_SLOWER = "much_slower"
    FASTER = "faster"
    FULL_SPEED = "full_speed"
    USUAL = "usual"


class PaceOutcome(str, Enum):
    """What really came of a wish, by the provider's own answer."""

    NOW = "now"                      # the provider confirmed the new speed
    NEXT_CALL = "next_call"          # it did not; kept as the pace the next call starts at
    NOT_POSSIBLE = "not_possible"    # it did not, and nothing keeps the wish for the next call
    AT_LIMIT = "at_limit"            # the voice was already at that end of the scale


@dataclass(frozen=True)
class PaceChange:
    """`after` is the pace asked for, whatever the `outcome`. `by_caller`: the wish came in the reply to the caller's own
    words; False: code cannot tell who wanted it."""

    at: datetime
    wish: PaceWish
    before: VoicePace
    after: VoicePace
    outcome: PaceOutcome
    by_caller: bool


def pace_of(value: Any) -> Optional[VoicePace]:
    """The pace a stored or received value names; None for none, and for a name this code does not know."""
    return next((pace for pace in VoicePace if pace.value == value), None)


@dataclass(frozen=True)
class CallPace:
    started: VoicePace
    changes: Tuple[PaceChange, ...] = ()

    @property
    def last(self) -> VoicePace:
        """The pace last asked for: what the next call that goes by this one starts at."""
        return self.changes[-1].after if self.changes else self.started

    def to_record(self) -> Dict[str, Any]:
        return {"started": self.started.value, "changes": [
            {"at": change.at.astimezone(timezone.utc).isoformat(), "wish": change.wish.value,
             "before": change.before.value, "after": change.after.value, "outcome": change.outcome.value,
             "by_caller": change.by_caller} for change in self.changes]}

    @staticmethod
    def from_record(raw: Any) -> Optional["CallPace"]:
        """None for anything but the shape `to_record` writes: the pace is a remark on the call, never a reason to lose
        the call it came with."""
        try:
            return CallPace(VoicePace(raw["started"]), tuple(
                PaceChange(datetime.fromisoformat(change["at"]).astimezone(timezone.utc), PaceWish(change["wish"]),
                           VoicePace(change["before"]), VoicePace(change["after"]), PaceOutcome(change["outcome"]),
                           change["by_caller"] is True) for change in raw["changes"]))
        except (KeyError, TypeError, ValueError):
            return None
