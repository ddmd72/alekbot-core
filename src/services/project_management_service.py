"""ProjectManagementService — what the projects specialist reads and proposes, and the owner's save of its proposals
(alek-ops design `project_conversational_management.md`; draft kinds `create` and `bind`, slice S1; `attach`,
`model`, `unbind` and `detach`, slices S2-S5; `archive`, the owner's close of a project, and the reopen of a closed one
by a bind).

The owner describes the work; the specialist proposes the whole setup; one click confirms. This service is the code
around the model on both ends:

- Where the turn is (`place`): the owner's primary chat, his project's channel, or a channel bound to nothing that passes
  every BIND check (`ProjectCommandService.bind_refusal`); anywhere else nothing is offered. Smart reads it to offer the
  specialist at all, the specialist reads it again before it runs.
- Reads: one project (`project_view`: its record, its cost, the Passport, the Brief and the next step of its live
  `state.md` — a tool result, not the project's cached prompt, so a Brief the owner saved mid-session shows at once; another project's channel is named only in the primary chat, in a project's channel only that project is
  read, and in a channel bound to nothing, which other people may read, only whether it exists and its type), the list
  of all projects (`projects_view`, the primary chat only: it names every project and its channel), and the place's
  open proposal (`open_proposal`: the one the owner has not taken yet, which a correction builds on). Smart reads the
  board of open projects (`open_projects_board`) for its prompt in the owner's main chat and on a call
  (PROJECT_INBOX_RFC §4.9).
- Proposals (`propose_new_project`, `propose_bind`): code checks the proposal (module docstring of
  `domain.project_proposal`; the type is built and the modules compose with the Brief in the skeleton; the execution is
  one Smart runs on; the name is free, else the specialist is told to propose a bind; the project to bind exists; the
  Brief and every reason pass the security check as UNTRUSTED, since the Brief sits in every later prompt of the
  project), refuses an identical proposal already made in the same place, prices the model from the cost table, and
  stores a draft under a fresh code; the latest proposal of a place replaces the earlier one. A refusal raises
  `ProjectDraftRejected` with the one line the specialist reads; nothing is stored.
- Changes of a project, proposed only in its own channel (`propose_module_attach`, `propose_module_detach`,
  `propose_model`, `propose_unbind`): the project is read; an attach must compose with the project's modules and a
  module already attached with the same parameters is refused; a removal names a module the project has, and the
  owner is shown what stays (its files, as plain files) and what goes (its `state.md` sections, at the next fold); both
  are refused while a fold's output is stored, and both record the module list they were checked against. A model is
  one Smart runs on here and not the one the project runs on; the owner is shown its cost against the main setting,
  the trade-off and the one-time cost of the switch, and, when proposed, a second button that also starts the session
  fresh. Every reason passes the security check. The repeat guard of these kinds also keys on the session's
  generation: the same change may be proposed again after a fold.
- The close of a project (`propose_close`): in its own channel, or in the owner's main chat by name (where every
  project is read in full); never in a channel bound to nothing. The outcome is one of the type's `close_statuses` (a
  Goal: reached or dropped; an Area: closed); a closed project is refused. A closed project is changed by nothing else:
  a bind of it is proposed as its reopen (`BindPayload.reopens`), and a new project never takes its name.
- The save (`apply`, the applier of every kind above that `ProjectDraftService` dispatches to): the draft must be its
  place's latest proposal; every check runs again; then `ProjectCommandService` writes through the `$project` paths
  (`create_here`, `create_unbound`, `bind_here`, `add_module_here`, `detach_here`, `switch_model`, `unbind_here`), which
  run their own checks themselves (the channel still holds the project, the modules or the model did not change since
  the proposal, no fold is pending; `close_project` for a close). A refusal raises `ProjectDraftRefused` carrying the
  command's own reply (a read that failed or a fold being written keeps the draft for another press); a done save
  answers with that reply. A done close then lists the project's open reminders in the owner's primary chat
  (`ProjectCloseReminders`; none: no message), which never changes the save's answer.
- The inbox (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.4): `send_to_inbox` hands one item to a project from anywhere but
  that project's own run (the primary chat, another project's channel, a voice call, a background run), never from a
  channel bound to nothing; the target is found by its exact name (near names are listed in the primary chat and on a
  call only); a closed project, the room's own project, an empty or too long text, a malformed file ref and a project
  with `MAX_OPEN_ITEMS` waiting are refused (`InboxSendRefused`); the provenance is the domain's
  (`project_inbox_sending`), read from the run's context, never from the model. The item's id makes a retried send one
  item. A workspace file the item names outside the target's folder is copied into it by code (`InboxHandover`,
  decision `workspace_cases_root.md`), because a project's run reads only its own folder: a binary file into its
  `files/`, an outside-content file into `inbox/outside/`, any other into `inbox/`, named by the item id's first 8
  characters; the item names the copy. The sender must be able to read the source (the path gate for its run), a
  missing source refuses the send, and the copy is made after every other check, right before the item is stored, so
  a refused send leaves no copy. `withdraw_inbox_item` drops an item still waiting, on the owner's request. Nothing
  runs in the project.
"""
import re
import secrets
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..domain.billing import output_price
from ..domain.exceptions import InboxSendRefused, ProjectDraftRefused, ProjectDraftRejected, WorkspaceRefused
from ..domain.file_ref import FileRefKind, classify_ref
from ..domain.project import AttachedModule, ModeChange, NamesChange, Project, ProjectExecutionSetting, children_digest
from ..domain.project_catalogue import programme_subject, render_catalogue, section_text
from ..domain.project_command import ModuleArg, ProjectApplied, ProjectReply, module_params
from ..domain.project_composition import NEXT_STEP_HEADING, PASSPORT_HEADING
from ..domain.project_cost_table import CostTable, build_cost_table, render_ratio
from ..domain.project_draft import (
    FRESH_START,
    DraftOrigin,
    ProjectDraft,
    ProjectDraftKind,
    ProjectDraftStored,
    SaveRefusal,
)
from ..domain.project_draft_receipt import render_module
from ..domain.subproject import queued_for, queued_out, subproject_state_path
from ..domain.project_files import (
    creation_files,
    module_skeleton_files,
    project_folder,
    with_brief,
)
from ..domain.project_inbox import (
    MAX_OPEN_ITEMS,
    TEXT_MAX_CHARS,
    InboxAddressee,
    InboxDropReason,
    InboxItem,
    InboxSource,
    InboxState,
    in_order,
    inbox_item_id,
)
from ..domain.project_inbox_sending import InboxSender, file_ref_problem, provenance
from ..domain.workspace import (
    INBOX_HANDOVER_ORIGIN,
    WORKSPACE_REF_PREFIX,
    BackgroundWrite,
    in_run_folder,
    inbox_copy_path,
    parse_workspace_path,
)
from ..domain.project_management_texts import (
    SPEND_UNREADABLE,
    render_inbox_not_resent,
    render_inbox_sent,
    render_inbox_withdrawn,
    render_open_projects,
    render_open_proposal,
    render_project,
    render_project_files,
    render_subproject,
    render_project_list,
    render_project_names,
    render_project_spend,
)
from ..domain.project_mode import ProjectModeEntry, mode_problem
from ..domain.project_names import (
    ProjectMatch,
    aliases_problem,
    clean_description,
    description_problem,
    display_name,
    child_name_clash,
    match_projects,
    model_name,
    name_clash,
    names_of,
    normalize,
    title_problem,
)
from ..domain.project_packages import ProjectPackages
from ..domain.project_proposal import (
    SMART_PROVIDERS_FROM,
    ArchivePayload,
    BindPayload,
    ModePayload,
    ModelPayload,
    ModulePayload,
    NewProject,
    NewProjectPayload,
    ProjectPlace,
    ProjectPlaceKind,
    ProposalChannel,
    RenamePayload,
    UnbindPayload,
    execution_problem,
    new_project_problem,
    proposal_key,
)
from ..domain.project_owner_text import REASON_MAX_CHARS
from ..domain.project_spend import summarize_project_spend
from ..domain.project_template import STATE_FILE, TemplateError
from ..domain.subproject import (
    StructureChange,
    StructureEvent,
    StructureEventKind,
    StructureOutcome,
    Subproject,
    SubprojectClose,
    purpose_problem,
)
from ..domain.subproject_closes import close_specs, missing_closes
from ..domain.subproject_fold import render_closed_subprojects
from ..domain.prompt_v3.security import TrustZone
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.ui_messages import UIMessage
from ..domain.user import PerformanceTier
from ..ports.notification_state_port import NotificationStatePort
from ..ports.project_inbox_port import InboxHandover, ProjectInboxPort
from ..ports.project_draft_repository import ProjectDraftRepository
from ..ports.project_store_port import ProjectStorePort
from ..ports.security_port import SecurityPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .channel_binding_service import ChannelBindingService
    from .project_close_reminders import ProjectCloseReminders
    from .project_command_service import ProjectCommandService

MainSetting = Callable[[str], Awaitable[ProjectExecutionSetting]]


def _draw_code() -> str:
    return secrets.token_hex(2)


def _text_problem(name: str, text: str) -> Optional[str]:
    if not text.strip():
        return f"{name} must say something"
    if len(text) > REASON_MAX_CHARS:
        return f"{name} is {len(text)} characters, over the cap of {REASON_MAX_CHARS}"
    return None


