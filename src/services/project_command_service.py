"""`$project` (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6, §5.7 "Attaching"): create a project and bind the channel to
it, bind or move an existing one, attach a module, unbind, show the state. The handler parses the command
(`domain/project_command.py`) and renders the reply; this service decides and writes.

Every BIND (create, bind existing, move, already bound) runs the same checks before anything is written, and a refusal
writes nothing: the channel is not a DM or a group conversation (by the event's channel type) and, when the optional
`channel_info` port is wired (off by default, `PROJECT_CHANNEL_VISIBILITY_CHECK`), not a channel shared outside the
workspace or a public one (read from the platform at bind time; its member count joins the reply); the owner has a `$primary`, it is not this channel, and this channel is nobody
else's primary (reminders and alerts must never land where members read); the channel holds no agent binding and no
other project. The binding is written conditionally (`bind_if_absent`): one that appeared after the check wins, and
the reply says what is there now. A move unbinds the old channel before binding the new one (a crash between leaves no
channel, never two); the binding is written before the record (§5.6, two stores). The channel's ordinary session is
handed to the main consolidation on every BIND (an earlier failed hand-off retries), and so is every other user's
session `{user}:{channel}` in it (each through their own user id; a failure there is logged, never the owner's reply).

ADD validates the new composition, copies the module's skeleton, records the module on the project (refused while a
fold's output is stored: the fold would re-apply it over the attach) and inserts the module's sections into the live
`state.md` (a failure there is logged; the next fold re-creates missing sections). OFF requests the unbind fold, then
unbinds (`unbind_if`): leaving a project is never refused. LIST answers only in the owner's primary chat, since it
names every project and its channel.
"""
import uuid
from typing import TYPE_CHECKING, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple, Union

from ..domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from ..domain.chat_channel import ChannelInfo, ChannelVisibility
from ..domain.exceptions import WorkspaceConflict, WorkspaceRefused
from ..domain.messaging import session_id_for
from ..domain.project import AttachedModule, ModuleAttach, Project, ProjectExecutionSetting
from ..domain.project_command import (
    ModuleArg,
    ProjectCommand,
    ProjectCommandKind,
    ProjectReply,
    module_params,
)
from ..domain.project_composition import ModuleSpec
from ..domain.project_files import (
    ATTACH_ORIGIN,
    CREATE_ORIGIN,
    creation_files,
    insert_module_sections,
    module_skeleton_files,
    project_folder,
)
from ..domain.project_fold_task_keys import FoldTrigger
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import STATE_FILE, TemplateError
from ..domain.ui_messages import UIMessage
from ..domain.workspace import BackgroundWrite
from ..ports.chat_channel_info_port import ChatChannelInfoPort
from ..ports.notification_state_port import NotificationStatePort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .channel_binding_service import ChannelBindingService
    from .channel_session_handoff import ChannelSessionHandoff
    from .project_fold_scheduler import ProjectFoldScheduler
    from .project_session_service import ProjectSessionService
    from .workspace_service import WorkspaceService

_DM_TYPES = ("im", "mpim")


def _new_id() -> str:
    return uuid.uuid4().hex


class _CheckFailed(Exception):
    """A read the decision needs failed: the command answers PROJECT_CHECK_FAILED and writes nothing more."""


def render_module(module: AttachedModule) -> str:
    """A module in the grammar's own form: `name` or `name:k=v,k=v1,v2`."""
    if not module.params:
        return module.name
    items = [f"{key}={','.join(value) if isinstance(value, list) else value}" for key, value in module.params.items()]
    return f"{module.name}:" + ",".join(items)


def render_template(project_type: str, modules: Sequence[AttachedModule]) -> str:
    """The project's composition as the replies show it: `goal + catalogue:kind=people,fields=role + learning`."""
    return " + ".join([project_type] + [render_module(m) for m in modules])


def render_spec(spec: ModuleSpec) -> str:
    """A module's parameters as the help shows them, required first: `catalogue:kind=…[,fields=…][,prefix=…]`."""
    text = spec.name
    first = True
    for param in sorted(spec.parameters, key=lambda p: not p.required):
        sep = ":" if first else ","
        text += f"{sep}{param.name}=…" if param.required else f"[{sep}{param.name}=…]"
        first = False
    return text


