"""The daily email review names the user's response language in the alert (the alert itself is English system text).

The review service is the real one (its `build_alert` text), the notifier and the language port are fakes.
"""
from typing import Any, Dict, List, Optional, Tuple

import pytest

from src.domain.agent import AgentStatus
from src.domain.language import LanguageCode
from src.domain.notify_result import NotifyResult
from src.ports.language_service_port import LanguageServicePort
from src.services.background_empty_answer_reporter import BackgroundEmptyAnswerReporter
from src.services.daily_email_review_task import DailyEmailReviewTask
from src.services.email_review_service import EmailReviewService

PAYLOAD = {"user_id": "user-1", "account_id": "acct-1", "slot_date": "2026-10-22"}
DELIVERED = NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=True)


class Language(LanguageServicePort):
    def __init__(self, preferred: Optional[LanguageCode], mirror: bool, ui: LanguageCode) -> None:
        self._preference: Tuple[Optional[LanguageCode], bool] = (preferred, mirror)
        self._ui = ui

    async def resolve_ui_language(self, user_id: str) -> LanguageCode:
        return self._ui

    async def get_preference(self, user_id: str) -> Tuple[Optional[LanguageCode], bool]:
        return self._preference


class Review(EmailReviewService):
    def __init__(self) -> None:  # the real build_alert, no mail provider
        pass

    async def fetch_review_payload(self, user_id: str) -> Any:
        return [{"email_id": "e1"}]


class Notifier:
    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    async def notify(self, **kwargs: Any) -> NotifyResult:
        self.calls.append(kwargs)
        return DELIVERED


async def _alert(language: Language, system_default: LanguageCode = LanguageCode.EN) -> str:
    async def ensure(user_id: str) -> None:
        return None

    notifier = Notifier()
    task = DailyEmailReviewTask(
        email_review=Review(), ensure_agents=ensure, notification_service=notifier,  # type: ignore[arg-type]
        gmail_reconnect_flag=None, empty_answer_reporter=BackgroundEmptyAnswerReporter(alert_sink=None),  # type: ignore[arg-type]
        language_service=language, system_default_language=system_default)
    assert await task(PAYLOAD, {}) == ({"status": "ok", "emails": 1}, 200)
    return notifier.calls[0]["system_alert"]


@pytest.mark.parametrize("language", [
    LanguageCode.UK, LanguageCode.EN, LanguageCode.FR, LanguageCode.ES])
def test_the_alert_names_each_supported_language_and_never_points_at_its_own(language):
    alert = EmailReviewService.build_alert("2026-10-22", 3, language.english_name)

    assert f"Write the report and your reply in {language.english_name}." in alert
    assert f"The report is written in {language.english_name}" in alert
    assert f"the page is in {language.english_name}" in alert
    assert "same language as this instruction" not in alert
    assert "the user's language" not in alert


async def test_a_french_user_gets_french_named_in_the_alert_sent_to_smart():
    alert = await _alert(Language(LanguageCode.FR, mirror=False, ui=LanguageCode.EN))

    assert "Write the report and your reply in French." in alert
    assert "in English." not in alert


async def test_an_english_user_gets_english_named_in_the_alert():
    alert = await _alert(Language(LanguageCode.EN, mirror=True, ui=LanguageCode.EN))

    assert "Write the report and your reply in English." in alert


async def test_a_mirroring_user_with_a_stored_language_gets_it_not_the_ui_language():
    alert = await _alert(Language(LanguageCode.ES, mirror=True, ui=LanguageCode.UK))

    assert "Write the report and your reply in Spanish." in alert


async def test_a_mirroring_user_with_nothing_stored_gets_the_ui_language_chain():
    alert = await _alert(Language(None, mirror=True, ui=LanguageCode.UK))

    assert "Write the report and your reply in Ukrainian." in alert


async def test_a_fixed_user_with_nothing_stored_gets_the_system_default():
    alert = await _alert(Language(None, mirror=False, ui=LanguageCode.UK), system_default=LanguageCode.FR)

    assert "Write the report and your reply in French." in alert
