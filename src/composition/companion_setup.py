"""The companions' extractor and the web call's "keep as a file" (VOICE_CALL_LIVE_TEXT_RFC §4.11): the one extractor
runner the voice call summarizer and the call-file summaries run through, and the service that keeps a call as a file."""
from dataclasses import dataclass
from typing import Any

from ..config.environment import EnvironmentConfig
from ..ports.quota_service import QuotaService
from ..ports.user_repository import UserRepository
from ..services.call_text_file_service import CallTextFileService
from ..services.prompt_builder import PromptBuilder
from ..services.user_notification_service import UserNotificationService
from ..utils.logger import logger
from .companion_extractor_runner import CompanionExtractorRunner
from .language_setup import Languages


@dataclass(frozen=True)
class Companions:
    extractor_runner: CompanionExtractorRunner
    call_text_files: CallTextFileService


def build_companions(db_client: Any, env_config: EnvironmentConfig, *, container: Any, user_repo: UserRepository,
                     quota_service: QuotaService, notification_service: UserNotificationService,
                     languages: Languages) -> Companions:
    """The extractor runner and the call text file service built over it."""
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
    call_text_files = CallTextFileService(
        extractor=extractor,
        drive=container.user_drive_service,
        notifications=notification_service,
        users=user_repo,
        localization=languages.localization_port,
        language=languages.resolver,
        prompt_content=container.prompt_content_store,
    )
    return Companions(extractor_runner=extractor, call_text_files=call_text_files)