def render_model(setting: ProjectExecutionSetting) -> str:
    """`provider · tier[ · thinking]`."""
    parts = [setting.provider, setting.tier.value]
    if setting.thinking_effort:
        parts.append(setting.thinking_effort)
    return " · ".join(parts)


class ProjectCommandService:
    """See the module docstring."""

    def __init__(self, *, store: ProjectStorePort, sessions: "ProjectSessionService", packages: ProjectPackages,
                 bindings: "ChannelBindingService", workspace: "WorkspaceService",
                 workspace_store: WorkspaceStorePort, folds: Optional["ProjectFoldScheduler"],
                 handoff: "ChannelSessionHandoff", notification_state: NotificationStatePort,
                 channel_info: Optional[ChatChannelInfoPort],
                 main_setting: Callable[[str], Awaitable[ProjectExecutionSetting]],
                 users: Optional[UserRepository] = None,
                 new_id: Callable[[], str] = _new_id) -> None:
        self._store = store
        self._sessions = sessions
        self._packages = packages
        self._bindings = bindings
        self._workspace = workspace
        self._workspace_store = workspace_store
        self._folds = folds
        self._handoff = handoff
        self._notification_state = notification_state
        self._channel_info = channel_info
        self._main_setting = main_setting
        self._users = users
        self._new_id = new_id

    def usage_fields(self) -> Dict[str, str]:
        """The `types` and `modules` fields of the usage and list texts, from the loaded packages."""
        types = ", ".join(f"`{t}`" for t in sorted(t.value for t in self._packages.types))
        modules = ", ".join(f"`{render_spec(self._packages.modules[name].spec)}`"
                            for name in sorted(self._packages.modules))
        return {"types": types, "modules": modules}

    async def run(self, user_id: str, platform: str, channel_id: str, channel_type: str,
                  command: ProjectCommand) -> ProjectReply:
        """The reply to one parsed command; every refusal writes nothing (module docstring)."""
        try:
            if command.kind is ProjectCommandKind.NOT_YET:
                return ProjectReply.of(UIMessage.PROJECT_NOT_AVAILABLE_YET, word=command.word or "")
            if command.kind is ProjectCommandKind.LIST:
                return await self._list(user_id, platform, channel_id)
            if command.kind is ProjectCommandKind.STATUS:
                return await self._status(user_id, channel_id)
            if command.kind is ProjectCommandKind.OFF:
                return await self._off(user_id, channel_id)
            if command.kind is ProjectCommandKind.ADD:
                return await self._add(user_id, channel_id, command.modules[0])
            return await self._bind(user_id, platform, channel_id, channel_type, command)
        except _CheckFailed:
            return ProjectReply.of(UIMessage.PROJECT_CHECK_FAILED)

    # ---------------------------------------------------------------------------------------------- reads

    async def _read_binding(self, channel_id: str) -> Optional[ChannelBinding]:
        try:
            return await self._bindings.get_fresh(channel_id)
        except Exception:
            logger.error("[ProjectCommand] binding read for %s failed", channel_id, exc_info=True)
            raise _CheckFailed() from None

    async def _own_project(self, user_id: str, channel_id: str) -> Union[ChannelBinding, ProjectReply]:
        """The channel's binding when it is the user's project; else the refusal (not bound, or another owner's)."""
        binding = await self._read_binding(channel_id)
        if binding is None or not binding.is_project:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        if binding.created_by != user_id:
            return ProjectReply.of(UIMessage.PROJECT_NOT_OWNER)
        return binding

    @staticmethod
    def _taken_reply(binding: ChannelBinding, user_id: str, slug: str) -> Optional[ProjectReply]:
        """Step 4 of a BIND: the refusal for what the channel holds now; None when it holds this user's `slug`."""
        if not binding.is_project:
            return ProjectReply.of(UIMessage.PROJECT_AGENT_CHANNEL_REFUSED)
        if binding.created_by != user_id:
            return ProjectReply.of(UIMessage.PROJECT_NOT_OWNER)
        if binding.project_slug != slug:
            return ProjectReply.of(UIMessage.PROJECT_CHANNEL_TAKEN, slug=binding.project_slug or "", other=slug)
        return None

    async def _fitness_refusal(self, user_id: str, platform: str, channel_id: str,
                               channel_type: str) -> Tuple[Optional[ProjectReply], Optional[ChannelInfo]]:
        """Steps 1-3 of a BIND: `(refusal or None, ChannelInfo or None)`."""
        if channel_type in _DM_TYPES:
            return ProjectReply.of(UIMessage.PROJECT_DM_REFUSED), None
        info: Optional[ChannelInfo] = None
        if self._channel_info is not None:      # the visibility check is off unless a port is wired (owner decision)
            try:
                info = await self._channel_info.describe(channel_id)
            except Exception:
                logger.error("[ProjectCommand] channel lookup for %s failed; bind refused", channel_id, exc_info=True)
                raise _CheckFailed() from None
            if info.visibility is ChannelVisibility.DM:
                return ProjectReply.of(UIMessage.PROJECT_DM_REFUSED), info
            if info.visibility is ChannelVisibility.GROUP_DM:
                return ProjectReply.of(UIMessage.PROJECT_GROUP_DM_REFUSED), info
            if info.shared_outside:
                return ProjectReply.of(UIMessage.PROJECT_SHARED_REFUSED), info
            if info.visibility is ChannelVisibility.PUBLIC:
                return ProjectReply.of(UIMessage.PROJECT_PUBLIC_REFUSED), info
        try:
            own = await self._notification_state.get_primary(user_id)
            others = [u for u in await self._notification_state.primary_users_of(platform, channel_id)
                      if u != user_id]
        except Exception:
            logger.error("[ProjectCommand] primary read for %s failed; bind refused", user_id[:8], exc_info=True)
            raise _CheckFailed() from None
        if own is None:
            return ProjectReply.of(UIMessage.PROJECT_NO_PRIMARY_REFUSED), info
        if own.platform == platform and own.channel_id == channel_id:
            return ProjectReply.of(UIMessage.PROJECT_PRIMARY_REFUSED), info
        if others:
            logger.info("[ProjectCommand] %s is another user's primary; bind refused", channel_id)
            return ProjectReply.of(UIMessage.PROJECT_OTHERS_PRIMARY_REFUSED), info
        return None, info

    # ---------------------------------------------------------------------------------------------- BIND

    async def _bind(self, user_id: str, platform: str, channel_id: str, channel_type: str,
                    command: ProjectCommand) -> ProjectReply:
        slug = command.slug or ""
        binding = await self._read_binding(channel_id)
        refusal, info = await self._fitness_refusal(user_id, platform, channel_id, channel_type)
        if refusal is not None:
            if binding is not None and binding.is_project and binding.created_by == user_id:
                return refusal.then(UIMessage.PROJECT_STILL_BOUND, slug=binding.project_slug or "")
            return refusal
        already = False
        if binding is not None:
            taken = self._taken_reply(binding, user_id, slug)
            if taken is not None:
                return taken
            already = True
        project = await self._store.get_project(user_id, slug)
        extra = ProjectReply(())
        created = False
        if project is not None:
            if command.project_type is not None or command.modules:
                extra = extra.then(UIMessage.PROJECT_ARGS_IGNORED, slug=slug,
                                   template=render_template(project.template, project.modules))
        else:
            made = await self._create(user_id, slug, command)
            if isinstance(made, ProjectReply):
                return made
            project, created = made, True
        template = render_template(project.template, project.modules)
        main: ProjectReply
        moved = False
        if already:
            main = ProjectReply.of(UIMessage.PROJECT_ALREADY_BOUND, slug=slug)
        else:
            old = project.bound_channel
            if old is not None and old != channel_id:
                moved = await self._bindings.unbind_if(old, kind=BINDING_KIND_PROJECT, owner=user_id, slug=slug)
            if created:
                main = ProjectReply.of(UIMessage.PROJECT_CREATED, slug=slug, template=template)
            elif moved:
                main = ProjectReply.of(UIMessage.PROJECT_MOVED, slug=slug, template=template, old_channel=old or "")
            else:
                main = ProjectReply.of(UIMessage.PROJECT_BOUND, slug=slug, template=template)
            lost = await self._write_binding(user_id, slug, channel_id)
            if lost is not None:
                if created or moved:
                    lost = lost.then(UIMessage.PROJECT_LEFT_UNBOUND, slug=slug)
                await self._store.set_bound_channel(user_id, slug, None)
                logger.info("[ProjectCommand] %s: bind of %s by %s lost a race; project left unbound", channel_id,
                            slug, user_id[:8])
                return lost
        await self._store.set_bound_channel(user_id, slug, channel_id)
        logger.info("[ProjectCommand] %s bound to project %s of %s (created=%s moved=%s already=%s)", channel_id, slug,
                    user_id[:8], created, moved, already)
        reply = main + self._members(info) + extra
        reply = reply + await self._hand_off(user_id, channel_id)
        await self._hand_off_others(user_id, channel_id)
        return reply

    async def _write_binding(self, user_id: str, slug: str, channel_id: str) -> Optional[ProjectReply]:
        """Step 10: the conditional write. None when the channel now holds this project; else the reply for what it
        holds (a binding that appeared after the check)."""
        binding = ChannelBinding(channel_id=channel_id, agent_type=BINDING_KIND_PROJECT, intent=BINDING_KIND_PROJECT,
                                 created_by=user_id, kind=BINDING_KIND_PROJECT, project_slug=slug)
        if await self._bindings.bind_if_absent(binding):
            return None
        now = await self._read_binding(channel_id)
        if now is None:      # appeared and vanished again meanwhile: nothing is bound; the owner sends it again
            return ProjectReply.of(UIMessage.PROJECT_CHECK_FAILED)
        return self._taken_reply(now, user_id, slug)

    async def _create(self, user_id: str, slug: str, command: ProjectCommand) -> Union[Project, ProjectReply]:
        """Steps 6-8: the files, then the record. A crash between leaves files stamped `CREATE_ORIGIN`; the same
        command repeated reuses them and completes."""
        types = self.usage_fields()["types"]
        if command.project_type is None:
            return ProjectReply.of(UIMessage.PROJECT_TYPE_REQUIRED, slug=slug, types=types)
        if command.project_type not in {t.value for t in self._packages.types}:
            return ProjectReply.of(UIMessage.PROJECT_TYPE_UNKNOWN, type=command.project_type, types=types)
        try:
            attached = [AttachedModule(name=arg.name, params=module_params(self._packages.module_package(arg.name).spec,
                                                                           arg))
                        for arg in command.modules]
            template = self._packages.compose(slug, command.project_type,
                                              [(m.name, m.composition_params()) for m in attached])
            files = creation_files(self._packages, slug, command.project_type, attached, template)
        except TemplateError as e:
            return ProjectReply.of(UIMessage.PROJECT_CREATE_REFUSED, reason=str(e))
        folder = project_folder(slug)
        entries = await self._workspace_store.list(user_id, folder)
        if any(e.live and e.origin != CREATE_ORIGIN for e in entries):
            return ProjectReply.of(UIMessage.PROJECT_FOLDER_TAKEN, slug=slug)
        try:
            setting = await self._main_setting(user_id)
        except Exception:
            logger.error("[ProjectCommand] main-agent setting of %s not read", user_id[:8], exc_info=True)
            raise _CheckFailed() from None
        for path, text in files.items():
            try:
                outcome = await self._workspace.write_background(user_id, path, text, origin=CREATE_ORIGIN)
            except WorkspaceRefused as e:
                return ProjectReply.of(UIMessage.PROJECT_CREATE_REFUSED, reason=str(e))
            if outcome is BackgroundWrite.TAKEN:
                return ProjectReply.of(UIMessage.PROJECT_FOLDER_TAKEN, slug=slug)
        project = await self._sessions.create_project(user_id, slug, command.project_type, setting,
                                                      state_snapshot=files[folder + STATE_FILE], modules=attached)
        logger.info("[ProjectCommand] project %s of %s created (%s)", slug, user_id[:8],
                    render_template(command.project_type, attached))
        return project

    @staticmethod
    def _members(info: Optional[ChannelInfo]) -> ProjectReply:
        if info is None:        # no visibility check ran: nothing is claimed about who reads the channel
            return ProjectReply(())
        others = info.others()
        if others == 0:
            return ProjectReply.of(UIMessage.PROJECT_MEMBERS_NONE)
        return ProjectReply.of(UIMessage.PROJECT_MEMBERS, count=str(others))

    async def _hand_off(self, user_id: str, channel_id: str) -> ProjectReply:
        result = await self._handoff.hand_off(user_id, session_id_for(user_id, channel_id))
        if result.left > 0:
            return ProjectReply.of(UIMessage.PROJECT_HISTORY_HANDOFF_FAILED)
        if result.handed > 0:
            return ProjectReply.of(UIMessage.PROJECT_HISTORY_HANDED_OFF, count=str(result.handed))
        return ProjectReply(())

    async def _hand_off_others(self, owner_id: str, channel_id: str) -> None:
        """Every other user's ordinary session in the channel goes the owner's way: handed to that user's own
        consolidation and cut from the session, so no one's chat history sits unread beside the project's. Best effort:
        the owner's reply never depends on it (a failure is logged, and the next BIND retries)."""
        if self._users is None:
            return
        try:
            others = [u.user_id for u in await self._users.list_users() if u.user_id != owner_id]
        except Exception:
            logger.error("[ProjectCommand] users not listed for the hand-off of %s", channel_id, exc_info=True)
            return
        for other in others:
            try:
                result = await self._handoff.hand_off(other, session_id_for(other, channel_id))
            except Exception:
                logger.error("[ProjectCommand] hand-off of %s for %s failed", channel_id, other[:8], exc_info=True)
                continue
            if result.left > 0:
                logger.error("[ProjectCommand] hand-off of %s for %s left %d messages", channel_id, other[:8],
                             result.left)

    # ---------------------------------------------------------------------------------------------- ADD

    async def _add(self, user_id: str, channel_id: str, arg: ModuleArg) -> ProjectReply:
        own = await self._own_project(user_id, channel_id)
        if isinstance(own, ProjectReply):
            return own
        slug = own.project_slug or ""
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        if project.pending_fold_id is not None:
            return ProjectReply.of(UIMessage.PROJECT_ADD_FOLD_PENDING, slug=slug)
        try:
            package = self._packages.module_package(arg.name)
            attached = AttachedModule(name=arg.name, params=module_params(package.spec, arg))
            modules = [*project.modules, attached]
            template = self._packages.compose(slug, project.template,
                                              [(m.name, m.composition_params()) for m in modules])
            files = module_skeleton_files(package, attached.params, template)
        except TemplateError as e:
            return ProjectReply.of(UIMessage.PROJECT_ADD_REFUSED, reason=str(e))
        folder = project_folder(slug)
        live = {e.path: e for e in await self._workspace_store.list(user_id, folder) if e.live}
        for relative in files:
            entry = live.get(folder + relative)
            if entry is not None and entry.origin != ATTACH_ORIGIN:
                return ProjectReply.of(UIMessage.PROJECT_ADD_FILE_EXISTS, path=relative)
        for relative, text in files.items():
            try:
                outcome = await self._workspace.write_background(user_id, folder + relative, text,
                                                                 origin=ATTACH_ORIGIN)
            except WorkspaceRefused as e:
                return ProjectReply.of(UIMessage.PROJECT_ADD_REFUSED, reason=str(e))
            if outcome is BackgroundWrite.TAKEN:
                return ProjectReply.of(UIMessage.PROJECT_ADD_FILE_EXISTS, path=relative)
        outcome_attach = await self._store.attach_module(user_id, slug, attached, expected_count=len(project.modules))
        if outcome_attach is ModuleAttach.FOLD_PENDING:
            return ProjectReply.of(UIMessage.PROJECT_ADD_FOLD_PENDING, slug=slug)
        if outcome_attach is ModuleAttach.CHANGED:
            return ProjectReply.of(UIMessage.PROJECT_ADD_CHANGED)
        if outcome_attach is ModuleAttach.NO_PROJECT:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        await self._insert_sections(user_id, folder + STATE_FILE, package.spec)
        logger.info("[ProjectCommand] module %s attached to %s of %s", arg.name, slug, user_id[:8])
        return ProjectReply.of(UIMessage.PROJECT_MODULE_ADDED, module=render_module(attached), slug=slug,
                               files=", ".join(f"`{relative}`" for relative in files))

    async def _insert_sections(self, user_id: str, path: str, spec: ModuleSpec) -> None:
        """Step 6 of ADD: the module's sections into the live `state.md`, under the generation read (one retry on a
        conflict). Never refuses the command: a failure is logged and the next fold re-creates missing sections."""
        if not spec.sections:
            return
        fold_id = f"attach:{self._new_id()}"
        for attempt in range(2):
            try:
                blob = await self._workspace_store.read(user_id, path)
            except FileNotFoundError:
                return
            text = blob.data.decode("utf-8", errors="replace")
            new = insert_module_sections(text, spec.sections)
            if new == text:
                return
            try:
                await self._workspace.replace_background(user_id, path, new, origin=ATTACH_ORIGIN, fold_id=fold_id,
                                                         expected_generation=blob.entry.generation)
                return
            except WorkspaceConflict:
                if attempt == 0:
                    continue
                logger.warning("[ProjectCommand] %s changed twice while sections were inserted; left to the next fold",
                               path)
            except WorkspaceRefused as e:
                logger.warning("[ProjectCommand] sections not inserted into %s: %s; left to the next fold", path, e)
                return

    # ---------------------------------------------------------------------------------------------- OFF, STATUS, LIST

    async def _off(self, user_id: str, channel_id: str) -> ProjectReply:
        own = await self._own_project(user_id, channel_id)
        if isinstance(own, ProjectReply):
            return own
        slug = own.project_slug or ""
        queued = await self._folds.request(user_id, slug, FoldTrigger.UNBIND) if self._folds is not None else False
        if not await self._bindings.unbind_if(channel_id, kind=BINDING_KIND_PROJECT, owner=user_id, slug=slug):
            # The binding changed under us; the record must not keep a channel this project no longer owns.
            project = await self._store.get_project(user_id, slug)
            if project is not None and project.bound_channel == channel_id:
                await self._store.set_bound_channel(user_id, slug, None)
                logger.info("[ProjectCommand] %s: unbind of %s lost a race; the record's channel cleared", channel_id,
                            slug)
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        project = await self._store.get_project(user_id, slug)
        if project is not None and project.bound_channel == channel_id:
            await self._store.set_bound_channel(user_id, slug, None)
        logger.info("[ProjectCommand] %s unbound from project %s of %s (fold queued=%s)", channel_id, slug,
                    user_id[:8], queued)
        return ProjectReply.of(UIMessage.PROJECT_UNBOUND if queued else UIMessage.PROJECT_UNBOUND_FOLD_NOT_QUEUED,
                               slug=slug)

    async def _status(self, user_id: str, channel_id: str) -> ProjectReply:
        own = await self._own_project(user_id, channel_id)
        if isinstance(own, ProjectReply):
            return own
        project = await self._store.get_project(user_id, own.project_slug or "")
        if project is None:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        return ProjectReply.of(UIMessage.PROJECT_STATUS, slug=project.slug,
                               template=render_template(project.template, project.modules),
                               model=render_model(project.execution))

    async def _list(self, user_id: str, platform: str, channel_id: str) -> ProjectReply:
        try:
            own = await self._notification_state.get_primary(user_id)
        except Exception:
            logger.error("[ProjectCommand] primary read for %s failed", user_id[:8], exc_info=True)
            raise _CheckFailed() from None
        if own is None:
            return ProjectReply.of(UIMessage.PROJECT_LIST_NO_PRIMARY)
        if (own.platform, own.channel_id) != (platform, channel_id):
            return ProjectReply.of(UIMessage.PROJECT_LIST_PRIMARY_ONLY)
        projects: List[Project] = await self._store.list_projects(user_id)
        items = ProjectReply(())
        for project in projects:
            channel = (f"<#{project.bound_channel}>" if project.bound_channel
                       else UIMessage.PROJECT_LIST_NO_CHANNEL)
            items = items.then(UIMessage.PROJECT_LIST_ITEM, slug=project.slug,
                               template=render_template(project.template, project.modules), channel=channel)
        fields = self.usage_fields()
        return ProjectReply.of(UIMessage.PROJECT_LIST, projects=items if projects else UIMessage.PROJECT_LIST_EMPTY,
                               types=fields["types"], modules=fields["modules"])
