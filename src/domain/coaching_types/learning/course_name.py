"""What a course is called on a screen: its language, in the owner's UI language (the calls' choice screen, a kept call's
Cabinet card). Pure.

A course knows its language only once its intake recorded it, and a language no pack covers has the name the learner gave it;
before either the course goes by its project's title. Two open courses of one language would read alike, so there, and on a
card, which outlives its course, the title stands beside the language.

The module holds the read's shape beside the names on purpose (one concept), waiving the one-public-class rule.

Public interface:
    CourseSummary(language, own_name, level)     what a course's records say of it; `code` its language's code or None
    course_names(courses, ui_language) -> Tuple[str, ...]     the open courses' names, in the order given
    full_course_name(project, course, ui_language) -> str     one course's name with its project's title
"""
from collections import Counter
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from ...language import LanguageCode
from ...language_names import language_label
from ...project import Project
from .vocabulary import OTHER

_JOIN = " · "


@dataclass(frozen=True)
class CourseSummary:
    """`language`: the stored value, a pack's code or `other` ("": not recorded yet); `own_name`: what the learner called
    an `other` one; `level`: the level the course works towards now ("": none yet)."""

    language: str = ""
    own_name: str = ""
    level: str = ""

    @property
    def code(self) -> Optional[str]:
        return self.language if self.language and self.language != OTHER else None


def _title(project: Project) -> str:
    return project.title or project.slug


def _language(course: CourseSummary, ui_language: LanguageCode) -> str:
    if course.code is not None:
        return language_label(course.code, ui_language) or course.code.upper()
    name = " ".join(course.own_name.split())
    return name[:1].upper() + name[1:]


def course_names(courses: Sequence[Tuple[Project, CourseSummary]], ui_language: LanguageCode) -> Tuple[str, ...]:
    languages = [_language(course, ui_language) for _, course in courses]
    alike = Counter(name.casefold() for name in languages)
    return tuple(_title(project) if not name else name if alike[name.casefold()] == 1 else name + _JOIN + _title(project)
                 for (project, _), name in zip(courses, languages))


def full_course_name(project: Project, course: CourseSummary, ui_language: LanguageCode) -> str:
    name = _language(course, ui_language)
    if not name:
        return _title(project)
    return name + _JOIN + project.title if project.title and project.title.casefold() != name.casefold() else name
