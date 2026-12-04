"""ProjectDraftEventSender — queues the turn that follows the owner's save of a project draft (`ProjectDraftEvents`;
`domain.project_draft_event`).

`ProjectDraftService.save` calls it once the applier wrote (`saved`) or refused for good (`refused`); which saves get a
turn is decided there. The sender builds the event (its place, the code-built change lines, and the reply the owner was
shown beside the button, rendered in English for the model from the same `saved_answer` / `refusal_answer` the button
and the command render) and enqueues one `project_draft_event` worker task, named by the event's key: a second queue of
the same outcome of the same draft is one task while it lives (the worker task's own mark covers the rest). Backend
errors propagate; the save logs them.
"""
from typing import Mapping

from ..domain.exceptions import ProjectDraftRefused
from ..domain.language import LanguageCode
from ..domain.project_command import ProjectReply
from ..domain.project_draft import ProjectDraftSaved
from ..domain.project_draft_event import (
    DraftEventResult,
    ProjectDraftEvent,
    draft_event,
)
from ..domain.project_draft_receipt import refusal_answer, saved_answer
from ..domain.project_packages import ProjectPackages
from ..domain.ui_messages import UIMessage
from ..ports.localization_port import LocalizationPort
from ..ports.task_queue import TaskQueue
from ..utils.logger import logger

# The model reads the reply; the owner saw it in his own language beside the button.
_MODEL_LANGUAGE = LanguageCode.EN


class ProjectDraftEventSender:
    """See the module docstring."""

    def __init__(self, queue: TaskQueue, localization: LocalizationPort, deadline_seconds: int, *,
                 packages: ProjectPackages) -> None:
        """`packages`: the loaded type and module packages, where a done attach or detach finds the module's
        procedure the event quotes (`domain.project_draft_event.module_procedure`)."""
        self._packages = packages
        self._queue = queue
        self._localization = localization
        self._deadline_s = deadline_seconds

    async def saved(self, code: str, saved: ProjectDraftSaved) -> None:
        await self._enqueue(draft_event(saved.draft, code, DraftEventResult.DONE, saved.outcome.value,
                                        self._english(saved_answer(saved)), self._packages))

    async def refused(self, code: str, refused: ProjectDraftRefused) -> None:
        draft = refused.draft
        if draft is None:          # a refusal with no draft names nothing to tell; the save never asks for it
            return
        await self._enqueue(draft_event(draft, code, DraftEventResult.REFUSED, refused.reason.value,
                                        self._english(refusal_answer(refused))))

    def _english(self, reply: ProjectReply) -> str:
        def text(message: UIMessage, fields: Mapping[str, str]) -> str:
            return self._localization.get_ui_string(_MODEL_LANGUAGE, message).format(**fields)

        return reply.render(text)

    async def _enqueue(self, event: ProjectDraftEvent) -> None:
        await self._queue.enqueue_worker_task(
            "project_draft_event",
            {"user_id": event.user_id, "code": event.code, "kind": event.kind.value, "slug": event.slug,
             "result": event.result.value, "outcome": event.outcome, "channel": event.channel,
             "changes": list(event.changes), "reply": event.reply, "model": event.model,
             "saved_text": event.saved_text, "heading": event.heading, "module": event.module,
             "module_text": event.module_text},
            deadline_seconds=self._deadline_s, dedup_key=event.key)
        logger.info("[ProjectDraft] turn after the save queued: %s of %s for %s (%s)", event.kind.value, event.slug,
                    event.user_id[:8], event.result.value)
