"""The kinds of run hook 1 tells apart (COACHING_PLATFORM_RFC §5.3.4): by them the summary chooses its rows, a type's
section what it says, and a card kind declares where it is counted. `kernel_hooks.run_kind` says which one a run is.
Pure: stdlib only."""
from __future__ import annotations

from enum import Enum


class RunKind(str, Enum):
    CHAT = "chat"                   # the client is in the run
    CALL_REVIEW = "call_review"
    REMINDER = "reminder"           # and any other run without the client
    DAY_MESSAGE = "day_message"     # the kernel's own day run
    PLANNING = "planning"           # the coach's own run that makes the next plan, the client away and nothing posted
