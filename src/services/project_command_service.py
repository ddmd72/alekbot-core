"""`$project` (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6, §5.7 "Attaching"): create a project and bind the channel to
it, bind or move an existing one, attach a module, unbind, show the state. The handler parses the command
(`domain/project_command.py`) and renders the reply; this service decides and writes.

Every BIND (create, bind existing, move, already bound) runs the same checks before anything is written, and a refusal
writes nothing: the channel is not a DM or a group conversation (by the event's channel type) and, when the optional
`channel_info` port is wired (off by default, `PROJECT_CHANNEL_VISIBILITY_CHECK`), not a channel shared outside the
workspace or a public one (read from the platform at bind time; its member count joins the reply); the owner has a `$primary`, it is not this channel, and this channel is nobody
else's primary (reminders and alerts must never land where members read); the channel holds no agent binding and no
other project. The binding is written conditionally (`bind_if_absent`): one that appeared after the check wins, and
the reply says what is there now. Every creation (the command's and a proposal's) adds the modules the type starts with
ahead of the chosen ones (`project_files.creation_modules`: a Goal's and an Area's materials catalogue). A move unbinds
the old channel before binding the new one (a crash between leaves no channel, never two); the binding is written before
the record (§5.6, two stores). The channel's ordinary session is handed to the main consolidation on every BIND (an
earlier failed hand-off retries), and so is every other user's session `{user}:{channel}` in it (each through their own
user id; a failure there is logged, never the owner's reply).

ADD validates the new composition, copies the module's skeleton, records the module on the project (refused while a
fold's output is stored: the fold would re-apply it over the attach) and inserts the module's sections into the live
`state.md` (a failure there is logged; the next fold re-creates missing sections). OFF requests the unbind fold, then
unbinds (`unbind_if`): leaving a project is never refused. LIST answers only in the owner's primary chat, since it
names every project and its channel. `model`, `brief` and `rules` are no commands: the answer tells the owner to say in
the project's channel what he wants, and the bot proposes it.

The projects specialist's proposals are saved through the same paths (`ProjectManagementService`, alek-ops design
`project_conversational_management.md`): `bind_refusal` is steps 1-3 of a BIND for a channel the specialist proposes in;
`create_here` creates a project with the proposed type, modules, Brief and execution setting and binds this channel to
it in one BIND (a project of that name that exists by then is refused, never bound); `create_unbound` creates one with
no channel; `bind_here` binds this channel to an existing project (moving it from another channel as the command
does). Each runs every check of the command again and answers with the command's own reply and whether it was done
(`ProjectApplied`). The changes of a project are saved in its own channel, which must still hold that project:
`add_module_here` runs ADD with the proposed module (refused when the modules changed since the proposal); `detach_here`
removes a module from the record (its files stay as plain files, its `state.md` sections leave at the next fold:
`ProjectPackages.module_headings`); `switch_model` sets the execution now, with the flag that makes the next owner
turn post the model it runs on, or with `fresh` records it as pending and requests the `new` fold, as `$new` does, whose
cut applies it (a plain switch meanwhile replaces it); `unbind_here` is OFF.

Closing a project (`close_project`, the owner's save of an `archive` proposal; no command) records the close on the
record first (`archive_project`, refused while a fold's output is stored), sets the `status:` line of the Passport in
`state.md` and in the snapshot to the close's outcome (so whoever reads the files sees it even when no fold follows),
requests the `close` fold (the last one, which records the outcome and, for a Goal, its lessons) and releases the
project's channel as OFF does, then drops every item still waiting in the project's inbox (PROJECT_INBOX_RFC A5: a closed
project takes nothing; a reopened one starts with an empty inbox). A closed project is refused by every BIND (`PROJECT_IS_ARCHIVED`) and by every change
of a project; `bind_here` with `reopen` clears the close (`reopen_project`), sets the Passport's status back to the
type's first, and binds. A repeated save finishes what a crash left: the close stands and the steps after it run again.
LIST names the closed projects apart, after the others.

What a project's type does at a create, a close and a reopen is hook 5 (`lifecycle(event, project)`,
COACHING_PLATFORM_RFC §5.7, `domain/coaching_hooks.py`), told after a create's files and before its record (with the
record about to be stored), after a close's writes (where the voice tutor's binding went with its project) and before a
reopen's writes; a refusal it answers stops a reopen (`PROJECT_REOPEN_REFUSED` with its reason) and is logged and
ignored at a create and a close; the no-op default does nothing and refuses nothing.

The Passport's `status:` line has one writer, `passport_status_writer(user_id, slug, status)` (public: the coaching
kernel's status mirror writes a coaching project's computed status through it, COACHING_PLATFORM_RFC §5.4.5, §5.7); a
close and a reopen write through the same code, stamped as the close's.

A project of a coaching type whose programme is not registered (`ProjectPackages.coaching_refusal`, COACHING_PLATFORM_RFC
§5.7) is refused at creation (`PROJECT_CREATE_REFUSED`) and at reopen (`PROJECT_REOPEN_REFUSED`), before anything is
written; `$project mode` refuses to change the mode of a project whose programme keeps it (`mode_refusal`).

A module the command attached (never one a proposal's save attached: that save queues its own turn) is told to
Smart in one background turn in this channel, the same `project_draft_event` turn a saved attach proposal gets
(`domain.project_draft_event.command_event`, through `events`): the command and its reply never enter the
conversation, and the block's procedure takes the module's agent text only at the next fold, so the turn quotes that
text as in force for the rest of the session. There is no command that removes a module.

ADD adopts a file the module would write that is already in the project's folder (left by a removed module of the same
shape) when it is one of the module's registries and reads as one (`check_registry`); any other file there refuses the
attach, naming the file and, for a registry that does not read, the first reason.
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Awaitable, Callable, Dict, List, Optional, Protocol, Sequence, Set, Tuple, Union

from ..domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from ..domain.coaching_hooks import LifecycleEvent, LifecycleHook, LifecycleRefusal, no_lifecycle
from ..domain.chat_channel import ChannelInfo, ChannelVisibility
from ..domain.exceptions import WorkspaceConflict, WorkspaceRefused
from ..domain.messaging import session_id_for
from ..domain.project import (
    ModeChange,
    AttachedModule,
    ModuleAttach,
    ModuleDetach,
    Project,
    ProjectArchive,
    ProjectArchiving,
    ProjectExecutionSetting,
)
from ..domain.project_draft_receipt import render_model, render_module
from ..domain.project_inbox import InboxDropReason
from ..domain.project_mode import ProjectModeEntry, mode_problem, modes_of, split_type_word
from ..domain.project_names import display_name
from ..domain.project_proposal import NewProject
from ..domain.project_spend import ProjectSpendKind, format_usd, summarize_project_spend
from ..domain.project_command import (
    ModuleArg,
    ProjectApplied,
    ProjectCommand,
    ProjectCommandKind,
    ProjectReply,
    module_params,
)
from ..domain.project_composition import ModuleSpec
from ..domain.subproject import queued_for, subproject_state_path
from ..domain.project_files import (
    ATTACH_ORIGIN,
    CLOSE_ORIGIN,
    CREATE_ORIGIN,
    STATUS_ORIGIN,
    creation_files,
    creation_modules,
    insert_module_sections,
    module_skeleton_files,
    project_folder,
    with_brief,
)
from ..domain.project_fold import with_passport_status
from ..domain.project_fold_task_keys import FoldTrigger
from ..domain.project_packages import ProjectPackages
from ..domain.project_registry import check_registry
from ..domain.project_template import STATE_FILE, ProjectTemplate, TemplateError
from ..domain.subproject import (
    StructureChange,
    StructureEvent,
    StructureEventKind,
    StructureOutcome,
    Subproject,
)
from ..domain.ui_messages import UIMessage
from ..domain.workspace import BackgroundWrite
from ..ports.chat_channel_info_port import ChatChannelInfoPort
from ..ports.notification_state_port import NotificationStatePort
from ..ports.project_store_port import ProjectStorePort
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


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _CheckFailed(Exception):
    """A read the decision needs failed: the command answers PROJECT_CHECK_FAILED and writes nothing more."""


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


SettingSource = Callable[[], Awaitable[ProjectExecutionSetting]]
# The setting a new project of a type starts on, by the type's value; None: the type has none, `main_setting` gives it.
TypeExecution = Callable[[str], Optional[ProjectExecutionSetting]]


def no_type_execution(_project_type: str) -> Optional[ProjectExecutionSetting]:
    """The default source: no type has a setting of its own."""
    return None


class ProjectCommandEvents(Protocol):
    """Queues the turn that follows a module attached by `$project add` (`ProjectDraftEventSender.module_added`).
    Backend errors propagate."""

    async def module_added(self, user_id: str, code: str, slug: str, channel: str, module: AttachedModule,
                           before: Sequence[AttachedModule], command: str, reply: ProjectReply) -> None: ...

    async def mode_set(self, user_id: str, code: str, slug: str, channel: str, mode: str, previous: Optional[str],
                       command: str, reply: ProjectReply, subproject: str = "") -> None: ...


@dataclass(frozen=True)
class ProjectCommandQueues:
    """What a project change sets off outside the project's own record, built in composition: the fold scheduler (the
    folds an unbind, a close and a fresh model switch request; None: no fold is queued), the turn after a module the
    command attached (`events`; None: no such turn) and what the project's type brings: what it does at a create, a
    close and a reopen (`lifecycle`, hook 5; the no-op default does nothing) and the setting a project the command
    creates starts on (`type_execution`; the default: no type has its own)."""
    folds: Optional["ProjectFoldScheduler"] = None
    events: Optional[ProjectCommandEvents] = None
    lifecycle: LifecycleHook = no_lifecycle
    type_execution: TypeExecution = no_type_execution


_LISTING_INDENT = "\n   "          # a continuation line under a part of `$project subprojects`


class ProjectCommandService:
    """See the module docstring."""

    def __init__(self, *, store: ProjectStorePort, sessions: "ProjectSessionService", packages: ProjectPackages,
                 bindings: "ChannelBindingService", workspace: "WorkspaceService",
                 workspace_store: WorkspaceStorePort, queues: ProjectCommandQueues,
                 handoff: "ChannelSessionHandoff", notification_state: NotificationStatePort,
                 channel_info: Optional[ChatChannelInfoPort],
                 main_setting: Callable[[str], Awaitable[ProjectExecutionSetting]],
                 new_id: Callable[[], str] = _new_id) -> None:
        """`queues`: the folds a change requests, the turn after a module the command attached and the type's lifecycle
        hook (module docstring)."""
        self._store = store
        self._sessions = sessions
        self._packages = packages
        self._bindings = bindings
        self._workspace = workspace
        self._workspace_store = workspace_store
        self._folds = queues.folds
        self._handoff = handoff
        self._notification_state = notification_state
        self._channel_info = channel_info
        self._main_setting = main_setting
        self._new_id = new_id
        self._events = queues.events
        self._lifecycle = queues.lifecycle
        self._type_execution = queues.type_execution
        self._clock: Callable[[], datetime] = _utcnow     # when a close is recorded (tests set it)

    async def live_state(self, user_id: str, slug: str, subproject: Optional[str] = None) -> str:
        """The project's live `state.md` as it stands now, or a subproject's state file (`subproject`: its id); "" when
        the file is absent (the projects specialist's project view reads it)."""
        path = subproject_state_path(slug, subproject) if subproject else project_folder(slug) + STATE_FILE
        try:
            blob = await self._workspace_store.read(user_id, path)
        except FileNotFoundError:
            return ""
        return blob.data.decode("utf-8", errors="replace")

    def usage_fields(self) -> Dict[str, str]:
        """The `types` and `modules` fields of the usage and list texts, from the loaded packages; a type with modes
        lists its mode words after it (a goal or an area is created by typing one)."""
        types = ", ".join(f"`{t}`" + (f" (`{' | '.join(modes_of(t))}`)" if modes_of(t) else "")
                          for t in sorted(t.value for t in self._packages.types))
        modules = ", ".join(f"`{render_spec(self._packages.modules[name].spec)}`"
                            for name in sorted(self._packages.modules))
        return {"types": types, "modules": modules}

    async def run(self, user_id: str, platform: str, channel_id: str, channel_type: str,
                  command: ProjectCommand) -> ProjectReply:
        """The reply to one parsed command; every refusal writes nothing (module docstring)."""
        try:
            if command.kind is ProjectCommandKind.NOT_YET:
                return ProjectReply.of(UIMessage.PROJECT_TALK_INSTEAD, word=command.word or "")
            if command.kind is ProjectCommandKind.LIST:
                return await self._list(user_id, platform, channel_id)
            if command.kind is ProjectCommandKind.STATUS:
                return await self._status(user_id, channel_id)
            if command.kind is ProjectCommandKind.OFF:
                return await self._off(user_id, channel_id)
            if command.kind is ProjectCommandKind.MODE:
                return await self._set_mode(user_id, platform, channel_id, command.mode or "", command.subproject)
            if command.kind is ProjectCommandKind.SUBPROJECTS:
                return await self._subprojects(user_id, channel_id)
            if command.kind is ProjectCommandKind.ADD:
                return await self._add(user_id, platform, channel_id, command.modules[0])
            return await self._bind(user_id, platform, channel_id, channel_type, command)
        except _CheckFailed:
            return ProjectReply.of(UIMessage.PROJECT_CHECK_FAILED)

    # ---------------------------------------------------------------------------------------------- proposals

    async def bind_refusal(self, user_id: str, platform: str, channel_id: str,
                           channel_type: str) -> Optional[ProjectReply]:
        """Steps 1-3 of a BIND for this channel (module docstring): the refusal, or None when it may be bound. A read
        that failed is the refusal PROJECT_CHECK_FAILED."""
        try:
            refusal, _ = await self._fitness_refusal(user_id, platform, channel_id, channel_type)
        except _CheckFailed:
            return ProjectReply.of(UIMessage.PROJECT_CHECK_FAILED)
        return refusal

    async def create_here(self, user_id: str, platform: str, channel_id: str, channel_type: str, slug: str,
                          new: NewProject) -> ProjectApplied:
        """Create `slug` as `new` describes and bind this channel to it, as one BIND (module docstring)."""
        async def create() -> Union[Project, ProjectReply]:
            return await self._create_project(user_id, slug, new.project_type, list(new.modules),
                                              self._fixed(new.execution), new.brief, names=new)
        return await self._applied(self._bind_slug(user_id, platform, channel_id, channel_type, slug, create=create,
                                                   must_create=True))

    async def create_unbound(self, user_id: str, slug: str, new: NewProject) -> ProjectApplied:
        """Create `slug` as `new` describes, bound to no channel; a project of that name is refused."""
        if await self._store.get_project(user_id, slug) is not None:
            return ProjectApplied(False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_EXISTS, slug=slug))
        # A fixed setting is never read, so nothing here raises _CheckFailed.
        made = await self._create_project(user_id, slug, new.project_type, list(new.modules),
                                          self._fixed(new.execution), new.brief, names=new)
        if isinstance(made, ProjectReply):
            return ProjectApplied(False, made)
        reply = ProjectReply.of(UIMessage.PROJECT_CREATED_NO_CHANNEL, slug=slug,
                                project=display_name(slug, made.title),
                                template=render_template(made.template, made.modules))
        if self._packages.is_coaching(made.template):
            reply = reply.then(UIMessage.PROJECT_PROGRAMME_BEGINS_THERE)
        return ProjectApplied(True, reply)

    async def bind_here(self, user_id: str, platform: str, channel_id: str, channel_type: str,
                        slug: str, *, reopen: bool = False) -> ProjectApplied:
        """Bind this channel to the existing project `slug` (moving it from its channel), as the command does; a
        project that no longer exists is refused. With `reopen` a closed project is reopened first; without it a
        closed project is refused."""
        async def missing() -> Union[Project, ProjectReply]:
            return ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
        return await self._applied(self._bind_slug(user_id, platform, channel_id, channel_type, slug, create=missing,
                                                   reopen=reopen))

    async def add_module_here(self, user_id: str, channel_id: str, slug: str, module: AttachedModule,
                          expected: Sequence[AttachedModule]) -> ProjectApplied:
        """ADD of `module` to `slug` in its channel, when its modules are still `expected` (module docstring)."""
        async def attach() -> Tuple[bool, ProjectReply]:
            project = await self._project_here(user_id, channel_id, slug)
            if isinstance(project, ProjectReply):
                return False, project
            if project.modules != list(expected):
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_MODULES_CHANGED, slug=slug)
            if project.pending_fold_id is not None:     # the command's own text asks for the command again
                return False, ProjectReply.of(UIMessage.PROJECT_CHANGE_FOLD_PENDING, slug=slug)
            return await self._attach(user_id, project, module)
        return await self._applied(attach())

    async def detach_here(self, user_id: str, channel_id: str, slug: str, module: AttachedModule,
                          expected: Sequence[AttachedModule]) -> ProjectApplied:
        """`module` removed from `slug`'s record in its channel, when its modules are still `expected`."""
        async def detach() -> Tuple[bool, ProjectReply]:
            project = await self._project_here(user_id, channel_id, slug)
            if isinstance(project, ProjectReply):
                return False, project
            changed = ProjectReply.of(UIMessage.PROJECT_PROPOSAL_MODULES_CHANGED, slug=slug)
            if project.modules != list(expected) or module not in project.modules:
                return False, changed
            outcome = await self._store.detach_module(user_id, slug, module, expected=expected)
            if outcome is ModuleDetach.FOLD_PENDING:
                return False, ProjectReply.of(UIMessage.PROJECT_CHANGE_FOLD_PENDING, slug=slug)
            if outcome is ModuleDetach.NO_PROJECT:
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
            if outcome is ModuleDetach.CHANGED:
                return False, changed
            logger.info("[ProjectCommand] module %s detached from %s of %s", module.name, slug, user_id[:8])
            return True, ProjectReply.of(UIMessage.PROJECT_MODULE_REMOVED, module=render_module(module), slug=slug)
        return await self._applied(detach())

    async def switch_model(self, user_id: str, channel_id: str, slug: str, setting: ProjectExecutionSetting,
                           previous: ProjectExecutionSetting, *, fresh: bool) -> ProjectApplied:
        """`slug` runs on `setting` when it still runs on `previous`, and the next owner turn tells the owner. At once
        (from the next message), or with `fresh` after a fold: the session is folded now, as `$new` does, on the current
        setting (its stored request frame names that model), and the fold's cut applies `setting`
        (`pending_execution`); a fold that cannot be queued switches at once."""
        async def switch() -> Tuple[bool, ProjectReply]:
            project = await self._project_here(user_id, channel_id, slug)
            if isinstance(project, ProjectReply):
                return False, project
            if project.execution != previous:
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_MODEL_CHANGED, slug=slug)
            message = UIMessage.PROJECT_MODEL_SWITCHED_NOT_FRESH if fresh else UIMessage.PROJECT_MODEL_SWITCHED
            switched = ProjectReply.of(message, slug=slug, model=render_model(setting))     # at once
            if fresh and self._folds is not None:
                waiting = ProjectReply.of(UIMessage.PROJECT_MODEL_SWITCHED_FRESH, slug=slug, model=render_model(setting))
                if project.pending_execution == setting:     # this switch already waits for its fold
                    return True, waiting
                if not await self._store.set_pending_execution(user_id, slug, setting):
                    return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
                if await self._folds.request(user_id, slug, FoldTrigger.NEW):
                    logger.info("[ProjectCommand] %s of %s switches to %s at the fold's cut", slug, user_id[:8],
                                render_model(setting))
                    return True, waiting
                await self._store.drop_pending_execution(user_id, slug)
            if not await self._store.set_execution(user_id, slug, setting):
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
            logger.info("[ProjectCommand] %s of %s switched to %s (fresh=%s)", slug, user_id[:8], render_model(setting),
                        fresh)
            return True, switched
        return await self._applied(switch())

    async def unbind_here(self, user_id: str, channel_id: str, slug: str) -> ProjectApplied:
        """OFF in `slug`'s channel, when the channel still holds it: the session is folded, then the channel unbound."""
        async def unbind() -> Tuple[bool, ProjectReply]:
            own = await self._own_project(user_id, channel_id)
            if isinstance(own, ProjectReply) or own.project_slug != slug:
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NOT_HERE, slug=slug)
            reply = await self._off(user_id, channel_id)
            done = bool({UIMessage.PROJECT_UNBOUND, UIMessage.PROJECT_UNBOUND_FOLD_NOT_QUEUED}
                        & set(reply.messages()))
            return done, reply
        return await self._applied(unbind())

    async def close_project(self, user_id: str, slug: str, outcome: str, *,
                            channel_id: Optional[str]) -> ProjectApplied:
        """Close `slug` with `outcome` (module docstring). `channel_id` is the project's channel the close was proposed
        in, which must still hold it; None for a close proposed in the owner's main chat."""
        async def close() -> Tuple[bool, ProjectReply]:
            if channel_id is not None:
                own = await self._own_project(user_id, channel_id)
                if isinstance(own, ProjectReply) or own.project_slug != slug:
                    return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NOT_HERE, slug=slug)
            outcome_of = await self._store.archive_project(user_id, slug,
                                                           ProjectArchive(outcome=outcome, archived_at=self._clock()))
            if outcome_of is ProjectArchiving.NO_PROJECT:
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
            if outcome_of is ProjectArchiving.FOLD_PENDING:
                return False, ProjectReply.of(UIMessage.PROJECT_CHANGE_FOLD_PENDING, slug=slug)
            project = await self._store.get_project(user_id, slug)
            if project is None or project.archived is None:     # gone, or reopened meanwhile
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
            closed_as = project.archived.outcome
            await self._set_passport_status(user_id, project, closed_as)
            queued = await self._folds.request(user_id, slug, FoldTrigger.CLOSE) if self._folds is not None else False
            await self._release(user_id, slug, {c for c in (channel_id, project.bound_channel) if c is not None})
            await self._clear_inbox(user_id, slug)
            self._ignored(LifecycleEvent.CLOSED, project, await self._lifecycle(LifecycleEvent.CLOSED, project))
            logger.info("[ProjectCommand] project %s of %s closed as %s (%s, fold queued=%s)", slug, user_id[:8],
                        closed_as, outcome_of.value, queued)
            message = UIMessage.PROJECT_CLOSED if queued else UIMessage.PROJECT_CLOSED_FOLD_NOT_QUEUED
            return True, ProjectReply.of(message, slug=slug, project=display_name(slug, project.title),
                                         outcome=closed_as)
        return await self._applied(close())

    @staticmethod
    def _ignored(event: LifecycleEvent, project: Project, refusal: Optional[LifecycleRefusal]) -> None:
        """A refusal hook 5 answers at a create or a close: the RFC names none there (§5.7 row 5), so it is logged and
        the command goes on."""
        if refusal is not None:
            logger.warning("[ProjectCommand] %s of %s of %s: the type's refusal is ignored (%s)", event.value,
                           project.slug, project.user_id[:8], refusal.reason)

    async def _release(self, user_id: str, slug: str, channels: Set[str]) -> None:
        """The project's channels made ordinary chats again (OFF's writes without its fold): each binding while it
        still names this project, then the record's channel."""
        for channel_id in sorted(channels):
            await self._bindings.unbind_if(channel_id, kind=BINDING_KIND_PROJECT, owner=user_id, slug=slug)
        if channels:
            await self._store.set_bound_channel(user_id, slug, None)

    async def _clear_inbox(self, user_id: str, slug: str) -> None:
        """Every item still waiting in the closed project's inbox dropped (`project_closed`); a repeated close drops
        nothing more. Never refuses: a failure is logged, and the close stands either way."""
        inbox = self._sessions.inbox
        if inbox is None:
            return
        try:
            await inbox.drop_all(user_id, slug, InboxDropReason.PROJECT_CLOSED, self._clock())
        except Exception:
            logger.error("[ProjectCommand] inbox of %s for %s not cleared at the close", slug, user_id[:8],
                         exc_info=True)

    async def passport_status_writer(self, user_id: str, slug: str, status: str) -> None:
        """The public Passport writer (module docstring; COACHING_PLATFORM_RFC §5.7): the `status:` line of the Passport
        of `slug` set to `status`, in the live `state.md` and in the generation's snapshot, stamped `STATUS_ORIGIN`.
        Nothing for no such project; a Passport that already says `status`, or has no status line yet, is left as it
        is. Never refuses: a failed read or write is logged."""
        try:
            project = await self._store.get_project(user_id, slug)
        except Exception as e:
            logger.error("[ProjectCommand] %s of %s: status %s not written, the project was not read: %s", slug,
                         user_id[:8], status, e, exc_info=True)
            return
        if project is None:
            logger.warning("[ProjectCommand] %s of %s: status %s not written, no such project", slug, user_id[:8],
                           status)
            return
        try:
            await self._set_passport_status(user_id, project, status, origin=STATUS_ORIGIN, fold_prefix="status")
        except Exception as e:
            logger.error("[ProjectCommand] %s of %s: status %s not written: %s", slug, user_id[:8], status, e,
                         exc_info=True)

    async def _set_passport_status(self, user_id: str, project: Project, status: str, *, origin: str = CLOSE_ORIGIN,
                                   fold_prefix: str = "close") -> None:
        """The `status:` line of the Passport in the live `state.md` and in the generation's snapshot set to `status`
        (one retry on a conflict), stamped `origin` (a close's or a reopen's by default). Never refuses: a failure is
        logged, and the record holds the close either way."""
        try:
            template = self._packages.compose(project.slug, project.template,
                                              [(m.name, m.composition_params()) for m in project.modules])
        except TemplateError as e:
            logger.warning("[ProjectCommand] %s: status not written, the template does not compose: %s", project.slug,
                           e)
            return
        path = project_folder(project.slug) + STATE_FILE
        fold_id = f"{fold_prefix}:{self._new_id()}"
        for attempt in range(2):
            try:
                blob = await self._workspace_store.read(user_id, path)
            except FileNotFoundError:
                break
            new = with_passport_status(blob.data.decode("utf-8", errors="replace"), template, status)
            if new is None:
                break
            try:
                await self._workspace.replace_background(user_id, path, new, origin=origin, fold_id=fold_id,
                                                         expected_generation=blob.entry.generation)
                break
            except WorkspaceConflict:
                if attempt == 0:
                    continue
                logger.warning("[ProjectCommand] %s changed twice while its status was written", path)
            except WorkspaceRefused as e:
                logger.warning("[ProjectCommand] status not written into %s: %s", path, e)
                break
        replaced = await self._store.replace_state_snapshot(
            user_id, project.slug, lambda snapshot: with_passport_status(snapshot, template, status))
        logger.info("[ProjectCommand] %s: status %s; snapshot %s", project.slug, status, replaced.value)

    async def _project_here(self, user_id: str, channel_id: str, slug: str) -> Union[Project, ProjectReply]:
        """The project `slug` when this channel still holds it (the owner's binding of that slug) and it is not closed;
        else the refusal."""
        own = await self._own_project(user_id, channel_id)
        if isinstance(own, ProjectReply) or own.project_slug != slug:
            return ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NOT_HERE, slug=slug)
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
        if project.archived is not None:
            return ProjectReply.of(UIMessage.PROJECT_PROPOSAL_ARCHIVED, slug=slug)
        return project

    def _first_status(self, project: Project) -> Optional[str]:
        """The live status of the project's type (its first status value), or None when the type is not loaded."""
        try:
            values = self._packages.type_package(project.template).pack.status_values
        except TemplateError:
            return None
        return values[0] if values else None

    @staticmethod
    def _fixed(setting: ProjectExecutionSetting) -> SettingSource:
        async def source() -> ProjectExecutionSetting:
            return setting
        return source

    @staticmethod
    async def _applied(bind: Awaitable[Tuple[bool, ProjectReply]]) -> ProjectApplied:
        try:
            done, reply = await bind
        except _CheckFailed:
            return ProjectApplied(False, ProjectReply.of(UIMessage.PROJECT_CHECK_FAILED))
        return ProjectApplied(done, reply)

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

        async def create() -> Union[Project, ProjectReply]:
            return await self._create(user_id, slug, command)
        _, reply = await self._bind_slug(user_id, platform, channel_id, channel_type, slug, create=create,
                                         args_given=command.project_type is not None or bool(command.modules))
        return reply

    async def _bind_slug(self, user_id: str, platform: str, channel_id: str, channel_type: str, slug: str, *,
                         create: Callable[[], Awaitable[Union[Project, ProjectReply]]], args_given: bool = False,
                         must_create: bool = False, reopen: bool = False) -> Tuple[bool, ProjectReply]:
        """The BIND of `slug` here (module docstring): `(done, reply)`. `create` makes the project when it does not
        exist (its refusal is the reply); with `must_create` an existing project is refused instead of bound. A closed
        project is refused, or reopened first with `reopen`."""
        binding = await self._read_binding(channel_id)
        refusal, info = await self._fitness_refusal(user_id, platform, channel_id, channel_type)
        if refusal is not None:
            if binding is not None and binding.is_project and binding.created_by == user_id:
                return False, refusal.then(UIMessage.PROJECT_STILL_BOUND, slug=binding.project_slug or "")
            return False, refusal
        already = False
        if binding is not None:
            taken = self._taken_reply(binding, user_id, slug)
            if taken is not None:
                return False, taken
            already = True
        project = await self._store.get_project(user_id, slug)
        extra = ProjectReply(())
        created = False
        if project is not None:
            if must_create:
                return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_EXISTS, slug=slug)
            if project.archived is not None:
                if not reopen:
                    return False, ProjectReply.of(UIMessage.PROJECT_IS_ARCHIVED, slug=slug)
                refused = self._packages.coaching_refusal(project.template)
                if refused is not None:
                    return False, ProjectReply.of(UIMessage.PROJECT_REOPEN_REFUSED, slug=slug, reason=refused)
                # Hook 5 before the reopen's write: a type that refuses it (RFC §5.7 row 5) leaves the project closed.
                refusal = await self._lifecycle(LifecycleEvent.REOPENED, project)
                if refusal is not None:
                    logger.info("[ProjectCommand] reopen of %s of %s refused by its type", slug, user_id[:8])
                    return False, ProjectReply.of(UIMessage.PROJECT_REOPEN_REFUSED, slug=slug, reason=refusal.reason)
                if await self._store.reopen_project(user_id, slug) is not None:
                    reopened = await self._store.get_project(user_id, slug)
                    if reopened is None:
                        return False, ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
                    project = reopened
                    first = self._first_status(project)
                    if first is not None:
                        await self._set_passport_status(user_id, project, first)
                    extra = extra.then(UIMessage.PROJECT_REOPENED, slug=slug,
                                       project=display_name(slug, project.title))
                    logger.info("[ProjectCommand] project %s of %s reopened", slug, user_id[:8])
            elif not already:
                denied = await self._lifecycle(LifecycleEvent.BOUND, project)
                if denied is not None:
                    logger.info("[ProjectCommand] bind of %s of %s refused by its type", slug, user_id[:8])
                    return False, ProjectReply.of(UIMessage.PROJECT_REOPEN_REFUSED, slug=slug, reason=denied.reason)
            if args_given:
                extra = extra.then(UIMessage.PROJECT_ARGS_IGNORED, slug=slug,
                                   template=render_template(project.template, project.modules))
        else:
            made = await create()
            if isinstance(made, ProjectReply):
                return False, made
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
                main = ProjectReply.of(UIMessage.PROJECT_CREATED, slug=slug, template=template,
                                       project=display_name(slug, project.title))
                if self._packages.is_coaching(project.template):
                    main = main.then(UIMessage.PROJECT_PROGRAMME_BEGINS_HERE)
            elif moved:
                main = ProjectReply.of(UIMessage.PROJECT_MOVED, slug=slug, template=template, old_channel=old or "",
                                       project=display_name(slug, project.title))
            else:
                main = ProjectReply.of(UIMessage.PROJECT_BOUND, slug=slug, template=template,
                                       project=display_name(slug, project.title))
            lost = await self._write_binding(user_id, slug, channel_id)
            if lost is not None:
                if created or moved:
                    lost = lost.then(UIMessage.PROJECT_LEFT_UNBOUND, slug=slug)
                await self._store.set_bound_channel(user_id, slug, None)
                logger.info("[ProjectCommand] %s: bind of %s by %s lost a race; project left unbound", channel_id,
                            slug, user_id[:8])
                return False, lost
        await self._store.set_bound_channel(user_id, slug, channel_id)
        logger.info("[ProjectCommand] %s bound to project %s of %s (created=%s moved=%s already=%s)", channel_id, slug,
                    user_id[:8], created, moved, already)
        reply = main + self._members(info) + extra
        reply = reply + await self._hand_off(user_id, channel_id)
        await self._handoff.hand_off_others(user_id, channel_id)
        return True, reply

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
        """Steps 6-8 for the command: its type and modules, the new-project setting (`main_setting`), no Brief."""
        types = self.usage_fields()["types"]
        if command.project_type is None:
            return ProjectReply.of(UIMessage.PROJECT_TYPE_REQUIRED, slug=slug, types=types)
        project_type, mode = split_type_word(command.project_type)     # the type word may be a mode value
        if project_type not in {t.value for t in self._packages.types}:
            return ProjectReply.of(UIMessage.PROJECT_TYPE_UNKNOWN, type=command.project_type, types=types)
        try:
            attached = [AttachedModule(name=arg.name, params=module_params(self._packages.module_package(arg.name).spec,
                                                                           arg))
                        for arg in command.modules]
        except TemplateError as e:
            return ProjectReply.of(UIMessage.PROJECT_CREATE_REFUSED, reason=str(e))

        async def main_setting() -> ProjectExecutionSetting:
            return self._type_execution(project_type) or await self._main_setting(user_id)
        return await self._create_project(user_id, slug, project_type, attached, main_setting, None, mode=mode)

    async def _create_project(self, user_id: str, slug: str, project_type: str, attached: List[AttachedModule],
                              setting_source: SettingSource, brief: Optional[str],
                              names: Optional[NewProject] = None,
                              mode: Optional[str] = None) -> Union[Project, ProjectReply]:
        """Steps 6-8: the files, then the record. A crash between leaves files stamped `CREATE_ORIGIN`; the same
        command repeated reuses them and completes. `brief`, when given, is the body of the owner-only section of the
        new `state.md` (a proposal's Brief); `setting_source` gives the execution setting, read after every check;
        `names` (a proposal's) the title, aliases and description the record is made with (none: the command's slug
        alone). `mode` is the mode the project starts in (`names.mode` for a proposal's): a type with modes is never
        created without one, unless its programme keeps the mode (`starting_mode_problem`), and nothing is written before this check (the one enforcement of the rule)."""
        types = self.usage_fields()["types"]
        if project_type not in {t.value for t in self._packages.types}:
            return ProjectReply.of(UIMessage.PROJECT_TYPE_UNKNOWN, type=project_type, types=types)
        refused = self._packages.coaching_refusal(project_type)
        if refused is not None:
            return ProjectReply.of(UIMessage.PROJECT_CREATE_REFUSED, reason=refused)
        if names is not None and mode is None:
            mode = names.mode
        if self._packages.starting_mode_problem(project_type, mode) is not None:
            return ProjectReply.of(UIMessage.PROJECT_MODE_REQUIRED, slug=slug, type=project_type,
                                   modes=", ".join(f"`{m}`" for m in modes_of(project_type)))
        try:
            attached = creation_modules(self._packages, project_type, attached)
            template = self._packages.compose(slug, project_type,
                                              [(m.name, m.composition_params()) for m in attached])
            files = creation_files(self._packages, slug, project_type, attached, template)
            if brief is not None:
                files[project_folder(slug) + STATE_FILE] = with_brief(files[project_folder(slug) + STATE_FILE],
                                                                      template, brief)
        except TemplateError as e:
            return ProjectReply.of(UIMessage.PROJECT_CREATE_REFUSED, reason=str(e))
        folder = project_folder(slug)
        entries = await self._workspace_store.list(user_id, folder)
        if any(e.live and e.origin != CREATE_ORIGIN for e in entries):
            return ProjectReply.of(UIMessage.PROJECT_FOLDER_TAKEN, slug=slug)
        try:
            setting = await setting_source()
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
        project = self._sessions.new_project(
            user_id, slug, project_type, setting, modules=attached,
            title=names.title if names is not None else None, aliases=names.aliases if names is not None else (),
            description=names.description if names is not None else None,
            modes=[ProjectModeEntry(mode=mode, since=self._clock(), generation=0,
                                    proposal=names.proposal if names is not None else None)] if mode else ())
        self._ignored(LifecycleEvent.CREATED, project, await self._lifecycle(LifecycleEvent.CREATED, project))
        project = await self._sessions.store_new_project(project, files[folder + STATE_FILE])
        logger.info("[ProjectCommand] project %s of %s created (%s)", slug, user_id[:8],
                    render_template(project_type, attached))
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

    # ---------------------------------------------------------------------------------------------- ADD

    async def _add(self, user_id: str, platform: str, channel_id: str, arg: ModuleArg) -> ProjectReply:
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
            attached = AttachedModule(name=arg.name,
                                      params=module_params(self._packages.module_package(arg.name).spec, arg))
        except TemplateError as e:
            return ProjectReply.of(UIMessage.PROJECT_ADD_REFUSED, reason=str(e))
        done, reply = await self._attach(user_id, project, attached)
        if done and self._events is not None:
            await self._tell_added(self._events, user_id, project, f"{platform}:{channel_id}", attached, reply)
        return reply

    async def _set_child_mode(self, user_id: str, platform: str, channel_id: str, project: Project, sid: str,
                              mode: str) -> ProjectReply:
        """`$project mode <Sn> <value>`: the mode of one open subproject, appended in one write of the record with its
        event (the typed command is the owner's confirmation, so neither carries a proposal), then the turn that tells
        the model."""
        slug = project.slug
        child = project.subproject(sid)
        if child is None or not child.is_open:
            return ProjectReply.of(UIMessage.PROJECT_SUBPROJECT_UNKNOWN, subproject=sid,
                                   project=display_name(slug, project.title))
        problem = mode_problem(child.template, mode)
        if problem is not None:
            return ProjectReply.of(UIMessage.PROJECT_MODE_REFUSED, reason=problem)
        if mode == child.mode:
            return ProjectReply.of(UIMessage.PROJECT_SUBPROJECT_MODE_UNCHANGED, subproject=sid,
                                   project=display_name(slug, project.title), mode=mode)
        now = self._clock()
        entry = ProjectModeEntry(mode=mode, since=now, generation=project.session.generation)
        event = StructureEvent(kind=StructureEventKind.MODE, subproject=sid, at=now, proposal=None, value=mode,
                               previous=child.mode)
        outcome = await self._store.change_structure(user_id, slug, StructureChange(
            closes={}, modes={sid: entry}, names={}, events=(event,), proposal=None, expected_digest=None,
            expected_modes={sid: child.mode}))
        if outcome is StructureOutcome.NO_PROJECT:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        if outcome is StructureOutcome.ARCHIVED:
            return ProjectReply.of(UIMessage.PROJECT_IS_ARCHIVED, slug=slug)
        if outcome is not StructureOutcome.APPLIED:
            return ProjectReply.of(UIMessage.PROJECT_MODE_REFUSED, reason="the subproject's mode changed meanwhile; "
                                                                           "read it and send the command again")
        logger.info("[ProjectCommand] subproject %s of %s of %s mode %s", sid, slug, user_id[:8], mode)
        reply = ProjectReply.of(UIMessage.PROJECT_SUBPROJECT_MODE_SET, subproject=sid,
                                project=display_name(slug, project.title), mode=mode)
        if self._events is not None:
            try:
                await self._events.mode_set(user_id, self._new_id(), slug, f"{platform}:{channel_id}", mode,
                                            child.mode, f"`$project mode {sid} {mode}`", reply, sid)
            except Exception as e:
                logger.error("[ProjectCommand] the turn after the mode of %s of %s for %s was not queued: %s: %s", sid,
                             slug, user_id[:8], type(e).__name__, e)
        return reply

    async def _set_mode(self, user_id: str, platform: str, channel_id: str, mode: str,
                        subproject: Optional[str] = None) -> ProjectReply:
        """`$project mode <value>`: append the mode to the history of this channel's project (the typed command is the
        owner's confirmation, so the entry carries no proposal), then queue the turn that tells the model; with a
        subproject's id first (`$project mode S1 <value>`), that part's."""
        own = await self._own_project(user_id, channel_id)
        if isinstance(own, ProjectReply):
            return own
        slug = own.project_slug or ""
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        if project.archived is not None:
            return ProjectReply.of(UIMessage.PROJECT_IS_ARCHIVED, slug=slug)
        if subproject:
            return await self._set_child_mode(user_id, platform, channel_id, project, subproject, mode)
        problem = mode_problem(project.template, mode) or self._packages.mode_refusal(project.template)
        if problem is not None:
            return ProjectReply.of(UIMessage.PROJECT_MODE_REFUSED, reason=problem)
        if mode == project.mode:
            return ProjectReply.of(UIMessage.PROJECT_MODE_UNCHANGED, project=display_name(slug, project.title),
                                   mode=mode)
        entry = ProjectModeEntry(mode=mode, since=self._clock(), generation=project.session.generation)
        outcome = await self._store.append_mode(user_id, slug, entry, expected_current=project.mode)
        if outcome is ModeChange.NO_PROJECT:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        if outcome is ModeChange.ARCHIVED:
            return ProjectReply.of(UIMessage.PROJECT_IS_ARCHIVED, slug=slug)
        if outcome is not ModeChange.SET:       # CHANGED: another change landed since the read; WRONG_TYPE: unreachable
            return ProjectReply.of(UIMessage.PROJECT_MODE_REFUSED, reason="the project's mode changed meanwhile; "
                                                                           "read it and send the command again")
        logger.info("[ProjectCommand] project %s of %s mode %s", slug, user_id[:8], mode)
        reply = ProjectReply.of(UIMessage.PROJECT_MODE_SET, project=display_name(slug, project.title), mode=mode)
        if self._events is not None:
            try:
                await self._events.mode_set(user_id, self._new_id(), slug, f"{platform}:{channel_id}", mode,
                                            project.mode, f"`$project mode {mode}`", reply)
            except Exception as e:
                logger.error("[ProjectCommand] the turn after the mode of %s for %s was not queued: %s: %s", slug,
                             user_id[:8], type(e).__name__, e)
        return reply

    async def _tell_added(self, events: ProjectCommandEvents, user_id: str, project: Project, channel: str,
                          attached: AttachedModule, reply: ProjectReply) -> None:
        """Queue the turn after the command's attach; a failure is logged at ERROR and the command's reply stands."""
        try:
            await events.module_added(user_id, self._new_id(), project.slug, channel, attached, project.modules,
                                      f"`$project add {render_module(attached)}`", reply)
        except Exception as e:
            logger.error("[ProjectCommand] the turn after module %s attached to %s for %s was not queued: %s: %s",
                         attached.name, project.slug, user_id[:8], type(e).__name__, e)

    async def _attach(self, user_id: str, project: Project, attached: AttachedModule) -> Tuple[bool, ProjectReply]:
        """ADD of `attached` to `project` as read (module docstring): `(done, reply)`."""
        slug = project.slug
        if project.pending_fold_id is not None:
            return False, ProjectReply.of(UIMessage.PROJECT_ADD_FOLD_PENDING, slug=slug)
        try:
            package = self._packages.module_package(attached.name)
            modules = [*project.modules, attached]
            template = self._packages.compose(slug, project.template,
                                              [(m.name, m.composition_params()) for m in modules])
            files = module_skeleton_files(package, attached.params, template)
        except TemplateError as e:
            return False, ProjectReply.of(UIMessage.PROJECT_ADD_REFUSED, reason=str(e))
        folder = project_folder(slug)
        live = {e.path: e for e in await self._workspace_store.list(user_id, folder) if e.live}
        adopted = set()
        for relative in files:
            entry = live.get(folder + relative)
            if entry is not None and entry.origin != ATTACH_ORIGIN:
                refusal = await self._adoption_refusal(user_id, folder, relative, template)
                if refusal is not None:
                    return False, refusal
                adopted.add(relative)
        for relative, text in files.items():
            if relative in adopted:
                continue
            try:
                outcome = await self._workspace.write_background(user_id, folder + relative, text,
                                                                 origin=ATTACH_ORIGIN)
            except WorkspaceRefused as e:
                return False, ProjectReply.of(UIMessage.PROJECT_ADD_REFUSED, reason=str(e))
            if outcome is BackgroundWrite.TAKEN:
                return False, ProjectReply.of(UIMessage.PROJECT_ADD_FILE_EXISTS, path=relative)
        outcome_attach = await self._store.attach_module(user_id, slug, attached, expected_count=len(project.modules))
        if outcome_attach is ModuleAttach.FOLD_PENDING:
            return False, ProjectReply.of(UIMessage.PROJECT_ADD_FOLD_PENDING, slug=slug)
        if outcome_attach is ModuleAttach.CHANGED:
            return False, ProjectReply.of(UIMessage.PROJECT_ADD_CHANGED)
        if outcome_attach is ModuleAttach.NO_PROJECT:
            return False, ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        await self._insert_sections(user_id, folder + STATE_FILE, package.spec)
        logger.info("[ProjectCommand] module %s attached to %s of %s (adopted %d file(s))", attached.name, slug,
                    user_id[:8], len(adopted))
        return True, ProjectReply.of(UIMessage.PROJECT_MODULE_ADDED, module=render_module(attached), slug=slug,
                                     files=", ".join(f"`{relative}`" for relative in files))

    async def _adoption_refusal(self, user_id: str, folder: str, relative: str,
                                template: ProjectTemplate) -> Optional[ProjectReply]:
        """None when the file already at `relative` is one of the module's registries and reads as one (it is adopted,
        never overwritten); else the refusal naming it."""
        ledger = next((entry for entry in template.ledgers if entry.path == relative), None)
        if ledger is None:
            return ProjectReply.of(UIMessage.PROJECT_ADD_FILE_EXISTS, path=relative)
        try:
            blob = await self._workspace_store.read(user_id, folder + relative)
        except FileNotFoundError:
            return ProjectReply.of(UIMessage.PROJECT_ADD_FILE_EXISTS, path=relative)
        problems = check_registry(blob.data.decode("utf-8", errors="replace"), ledger)
        if problems:
            logger.info("[ProjectCommand] %s not adopted: %d problem(s)", relative, len(problems))
            return ProjectReply.of(UIMessage.PROJECT_ADD_FILE_UNREADABLE, path=relative, reason=problems[0].detail)
        return None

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
        status = ProjectReply.of(UIMessage.PROJECT_STATUS, slug=project.slug,
                                 project=display_name(project.slug, project.title),
                                 template=render_template(project.template, project.modules),
                                 model=render_model(project.execution),
                                 mode=self._status_mode(project, self._packages.keeps_mode(project.template)))
        return (status + self._open_subprojects(project) + await self._spend(user_id, project.slug)
                + await self._inbox_waiting(user_id, project.slug))

    @staticmethod
    def _open_line(child: Subproject) -> ProjectReply:
        kind = f"{child.template}, {child.mode}" if child.mode else child.template
        return ProjectReply.of(UIMessage.PROJECT_SUBPROJECT_LINE, id=child.id, title=child.title, kind=kind,
                               purpose=child.description)

    async def _queued_lines(self, user_id: str, project: Project, child: Subproject) -> ProjectReply:
        """What of an open part waits for the next fold (the press writes the record, the fold the files): the Brief
        of a part whose file is not written yet (`queued_for`: a file with text is written), and the items to move into
        it, each marked as moving then."""
        state = await self.live_state(user_id, project.slug, child.id)
        opened, moves_in = queued_for(project.structure, project.session.structure_logged, child.id, state)
        lines = ProjectReply(())
        if opened is not None:
            # A Brief of several lines keeps the listing's indent on each of them.
            brief = _LISTING_INDENT.join((opened.brief or "-").strip("\n").split("\n"))
            lines = lines.then(UIMessage.PROJECT_SUBPROJECT_BRIEF_AT_FOLD, id=child.id, brief=brief)
        for event in moves_in:
            lines = lines.then(UIMessage.PROJECT_SUBPROJECT_MOVE_AT_FOLD, line=event.value or event.item or "",
                               source=event.source or UIMessage.PROJECT_STRUCTURE_THE_PROJECT)
        return lines

    @classmethod
    def _open_subprojects(cls, project: Project) -> ProjectReply:
        """The status's tree: one line per open subproject (id, title, type and mode, purpose); closed ones never; no
        line at all for a project with none open."""
        if not project.open_subprojects:
            return ProjectReply(())
        lines = ProjectReply(())
        for child in project.open_subprojects:
            lines = lines + cls._open_line(child)
        return ProjectReply.of(UIMessage.PROJECT_STATUS_SUBPROJECTS, parts=lines)

    async def _subprojects(self, user_id: str, channel_id: str) -> ProjectReply:
        """`$project subprojects`: every subproject of this channel's project, the open ones first (id, title, type and
        mode, purpose), then the closed ones in id order with outcome, close date and the three parts of the summary;
        in any channel that is no project's, the usage line."""
        try:
            binding = await self._bindings.get(channel_id)
        except Exception:
            logger.error("[ProjectCommand] binding of %s for %s not read", channel_id, user_id[:8], exc_info=True)
            raise _CheckFailed() from None
        if binding is None or not binding.is_project or binding.created_by != user_id or not binding.project_slug:
            return ProjectReply.of(UIMessage.PROJECT_USAGE, **self.usage_fields())
        project = await self._store.get_project(user_id, binding.project_slug)
        if project is None:
            return ProjectReply.of(UIMessage.PROJECT_NOT_BOUND)
        shown = display_name(project.slug, project.title)
        if not project.subprojects:
            return ProjectReply.of(UIMessage.PROJECT_SUBPROJECTS_NONE, project=shown)
        opened = ProjectReply(())
        for child in project.open_subprojects:
            opened = opened + self._open_line(child) + await self._queued_lines(user_id, project, child)
        reply = (ProjectReply.of(UIMessage.PROJECT_SUBPROJECTS_OPEN, project=shown, parts=opened)
                 if project.open_subprojects else ProjectReply.of(UIMessage.PROJECT_SUBPROJECTS_NO_OPEN, project=shown))
        closed = ProjectReply(())
        for child in sorted(project.subprojects, key=lambda c: int(c.id[1:])):
            done = child.closed
            if done is None:        # an open part: listed above
                continue
            kind = f"{child.template}, {child.mode}" if child.mode else child.template
            closed = closed.then(UIMessage.PROJECT_SUBPROJECT_CLOSED_LINE, id=child.id, title=child.title, kind=kind,
                                 date=done.closed_at.date().isoformat(), outcome=done.outcome,
                                 done=done.summary.done, result=done.summary.result, ending=done.summary.ending)
        return reply.then(UIMessage.PROJECT_SUBPROJECTS_CLOSED, parts=closed) if closed.lines else reply

    @staticmethod
    def _status_mode(project: Project, programme_mode: bool = False) -> ProjectReply:
        """The status's mode sentence, one per case: the mode in force; none yet, with the type's modes, for a record
        made before modes; nothing for a type without modes, nor for one whose programme (`programme_mode`)
        has not set it yet."""
        own = modes_of(project.template)
        if project.mode:
            return ProjectReply.of(UIMessage.PROJECT_STATUS_MODE, mode=project.mode)
        if own and not programme_mode:
            return ProjectReply.of(UIMessage.PROJECT_STATUS_NO_MODE, modes=", ".join(f"`{m}`" for m in own))
        return ProjectReply(())

    async def _inbox_waiting(self, user_id: str, slug: str) -> ProjectReply:
        """The status's inbox line, only when items wait (PROJECT_INBOX_RFC A1: an indicator, nothing is posted
        anywhere else). A failed count leaves the line out (logged): the status still answers."""
        inbox = self._sessions.inbox
        if inbox is None:
            return ProjectReply(())
        try:
            count = await inbox.open_count(user_id, slug)
        except Exception:
            logger.error("[ProjectCommand] inbox of %s for %s not counted", slug, user_id[:8], exc_info=True)
            return ProjectReply(())
        return ProjectReply.of(UIMessage.PROJECT_INBOX_WAITING, count=str(count)) if count > 0 else ProjectReply(())

    async def _spend(self, user_id: str, slug: str) -> ProjectReply:
        """The status's spend line: the last 7 days, the total since counting began and its breakdown by kind (plan
        checks and readings of sittings only in a project that paid for one); that nothing was counted yet when nothing was. A failed read leaves the line out (logged): the status still answers."""
        try:
            days = await self._store.get_spend(user_id, slug)
        except Exception:
            logger.error("[ProjectCommand] spend of %s for %s not read", slug, user_id[:8], exc_info=True)
            return ProjectReply(())
        spend = summarize_project_spend(days, self._clock().date())
        if spend.since is None:
            return ProjectReply.of(UIMessage.PROJECT_SPEND_NONE)
        kinds = spend.all_time.by_kind
        amounts = dict(week=format_usd(spend.last_week.total), total=format_usd(spend.all_time.total),
                       since=spend.since.isoformat(), turns=format_usd(kinds[ProjectSpendKind.TURN]),
                       keepalive=format_usd(kinds[ProjectSpendKind.KEEPALIVE]),
                       folds=format_usd(kinds[ProjectSpendKind.FOLD]))
        checks, reads = kinds[ProjectSpendKind.PLAN_CHECK], kinds[ProjectSpendKind.TALK_READ]
        if checks:
            amounts["checks"] = format_usd(checks)
        if reads:
            amounts["reads"] = format_usd(reads)
            message = UIMessage.PROJECT_SPEND_CHECKS_READS if checks else UIMessage.PROJECT_SPEND_READS
        else:
            message = UIMessage.PROJECT_SPEND_CHECKS if checks else UIMessage.PROJECT_SPEND
        return ProjectReply.of(message, **amounts)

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
        active = [p for p in projects if p.archived is None]
        items = ProjectReply(())
        for project in active:
            channel = (f"<#{project.bound_channel}>" if project.bound_channel
                       else UIMessage.PROJECT_LIST_NO_CHANNEL)
            items = items.then(UIMessage.PROJECT_LIST_ITEM, slug=project.slug,
                               project=display_name(project.slug, project.title),
                               template=render_template(project.template, project.modules), channel=channel)
        fields = self.usage_fields()
        reply = ProjectReply.of(UIMessage.PROJECT_LIST, projects=items if active else UIMessage.PROJECT_LIST_EMPTY,
                                types=fields["types"], modules=fields["modules"])
        closed = ProjectReply(())
        for project in projects:
            if project.archived is not None:
                closed = closed.then(UIMessage.PROJECT_LIST_ARCHIVED_ITEM, slug=project.slug,
                                     project=display_name(project.slug, project.title),
                                     template=render_template(project.template, project.modules),
                                     outcome=project.archived.outcome,
                                     date=project.archived.archived_at.date().isoformat())
        return reply.then(UIMessage.PROJECT_LIST_ARCHIVED, projects=closed) if closed.lines else reply
