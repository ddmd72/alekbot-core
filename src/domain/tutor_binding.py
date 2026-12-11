"""The voice tutor's binding to one Learning project (owner decision R3, alek-ops `designs/learning_type_build_plan.md`
§4). Pure: stdlib only.

The learner binds Lelik, the voice tutor, from inside a project. The binding is one pointer field on the user's record
(`UserProfile.tutor_project`), so two bindings at once are impossible by construction, not by a check: binding in
project B releases project A, and the tool's answer names A, which the bot tells the learner. Closing the bound project
clears the pointer. A tutor call reads the pointer: no binding, the call runs as before, with no project.

Public interface:
    TutorBinding(bound, previous)
"""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class TutorBinding:
    """A bind's outcome: `bound` False when nothing was written (no such user); `previous` the project the pointer named
    before (None: none), which lost the binding when it differs from the new one."""

    bound: bool
    previous: Optional[str] = None
