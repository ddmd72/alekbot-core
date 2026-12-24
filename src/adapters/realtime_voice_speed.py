"""The one place with the numbers behind `VoicePace`: the realtime providers' `audio.output.speed`, a multiplier of the
voice's own speed that both take the same way (xAI 0.7-1.5, OpenAI 0.25-1.5; both references read 2026-12-23)."""
import time
from typing import Callable, Dict, Final

from src.adapters.realtime_setting_update import SettingUpdate
from src.domain.voice_pace import VoicePace

# The first four by the owner's ear, 2026-12-23; nobody has listened to QUICK yet.
VOICE_SPEED: Final[Dict[VoicePace, float]] = {
    VoicePace.VERY_SLOW: 0.7, VoicePace.SLOW: 0.8, VoicePace.UNHURRIED: 0.9, VoicePace.NATURAL: 1.0, VoicePace.QUICK: 1.15,
}


def pace_update(clock: Callable[[], float] = time.monotonic) -> SettingUpdate[VoicePace]:
    return SettingUpdate("set_voice_pace", VOICE_SPEED, ("audio", "output", "speed"), clock)
