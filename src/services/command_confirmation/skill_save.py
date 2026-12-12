"""SkillSaveConfirmation — `$skill save CODE` and its confirm button (decision `confirm_command_button.md`).

`SkillService.save_draft` saves the drafted skill as the owner's next version. Answers:
- saved: `SKILL_SAVED` with the name and the version, the button gone. Then the history pair: the user-role
  `skill_saved_note` line (by owner decision, `src/handlers/CLAUDE.md`) and the model line `Saved skill <name> v<n>.`,
  in the project session when the channel is the owner's project workroom (a background turn), else in the channel's
  chat session. The skill is already saved: a failed append is logged, never raised;
- no such draft: `SKILL_DRAFT_NOT_FOUND`, the button gone;
- rejected (`SkillRejected`, `SkillNameReserved`): `SKILL_NOT_SAVED` with the reason, the button gone (a later press
  meets the same refusal); over the skill cap (`SkillCapExceeded`): the same line, the button kept (the draft stays, and
  once the owner deletes a skill the same code saves);
- an unexpected error (logged): `SKILL_UNAVAILABLE`, the button kept.

The chat session store is read when the pair is written (`sessions`), never before: a project workroom's pair never
touches it."""
import uuid
from typing import TYPE_CHECKING, Callable, Optional, Tuple

from ...domain.confirm_command import SKILL_SAVE, ConfirmationResult, Family
from ...domain.exceptions import SkillCapExceeded, SkillDraftNotFound, SkillNameReserved, SkillRejected
from ...domain.llm import Message, MessagePart
from ...domain.skill import skill_saved_note
from ...domain.ui_messages import UIMessage
from ...ports.command_confirmation_port import CommandConfirmationPort
from ...ports.session_store import SessionStore
from ...utils.logger import logger

if TYPE_CHECKING:
    from ..project_session_target import ProjectSessionTarget
    from ..skill_service import SkillService


class SkillSaveConfirmation(CommandConfirmationPort):

    def __init__(self, skills: "SkillService", sessions: Callable[[], SessionStore],
                 projects: Optional["ProjectSessionTarget"] = None) -> None:
        """`sessions`: the chat session store, read when a pair goes there. `projects`: where a project workroom's pair
        goes; None: every pair goes to the chat session."""
        self._skills = skills
        self._sessions = sessions
        self._projects = projects

    @property
    def families(self) -> Tuple[Family, ...]:
        return (SKILL_SAVE,)

    async def confirm(
        self, user_id: str, account_id: str, code: str, session_id: str, strings: Callable[[UIMessage], str],
        channel_id: Optional[str] = None,
    ) -> ConfirmationResult:
        try:
            name, version = await self._skills.save_draft(user_id, account_id, code)
        except SkillDraftNotFound as e:
            logger.info("ℹ️ [SkillSave] no draft %r for user %s: %s", code, user_id[:8], e)
            return ConfirmationResult(strings(UIMessage.SKILL_DRAFT_NOT_FOUND).format(code=code))
        except (SkillRejected, SkillNameReserved, SkillCapExceeded) as e:
            logger.warning("⚠️ [SkillSave] save %r rejected for user %s: %s", code, user_id[:8], e)
            return ConfirmationResult(strings(UIMessage.SKILL_NOT_SAVED).format(reason=str(e)),
                                      keep_button=isinstance(e, SkillCapExceeded))
        except Exception as e:
            logger.error("❌ [SkillSave] save %r failed for user %s: %s", code, user_id[:8], e, exc_info=True)
            return ConfirmationResult(strings(UIMessage.SKILL_UNAVAILABLE), keep_button=True)
        await self._append_saved_pair(user_id, name, version, session_id, channel_id)
        return ConfirmationResult(strings(UIMessage.SKILL_SAVED).format(name=name, version=version))

    async def _append_saved_pair(self, user_id: str, name: str, version: int, session_id: str,
                                 channel_id: Optional[str]) -> None:
        # The skill is already saved — a history-append failure is logged, never raised.
        try:
            note = skill_saved_note(name, version)
            model_text = f"Saved skill {name} v{version}."
            target = await self._projects.resolve(channel_id, user_id) if self._projects is not None else None
            if target is not None:
                await self._projects.append_background(   # type: ignore[union-attr]
                    target, turn_id=f"skill-saved:{uuid.uuid4().hex}", text=note, answer=model_text)
                return
            await self._sessions().append_messages_batch(
                session_id=session_id,
                owner_id=user_id,
                messages=[
                    Message(role="user", parts=[MessagePart(text=note)]),
                    Message(role="model", parts=[MessagePart(text=model_text, full_text=model_text)]),
                ],
            )
        except Exception as e:
            logger.error("❌ [SkillSave] Failed to append skill-save history pair for %s v%s (user %s): %s",
                         name, version, user_id[:8], e, exc_info=True)
