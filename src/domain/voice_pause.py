"""How long Lelik waits after the caller falls silent before he takes their words for finished
(decisions/lelik_voice_modes.md § The pause before he answers). Pure: stdlib only.

Every call opens at `USUAL`, today's behaviour; only a caller's wish in the call changes it (`voice_pause_tool.py`). The
numbers stand here and nowhere else. They are the silence a provider that owns the turns is set to; where the relay owns
them, it waits the difference to `USUAL` itself.
"""
from enum import Enum
from typing import Any, Dict, Final, Optional

# In a resumed call's session config, and in the end-of-call report of a call in which it was changed: the pause's value.
PAUSE_FIELD: Final[str] = "voice_pause"


class WaitingPause(str, Enum):
    USUAL = "usual"
    LONG = "long"
    VERY_LONG = "very_long"


PAUSE_MS: Final[Dict[WaitingPause, int]] = {
    WaitingPause.USUAL: 800, WaitingPause.LONG: 1500, WaitingPause.VERY_LONG: 2500,
}


def pause_of(value: Any) -> Optional[WaitingPause]:
    """The pause a stored or received value names; None for none, and for a name this code does not know."""
    return next((pause for pause in WaitingPause if pause.value == value), None)


def added_s(pause: WaitingPause) -> float:
    """How much longer than usual the wait is."""
    return (PAUSE_MS[pause] - PAUSE_MS[WaitingPause.USUAL]) / 1000
