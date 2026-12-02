"""Where a background write for a channel lands when the channel is a project's workroom (PROJECT_CHANNELS_RFC §5.2
table: `notify`, `notify_document_link`). `resolve` reads the channel's binding through `ChannelBindingPort`;
`is_workroom` tells the notification resolver to skip a project channel as a last-active fallback (§5.8);
`append_background` stores the pair as a background turn of the project session, which is not owner activity.
"""
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from ..domain.project import project_session_id
from ..ports.channel_binding_port import ChannelBindingPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_session_service import ProjectSessionService


@dataclass(frozen=True)
class ProjectTarget:
    owner_id: str
    slug: str

    @property
    def session_id(self) -> str:
        return project_session_id(self.owner_id, self.slug)


class ProjectSessionTarget:
    def __init__(self, bindings: ChannelBindingPort, sessions: "ProjectSessionService") -> None:
        self._bindings = bindings
        self._sessions = sessions

    async def resolve(self, channel_id: Optional[str], user_id: str) -> Optional[ProjectTarget]:
        """The project the channel is the workroom of, when `user_id` owns it; None for any other channel. A failed
        binding read counts as "not a project channel" and is logged (the write then goes the ordinary way)."""
        if not channel_id:
            return None
        try:
            binding = await self._bindings.get(channel_id)
        except Exception:
            logger.error("[ProjectTarget] binding lookup for %s failed", channel_id, exc_info=True)
            return None
        if binding is None or not binding.is_project or binding.created_by != user_id:
            return None
        return ProjectTarget(owner_id=binding.created_by, slug=binding.project_slug or "")

    async def is_workroom(self, channel_id: str) -> bool:
        """True when the channel is a project's workroom, whoever owns the project (the binding read from the port,
        uncached). A failed read is False, logged at ERROR: the caller then writes as it would to any channel."""
        try:
            binding = await self._bindings.get(channel_id)
        except Exception:
            logger.error("[ProjectTarget] binding lookup for %s failed", channel_id, exc_info=True)
            return False
        return binding is not None and binding.is_project

    async def append_background(self, target: ProjectTarget, *, turn_id: str, text: str, answer: str,
                                tool_activity: str = "", prompt_tokens: Optional[int] = None,
                                prompt_text: Optional[str] = None) -> None:
        await self._sessions.append_background_turn(
            target.owner_id, target.slug, turn_id=turn_id, text=text, tool_activity=tool_activity, answer=answer,
            prompt_tokens=prompt_tokens, prompt_text=prompt_text)
