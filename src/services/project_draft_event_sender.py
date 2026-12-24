"""ProjectDraftEventSender — queues the turn that follows the owner's save of a project draft (`ProjectDraftEvents`;
`domain.project_draft_event`).

`ProjectDraftService.save` calls it once the applier wrote (`saved`) or refused for good (`refused`); which saves get a
turn is decided there. The sender builds the event (its place, the code-built change lines, and the reply the owner was
shown beside the button, rendered in English for the model from the same `saved_answer` / `refusal_answer` the button
and the command render) and enqueues one `project_draft_event` worker task, named by the event's key: a second queue of
the same outcome of the same draft is one task while it lives (the worker task's own mark covers the rest). Backend
errors propagate; the save logs them.

`ProjectCommandService` calls `module_added` once a `$project add` command attached a module: the same event and task
(`command_event`), with the command's reply rendered in English the same way. Backend errors propagate; the command
logs them.
"""
from typing import Mapping, Optional, Sequence

from ..domain.exceptions import ProjectDraftRefused
from ..domain.language import LanguageCode
from ..domain.project import AttachedModule
from ..domain.project_command import ProjectReply
from ..domain.project_draft import ProjectDraftSaved
from ..domain.project_draft_event import (
    DraftEventResult,
    ProjectDraftEvent,
    command_event,
    draft_event,
    mode_command_event,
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

    async def module_added(self, user_id: str, code: str, slug: str, channel: str, module: AttachedModule,
                           before: Sequence[AttachedModule], command: str, reply: ProjectReply) -> None:
        """A `$project add` (`command`) attached `module` to `slug` in `channel` (`platform:channel_id`), the
        project's modules having been `before`; `code` names this one event."""
        await self._enqueue(command_event(user_id, code, slug, channel, module, before, command,
                                          self._english(reply), self._packages))

    async def mode_set(self, user_id: str, code: str, slug: str, channel: str, mode: str, previous: Optional[str],
                       command: str, reply: ProjectReply, subproject: str = "") -> None:
        """A `$project mode` (`command`) set `slug` (its part `subproject`, when given) in `channel` to `mode` from
        `previous`; `code` names this event."""
        await self._enqueue(mode_command_event(user_id, code, slug, channel, mode, previous, command,
                                               self._english(reply), subproject))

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
             "module_text": event.module_text, "command": event.command, "mode": event.mode,
             "previous_mode": event.previous_mode, "structure_note": event.structure_note,
             "programme": event.programme},
            deadline_seconds=self._deadline_s, dedup_key=event.key)
        logger.info("[ProjectDraft] turn after the save queued: %s of %s for %s (%s)", event.kind.value, event.slug,
                    event.user_id[:8], event.result.value)
