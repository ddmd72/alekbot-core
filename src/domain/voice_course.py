"""The courses a caller can name for a tutor call, as the voice routes see them (NATIVE_CALL_APP_RFC § "The course of a
tutor call"). Pure: stdlib and domain.

The call screens list the caller's open courses and send the one they tapped with the call's start. What a course is, what
it is called and which one the calls went to last are the type's; Learning's `CourseChoiceService` is the one
implementation.

`VoiceCourseUnavailable` is a refusal, not a fault: the named course cannot take the call (closed, not the caller's, no
course, or unreadable), and no call is started in its place, since a call of another course would teach another language
and end up in another project.

The module holds the shape, the refusal and the protocol on purpose (one contract), waiving the one-public-class rule.

Public interface:
    VoiceCourse(project, name, language, level, last)
    VoiceCourseUnavailable
    CALL_PROJECT_FIELD
    VoiceCourses
        .open_courses(user_id, ui_language) -> Tuple[VoiceCourse, ...]
        .open_course(user_id, slug) -> Optional[Project]
        .course_of_call(user_id) -> Optional[Project]
        .chosen(user_id, slug) -> None
"""
from dataclasses import dataclass
from typing import Final, Optional, Protocol, Tuple

from .language import LanguageCode
from .project import Project

# The slug of the project a call was fed from, on its ticket record and its call-kind record: a dropped call is resumed
# only by a call of the same project (`VoiceResumeService`). Absent on a call no project feeds.
CALL_PROJECT_FIELD: Final[str] = "project"


@dataclass(frozen=True)
class VoiceCourse:
    """`project`: the slug the call's start names it by; `name`: what the screen calls it, in the UI language;
    `language`: the code of its language, None when no code stands for it (yet); `level`: the level it works towards now,
    None before it has one; `last`: a tutor call that names no course goes to this one."""

    project: str
    name: str
    language: Optional[str] = None
    level: Optional[str] = None
    last: bool = False


class VoiceCourseUnavailable(Exception):
    """The course named for the call cannot take it; no call was started."""


class VoiceCourses(Protocol):
    """The type's side of choosing a course for a call."""

    async def open_courses(self, user_id: str, ui_language: LanguageCode) -> Tuple[VoiceCourse, ...]:
        """The caller's open courses, the oldest first; at most one is `last`. A store error raises."""
        ...

    async def open_course(self, user_id: str, slug: str) -> Optional[Project]:
        """The caller's own open course `slug`, or None. A store error raises."""
        ...

    async def course_of_call(self, user_id: str) -> Optional[Project]:
        """The open project of a tutor call that names no course (the `last` one of the list, when it is a course), or
        None: the call is unbound. A store error that hides the binding raises."""
        ...

    async def chosen(self, user_id: str, slug: str) -> None:
        """The caller started a call of `slug`: calls that name no course go there from now on. Never raises."""
        ...
