"""ProjectManagementService — what the projects specialist reads and proposes, and the owner's save of its proposals
(alek-ops design `project_conversational_management.md`, slice S1; draft kinds `create` and `bind`).

The owner describes the work; the specialist proposes the whole setup; one click confirms. This service is the code
around the model on both ends:

- Where the turn is (`place`): the owner's primary chat, his project's channel, or a channel bound to nothing that passes
  every BIND check (`ProjectCommandService.bind_refusal`); anywhere else nothing is offered. Smart reads it to offer the
  specialist at all, the specialist reads it again before it runs.
- Reads: one project (`project_view`: its record, its cost, the Passport, the Brief and the next step of its state
  snapshot; another project's channel is named only in the primary chat, in a project's channel only that project is
  read, and in a channel bound to nothing, which other people may read, only whether it exists and its type), the list
  of all projects (`projects_view`, the primary chat only: it names every project and its channel), and the place's
  open proposal (`open_proposal`: the one the owner has not taken yet, which a correction builds on).
- Proposals (`propose_new_project`, `propose_bind`): code checks the proposal (module docstring of
  `domain.project_proposal`; the type is built and the modules compose with the Brief in the skeleton; the execution is
  one Smart runs on; the name is free, else the specialist is told to propose a bind; the project to bind exists; the
  Brief and every reason pass the security check as UNTRUSTED, since the Brief sits in every later prompt of the
  project), refuses an identical proposal already made in the same place, prices the model from the cost table, and
  stores a draft under a fresh code; the latest proposal of a place replaces the earlier one. A refusal raises
  `ProjectDraftRejected` with the one line the specialist reads; nothing is stored.
- The save (`apply`, the applier of `create` and `bind` that `ProjectDraftService` dispatches to): the draft must be its
  place's latest proposal; every check runs again; then `ProjectCommandService` writes through the `$project` paths
  (`create_here`, `create_unbound`, `bind_here`), which run the BIND and creation checks themselves. A refusal raises
  `ProjectDraftRefused` carrying the command's own reply; a done save answers with that reply.
"""
import secrets
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..domain.billing import output_price
from ..domain.exceptions import ProjectDraftRefused, ProjectDraftRejected
from ..domain.project import AttachedModule, Project, ProjectExecutionSetting
from ..domain.project_catalogue import render_catalogue, section_text
from ..domain.project_command import ModuleArg, ProjectApplied, ProjectReply, module_params
from ..domain.project_composition import NEXT_STEP_HEADING, PASSPORT_HEADING
from ..domain.project_cost_table import CostTable, build_cost_table, render_ratio
from ..domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, ProjectDraftStored, SaveRefusal
from ..domain.project_files import creation_files, project_folder, with_brief
from ..domain.project_management_texts import render_open_proposal, render_project, render_project_list
from ..domain.project_packages import ProjectPackages
from ..domain.project_proposal import (
    SMART_PROVIDERS_FROM,
    BindPayload,
    NewProject,
    NewProjectPayload,
    ProjectPlace,
    ProjectPlaceKind,
    ProposalChannel,
    execution_problem,
    new_project_problem,
    proposal_key,
)
from ..domain.project_owner_text import REASON_MAX_CHARS
from ..domain.project_template import STATE_FILE, TemplateError
from ..domain.prompt_v3.security import TrustZone
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.ui_messages import UIMessage
from ..domain.user import PerformanceTier
from ..ports.notification_state_port import NotificationStatePort
from ..ports.project_draft_repository import ProjectDraftRepository
from ..ports.project_store_port import ProjectStorePort
from ..ports.security_port import SecurityPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .channel_binding_service import ChannelBindingService
    from .project_command_service import ProjectCommandService

MainSetting = Callable[[str], Awaitable[ProjectExecutionSetting]]


def _draw_code() -> str:
    return secrets.token_hex(2)


