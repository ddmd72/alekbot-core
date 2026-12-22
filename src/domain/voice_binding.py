"""The voice companion's binding to one project: the outcome of a bind (COACHING_PLATFORM_RFC §6.2 rows 3 and 20).
Pure: stdlib only.

The binding is one pointer field on the user's record (`UserProfile.tutor_project`, the stored name kept as it is), so
two bindings at once are impossible by construction, not by a check: binding project B releases project A, and the
answer names A. Which project types bind, and what a bound call does, is the type's (Learning's voice tutor today,
`domain/coaching_types/learning/tutor_binding.py`); the host knows only the pointer and this outcome.

Public interface:
    VoiceBinding(bound, previous)
"""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class VoiceBinding:
    """A bind's outcome: `bound` False when nothing was written (no such user); `previous` the project the pointer named
    before (None: none), which lost the binding when it differs from the new one."""

    bound: bool
    previous: Optional[str] = None
