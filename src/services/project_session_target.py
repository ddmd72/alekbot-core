"""Where a background write for a channel lands when the channel is a project's workroom (PROJECT_CHANNELS_RFC §5.2
table: `notify`, `notify_document_link`). `resolve` reads the channel's binding through `ChannelBindingPort`;
`is_workroom` tells the notification resolver to skip a project channel as a last-active fallback (§5.8);
`workroom` finds where a project's own reminder fires (the project's bound channel, when its binding still names the
project, §5.8) and `holds` re-checks that channel just before the post;
`append_background` stores the pair as a background turn of the project session, which is not owner activity.
"""
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from ..domain.project import ProjectExecutionSetting, project_session_id
from ..domain.channel_binding import ChannelBinding
from ..domain.turn_note import ReplyNote
from ..ports.channel_binding_port import ChannelBindingPort
from ..ports.user_repository import UserRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_session_service import ProjectSessionService


@dataclass(frozen=True)
class ProjectTarget:
    owner_id: str
    slug: str
    channel_id: Optional[str] = None                      # set by `workroom`: the project's bound channel
    execution: Optional[ProjectExecutionSetting] = None   # set by `workroom`: the project's setting
    project_type: str = ""                                # set with `execution`: the type may have a model of its own

    @property
    def session_id(self) -> str:
        return project_session_id(self.owner_id, self.slug)


class ProjectSessionTarget:
    def __init__(self, bindings: ChannelBindingPort, sessions: "ProjectSessionService",
                 users: Optional[UserRepository] = None) -> None:
        self._bindings = bindings
        self._sessions = sessions
        self._users = users       # reads the owner's Slack identity for the workroom mention; None: no mention

    async def owner_slack_id(self, user_id: str) -> Optional[str]:
        """The owner's Slack user id (their `slack` platform identity) for the mention that opens a project
        reminder posted in its workroom; None without one or on a failed read (logged)."""
        if self._users is None:
            return None
        try:
            profile = await self._users.get_user(user_id)
        except Exception as exc:
            logger.warning("[ProjectTarget] owner mention not resolved for %s: %s", user_id[:8], exc)
            return None
        return (profile.platform_identities or {}).get("slack") if profile is not None else None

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
        uncached). A failed read is logged at ERROR and raised: "not a workroom" would let the caller post into a
        channel its members read."""
        try:
            binding = await self._bindings.get(channel_id)
        except Exception:
            logger.error("[ProjectTarget] binding lookup for %s failed", channel_id, exc_info=True)
            raise
        return binding is not None and binding.is_project

    async def workroom(self, user_id: str, slug: str) -> Optional[ProjectTarget]:
        """Where `user_id`'s project `slug` holds its own runs (a project reminder, PROJECT_CHANNELS_RFC §5.8): the
        project's bound channel, its execution setting and its session; None when the project is gone, unbound, or
        the channel's binding no longer names this owner and project (the binding is the authority: the record and the
        binding are written in two steps). Read errors propagate: the caller retries rather than post elsewhere."""
        project = await self._sessions.get_project(user_id, slug)
        if project is None or not project.bound_channel:
            return None
        channel_id = project.bound_channel
        binding = await self._bindings.get(channel_id)
        if not self._names(binding, user_id, slug):
            logger.info("[ProjectTarget] project %s names channel %s, whose binding is not the project's; no workroom",
                        slug, channel_id)
            return None
        return ProjectTarget(owner_id=user_id, slug=slug, channel_id=channel_id, execution=project.execution,
                             project_type=project.template)

    async def with_execution(self, target: ProjectTarget) -> Optional[ProjectTarget]:
        """The target with the project's execution setting as stored now, and its type; None when the project record is gone. A background
        run delivered into the project's workroom runs on it, as the project's own run does. Read errors propagate:
        the caller runs no model rather than an unpinned one."""
        project = await self._sessions.get_project(target.owner_id, target.slug)
        if project is None:
            return None
        return replace(target, execution=project.execution, project_type=project.template)

    async def holds(self, target: ProjectTarget) -> bool:
        """True while the target's channel is still bound to the same owner and project (the binding read uncached).
        Read errors propagate."""
        if not target.channel_id:
            return False
        return self._names(await self._bindings.get(target.channel_id), target.owner_id, target.slug)

    @staticmethod
    def _names(binding: Optional[ChannelBinding], user_id: str, slug: str) -> bool:
        return (binding is not None and binding.is_project and binding.created_by == user_id
                and binding.project_slug == slug)

    async def append_background(self, target: ProjectTarget, *, turn_id: str, text: str, answer: str,
                                tool_activity: str = "", prompt_tokens: Optional[int] = None, sent_text: str = "",
                                message_at: Optional[datetime] = None, note: Optional[ReplyNote] = None,
                                run_started_at: Optional[datetime] = None, hints: str = "") -> None:
        await self._sessions.append_background_turn(
            target.owner_id, target.slug, turn_id=turn_id, text=text, tool_activity=tool_activity, answer=answer,
            prompt_tokens=prompt_tokens, sent_text=sent_text, message_at=message_at, note=note,
            run_started_at=run_started_at, **({"hints": hints} if hints else {}))

    async def keep_silent_note(self, target: ProjectTarget, note: ReplyNote, run_started_at: datetime) -> bool:
        return await self._sessions.keep_silent_note(target.owner_id, target.slug, note, run_started_at)
