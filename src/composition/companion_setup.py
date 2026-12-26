"""The companions' extractor and the web call's "keep as a file" (VOICE_CALL_LIVE_TEXT_RFC §4.11): the one extractor
runner the voice call summarizer and the call-file summaries run through, the tutor call's project service, and the
service that keeps a call as a file (or sends a tutor call to its project through the tutor call service)."""
from dataclasses import dataclass
from typing import Any, Optional

from ..config.environment import EnvironmentConfig
from ..ports.alert_sink import AlertSinkPort
from ..domain.coaching_types.learning.lesson_sheet import CallsOf
from ..ports.quota_service import QuotaService
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..services.call_text_file_service import CallTextFileService
from ..services.prompt_builder import PromptBuilder
from ..services.user_notification_service import UserNotificationService
from ..utils.logger import logger
from .companion_extractor_runner import CompanionExtractorRunner
from .language_setup import Languages
from .project_setup import ProjectBasis, Projects
from .coaching_engine_setup import CoachingEngine
from .tutor_call_setup import build_course_choice, build_tutor_calls
from ..services.coaching_types.learning.course_choice_service import CourseChoiceService
from ..services.coaching_types.learning.tutor_call_service import TutorCallService


@dataclass(frozen=True)
class Companions:
    extractor_runner: CompanionExtractorRunner
    call_text_files: CallTextFileService
    tutor_calls: Optional[TutorCallService] = None   # a tutor call on its bound Learning project; None without the workspace
    courses: Optional[CourseChoiceService] = None    # the learner's courses a tutor call can name; None without the projects


def build_companions(db_client: Any, env_config: EnvironmentConfig, *, container: Any, user_repo: UserRepository,
                     quota_service: QuotaService, notification_service: UserNotificationService,
                     languages: Languages, projects: Optional[Projects] = None,
                     basis: Optional[ProjectBasis] = None,
                     task_queue: Optional[TaskQueue] = None,
                     alerts: Optional[AlertSinkPort] = None,
                     calls: Optional[CallsOf] = None, coaching: Optional[CoachingEngine] = None) -> Companions:
    """The extractor runner, the tutor call service (with the projects, their basis and the task queue that carries the
    call review) and the call text file service built over them. `calls`: how the calls of a course's
    lessons stand (`tutor_call_setup.build_kept_calls`); `coaching`: the engine a sent call is marked through."""
    logger.info("🧑‍🏫 Initializing companion extractor: call summaries, call text files...")
    # repo=None is safe: the summarizer builds its prompt with include_biographical=False, the only path that reads it.
    extractor = CompanionExtractorRunner(
        context_builder=container.context_builder,
        user_repo=user_repo,
        prompt_builder=PromptBuilder(repo=None, assembly_service=container.assembly_service),
        quota_service=quota_service,
        prompt_content_store=container.prompt_content_store,
        language_service=languages.resolver,
        effective_config=container.config_service.effective_for,
    )
    tutor_calls = (build_tutor_calls(container=container, projects=projects, basis=basis, user_repo=user_repo,
                                     notifications=notification_service, task_queue=task_queue, alerts=alerts,
                                     calls=calls, coaching=coaching)
                   if projects is not None and basis is not None and task_queue is not None else None)
    call_text_files = CallTextFileService(
        extractor=extractor,
        drive=container.user_drive_service,
        notifications=notification_service,
        users=user_repo,
        localization=languages.localization_port,
        language=languages.resolver,
        prompt_content=container.prompt_content_store,
        tutor_calls=tutor_calls,
    )
    return Companions(extractor_runner=extractor, call_text_files=call_text_files, tutor_calls=tutor_calls,
                      courses=(build_course_choice(projects=projects, basis=basis, user_repo=user_repo)
                               if projects is not None and basis is not None and tutor_calls is not None else None))
