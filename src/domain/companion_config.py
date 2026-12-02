"""
CompanionTextMode — how a model turn is serialized into a consolidation batch or a call's text file.

Shared by `consolidation_serialization` and the call text file. (The per-channel companion memory policy that used to sit
here went with the text tutor, docs/10_rfcs/PROJECT_CHANNELS_RFC.md §8.)
"""

from enum import Enum


class CompanionTextMode(str, Enum):
    """How a model turn is serialized into the extraction batch."""
    SUMMARY = "summary"
    FULL = "full"
