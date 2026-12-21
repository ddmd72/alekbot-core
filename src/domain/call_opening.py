"""What a call bound to a project opened with, as the host carries it (COACHING_PLATFORM_RFC §6.2 row 5). Pure:
stdlib only.

The opening is the type's: the type draws it when the call starts, the call-kind record keeps it (`to_record`), and it
travels on the project request (`call_text_file.CallTextRequest.opening`) to the type's call file source
(`call_file_source.CallFileSource`), which alone reads it back. The host never looks inside it, so it is a protocol,
not a value: Learning's `tutor_lesson_opening.LessonOpening` (the project's slug and the call's must_say_today) is the
one implementation, and its stored shape is unchanged.

Public interface:
    CallOpening        .to_record() -> dict
"""
from typing import Any, Dict, Protocol


class CallOpening(Protocol):
    """A call's opening: whatever its type keeps on the call's record, as `to_record` writes it."""

    def to_record(self) -> Dict[str, Any]:
        """The opening as the call-kind record and the kept call's payload store it."""
        ...