class ProjectManagementService:
    """See the module docstring."""

    def __init__(self, *, store: ProjectStorePort, packages: ProjectPackages, drafts: ProjectDraftRepository,
                 commands: "ProjectCommandService", bindings: "ChannelBindingService",
                 notification_state: NotificationStatePort, security: SecurityPort, catalogue: ProviderCatalogue,
                 main_setting: MainSetting, code_source: Callable[[], str] = _draw_code) -> None:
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

    def catalogue_text(self) -> str:
        """The built types and modules as the specialist reads them."""
        return render_catalogue(self._packages)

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

    async def project_view(self, user_id: str, place: ProjectPlace, slug: Optional[str]) -> str:
        """One project as the specialist reads it; a refusal line where it may not be read here."""
        if place.kind is ProjectPlaceKind.PROJECT:
            if slug and slug != place.slug:
                return (f"Tool note: in the channel of project {place.slug} only that project is read; ask about "
                        f"{slug} in the main chat.")
            slug = place.slug
        if not slug:
            return "Tool note: name the project to read."
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return f"Tool note: the owner has no project named {slug}."
        if place.kind is ProjectPlaceKind.UNBOUND:
            # Other people may read this channel: no Brief, Passport, next step, model or channel of a project here.
            return (f"Project {slug}: type {project.template}. In a channel bound to nothing only that it exists and "
                    "its type are read.")
        snapshot = await self._store.get_state_snapshot(user_id, slug) or ""
        brief_heading = self._brief_heading(project.template)
        sections = [(h, section_text(snapshot, h) or "") for h in (PASSPORT_HEADING, brief_heading, NEXT_STEP_HEADING)]
        table = await self.cost_table(user_id)
        row = table.row(project.execution.provider, project.execution.tier)
        cost = (f"cost {row.cost_class.value.replace('_', ' ')}, {render_ratio(row.ratio)} the main setting's price"
                if row is not None and row.cost_class is not None and row.ratio is not None else "cost unknown")
        return render_project(project, snapshot_sections=sections, model_cost=cost,
                              show_channel=place.kind is ProjectPlaceKind.PRIMARY, here=place.channel_id)

    async def open_proposal(self, user_id: str, place: ProjectPlace) -> Optional[str]:
        """The place's current proposal the owner has not taken yet, as the specialist reads it (a correction builds on
        it); None when there is none."""
        code = await self._drafts.current_proposal(user_id, place.origin)
        draft = await self._drafts.get_draft(user_id, code) if code is not None else None
        return render_open_proposal(draft) if draft is not None else None

    async def projects_view(self, user_id: str, place: ProjectPlace) -> str:
        """Every project of the owner; refused outside the primary chat."""
        if place.kind is not ProjectPlaceKind.PRIMARY:
            return ("Tool note: the list of all projects names every project and its channel, so it answers only in "
                    "the owner's main chat." + (f" Here, read project {place.slug} instead."
                                                if place.kind is ProjectPlaceKind.PROJECT else ""))
        projects: List[Project] = await self._store.list_projects(user_id)
        return render_project_list(projects)

    def _brief_heading(self, project_type: str) -> str:
        try:
            return self._packages.type_package(project_type).pack.brief_heading
        except TemplateError:
            return "Brief"

    # ------------------------------------------------------------------------------------------------ proposals

    async def propose_new_project(self, user_id: str, place: ProjectPlace, *, slug: str, project_type: str,
                                  modules: Sequence[Mapping[str, Any]], brief: str, provider: str, tier: str,
                                  thinking_effort: Optional[str], type_reason: str, modules_reason: str,
                                  model_reason: str) -> Tuple[ProjectDraftStored, str]:
        """Check and store a new project's proposal (module docstring): the stored draft and the type's Brief
        heading. `ProjectDraftRejected` with the one-line reason otherwise."""
        if place.kind is ProjectPlaceKind.PROJECT:
            raise ProjectDraftRejected("this channel already holds a project; a new project starts in a new channel "
                                       "or in the owner's main chat")
        reasons = {"type_reason": type_reason, "modules_reason": modules_reason, "model_reason": model_reason}
        problem = new_project_problem(slug, brief, reasons)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        attached = self._modules(modules)
        self._compose(slug, project_type, attached, brief)
        setting = self._setting(provider, tier, thinking_effort)
        existing = await self._store.get_project(user_id, slug)
        if existing is not None:
            hint = ("propose_bind binds it to this channel, or choose another name"
                    if place.kind is ProjectPlaceKind.UNBOUND else "choose another name")
            raise ProjectDraftRejected(f"the owner already has a project named {slug} (type {existing.template}); "
                                       f"{hint}")
        await self._check(user_id, {"brief": brief, **reasons}, ProjectDraftRejected)
        table = await self.cost_table(user_id)
        row = table.row(setting.provider, setting.tier)
        channel = (ProposalChannel(platform=place.platform, channel_id=place.channel_id,
                                   channel_type=place.channel_type)
                   if place.kind is ProjectPlaceKind.UNBOUND else None)
        payload = NewProjectPayload(
            project_type=project_type, modules=attached, brief=brief, execution=setting, channel=channel,
            origin=place.origin, type_reason=type_reason, modules_reason=modules_reason, model_reason=model_reason,
            cost_class=row.cost_class.value if row is not None and row.cost_class is not None else None,
            ratio=row.ratio if row is not None else None)
        essentials = {"slug": slug, "type": project_type, "modules": [m.model_dump() for m in attached],
                      "brief": brief, "execution": setting.model_dump(mode="json"), "channel": channel is not None}
        draft = ProjectDraft(user_id=user_id, slug=slug, kind=ProjectDraftKind.CREATE, origin=DraftOrigin.MODEL,
                             reason=type_reason, generation=0, payload=payload)
        stored = await self._store_proposal(draft, place, essentials)
        return stored, self._brief_heading(project_type)

    async def propose_bind(self, user_id: str, place: ProjectPlace, *, slug: str, reason: str) -> ProjectDraftStored:
        """Check and store the proposal to bind this channel to the owner's project `slug` (module docstring);
        `ProjectDraftRejected` with the one-line reason otherwise."""
        if place.kind is not ProjectPlaceKind.UNBOUND:
            raise ProjectDraftRejected("only a channel bound to nothing can be bound to a project; this one cannot")
        if not reason.strip() or len(reason) > REASON_MAX_CHARS:
            raise ProjectDraftRejected(f"reason must say something, in at most {REASON_MAX_CHARS} characters")
        project = await self._store.get_project(user_id, slug)
        if project is None:
            raise ProjectDraftRejected(f"the owner has no project named {slug}; propose_new_project makes a new one")
        await self._check(user_id, {"reason": reason}, ProjectDraftRejected)
        channel = ProposalChannel(platform=place.platform, channel_id=place.channel_id, channel_type=place.channel_type)
        draft = ProjectDraft(user_id=user_id, slug=slug, kind=ProjectDraftKind.BIND, origin=DraftOrigin.MODEL,
                             reason=reason, generation=0, payload=BindPayload(channel=channel, origin=place.origin))
        return await self._store_proposal(draft, place, {"slug": slug})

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

    # ------------------------------------------------------------------------------------------------ the save

    async def apply(self, draft: ProjectDraft, code: str) -> ProjectReply:
        """Write a `create` or `bind` draft (module docstring): the command's reply when done, `ProjectDraftRefused`
        otherwise. Backend errors propagate."""
        payload = draft.payload
        if not isinstance(payload, (NewProjectPayload, BindPayload)):
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft)
        if await self._drafts.current_proposal(draft.user_id, payload.origin) != code:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft)
        if isinstance(payload, BindPayload):
            await self._check(draft.user_id, {"reason": draft.reason}, None, draft)
            ch = payload.channel
            applied = await self._commands.bind_here(draft.user_id, ch.platform, ch.channel_id, ch.channel_type,
                                                     draft.slug)
            return self._done(applied, draft)
        reasons = {"type_reason": payload.type_reason, "modules_reason": payload.modules_reason,
                   "model_reason": payload.model_reason}
        problem = (new_project_problem(draft.slug, payload.brief, reasons)
                   or execution_problem(payload.execution, self.smart_providers()))
        if problem is not None:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_PROPOSAL_CHANGED, reason=problem))
        await self._check(draft.user_id, {"brief": payload.brief, **reasons}, None, draft)
        new = NewProject(project_type=payload.project_type, modules=tuple(payload.modules), brief=payload.brief,
                         execution=payload.execution)
        if payload.channel is None:
            return self._done(await self._commands.create_unbound(draft.user_id, draft.slug, new), draft)
        ch = payload.channel
        return self._done(await self._commands.create_here(draft.user_id, ch.platform, ch.channel_id,
                                                           ch.channel_type, draft.slug, new), draft)

    @staticmethod
    def _done(applied: ProjectApplied, draft: ProjectDraft) -> ProjectReply:
        if applied.done:
            return applied.reply
        # A read that failed may work on the next press; any other refusal stands (the channel or the project changed).
        reason = (SaveRefusal.UNAVAILABLE if UIMessage.PROJECT_CHECK_FAILED in applied.reply.messages()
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

    def _setting(self, provider: str, tier: str, thinking_effort: Optional[str]) -> ProjectExecutionSetting:
        try:
            setting = ProjectExecutionSetting(provider=provider, tier=PerformanceTier(tier),
                                              thinking_effort=thinking_effort or None)
        except ValueError:
            raise ProjectDraftRejected(f"tier {tier!r} is not a tier") from None
        problem = execution_problem(setting, self.smart_providers())
        if problem is not None:
            raise ProjectDraftRejected(problem)
        return setting

    async def _check(self, user_id: str, texts: Dict[str, str], rejected: Optional[type],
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
