"""ProjectDraftSaveChoice — a press of the Slack «Save» button on a project draft's command message, whatever its kind:
the same save as the pasted `$project save <code>` (decision `project_owner_texts_by_draft.md`).

The button is the `project_draft_save` binding of the shared interactive-message mechanism: the Slack route queues the
press, `InteractiveChoiceService` resolves the clicker through IAM (an unknown or locked user stops there) and hands the
choice here with the resolved user. The binding's id is the project's slug, the option's id the draft's code
(`project_draft_receipt.save_button_message`).

1. Owner check: the clicker must have a project of that slug (`ProjectStorePort.get_project` under the clicker's own
   id); a member's press in the project's channel is None: nothing saved, nothing shown on the owner's message. The
   draft itself is read under the clicker's id, so another user's code is never found. (A later kind whose project does
   not exist yet, a creation, needs its own owner check here.)
2. The save is `ProjectDraftService.save(user_id, code)`, the command's own call, and the outcome is the command's
   answer, in the owner's UI language, in place of the button: saved (button gone); refused for good (no draft, no
   channel, stale, flagged: button gone, that code can never work again); unavailable or an unexpected error (logged:
   button kept, the code still works).

A store error of the owner check or a failed language read raises before anything is written, so the worker task is
retried (`InteractiveChoiceService`'s rule).
"""
from typing import TYPE_CHECKING, Mapping, Optional

from ..domain.choice_outcome import ChoiceOutcome
from ..domain.exceptions import ProjectDraftRefused
from ..domain.interactive_choice import InteractiveChoice
from ..domain.project_draft import SaveRefusal
from ..domain.project_draft_receipt import PROJECT_DRAFT_SAVE_KIND, refusal_reply, save_button_message, saved_reply
from ..domain.ui_messages import UIMessage
from ..ports.choice_handler_port import ChoiceHandlerPort
from ..ports.language_service_port import LanguageServicePort
from ..ports.localization_port import LocalizationPort
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_draft_service import ProjectDraftService


class ProjectDraftSaveChoice(ChoiceHandlerPort):

    def __init__(self, drafts: "ProjectDraftService", store: ProjectStorePort, language: LanguageServicePort,
                 localization: LocalizationPort) -> None:
        self._drafts = drafts
        self._store = store
        self._language = language
        self._localization = localization

    @property
    def kind(self) -> str:
        return PROJECT_DRAFT_SAVE_KIND

    async def handle(self, choice: InteractiveChoice, user_id: str, account_id: str) -> Optional[ChoiceOutcome]:
        slug, code = choice.binding.id, choice.option_id
        if await self._store.get_project(user_id, slug) is None:
            logger.info("[ProjectDraft] save button user=%s project=%s: not the clicker's project; ignored",
                        user_id[:8], slug)
            return None
        lang = await self._language.resolve_ui_language(user_id)

        def strings(message: UIMessage) -> str:
            return self._localization.get_ui_string(lang, message)

        def text(message: UIMessage, fields: Mapping[str, str]) -> str:
            return strings(message).format(**fields)

        message = save_button_message(slug, code, strings(UIMessage.PROJECT_DRAFT_SAVE_BUTTON))
        try:
            result = await self._drafts.save(user_id, code)
        except ProjectDraftRefused as e:
            logger.info("[ProjectDraft] save button user=%s project=%s: refused %s", user_id[:8], slug,
                        e.reason.value)
            return ChoiceOutcome(message=message, note=refusal_reply(e.reason, e.draft).render(text),
                                 keep_options=e.reason is SaveRefusal.UNAVAILABLE)
        except Exception as e:
            logger.error("[ProjectDraft] save button user=%s project=%s failed: %s", user_id[:8], slug,
                         type(e).__name__, exc_info=True)
            return ChoiceOutcome(message=message, note=refusal_reply(SaveRefusal.UNAVAILABLE, None).render(text),
                                 keep_options=True)
        return ChoiceOutcome(message=message, note=saved_reply(result.outcome, result.draft).render(text))