class ProjectManagementService:
    """See the module docstring."""

    def __init__(self, *, store: ProjectStorePort, packages: ProjectPackages, drafts: ProjectDraftRepository,
                 commands: "ProjectCommandService", bindings: "ChannelBindingService",
                 notification_state: NotificationStatePort, security: SecurityPort, catalogue: ProviderCatalogue,
                 main_setting: MainSetting,
                 code_source: Callable[[], str] = _draw_code,
                 close_reminders: Optional["ProjectCloseReminders"] = None,
                 inbox: Optional[InboxHandover] = None) -> None:
        """`inbox`: the projects' inbox the sending tools write and the copy a handed-over workspace file takes (None:
        every send is refused as unavailable)."""
        self._store = store
        self._packages = packages
        self._drafts = drafts
        self._commands = commands
        self._bindings = bindings
        self._notification_state = notification_state
        self._security = security
        self._catalogue = catalogue
        self._main_setting = main_setting
        self._code_source = code_source
        self._close_reminders = close_reminders     # None: a close lists no reminders (tests, no notes store)
        self._inbox = inbox

    # ------------------------------------------------------------------------------------------------ where and what

    async def place(self, user_id: str, platform: str, channel_id: str, channel_type: str) -> Optional[ProjectPlace]:
        """Where the turn is (module docstring), or None where nothing is offered. Backend errors propagate."""
        primary = await self._notification_state.get_primary(user_id)
        if primary is not None and (primary.platform, primary.channel_id) == (platform, channel_id):
            return ProjectPlace(ProjectPlaceKind.PRIMARY, platform, channel_id, channel_type)
        binding = await self._bindings.get(channel_id)
        if binding is not None:
            if binding.is_project and binding.created_by == user_id and binding.project_slug:
                return ProjectPlace(ProjectPlaceKind.PROJECT, platform, channel_id, channel_type,
                                    slug=binding.project_slug)
            return None
        if await self._commands.bind_refusal(user_id, platform, channel_id, channel_type) is not None:
            return None
        return ProjectPlace(ProjectPlaceKind.UNBOUND, platform, channel_id, channel_type)

    async def project_type_here(self, user_id: str, place: ProjectPlace) -> Optional[str]:
        """The type of the project whose channel the turn is in; None in any other place."""
        if place.kind is not ProjectPlaceKind.PROJECT or not place.slug:
            return None
        project = await self._store.get_project(user_id, place.slug)
        return project.template if project is not None else None

    def catalogue_text(self, project_type_here: Optional[str] = None) -> str:
        """The built types and modules as the specialist reads them (`render_catalogue`)."""
        return render_catalogue(self._packages, project_type_here)

    async def cost_table(self, user_id: str) -> CostTable:
        """The cost table against the owner's main Smart setting (read now)."""
        return build_cost_table(self._catalogue, await self._main_setting(user_id), output_price)

    @property
    def packages(self) -> ProjectPackages:
        """The loaded type and module packages (the tools' choices)."""
        return self._packages

    def smart_providers(self) -> Tuple[str, ...]:
        """The providers a project may run on here: Smart's allowed providers this deployment has models for."""
        return tuple(p for p in self._catalogue.allowed_providers.get(SMART_PROVIDERS_FROM, ())
                     if self._catalogue.models.get(p))

    def _execution_problem(self, setting: ProjectExecutionSetting) -> Optional[str]:
        """`execution_problem` against this deployment: Smart's registered providers and each one's project tier
        floor (a setting below its provider's floor is refused)."""
        return execution_problem(setting, self.smart_providers(), self._catalogue.project_tier_floors)

    async def project_view(self, user_id: str, place: ProjectPlace, slug: Optional[str],
                           subproject: Optional[str] = None, closed_subprojects: bool = False) -> str:
        """One project as the specialist reads it, found by any of its names (`slug`: the owner's words); a refusal
        line where it may not be read here, and the candidates to ask from where the words name none exactly. By
        default the project and the index of its open subprojects (no part's state, no closed part); `subproject` (an
        id, or a part's name) reads that one part: its record line and its live state sections, or for a closed part
        its outcome and summary; `closed_subprojects` adds every closed part with its outcome and summary. Words that
        name a part of a project, not the project, read that part."""
        project: Optional[Project]
        if place.kind is ProjectPlaceKind.PROJECT:
            project = await self._store.get_project(user_id, place.slug or "")
            if slug and (project is None or normalize(slug) not in names_of(project)):
                return (f"Tool note: in the channel of project {place.slug} only that project is read; ask about "
                        f"{slug} in the main chat.")
            if project is None:
                return f"Tool note: the owner has no project named {place.slug}."
        else:
            if not slug:
                return "Tool note: name the project to read."
            match = await self._match(user_id, slug)
            if match.project is None:
                return (f"Tool note: {self._ambiguous(place, slug, match)}." if match.candidates
                        else f"Tool note: the owner has no project named {slug}.")
            project = match.project
            subproject = subproject or match.subproject
        slug = project.slug
        if place.kind is ProjectPlaceKind.UNBOUND:
            # Other people may read this channel: no Brief, Passport, next step, model or channel of a project here.
            closed = " It is closed; binding it here reopens it." if project.archived is not None else ""
            return (f"Project {model_name(project)}: type {project.template}. In a channel bound to nothing only that "
                    f"it exists and its type are read.{closed}")
        if subproject:
            return await self._subproject_view(user_id, project, subproject)
        state = await self._live_state(user_id, slug)
        brief_heading = self._brief_heading(project.template)
        sections = [(h, section_text(state, h) or "") for h in (PASSPORT_HEADING, brief_heading, NEXT_STEP_HEADING)]
        table = await self.cost_table(user_id)
        row = table.row(project.execution.provider, project.execution.tier)
        cost = (f"cost {row.cost_class.value.replace('_', ' ')}, {render_ratio(row.ratio)} the main setting's price"
                if row is not None and row.cost_class is not None and row.ratio is not None else "cost unknown")
        view = render_project(project, state_sections=sections, model_cost=cost,
                              show_channel=place.kind is ProjectPlaceKind.PRIMARY, here=place.channel_id,
                              files=self._files(project), spend=await self._spend(user_id, slug),
                              programme_mode=self._packages.keeps_mode(project.template))
        return view + "\n" + self._closed_view(project) if closed_subprojects else view

    @staticmethod
    def _closed_view(project: Project) -> str:
        """Every closed subproject of the project with its outcome, close date and summary, or the line saying none is."""
        listed = render_closed_subprojects(project.subprojects, project.slug)
        return listed.rstrip("\n") if listed else "Closed subprojects: none; no subproject of this project is closed."

    async def _subproject_view(self, user_id: str, project: Project, words: str) -> str:
        """One part of the project, found by its id or by any of its names: its record line and, for an open part, its
        live state file's sections (the item ids a move or a close names are read here); for a closed part its outcome
        and summary."""
        wanted = normalize(words)
        child = next((c for c in project.subprojects if normalize(c.id) == wanted), None) or next(
            (c for c in project.subprojects if wanted in {normalize(n) for n in (c.title, *c.aliases)}), None)
        if child is None:
            ids = ", ".join(f"{c.id} {c.title}" for c in project.subprojects) or "none"
            return f"Tool note: project {project.slug} has no subproject {words!r}; its subprojects: {ids}."
        sections: List[Tuple[str, str]] = []
        opened, moves_in = None, ()
        moves_out = queued_out(project.structure, project.session.structure_logged, child.id)
        if child.is_open:
            state = await self._commands.live_state(user_id, project.slug, child.id)
            opened, moves_in = queued_for(project.structure, project.session.structure_logged, child.id, state)
            try:
                template = self._packages.compose_child(f"{project.slug}-{child.id.lower()}", child.template)
            except TemplateError as e:
                logger.warning("[ProjectManage] state of %s/%s not read by section: %s", project.slug, child.id, e)
            else:
                sections = [(h, section_text(state, h) or "") for h in template.headings()]
        return render_subproject(project, child, sections, subproject_state_path(project.slug, child.id),
                                 opened=opened, moves_in=moves_in, moves_out=moves_out)

    async def _live_state(self, user_id: str, slug: str) -> str:
        """The live `state.md` (the owner's saved Brief is there at once; the generation's snapshot takes it only at the
        fold), read through the `$project` service, which writes it; "" when the file is absent."""
        return await self._commands.live_state(user_id, slug)

    async def _spend(self, user_id: str, slug: str) -> str:
        """What the project cost (`render_project_spend`), as of today in UTC; a line saying it cannot be read now when
        the read fails (logged)."""
        try:
            days = await self._store.get_spend(user_id, slug)
        except Exception:
            logger.error("[ProjectManage] spend of %s for %s not read", slug, user_id[:8], exc_info=True)
            return SPEND_UNREADABLE
        return render_project_spend(summarize_project_spend(days, datetime.now(timezone.utc).date()))

    def _files(self, project: Project) -> str:
        """Where the project's registries and notes live (`render_project_files`), from its composed template; a line
        saying they cannot be named when its type or a module no longer composes."""
        try:
            own, per_module = self._packages.registry_paths(
                project.template, [(m.name, m.composition_params()) for m in project.modules])
            notes = self._packages.type_package(project.template).pack.notes_folder
        except TemplateError as e:
            logger.warning("[ProjectManage] registries of %s not named: %s", project.slug, e)
            return (f"Files: under {project_folder(project.slug)}; its registries cannot be named now ({e}): view "
                    f"that folder to find them.")
        return render_project_files(project, own, per_module, notes)

    async def open_proposal(self, user_id: str, place: ProjectPlace) -> Optional[str]:
        """The place's current proposal the owner has not taken yet, as the specialist reads it (a correction builds on
        it); None when there is none."""
        code = await self._drafts.current_proposal(user_id, place.origin)
        draft = await self._drafts.get_draft(user_id, code) if code is not None else None
        return render_open_proposal(draft) if draft is not None else None

    async def projects_view(self, user_id: str, place: ProjectPlace) -> str:
        """Every project of the owner in the primary chat and on a call (nobody else reads either); the open projects'
        names only in a background run; refused anywhere else."""
        if place.kind is ProjectPlaceKind.BACKGROUND:
            return render_project_names(await self._store.list_projects(user_id))
        if place.kind not in (ProjectPlaceKind.PRIMARY, ProjectPlaceKind.VOICE):
            return ("Tool note: the list of all projects names every project and its channel, so it answers only in "
                    "the owner's main chat." + (f" Here, read project {place.slug} instead."
                                                if place.kind is ProjectPlaceKind.PROJECT else ""))
        projects: List[Project] = await self._store.list_projects(user_id)
        return render_project_list(projects)

    async def open_projects_board(self, user_id: str) -> Optional[str]:
        """The `open_projects` block of Smart's prompt (`render_open_projects`): the owner's open projects, oldest first,
        one board line each; None when none is open. One read of the store; backend errors propagate."""
        return render_open_projects(await self._store.list_projects(user_id))

    async def _match(self, user_id: str, words: str) -> ProjectMatch:
        """The project the owner's words name among all of his (closed ones too): never a guess (`match_projects`)."""
        return match_projects(await self._store.list_projects(user_id), words)

    @staticmethod
    def _ambiguous(place: ProjectPlace, words: str, match: ProjectMatch) -> str:
        """The line for words that name no project exactly but come near some: in the main chat the candidates to ask
        the owner from; in a channel bound to nothing, which others may read, only that he is asked for the name."""
        if place.kind is ProjectPlaceKind.PRIMARY:
            names = "; ".join(model_name(p) for p in match.candidates)
            return (f"no project is named exactly {words!r}; the owner may mean one of these: {names}. Ask him which "
                    "one; never pick one for him")
        return (f"no project is named exactly {words!r}; ask the owner for the project's exact name or title, and do "
                "not guess")

    def _brief_heading(self, project_type: str) -> str:
        try:
            return self._packages.type_package(project_type).pack.brief_heading
        except TemplateError:
            return "Brief"

    # ------------------------------------------------------------------------------------------------ proposals

    async def propose_new_project(self, user_id: str, place: ProjectPlace, *, slug: str, project_type: str,
                                  modules: Sequence[Mapping[str, Any]], brief: str, provider: str, tier: str,
                                  thinking_effort: Optional[str], type_reason: str, modules_reason: str,
                                  model_reason: str, title: Optional[str] = None,
                                  aliases: Sequence[str] = (),
                                  description: Optional[str] = None, mode: Optional[str] = None,
                                  mode_reason: Optional[str] = None,
                                  owner_named_model: bool = False) -> Tuple[ProjectDraftStored, str]:
        """Check and store a new project's proposal (module docstring): the stored draft and the type's Brief
        heading. `title` and `aliases` are what the owner will call it (`domain.project_names`: well formed, and no
        name of another of his projects, closed ones included); `description` the sentence on what it is about (well
        formed, stored stripped). The tool requires both a title and a description; the service does not, since
        `$project` creates a project with neither. `mode` is the mode the project starts in, required for a type with
        modes (`mode_reason` says why it fits); for a type whose programme keeps the mode it is left out of the
        proposal, whatever was passed. A type with a model setting of its own is proposed on it unless the owner named
        another (`owner_named_model`, `_for_type`); the draft then has no `model_reason` when the model changed. `ProjectDraftRejected` with the one-line reason otherwise."""
        if place.kind is ProjectPlaceKind.PROJECT:
            raise ProjectDraftRejected("this channel already holds a project; a new project starts in a new channel "
                                       "or in the owner's main chat")
        reasons = {"type_reason": type_reason, "modules_reason": modules_reason, "model_reason": model_reason}
        if self._packages.keeps_mode(project_type):
            mode = None
        if mode is not None:
            reasons["mode_reason"] = mode_reason or ""
        problem = (new_project_problem(slug, brief, reasons) or self._names_problem(title, aliases)
                   or self._description_problem(description))
        if problem is not None:
            raise ProjectDraftRejected(problem)
        description = clean_description(description) if description is not None else None
        attached = self._modules(modules)
        self._compose(slug, project_type, attached, brief)
        # After the type is known built, so a refusal names the type.
        problem = (self._packages.starting_mode_problem(project_type, mode)
                   or self._unnamed_subject(project_type, brief))
        if problem is not None:
            raise ProjectDraftRejected(problem)
        asked = self._setting(provider, tier, thinking_effort)
        setting = self._for_type(project_type, asked, owner_named_model)
        if (setting.provider, setting.tier) != (asked.provider, asked.tier):
            model_reason = ""       # it argues for the other model; the owner is shown code's words for the type's own
        existing = await self._store.get_project(user_id, slug)
        if existing is not None:
            closed = existing.archived is not None
            hint = (("propose_bind reopens it with this channel as its workroom" if closed else
                     "propose_bind binds it to this channel") + ", or choose another name"
                    if place.kind is ProjectPlaceKind.UNBOUND else "choose another name")
            state = "a closed project" if closed else "a project"
            raise ProjectDraftRejected(f"the owner already has {state} named {slug} (type {existing.template}); "
                                       f"{hint}")
        clash = name_clash(await self._store.list_projects(user_id), slug, title, aliases)
        if clash is not None:
            raise ProjectDraftRejected(f"{clash}; choose names no other project of the owner has")
        await self.check(user_id, {"brief": brief, **reasons, **self._name_texts(title, aliases, description)},
                          ProjectDraftRejected)
        table = await self.cost_table(user_id)
        row = table.row(setting.provider, setting.tier)
        channel = (ProposalChannel(platform=place.platform, channel_id=place.channel_id,
                                   channel_type=place.channel_type)
                   if place.kind is ProjectPlaceKind.UNBOUND else None)
        payload = NewProjectPayload(
            project_type=project_type, modules=attached, brief=brief, execution=setting, channel=channel,
            origin=place.origin, type_reason=type_reason, modules_reason=modules_reason, model_reason=model_reason,
            cost_class=row.cost_class.value if row is not None and row.cost_class is not None else None,
            ratio=row.ratio if row is not None else None, title=title, aliases=list(aliases), description=description,
            mode=mode, mode_reason=mode_reason if mode is not None else None)
        essentials = {"slug": slug, "type": project_type, "modules": [m.model_dump() for m in attached],
                      "brief": brief, "execution": setting.model_dump(mode="json"), "channel": channel is not None,
                      "mode": mode,
                      **({"title": title, "aliases": list(aliases)} if title is not None or aliases else {}),
                      **({"description": description} if description is not None else {})}
        draft = ProjectDraft(user_id=user_id, slug=slug, kind=ProjectDraftKind.CREATE, origin=DraftOrigin.MODEL,
                             reason=type_reason, generation=0, payload=payload, title=title)
        stored = await self._store_proposal(draft, place, essentials)
        return stored, self._brief_heading(project_type)

    async def propose_bind(self, user_id: str, place: ProjectPlace, *, slug: str, reason: str) -> ProjectDraftStored:
        """Check and store the proposal to bind this channel to the owner's project `slug` (module docstring);
        `ProjectDraftRejected` with the one-line reason otherwise."""
        if place.kind is not ProjectPlaceKind.UNBOUND:
            raise ProjectDraftRejected("only a channel bound to nothing can be bound to a project; this one cannot")
        if not reason.strip() or len(reason) > REASON_MAX_CHARS:
            raise ProjectDraftRejected(f"reason must say something, in at most {REASON_MAX_CHARS} characters")
        match = await self._match(user_id, slug)
        if match.project is None:
            raise ProjectDraftRejected(self._ambiguous(place, slug, match) if match.candidates else
                                       f"the owner has no project named {slug}; propose_new_project makes a new one")
        project = match.project
        slug = project.slug
        await self.check(user_id, {"reason": reason}, ProjectDraftRejected)
        channel = ProposalChannel(platform=place.platform, channel_id=place.channel_id, channel_type=place.channel_type)
        reopens = project.archived is not None
        draft = ProjectDraft(user_id=user_id, slug=slug, kind=ProjectDraftKind.BIND, origin=DraftOrigin.MODEL,
                             reason=reason, generation=0, title=project.title,
                             payload=BindPayload(channel=channel, origin=place.origin, reopens=reopens,
                                                 programme=self._packages.is_coaching(project.template)))
        return await self._store_proposal(draft, place, {"slug": slug, **({"reopens": True} if reopens else {})})

    async def propose_module_attach(self, user_id: str, place: ProjectPlace, *, module: Mapping[str, Any],
                                    reason: str) -> ProjectDraftStored:
        """Check and store the proposal to attach `module` (`{name, params}`) to the project of this channel."""
        project = await self.here(user_id, place, reason)
        [attached] = self._modules([module])
        if attached in project.modules:
            raise ProjectDraftRejected(f"the project already has {render_module(attached)}; nothing to attach")
        try:
            template = self._packages.compose(project.slug, project.template,
                                              [(m.name, m.composition_params()) for m in [*project.modules, attached]])
            module_skeleton_files(self._packages.module_package(attached.name), attached.params, template)
        except TemplateError as e:
            raise ProjectDraftRejected(str(e)) from None
        await self.check(user_id, {"reason": reason}, ProjectDraftRejected)
        payload = ModulePayload(module=attached, expected=list(project.modules), channel_id=place.channel_id,
                                origin=place.origin)
        return await self.store_change(project, ProjectDraftKind.ATTACH, reason, payload, place,
                                        {"module": attached.model_dump()})

    async def propose_module_detach(self, user_id: str, place: ProjectPlace, *, module: str,
                                    reason: str) -> ProjectDraftStored:
        """Check and store the proposal to remove `module` (as `get_project` names it) from the project of this
        channel, with what stays and what goes."""
        project = await self.here(user_id, place, reason)
        found = next((m for m in project.modules if render_module(m) == module), None)
        if found is None:
            names = ", ".join(render_module(m) for m in project.modules) or "none"
            raise ProjectDraftRejected(f"the project has no module {module!r}; its modules: {names}")
        remaining = list(project.modules)
        remaining.remove(found)
        try:
            before = self._packages.compose(project.slug, project.template,
                                            [(m.name, m.composition_params()) for m in project.modules])
            after = self._packages.compose(project.slug, project.template,
                                           [(m.name, m.composition_params()) for m in remaining])
            files = sorted(module_skeleton_files(self._packages.module_package(found.name), found.params, before))
        except TemplateError as e:
            raise ProjectDraftRejected(str(e)) from None
        sections = [h for h in before.headings() if h not in after.headings()]
        await self.check(user_id, {"reason": reason}, ProjectDraftRejected)
        payload = ModulePayload(module=found, expected=list(project.modules), channel_id=place.channel_id,
                                origin=place.origin, files=files, sections=sections)
        return await self.store_change(project, ProjectDraftKind.DETACH, reason, payload, place,
                                        {"module": found.model_dump()})

    async def propose_model(self, user_id: str, place: ProjectPlace, *, provider: str, tier: str,
                            thinking_effort: Optional[str], reason: str, trade_off: str,
                            offer_fresh_start: bool) -> ProjectDraftStored:
        """Check and store the proposal to run the project of this channel on another model."""
        project = await self.here(user_id, place, reason, check_fold=False)
        problem = _text_problem("trade_off", trade_off)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        setting = self._setting(provider, tier, thinking_effort)
        if setting == project.execution:
            raise ProjectDraftRejected("the project already runs on this model")
        await self.check(user_id, {"reason": reason, "trade_off": trade_off}, ProjectDraftRejected)
        row = (await self.cost_table(user_id)).row(setting.provider, setting.tier)
        payload = ModelPayload(
            execution=setting, previous=project.execution, channel_id=place.channel_id, origin=place.origin,
            trade_off=trade_off, fresh_offered=offer_fresh_start,
            cost_class=row.cost_class.value if row is not None and row.cost_class is not None else None,
            ratio=row.ratio if row is not None else None)
        return await self.store_change(project, ProjectDraftKind.MODEL, reason, payload, place,
                                        {"execution": setting.model_dump(mode="json"), "fresh": offer_fresh_start})

    async def propose_unbind(self, user_id: str, place: ProjectPlace, *, reason: str) -> ProjectDraftStored:
        """Check and store the proposal to make the project's channel an ordinary chat again."""
        project = await self.here(user_id, place, reason, check_fold=False)
        await self.check(user_id, {"reason": reason}, ProjectDraftRejected)
        payload = UnbindPayload(channel_id=place.channel_id, origin=place.origin)
        return await self.store_change(project, ProjectDraftKind.UNBIND, reason, payload, place, {})

    async def propose_close(self, user_id: str, place: ProjectPlace, *, outcome: str, reason: str,
                            slug: Optional[str] = None,
                            subproject_closes: Sequence[Mapping[str, Any]] = ()) -> ProjectDraftStored:
        """Check and store the proposal to close a project with `outcome`: the project of this channel, or in the
        owner's main chat the project named `slug`. While the project has open subprojects the proposal closes them
        all (one press, owner decision 6): `subproject_closes` holds one entry per open subproject (`subproject`,
        `outcome` of that part's type, `done`, `result`, `ending`), and a close that leaves one out is refused naming
        the ones missing."""
        if place.kind is ProjectPlaceKind.UNBOUND:
            raise ProjectDraftRejected("a project is closed in its own channel or in the owner's main chat, never in a "
                                       "channel bound to nothing")
        if place.kind is ProjectPlaceKind.PROJECT:
            project = await self.here(user_id, place, reason, check_fold=False)
            if slug and normalize(slug) not in names_of(project):
                raise ProjectDraftRejected(f"in the channel of project {place.slug} only that project is closed; "
                                           f"close {slug} in its own channel or in the main chat")
        else:
            project = await self._named(user_id, place, slug, reason, "close")
            if project.archived is not None:
                raise ProjectDraftRejected(f"project {project.slug} is closed already, as {project.archived.outcome}")
        allowed = self._close_statuses(project.template)
        if not allowed:
            raise ProjectDraftRejected(f"a project of type {project.template} cannot be closed")
        if outcome not in allowed:
            raise ProjectDraftRejected(f"outcome {outcome!r} does not close a {project.template}; one of "
                                       f"{list(allowed)}, as the owner's words say")
        closes = close_specs(project, subproject_closes, frozenset(), self._close_statuses)
        missing = missing_closes(project, closes)
        if missing:
            raise ProjectDraftRejected(
                f"project {project.slug} has open subprojects, and closing it closes them with it, each with its own "
                f"summary: subproject_closes lacks {', '.join(missing)}. Read each with get_project (its `subproject` "
                "argument) and give its outcome, done, result and ending")
        texts = {"reason": reason, **{f"subproject_closes[{i}].{k}": v for i, c in enumerate(closes)
                                      for k, v in (("done", c.summary.done), ("result", c.summary.result),
                                                   ("ending", c.summary.ending))}}
        await self.check(user_id, texts, ProjectDraftRejected)
        channel_id = place.channel_id if place.kind is ProjectPlaceKind.PROJECT else None
        payload = ArchivePayload(outcome=outcome, channel_id=channel_id, origin=place.origin, subproject_closes=closes,
                                 children_digest=children_digest(project) if closes else None)
        return await self.store_change(project, ProjectDraftKind.ARCHIVE, reason, payload, place,
                                       {"slug": project.slug, "outcome": outcome,
                                        **({"subproject_closes": [c.model_dump(mode="json") for c in closes]}
                                           if closes else {})})

    async def propose_rename(self, user_id: str, place: ProjectPlace, *, title: str, aliases: Optional[Sequence[str]],
                             reason: str, slug: Optional[str] = None,
                             description: Optional[str] = None,
                             subproject: Optional[str] = None) -> ProjectDraftStored:
        """Check and store the proposal to give a project a new `title`, `aliases` (None: its aliases stay) and
        `description` (None: its description stays): the project of this channel, or in the owner's main chat the
        project his words `slug` name. Never in a channel bound to nothing; a closed project keeps its names and its
        description. The slug, the files and the channel never change. The same proposal made again in the same place
        and generation is refused (`store_change`), so a description passed over is not pressed on the owner. With
        `subproject` (an id) the names are a part's, and `description` its purpose (one line, at most the cap): only
        in the project's own channel, never against a name of another project, of the project or of another part."""
        if subproject:
            return await self._propose_child_rename(user_id, place, subproject, title, aliases, description, reason)
        if place.kind is ProjectPlaceKind.UNBOUND:
            raise ProjectDraftRejected("a project is renamed in its own channel or in the owner's main chat, never in "
                                       "a channel bound to nothing")
        if place.kind is ProjectPlaceKind.PROJECT:
            project = await self.here(user_id, place, reason, check_fold=False)
            if slug and normalize(slug) not in names_of(project):
                raise ProjectDraftRejected(f"in the channel of project {place.slug} only that project is renamed; "
                                           f"rename {slug} in its own channel or in the main chat")
        else:
            project = await self._named(user_id, place, slug, reason, "rename")
            if project.archived is not None:
                raise ProjectDraftRejected(f"project {project.slug} is closed; its names stay as they are")
        wanted = list(aliases) if aliases is not None else list(project.aliases)
        problem = self._names_problem(title, wanted) or self._description_problem(description)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        described = clean_description(description) if description is not None else project.description
        if (title, wanted, described) == (project.title, list(project.aliases), project.description):
            raise ProjectDraftRejected("the project already has exactly these names and this description; nothing "
                                       "to change")
        clash = name_clash(await self._store.list_projects(user_id), project.slug, title, wanted)
        if clash is not None:
            raise ProjectDraftRejected(f"{clash}; choose names no other project of the owner has")
        await self.check(user_id, {"reason": reason, **self._name_texts(title, wanted, described)},
                          ProjectDraftRejected)
        payload = RenamePayload(title=title, aliases=wanted, description=described, previous_title=project.title,
                                previous_aliases=list(project.aliases), previous_description=project.description,
                                channel_id=place.channel_id if place.kind is ProjectPlaceKind.PROJECT else None,
                                origin=place.origin)
        return await self.store_change(project, ProjectDraftKind.RENAME, reason, payload, place,
                                        {"slug": project.slug, "title": title, "aliases": wanted,
                                         **({"description": described} if described is not None else {})})

    async def _open_child(self, project: Project, words: str) -> Subproject:
        """The open subproject `words` name by its id; ProjectDraftRejected for any other."""
        child = project.subproject(words.strip().upper())
        if child is None or not child.is_open:
            open_ids = ", ".join(f"{c.id} {c.title}" for c in project.open_subprojects) or "none"
            raise ProjectDraftRejected(f"project {project.slug} has no open subproject {words!r}; its open ones: "
                                       f"{open_ids}")
        return child

    async def _propose_child_rename(self, user_id: str, place: ProjectPlace, words: str, title: str,
                                    aliases: Optional[Sequence[str]], description: Optional[str],
                                    reason: str) -> ProjectDraftStored:
        project = await self.here(user_id, place, reason, check_fold=False)
        child = await self._open_child(project, words)
        wanted = list(aliases) if aliases is not None else list(child.aliases)
        purpose = description if description is not None else child.description
        problem = self._names_problem(title, wanted) or purpose_problem(purpose)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        if (title, wanted, purpose) == (child.title, list(child.aliases), child.description):
            raise ProjectDraftRejected(f"{child.id} already has exactly these names and this purpose; nothing to "
                                       "change")
        others = [p for p in await self._store.list_projects(user_id) if p.slug != project.slug]
        clash = child_name_clash(project, child.id, title, wanted) or name_clash(others, "", title, wanted)
        if clash is not None:
            raise ProjectDraftRejected(f"{clash}; choose names nothing else of the owner's has")
        await self.check(user_id, {"reason": reason, **self._name_texts(title, wanted, purpose)}, ProjectDraftRejected)
        payload = RenamePayload(title=title, aliases=wanted, description=purpose, previous_title=child.title,
                                previous_aliases=list(child.aliases), previous_description=child.description,
                                channel_id=place.channel_id, origin=place.origin, subproject=child.id)
        return await self.store_change(project, ProjectDraftKind.RENAME, reason, payload, place,
                                       {"slug": project.slug, "subproject": child.id, "title": title,
                                        "aliases": wanted, "description": purpose})

    async def propose_mode(self, user_id: str, place: ProjectPlace, *, mode: str, reason: str,
                           subproject: Optional[str] = None) -> ProjectDraftStored:
        """Check and store the proposal to run the project of this channel in `mode` (module docstring). Only in the
        project's own channel; a mode change touches no file, so a running fold does not block it. `mode` must be a
        mode of the project's type and not the one it already runs in, and the type's programme must not keep the
        mode (`ProjectPackages.mode_refusal`, checked again at the save); `ProjectDraftRejected` with the one-line
        reason otherwise. With `subproject` (an id) the mode is that open part's own, one of its type's modes and not the
        one it runs in."""
        project = await self.here(user_id, place, reason, check_fold=False)
        if subproject:
            child = await self._open_child(project, subproject)
            problem = mode_problem(child.template, mode)
            if problem is not None:
                raise ProjectDraftRejected(problem)
            if mode == child.mode:
                raise ProjectDraftRejected(f"{child.id} already runs in mode {mode}; nothing to change")
            await self.check(user_id, {"reason": reason}, ProjectDraftRejected)
            payload = ModePayload(mode=mode, previous=child.mode, channel_id=place.channel_id, origin=place.origin,
                                  subproject=child.id)
            return await self.store_change(project, ProjectDraftKind.MODE, reason, payload, place,
                                           {"slug": project.slug, "mode": mode, "subproject": child.id})
        problem = mode_problem(project.template, mode) or self._packages.mode_refusal(project.template)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        if mode == project.mode:
            raise ProjectDraftRejected(f"the project already runs in mode {mode}; nothing to change")
        await self.check(user_id, {"reason": reason}, ProjectDraftRejected)
        payload = ModePayload(mode=mode, previous=project.mode, channel_id=place.channel_id, origin=place.origin)
        return await self.store_change(project, ProjectDraftKind.MODE, reason, payload, place,
                                        {"slug": project.slug, "mode": mode})

    async def _named(self, user_id: str, place: ProjectPlace, words: Optional[str], reason: str,
                     verb: str) -> Project:
        """The project the owner's words name in his main chat, for a close or a rename; `ProjectDraftRejected` for a
        reason that says nothing, no words, or words that name no project exactly."""
        problem = _text_problem("reason", reason)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        if not words:
            raise ProjectDraftRejected(f"name the project to {verb}")
        match = await self._match(user_id, words)
        if match.project is None:
            raise ProjectDraftRejected(self._ambiguous(place, words, match) if match.candidates
                                       else f"the owner has no project named {words}")
        if match.subproject is not None:
            child = match.project.subproject(match.subproject)
            raise ProjectDraftRejected(
                f"{match.subproject} {child.title if child else ''} is a subproject of {model_name(match.project)}: "
                f"change it in that project's channel (closing the whole project here closes its subprojects with "
                "it, each with its own summary)")
        return match.project

    @staticmethod
    def _names_problem(title: Optional[str], aliases: Sequence[str]) -> Optional[str]:
        """The shape refusal of a title and aliases (`domain.project_names`), or None."""
        return (title_problem(title) if title is not None else None) or aliases_problem(aliases)

    @staticmethod
    def _description_problem(description: Optional[str]) -> Optional[str]:
        """The shape refusal of a description (`domain.project_names`), or None (none given: nothing to check)."""
        return description_problem(description) if description is not None else None

    @staticmethod
    def _name_texts(title: Optional[str], aliases: Sequence[str],
                    description: Optional[str] = None) -> Dict[str, str]:
        """The names and the description as texts for the security check, each under its own name."""
        return {**({"title": title} if title is not None else {}),
                **{f"aliases[{i}]": alias for i, alias in enumerate(aliases)},
                **({"description": description} if description is not None else {})}

    def _close_statuses(self, project_type: str) -> Tuple[str, ...]:
        try:
            return self._packages.type_package(project_type).pack.close_statuses
        except TemplateError:
            return ()

    async def here(self, user_id: str, place: ProjectPlace, reason: str, *, check_fold: bool = True) -> Project:
        """The project of this channel for a change of it; `ProjectDraftRejected` anywhere else, for a reason that says
        nothing, and (for a module change) while a fold's output is stored."""
        if place.kind is not ProjectPlaceKind.PROJECT or not place.slug:
            raise ProjectDraftRejected("a change of a project is proposed only in that project's own channel")
        problem = _text_problem("reason", reason)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        project = await self._store.get_project(user_id, place.slug)
        if project is None:
            raise ProjectDraftRejected(f"project {place.slug} is not found")
        if project.archived is not None:
            raise ProjectDraftRejected(f"project {place.slug} is closed; nothing of it is changed here")
        if check_fold and project.pending_fold_id is not None:
            raise ProjectDraftRejected("the project's session is being folded right now; nothing was stored: tell the "
                                       "owner to ask again in a few minutes")
        return project

    async def store_change(self, project: Project, kind: ProjectDraftKind, reason: str, payload: Any,
                            place: ProjectPlace, essentials: Mapping[str, Any]) -> ProjectDraftStored:
        draft = ProjectDraft(user_id=project.user_id, slug=project.slug, kind=kind, origin=DraftOrigin.MODEL,
                             reason=reason, generation=project.session.generation, payload=payload,
                             title=project.title)
        return await self._store_proposal(draft, place, {**essentials, "generation": project.session.generation})

    async def _store_proposal(self, draft: ProjectDraft, place: ProjectPlace,
                              essentials: Mapping[str, Any]) -> ProjectDraftStored:
        key = proposal_key(draft.kind.value, place.origin, essentials)
        if not await self._drafts.claim_proposal(draft.user_id, key):
            raise ProjectDraftRejected(
                "this exact proposal was already made here and the owner did not take it, which is his answer; do "
                "not repeat it. Propose again only what the owner asks to change")
        code = await self._drafts.store_draft(draft, self._code_source)
        if code is None:
            logger.error("[ProjectManage] no free draft code for %s", draft.user_id[:8])
            raise RuntimeError("could not allocate a draft code")
        await self._drafts.set_current_proposal(draft.user_id, place.origin, code)
        logger.info("[ProjectManage] proposed %s of %s for %s", draft.kind.value, draft.slug, draft.user_id[:8])
        return ProjectDraftStored(code=code, draft=draft)

    # ------------------------------------------------------------------------------------------------ the inbox

    async def send_to_inbox(self, user_id: str, account_id: str, place: ProjectPlace, sender: InboxSender, *,
                            project: str, text: str, file_ref: Optional[str], quoted: str) -> str:
        """Hand one item to the inbox of the project `project` names (module docstring) and return the result the
        specialist reads. `InboxSendRefused` with the one-line reason when nothing is stored; a store error
        propagates (the item is not sent, never half stored)."""
        inbox = self._inbox_port()
        if place.kind is ProjectPlaceKind.UNBOUND:
            raise InboxSendRefused("nothing is sent to a project's inbox from a channel bound to nothing")
        body = text.strip()
        if not body:
            raise InboxSendRefused("the text is empty: write the item itself, readable without this conversation")
        if len(body) > TEXT_MAX_CHARS:
            raise InboxSendRefused(f"the text is {len(body)} characters, over the cap of {TEXT_MAX_CHARS}: shorten it")
        ref = (file_ref or "").strip() or None
        problem = file_ref_problem(ref) if ref is not None else None
        if problem is not None:
            raise InboxSendRefused(problem)
        target, part = await self._inbox_target(user_id, place, project)
        if target.archived is not None:
            raise InboxSendRefused(f"project {model_name(target)} was closed on "
                                   f"{target.archived.archived_at.date().isoformat()} as {target.archived.outcome}; "
                                   "a closed project takes nothing")
        if sender.room == target.slug:
            raise InboxSendRefused(f"this run is project {target.slug}'s own work, which is never sent to its own "
                                   "inbox: say it in this run's answer")
        marked = provenance(sender, quoted)
        item_id = inbox_item_id(sender.turn_id, target.slug, marked.quote, body)
        copy = self._workspace_copy(ref, sender, target.slug, item_id)
        waiting = await inbox.list_open(user_id, target.slug)
        stored = next((i for i in waiting if i.item_id == item_id), None)
        repeated = stored is not None
        if stored is None:
            if len(waiting) >= MAX_OPEN_ITEMS:
                raise InboxSendRefused(f"project {target.slug} already has {len(waiting)} items waiting and the owner "
                                       "has not been there since; tell him rather than add more")
            if copy is not None:
                await self._keep_copy(user_id, copy[0], copy[1], item_id)
            item = InboxItem(
                item_id=item_id, user_id=user_id, account_id=account_id, addressee=InboxAddressee(ref=target.slug, subproject=part),
                source=InboxSource(kind=sender.kind, ref=sender.ref, turn_id=sender.turn_id), whose=marked.whose,
                quoted_owner_words=marked.quote, text=body,
                file_ref=f"{WORKSPACE_REF_PREFIX}{copy[1]}" if copy is not None else ref,
                created_at=datetime.now(timezone.utc))
            stored = await inbox.put(item)
            repeated = stored != item
            if stored.state is not InboxState.NEW:
                # Sent earlier in this turn and no longer waiting (withdrawn, shown, or dropped at a close).
                logger.info("[ProjectManage] inbox item %s to %s for %s not sent again: %s", stored.label,
                            target.slug, user_id[:8], stored.state.value)
                return render_inbox_not_resent(stored, target)
            if not repeated:
                waiting = [*waiting, stored]
        this_run = [i for i in in_order(waiting) if i.source.turn_id == sender.turn_id]
        logger.info("[ProjectManage] inbox item %s to %s for %s: source=%s whose=%s repeated=%s", stored.label,
                    target.slug, user_id[:8], stored.source.kind.value, stored.whose.value, repeated)
        return render_inbox_sent(stored, target, marked.why, this_run, repeated=repeated,
                                 copied=stored.file_ref if copy is not None else None)

    async def withdraw_inbox_item(self, user_id: str, place: ProjectPlace, *, project: str, item: str) -> str:
        """Drop the item labelled `item`, still waiting in the inbox of the project `project` names, on the owner's
        request (the primary chat, a project's channel or a call); `InboxSendRefused` when there is none."""
        inbox = self._inbox_port()
        if place.kind not in (ProjectPlaceKind.PRIMARY, ProjectPlaceKind.PROJECT, ProjectPlaceKind.VOICE):
            raise InboxSendRefused("an item is withdrawn only on the owner's own request, in a chat or on a call")
        label = item.strip()
        if not label:
            raise InboxSendRefused("name the item by the label its send gave")
        target, _ = await self._inbox_target(user_id, place, project)
        found = next((i for i in await inbox.list_open(user_id, target.slug) if label in (i.label, i.item_id)), None)
        if found is None or not await inbox.drop(user_id, target.slug, found.item_id, InboxDropReason.OWNER,
                                                 datetime.now(timezone.utc)):
            raise InboxSendRefused(f"no item {label!r} waits in the inbox of project {target.slug}: it was never sent "
                                   f"there, was withdrawn already, the project has shown it to the owner, or {label!r} "
                                   "is not an item's label")
        logger.info("[ProjectManage] inbox item %s of %s withdrawn for %s", found.label, target.slug, user_id[:8])
        return render_inbox_withdrawn(found.label, target)

    def _inbox_port(self) -> ProjectInboxPort:
        if self._inbox is None:
            raise InboxSendRefused("the projects' inbox is not available in this deployment")
        return self._inbox.port

    @staticmethod
    def _workspace_copy(ref: Optional[str], sender: InboxSender, target: str, item_id: str) -> Optional[Tuple[str, str]]:
        """(source path, copy path) when the item's file is a workspace file outside the target project's folder, which
        code copies into it (module docstring); None for any other file. The sender must be able to read the source:
        the path gate for the sender's run (`sender.room`) refuses a project's run naming a file outside its folder."""
        if ref is None or classify_ref(ref) is not FileRefKind.WORKSPACE:
            return None
        try:
            source = parse_workspace_path(ref, room=sender.room)
        except WorkspaceRefused as e:
            raise InboxSendRefused(f"file_ref: {e}") from None
        if in_run_folder(source, target):
            return None
        return source, inbox_copy_path(source, target, item_id)

    async def _keep_copy(self, user_id: str, source: str, copy: str, item_id: str) -> None:
        """Copy the item's workspace file into the target's folder, right before the item is stored, so a refused send
        leaves no copy. A repeat of the same send finds its own copy and reuses it."""
        if self._inbox is None:
            raise RuntimeError("the inbox copy runs only where a project's inbox is wired")
        try:
            done = await self._inbox.keep_copy(user_id, source, copy, f"{INBOX_HANDOVER_ORIGIN}:{item_id}")
        except FileNotFoundError:
            raise InboxSendRefused(f"file_ref: workspace:{source} does not exist; nothing was sent") from None
        except WorkspaceRefused as e:
            raise InboxSendRefused(f"file_ref: workspace:{source} could not be copied into the project's folder: "
                                   f"{e}") from None
        if done is BackgroundWrite.TAKEN:
            raise InboxSendRefused(f"file_ref: another file already holds {copy}, where the copy would go; nothing "
                                   "was sent")

    async def _inbox_target(self, user_id: str, place: ProjectPlace,
                            words: str) -> Tuple[Project, Optional[str]]:
        """The project the words name exactly, and the part when they name one of its subprojects (an item sent to a
        part lands in the project's inbox, labelled with the part); the near ones are offered to ask from only where
        nobody else reads (the primary chat, a call), never in another project's channel or a background run."""
        if not words.strip():
            raise InboxSendRefused("name the project")
        match = await self._match(user_id, words)
        if match.project is not None:
            return match.project, match.subproject
        if match.candidates and place.kind in (ProjectPlaceKind.PRIMARY, ProjectPlaceKind.VOICE):
            names = "; ".join(model_name(p) for p in match.candidates)
            raise InboxSendRefused(f"no project is named exactly {words!r}; the owner may mean one of these: {names}. "
                                   "Ask him which one; never pick one for him")
        hint = {ProjectPlaceKind.PROJECT: "; ask the owner for the project's exact name, and do not guess",
                ProjectPlaceKind.BACKGROUND: ("; pass one name from its line in list_projects: the title, the id in "
                                              "brackets, or one alias, never the whole line")}
        raise InboxSendRefused(f"the owner has no project named exactly {words!r}{hint.get(place.kind, '')}")

    # ------------------------------------------------------------------------------------------------ the save

    async def apply(self, draft: ProjectDraft, code: str, option: Optional[str] = None) -> ProjectReply:
        """Write a proposal's draft (module docstring); `option` `fresh` also starts a switched project fresh. The
        command's reply when done, `ProjectDraftRefused` otherwise. Backend errors propagate."""
        payload = draft.payload
        if not isinstance(payload, (NewProjectPayload, BindPayload, ModulePayload, ModelPayload, UnbindPayload,
                                    ArchivePayload, RenamePayload, ModePayload)):
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft)
        if await self._drafts.current_proposal(draft.user_id, payload.origin) != code:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft)
        if isinstance(payload, RenamePayload):
            return await self._rename(draft, payload, code)
        if isinstance(payload, ModePayload):
            return await self._set_mode(draft, payload, code)
        if isinstance(payload, (ModulePayload, ModelPayload, UnbindPayload, ArchivePayload)):
            return await self._apply_change(draft, payload, option, code)
        if isinstance(payload, BindPayload):
            await self.check(draft.user_id, {"reason": draft.reason}, None, draft)
            ch = payload.channel
            applied = await self._commands.bind_here(draft.user_id, ch.platform, ch.channel_id, ch.channel_type,
                                                     draft.slug, reopen=payload.reopens)
            return self._done(applied, draft)
        reasons = {"type_reason": payload.type_reason, "modules_reason": payload.modules_reason,
                   **({"model_reason": payload.model_reason} if payload.model_reason else {})}   # "": the type's own
        if payload.mode is not None:
            reasons["mode_reason"] = payload.mode_reason or ""
        problem = (self._packages.starting_mode_problem(payload.project_type, payload.mode)   # none: before modes
                   or new_project_problem(draft.slug, payload.brief, reasons)
                   or self._execution_problem(payload.execution)
                   or self._names_problem(payload.title, payload.aliases)
                   or self._description_problem(payload.description)
                   or self._new_names_clash(await self._store.list_projects(draft.user_id), draft.slug, payload))
        if problem is not None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
        await self.check(draft.user_id, {"brief": payload.brief, **reasons,
                                          **self._name_texts(payload.title, payload.aliases, payload.description)},
                          None, draft)
        new = NewProject(project_type=payload.project_type, modules=tuple(payload.modules), brief=payload.brief,
                         execution=payload.execution, title=payload.title, aliases=tuple(payload.aliases),
                         description=payload.description, mode=payload.mode, proposal=code)
        if payload.channel is None:
            return self._done(await self._commands.create_unbound(draft.user_id, draft.slug, new), draft)
        ch = payload.channel
        return self._done(await self._commands.create_here(draft.user_id, ch.platform, ch.channel_id,
                                                           ch.channel_type, draft.slug, new), draft)

    @staticmethod
    def _new_names_clash(projects: Sequence[Project], slug: str, payload: NewProjectPayload) -> Optional[str]:
        """A clash of a new project's title or aliases with another project's names at the save; the project of the
        same slug, if one appeared meanwhile, is left to the create's own refusal."""
        if payload.title is None and not payload.aliases:
            return None
        return name_clash([p for p in projects if p.slug != slug], slug, payload.title, payload.aliases)

    async def _structure_refusal(self, draft: ProjectDraft, outcome: StructureOutcome, *, going_on: Sequence[
            StructureOutcome] = (StructureOutcome.APPLIED, StructureOutcome.ALREADY)) -> None:
        """Raise the refusal a structure write's `outcome` is, unless it is one of `going_on`."""
        if outcome in going_on:
            return
        reason = {StructureOutcome.ARCHIVED: "the project was closed, and a closed project keeps its parts",
                  StructureOutcome.CHANGED: "the project's subprojects or a mode changed since the proposal",
                  StructureOutcome.REFUSED: "the record's rules refuse the change as proposed"}
        if outcome is StructureOutcome.NO_PROJECT:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=draft.slug))
        raise ProjectDraftRefused(SaveRefusal.STALE, draft, ProjectReply.of(
            UIMessage.PROJECT_PROPOSAL_CHANGED, reason=reason.get(outcome, "the project changed")))

    async def _close_children(self, draft: ProjectDraft, payload: ArchivePayload, code: str) -> None:
        """The first step of a project's close that has open subprojects: close each with its summary in one write of
        the record (a repeated press finds the events of this proposal and goes on); the project's own close follows."""
        user_id, slug = draft.user_id, draft.slug
        project = await self._store.get_project(user_id, slug)
        if project is None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug))
        if project.pending_fold_id is not None and not any(e.proposal == code for e in project.structure):
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_CHANGE_FOLD_PENDING, slug=slug))
        texts = {f"subproject_closes[{i}].{k}": v for i, c in enumerate(payload.subproject_closes)
                 for k, v in (("done", c.summary.done), ("result", c.summary.result), ("ending", c.summary.ending))}
        await self.check(user_id, texts, None, draft)
        now = datetime.now(timezone.utc)
        closes = {c.id: SubprojectClose(outcome=c.outcome, summary=c.summary, closed_at=now,
                                        generation=project.session.generation, proposal=code)
                  for c in payload.subproject_closes}
        events = tuple(StructureEvent(kind=StructureEventKind.CLOSED, subproject=c.id, at=now, proposal=code,
                                      value=c.outcome) for c in payload.subproject_closes)
        outcome = await self._store.change_structure(user_id, slug, StructureChange(
            closes=closes, modes={}, names={}, events=events, proposal=code, expected_digest=payload.children_digest))
        # An archived project means a press that finished its close and crashed before the draft was deleted.
        await self._structure_refusal(draft, outcome, going_on=(StructureOutcome.APPLIED, StructureOutcome.ALREADY,
                                                                 StructureOutcome.ARCHIVED))

    async def _rename_child(self, draft: ProjectDraft, payload: RenamePayload, code: str) -> ProjectReply:
        """The save of a subproject's rename: its names and purpose are checked again (shape, the security check, no
        other name of the family or of another project) and must still be the ones the proposal read; then one write of
        the record sets them under the digest of the children list just read."""
        user_id, slug = draft.user_id, draft.slug
        project = await self._store.get_project(user_id, slug)
        if project is None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug))
        child = project.subproject(payload.subproject or "")
        stored = any(e.proposal == code for e in project.structure)
        if not stored and (child is None or not child.is_open or (
                child.title, list(child.aliases), child.description) != (
                payload.previous_title, payload.previous_aliases, payload.previous_description)):
            raise ProjectDraftRefused(SaveRefusal.STALE, draft, ProjectReply.of(
                UIMessage.PROJECT_PROPOSAL_CHANGED, reason="the subproject's names changed since the proposal"))
        if child is None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft, ProjectReply.of(
                UIMessage.PROJECT_PROPOSAL_CHANGED, reason="the subproject is gone"))
        others = [p for p in await self._store.list_projects(user_id) if p.slug != slug]
        problem = (self._names_problem(payload.title, payload.aliases) or purpose_problem(payload.description or "")
                   or (None if stored else child_name_clash(project, child.id, payload.title, payload.aliases)
                       or name_clash(others, "", payload.title, payload.aliases)))
        if problem is not None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
        await self.check(user_id, {"reason": draft.reason,
                                   **self._name_texts(payload.title, payload.aliases, payload.description)},
                         None, draft)
        event = StructureEvent(kind=StructureEventKind.RENAMED, subproject=child.id, at=datetime.now(timezone.utc),
                               proposal=code, value=payload.title, previous=payload.previous_title)
        outcome = await self._store.change_structure(user_id, slug, StructureChange(
            closes={}, modes={}, names={child.id: (payload.title, tuple(payload.aliases), payload.description or "")},
            events=(event,), proposal=code, expected_digest=children_digest(project)))
        await self._structure_refusal(draft, outcome)
        logger.info("[ProjectManage] subproject %s of %s renamed for %s", child.id, slug, user_id[:8])
        reply = ProjectReply.of(UIMessage.PROJECT_SUBPROJECT_RENAMED, subproject=child.id,
                                project=display_name(slug, project.title), title=payload.title,
                                aliases=", ".join(payload.aliases) if payload.aliases
                                else UIMessage.PROJECT_NEW_MODULES_NONE)
        if payload.description and payload.description != payload.previous_description:
            reply = reply.then(UIMessage.PROJECT_DESCRIPTION_LINE, description=payload.description)
        return reply

    async def _rename(self, draft: ProjectDraft, payload: RenamePayload, code: str = "") -> ProjectReply:
        """The save of a rename: the names and the description are checked again (shape, the security check, no other
        project's name), then set over the ones the proposal read (`ProjectStorePort.set_names`); a subproject's rename
        goes through `_rename_child`."""
        if payload.subproject:
            return await self._rename_child(draft, payload, code)
        user_id, slug = draft.user_id, draft.slug
        problem = (self._names_problem(payload.title, payload.aliases)
                   or self._description_problem(payload.description)
                   or name_clash(await self._store.list_projects(user_id), slug, payload.title, payload.aliases))
        if problem is not None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
        await self.check(user_id, {"reason": draft.reason,
                                    **self._name_texts(payload.title, payload.aliases, payload.description)},
                          None, draft)
        outcome = await self._store.set_names(user_id, slug, payload.title, payload.aliases,
                                              expected_title=payload.previous_title,
                                              expected_aliases=payload.previous_aliases,
                                              description=payload.description,
                                              expected_description=payload.previous_description)
        refusals = {
            NamesChange.NO_PROJECT: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug),
            NamesChange.ARCHIVED: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED,
                                                  reason="the project was closed, and a closed project keeps its names"),
            NamesChange.CHANGED: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED,
                                                 reason="the project's names changed since the proposal"),
        }
        if outcome in refusals:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft, refusals[outcome])
        logger.info("[ProjectManage] project %s of %s renamed", slug, user_id[:8])
        reply = ProjectReply.of(UIMessage.PROJECT_RENAMED, slug=slug, title=payload.title,
                                aliases=", ".join(payload.aliases) if payload.aliases
                                else UIMessage.PROJECT_NEW_MODULES_NONE)
        if payload.description is not None and payload.description != payload.previous_description:
            reply = reply.then(UIMessage.PROJECT_DESCRIPTION_LINE, description=payload.description)
        return reply

    async def _set_mode(self, draft: ProjectDraft, payload: ModePayload, code: str) -> ProjectReply:
        """The save of a mode proposal: the pair is checked again (shape, the security check), then the entry is
        appended over the mode the proposal read (`ProjectStorePort.append_mode`); no generation, file or version
        starts. The entry's generation is the record's current one, read just before the append."""
        user_id, slug = draft.user_id, draft.slug
        project = await self._store.get_project(user_id, slug)
        if project is None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug))
        if payload.subproject:
            return await self._set_child_mode(draft, payload, code, project)
        problem = mode_problem(project.template, payload.mode) or self._packages.mode_refusal(project.template)
        if problem is not None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
        await self.check(user_id, {"reason": draft.reason}, None, draft)
        entry = ProjectModeEntry(mode=payload.mode, since=datetime.now(timezone.utc),
                                 generation=project.session.generation, proposal=code)
        outcome = await self._store.append_mode(user_id, slug, entry, expected_current=payload.previous)
        refusals = {
            ModeChange.NO_PROJECT: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug),
            ModeChange.ARCHIVED: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED,
                                                 reason="the project was closed, and a closed project keeps its mode"),
            ModeChange.CHANGED: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED,
                                                reason="the project's mode changed since the proposal"),
            ModeChange.WRONG_TYPE: ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED,
                                                   reason=f"{payload.mode} is not a mode of this project's type"),
        }
        if outcome in refusals:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft, refusals[outcome])
        logger.info("[ProjectManage] project %s of %s mode %s", slug, user_id[:8], payload.mode)
        return ProjectReply.of(UIMessage.PROJECT_MODE_SET, project=display_name(slug, project.title), mode=payload.mode)

    async def _set_child_mode(self, draft: ProjectDraft, payload: ModePayload, code: str,
                              project: Project) -> ProjectReply:
        """The save of a subproject's mode: the pair is checked again, then one write of the record appends the entry
        and the event over the mode the proposal read (`StructureChange.expected_modes`)."""
        user_id, slug, sid = draft.user_id, draft.slug, payload.subproject or ""
        child = project.subproject(sid)
        stored = any(e.proposal == code for e in project.structure)
        if child is None or not child.is_open:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft, ProjectReply.of(
                UIMessage.PROJECT_PROPOSAL_CHANGED, reason="the subproject is gone or closed"))
        problem = None if stored else mode_problem(child.template, payload.mode)
        if problem is not None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
        await self.check(user_id, {"reason": draft.reason}, None, draft)
        now = datetime.now(timezone.utc)
        entry = ProjectModeEntry(mode=payload.mode, since=now, generation=project.session.generation, proposal=code)
        event = StructureEvent(kind=StructureEventKind.MODE, subproject=sid, at=now, proposal=code, value=payload.mode,
                               previous=payload.previous)
        outcome = await self._store.change_structure(user_id, slug, StructureChange(
            closes={}, modes={sid: entry}, names={}, events=(event,), proposal=code, expected_digest=None,
            expected_modes={sid: payload.previous}))
        await self._structure_refusal(draft, outcome)
        logger.info("[ProjectManage] subproject %s of %s mode %s", sid, slug, payload.mode)
        return ProjectReply.of(UIMessage.PROJECT_SUBPROJECT_MODE_SET, subproject=sid,
                               project=display_name(slug, project.title), mode=payload.mode)

    async def _apply_change(self, draft: ProjectDraft, payload: Any, option: Optional[str],
                            code: str = "") -> ProjectReply:
        user_id, slug = draft.user_id, draft.slug
        if isinstance(payload, ModelPayload):
            problem = self._execution_problem(payload.execution)
            if problem is not None:
                raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                          ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
            await self.check(user_id, {"reason": draft.reason, "trade_off": payload.trade_off}, None, draft)
            return self._done(await self._commands.switch_model(
                user_id, payload.channel_id, slug, payload.execution, payload.previous,
                fresh=option == FRESH_START), draft)
        await self.check(user_id, {"reason": draft.reason}, None, draft)
        if isinstance(payload, ArchivePayload):
            if payload.subproject_closes:
                await self._close_children(draft, payload, code)
            reply = self._done(await self._commands.close_project(user_id, slug, payload.outcome,
                                                                  channel_id=payload.channel_id), draft)
            if self._close_reminders is not None:
                await self._close_reminders.tell(user_id, slug)
            return reply
        if isinstance(payload, UnbindPayload):
            return self._done(await self._commands.unbind_here(user_id, payload.channel_id, slug), draft)
        change = (self._commands.add_module_here if draft.kind is ProjectDraftKind.ATTACH else self._commands.detach_here)
        return self._done(await change(user_id, payload.channel_id, slug, payload.module, payload.expected), draft)

    # A read that failed, or a fold being written, may pass on the next press: the draft and its button stay.
    _RETRY_LATER = frozenset({UIMessage.PROJECT_CHECK_FAILED, UIMessage.PROJECT_CHANGE_FOLD_PENDING})

    @classmethod
    def _done(cls, applied: ProjectApplied, draft: ProjectDraft) -> ProjectReply:
        if applied.done:
            return applied.reply
        # Any other refusal stands (the channel, the project or what it holds changed).
        reason = (SaveRefusal.UNAVAILABLE if cls._RETRY_LATER & set(applied.reply.messages())
                  else SaveRefusal.STALE)
        raise ProjectDraftRefused(reason, draft, applied.reply)

    # ------------------------------------------------------------------------------------------------ checks

    def _modules(self, modules: Sequence[Mapping[str, Any]]) -> List[AttachedModule]:
        """The proposed modules (each `{name, params: [{name, values}]}`) as the record stores them, typed by each
        module's spec (`module_params`); `ProjectDraftRejected` naming the entry otherwise."""
        attached = []
        for i, module in enumerate(modules):
            name, params = module.get("name"), module.get("params") or []
            if not isinstance(name, str) or not isinstance(params, list):
                raise ProjectDraftRejected(f"modules[{i}]: needs a name and a list of parameters")
            values = []
            for j, param in enumerate(params):
                key = param.get("name") if isinstance(param, dict) else None
                items = param.get("values") if isinstance(param, dict) else None
                if (not isinstance(key, str) or not key or not isinstance(items, list) or not items
                        or not all(isinstance(v, str) and v for v in items)):
                    raise ProjectDraftRejected(f"modules[{i}].params[{j}]: a name and a non-empty list of texts")
                values.append((key, tuple(items)))
            try:
                spec = self._packages.module_package(name).spec
                attached.append(AttachedModule(name=name, params=module_params(spec, ModuleArg(name, tuple(values)))))
            except TemplateError as e:
                raise ProjectDraftRejected(f"modules[{i}]: {e}") from None
        return attached

    def _compose(self, slug: str, project_type: str, attached: List[AttachedModule], brief: str) -> None:
        """The type is built, the modules compose with it, and the Brief fits the new `state.md`."""
        try:
            if project_type not in {t.value for t in self._packages.types}:
                raise TemplateError(f"type {project_type!r} is not built; one of "
                                    f"{sorted(t.value for t in self._packages.types)}")
            template = self._packages.compose(slug, project_type, [(m.name, m.composition_params()) for m in attached])
            files = creation_files(self._packages, slug, project_type, attached, template)
            with_brief(files[project_folder(slug) + STATE_FILE], template, brief)
        except TemplateError as e:
            raise ProjectDraftRejected(str(e)) from None

    def _unnamed_subject(self, project_type: str, brief: str) -> Optional[str]:
        """Why a coaching type's proposal waits: the first field of its Brief, the one thing its acquaintance does not
        ask (`programme_subject`), is not there or has no word in it, on its line or the lines up to the next field.
        List and bold marks around a field's name are not a reason to ask again."""
        subject = programme_subject(self._packages, project_type)
        if subject is None:
            return None
        said = re.search(rf"(?mis)^[ \t*_-]*{re.escape(subject)}[ \t*_]*:(.*?)(?=^[ \t*_-]*[^\W\d_][^\n:]*:|\Z)", brief)
        if said is None:
            return f"the Brief has no '{subject}:' line; each of its fields starts its own line with its name"
        if re.search(r"[^\W_]", said.group(1)):
            return None
        return (f"the owner has not said the {subject}, the one thing a {project_type} project needs before it is "
                "proposed: ask him for it in your note, and for nothing else")

    def _for_type(self, project_type: str, asked: ProjectExecutionSetting,
                  owner_named: bool) -> ProjectExecutionSetting:
        """The setting a new project of the type is proposed on: `asked` for a type with none of its own (or one that
        does not run here), else the type's, unless the owner named another. The general default never counts as named,
        whatever the caller says: the specialist's prompt calls it the owner's choice for all project work."""
        own = self._packages.default_execution(project_type)
        if own is None or self._execution_problem(own) is not None:
            return asked
        general = self._packages.general_execution
        unnamed = general is not None and (asked.provider, asked.tier) == (general.provider, general.tier) and (
            asked.thinking_effort in (None, general.thinking_effort))
        return asked if owner_named and not unnamed else own

    def _setting(self, provider: str, tier: str, thinking_effort: Optional[str]) -> ProjectExecutionSetting:
        try:
            setting = ProjectExecutionSetting(provider=provider, tier=PerformanceTier(tier),
                                              thinking_effort=thinking_effort or None)
        except ValueError:
            raise ProjectDraftRejected(f"tier {tier!r} is not a tier") from None
        problem = self._execution_problem(setting)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        return setting

    async def check(self, user_id: str, texts: Dict[str, str], rejected: Optional[type],
                     draft: Optional[ProjectDraft] = None) -> None:
        """The security check on each model-written text, as UNTRUSTED: a proposal raises `rejected`; a save raises
        `ProjectDraftRefused(REJECTED)`."""
        for name, value in texts.items():
            try:
                result = await self._security.validate(value, context=f"project_proposal_{name}_user_{user_id[:8]}",
                                                       zone=TrustZone.UNTRUSTED)
                flagged, detail = result.action_taken != "passed", str(result.patterns_detected)
            except ValueError as e:       # the regex and composite adapters raise on HIGH and CRITICAL
                flagged, detail = True, str(e)
            if flagged:
                logger.warning("[ProjectManage] %s of a proposal for %s flagged: %s", name, user_id[:8], detail)
                if rejected is not None:
                    raise rejected(f"the {name} was flagged by the security check; do not reword it; tell the owner "
                                   "what was flagged")
                raise ProjectDraftRefused(SaveRefusal.REJECTED, draft)
