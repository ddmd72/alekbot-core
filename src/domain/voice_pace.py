from enum import Enum


class VoicePace(str, Enum):
    """How fast the voice companion speaks on a call, against the way people talk in life. What the speed of the voice
    provider is for each is not said here: that is the provider's own scale. Declared from the slowest up."""

    VERY_SLOW = "very_slow"
    SLOW = "slow"
    UNHURRIED = "unhurried"
    NATURAL = "natural"
    # Above the usual speed: a caller's own wish in a call (`voice_pace_tool.py`), never a pace a course names.
    QUICK = "quick"
