"""CourseChoiceService: the learner's open courses for a tutor call, the one a call names, and what a kept call's course is
called (NATIVE_CALL_APP_RFC §5.8). Learning's `VoiceCourses` (`domain/voice_course.py`).

A course is a Learning project with a programme: `summary_of` answers None for a project that is none, and such a project is
neither listed nor taken for a call by name. A tutor call that names no course goes to the open project the voice binding
names, a project without a programme included; with none bound (the course called last was closed, or no choice was ever
made), to the only open course when there is exactly one (`course_of_call`). The list's `last` is that same answer.

The choice moves that one binding (`chosen`), so there is no second memory of "the last course": the page, the app, the
Siri phrase of an older app and the tutor's offer in the chat all read the same pointer.

Public interface:
    CourseChoiceService(projects, users, binding, summary_of)
    open_courses(user_id, ui_language) -> Tuple[VoiceCourse, ...]       a store error raises
    open_course(user_id, slug) -> Optional[Project]                     a store error raises
    course_of_call(user_id) -> Optional[Project]                        a binding that cannot be read raises
    chosen(user_id, slug) -> None                                       never raises
    name_of(user_id, slug, ui_language) -> Optional[str]                an open or a closed course; None: no such project
"""
import asyncio
from typing import Awaitable, Callable, Optional, Sequence, Tuple

from ....domain.coaching_types.learning.course_name import CourseSummary, course_names, full_course_name
from ....domain.language import LanguageCode
from ....domain.project import Project, is_valid_slug
from ....domain.project_template import ProjectType
from ....domain.voice_course import VoiceCourse
from ....ports.project_store_port import ProjectStorePort
from ....ports.user_repository import UserRepository
from ....utils.logger import logger
from .tutor_binding_service import TutorBindingService

# (user_id, slug) -> what the programme's records say of the course; None: the project is no programme
SummaryOf = Callable[[str, str], Awaitable[Optional[CourseSummary]]]
_Course = Tuple[Project, CourseSummary]


class CourseChoiceService:
    def __init__(self, projects: ProjectStorePort, users: UserRepository, binding: TutorBindingService,
                 summary_of: SummaryOf) -> None:
        self._projects = projects
        self._users = users
        self._binding = binding
        self._summary_of = summary_of

    @staticmethod
    def _is_open(project: Optional[Project]) -> bool:
        return project is not None and project.archived is None and project.template == ProjectType.LEARNING.value

    async def _courses(self, user_id: str) -> Tuple[_Course, ...]:
        candidates = [project for project in await self._projects.list_projects(user_id) if self._is_open(project)]
        summaries = await asyncio.gather(*(self._summary_of(user_id, project.slug) for project in candidates))
        return tuple((project, summary) for project, summary in zip(candidates, summaries) if summary is not None)

    async def open_courses(self, user_id: str, ui_language: LanguageCode) -> Tuple[VoiceCourse, ...]:
        courses = await self._courses(user_id)
        unnamed = await self._unnamed(user_id, courses)
        return tuple(VoiceCourse(project=project.slug, name=name, language=summary.code, level=summary.level or None,
                                 last=unnamed is not None and project.slug == unnamed.slug)
                     for (project, summary), name in zip(courses, course_names(courses, ui_language)))

    async def course_of_call(self, user_id: str) -> Optional[Project]:
        return await self._unnamed(user_id)

    async def _unnamed(self, user_id: str, courses: Optional[Sequence[_Course]] = None) -> Optional[Project]:
        """The one rule of a call that names no course. `courses`: the open ones, when they are read already; else they
        are read only with nothing bound, and a failed read leaves the call unbound (logged)."""
        user = await self._users.get_user(user_id)
        if user is not None and user.tutor_project:
            bound = await self._projects.get_project(user_id, user.tutor_project)
            if bound is not None and bound.archived is None:
                return bound
        if courses is None:
            try:
                courses = await self._courses(user_id)
            except Exception:
                logger.error("[CourseChoice] %s: nothing is bound and the courses could not be read; the call is unbound",
                             user_id[:8], exc_info=True)
                return None
        return courses[0][0] if len(courses) == 1 else None

    async def open_course(self, user_id: str, slug: str) -> Optional[Project]:
        if not is_valid_slug(slug):
            return None
        project, summary = await asyncio.gather(self._projects.get_project(user_id, slug),
                                                self._summary_of(user_id, slug))
        return project if self._is_open(project) and summary is not None else None

    async def chosen(self, user_id: str, slug: str) -> None:
        try:
            await self._binding.bind(user_id, slug)
        except Exception:
            logger.error("[CourseChoice] %s: the call is of %s, but the choice was not kept", user_id[:8], slug,
                         exc_info=True)

    async def name_of(self, user_id: str, slug: str, ui_language: LanguageCode) -> Optional[str]:
        project, summary = await asyncio.gather(self._projects.get_project(user_id, slug),
                                                self._summary_of(user_id, slug))
        return full_course_name(project, summary or CourseSummary(), ui_language) if project is not None else None
