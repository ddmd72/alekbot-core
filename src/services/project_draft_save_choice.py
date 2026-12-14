"""ProjectDraftSaveChoice — a press of the Slack «Save» button on a project draft's command message, whatever its kind:
the same save as the pasted `$project save <code>` (decision `project_owner_texts_by_draft.md`).

The button is the `project_draft_save` binding of the shared interactive-message mechanism: the Slack route queues the
press, `InteractiveChoiceService` resolves the clicker through IAM (an unknown or locked user stops there) and hands the
choice here with the resolved user. The binding's id is the project's slug, the option's id the draft's code, or the
code and a save option for a second button (`project_draft_receipt.option_id`: a model switch that also starts fresh).

1. Owner check: when the binding carries the asking owner's platform id, another clicker is ignored silently; the
   clicker must have a project of that slug or the draft of that code (both read under the
   clicker's own id: a proposed new project does not exist yet, so its draft is the proof); a member's press is None:
   nothing saved, nothing shown on the owner's message. Another user's code is never found.
2. The save is `ProjectDraftService.save(user_id, code, option)`, the command's own call (an option only by button), and the outcome is the command's
   answer (`saved_answer`, `refusal_answer`: a new project or a bind answers with its own `$project` reply), in the
   owner's UI language, in place of the button: saved (button gone); refused for good (no draft, no channel, stale,
   flagged: button gone, that code can never work again); unavailable or an unexpected error (logged: button kept,
   with its own label, the code still works).

A store error of the owner check or a failed language read raises before anything is written, so the worker task is
retried (`InteractiveChoiceService`'s rule).
"""
from typing import TYPE_CHECKING, Mapping, Optional

from ..domain.choice_outcome import ChoiceOutcome
from ..domain.exceptions import ProjectDraftRefused
from ..domain.interactive_choice import InteractiveChoice
from ..domain.project_draft import SaveRefusal
from ..domain.project_draft_receipt import (
    PROJECT_DRAFT_SAVE_KIND,
    draft_button_label,
    fresh_offered,
    parse_draft_binding_id,
    refusal_answer,
    refusal_reply,
    save_button_message,
    saved_answer,
    split_option,
)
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
        owner, slug = parse_draft_binding_id(choice.binding.id)
        if owner is not None and choice.platform_user_id != owner:
            logger.info("[ProjectDraft] save button user=%s project=%s: not the asking owner's message; ignored",
                        user_id[:8], slug)
            return None
        code, option = split_option(choice.option_id)
        draft = await self._drafts.peek(user_id, code)
        if draft is None and await self._store.get_project(user_id, slug) is None:
            logger.info("[ProjectDraft] save button user=%s project=%s: not the clicker's project; ignored",
                        user_id[:8], slug)
            return None
        lang = await self._language.resolve_ui_language(user_id)

        def strings(message: UIMessage) -> str:
            return self._localization.get_ui_string(lang, message)

        def text(message: UIMessage, fields: Mapping[str, str]) -> str:
            return strings(message).format(**fields)

        fresh = strings(UIMessage.PROJECT_SWITCH_FRESH_BUTTON) if fresh_offered(draft) else None
        message = save_button_message(slug, code, strings(draft_button_label(draft)), fresh, owner)
        try:
            result = await self._drafts.save(user_id, code, option)
        except ProjectDraftRefused as e:
            logger.info("[ProjectDraft] save button user=%s project=%s: refused %s", user_id[:8], slug,
                        e.reason.value)
            return ChoiceOutcome(message=message, note=refusal_answer(e).render(text),
                                 keep_options=e.reason is SaveRefusal.UNAVAILABLE)
        except Exception as e:
            logger.error("[ProjectDraft] save button user=%s project=%s failed: %s", user_id[:8], slug,
                         type(e).__name__, exc_info=True)
            return ChoiceOutcome(message=message, note=refusal_reply(SaveRefusal.UNAVAILABLE, None).render(text),
                                 keep_options=True)
        return ChoiceOutcome(message=message, note=saved_answer(result).render(text))
