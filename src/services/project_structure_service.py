"""ProjectStructureService — the proposals that open, restructure and close a project's subprojects, and the owner's save
of them (draft kinds `subproject`, `restructure`, `close_subproject`; payload `StructurePayload`; alek-ops design
`project_subprojects_design.md` §5, cards SP7).

A subproject is a part of a project that needs its resources but is led another way: its own type, mode, Brief and
state, in the project's channel. The projects specialist proposes; the owner presses one button; code opens the children,
closes them with their summaries and moves the items. The model never writes `state.md`, the rules or the Brief.

Proposals (`propose_subproject`, `propose_restructure`, `propose_close_subproject`), only in the project's own channel:
the project is read; each child opened has a title and aliases of the right shape, a purpose that is one line of at most
`SUBPROJECT_PURPOSE_MAX_CHARS` characters (refused naming its length and the cap), a type that is built, a mode of that
type, a Brief that says something, and a free id (one past the highest ever on the record); at most
`MAX_OPEN_SUBPROJECTS` are open after the change; each child closed is open, with an outcome of its type's
`close_statuses` (`REPLACED_OUTCOME` when an open names it in `replaces`: a type change) and a three-part summary;
every text passes the security check as UNTRUSTED. The requested moves are decided by `plan_moves` over the live state
files: a refused move (an unknown id, a family section, a full target section) refuses the proposal, listing each; an
item whose section has no home in the target's type is shown to the owner as staying and the proposal goes on.

The save (`apply`) writes the record only: one transaction (`ProjectStorePort.change_structure`) opens and closes the
children and appends one event per change — an OPENED event with the child's title, type, mode and Brief, a MOVED event
per item with its source and its target, a CLOSED event with the outcome — checked against the digest of the children
list the proposal read. It writes no workspace file. The next fold applies the events (`subproject_moves.apply_structure`):
it starts each new child's state file from its skeleton and the Brief of its OPENED event, and moves each item, deciding
there the id it takes, with its own crash-safe writes. So the subproject exists, and shows in the index, from the press;
its items move at the next fold. A repeated press finds the events of this proposal stored (`ALREADY`) and answers as
saved; a refused press leaves nothing behind.

Public interface:
    ProjectStructureService
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..domain.exceptions import ProjectDraftRefused, ProjectDraftRejected
from ..domain.project import Project, children_digest
from ..domain.project_draft import ProjectDraft, ProjectDraftKind, ProjectDraftStored, SaveRefusal
from ..domain.project_files import project_folder
from ..domain.subproject import subproject_state_path
from ..domain.project_mode import ProjectModeEntry, mode_problem
from ..domain.project_names import (
    aliases_problem,
    child_name_clash,
    display_name,
    name_clash,
    normalize,
    title_problem,
)
from ..domain.project_owner_text import BRIEF_MAX_CHARS, REASON_MAX_CHARS
from ..domain.project_packages import ProjectPackages
from ..domain.project_proposal import CloseSpec, OpenSpec, ProjectPlace, StructurePayload
from ..domain.project_template import STATE_FILE, ProjectTemplate, TemplateError
from ..domain.project_command import ProjectReply
from ..domain.subproject import (
    MAX_OPEN_SUBPROJECTS,
    StructureChange,
    StructureEvent,
    StructureEventKind,
    StructureOutcome,
    Subproject,
    SubprojectClose,
    next_subproject_id,
    purpose_problem,
)
from ..domain.subproject_closes import close_specs
from ..domain.subproject_moves import MovePlan, child_skeleton, plan_moves
from ..domain.ui_messages import UIMessage
from ..ports.project_draft_repository import ProjectDraftRepository
from ..ports.project_store_port import ProjectStorePort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_management_service import ProjectManagementService

_NEW = "new"
_PROJECT = "project"
_HEADING_LINE = "## "


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _brief_problem(brief: str) -> Optional[str]:
    if not brief.strip():
        return "brief is empty"
    if len(brief) > BRIEF_MAX_CHARS:
        return f"brief is {len(brief)} characters, over the cap of {BRIEF_MAX_CHARS}"
    if any(line.startswith(_HEADING_LINE) for line in brief.split("\n")):
        return "a line of the brief starts with '## ', which would start another section of the state file"
    return None


def _reason_problem(name: str, text: str) -> Optional[str]:
    if not text.strip():
        return f"{name} must say something"
    if len(text) > REASON_MAX_CHARS:
        return f"{name} is {len(text)} characters, over the cap of {REASON_MAX_CHARS}"
    return None


class ProjectStructureService:
    """See the module docstring. `manager` is the management service whose place, reason, security and draft-storing
    helpers every proposal uses (it is built first and passed in)."""

    def __init__(self, *, store: ProjectStorePort, packages: ProjectPackages, drafts: ProjectDraftRepository,
                 workspace_store: WorkspaceStorePort, manager: "ProjectManagementService",
                 clock: Callable[[], datetime] = _now) -> None:
        self._store = store
        self._packages = packages
        self._drafts = drafts
        self._workspace_store = workspace_store
        self._manager = manager
        self._clock = clock

    # ------------------------------------------------------------------------------------------------ proposals

    async def propose_subproject(self, user_id: str, place: ProjectPlace, *, title: str, aliases: Sequence[str],
                                 description: str, project_type: str, mode: Optional[str], mode_reason: str,
                                 brief: str, moves: Sequence[Mapping[str, Any]], reason: str) -> ProjectDraftStored:
        """Check and store the proposal to open one subproject with the items it takes over (`to` of a move: `new`, or
        the id of an open child, or `project`); `ProjectDraftRejected` with the reason otherwise."""
        project = await self._manager.here(user_id, place, reason, check_fold=False)
        opens = [{"key": _NEW, "title": title, "aliases": list(aliases), "description": description,
                  "type": project_type, "mode": mode, "mode_reason": mode_reason, "brief": brief}]
        return await self._propose(user_id, place, project, ProjectDraftKind.SUBPROJECT, reason, opens, [], moves)

    async def propose_restructure(self, user_id: str, place: ProjectPlace, *, opens: Sequence[Mapping[str, Any]],
                                  closes: Sequence[Mapping[str, Any]], moves: Sequence[Mapping[str, Any]],
                                  reason: str) -> ProjectDraftStored:
        """Check and store the proposal of any mix of opens, closes and moves (`to` of a move: `project`, an open
        child's id, or the `key` of an open of this proposal)."""
        project = await self._manager.here(user_id, place, reason, check_fold=False)
        return await self._propose(user_id, place, project, ProjectDraftKind.RESTRUCTURE, reason, opens, closes, moves)

    async def propose_close_subproject(self, user_id: str, place: ProjectPlace, *, subproject: str, outcome: str,
                                       summary: Mapping[str, str], reason: str) -> ProjectDraftStored:
        """Check and store the proposal to close one open subproject with its summary (`done`, `result`, `ending`)."""
        project = await self._manager.here(user_id, place, reason, check_fold=False)
        closes = [{"subproject": subproject, "outcome": outcome, **summary}]
        return await self._propose(user_id, place, project, ProjectDraftKind.CLOSE_SUBPROJECT, reason, [], closes, [])

    async def _propose(self, user_id: str, place: ProjectPlace, project: Project, kind: ProjectDraftKind, reason: str,
                       opens_in: Sequence[Mapping[str, Any]], closes_in: Sequence[Mapping[str, Any]],
                       moves_in: Sequence[Mapping[str, Any]]) -> ProjectDraftStored:
        if not opens_in and not closes_in and not moves_in:
            raise ProjectDraftRejected("the proposal changes nothing; name a subproject to open or close, or an item "
                                       "to move")
        closing = self._closes(project, closes_in, {str(o.get("replaces")) for o in opens_in if o.get("replaces")})
        opens = self._opens(project, opens_in, closing)
        still_open = {c.id for c in project.open_subprojects} - {c.id for c in closing} | {o.id for o in opens}
        if len(still_open) > MAX_OPEN_SUBPROJECTS:
            raise ProjectDraftRejected(f"{len(still_open)} subprojects would be open, over the cap of "
                                       f"{MAX_OPEN_SUBPROJECTS}; close one first or open fewer")
        await self._names_free(user_id, project, opens)
        await self._manager.check(user_id, self._texts(opens, closing, reason), ProjectDraftRejected)
        keys = {key: spec.id for entry, spec in zip(opens_in, opens)
                if (key := str(entry.get("key") or (_NEW if len(opens_in) == 1 else "")))}
        plan = await self._plan(user_id, project, opens, closing, moves_in, keys)
        payload = StructurePayload(
            opens=opens, closes=closing, moves=plan.moves, stays=plan.stays, children_digest=children_digest(project),
            channel_id=place.channel_id, origin=place.origin)
        essentials = {"opens": [o.model_dump(mode="json") for o in opens],
                      "closes": [c.model_dump(mode="json") for c in closing],
                      "moves": [[m.item, m.source, m.target] for m in plan.moves],
                      "stays": [s.item for s in plan.stays], "digest": payload.children_digest}
        return await self._manager.store_change(project, kind, reason, payload, place, essentials)

    def _closes(self, project: Project, closes_in: Sequence[Mapping[str, Any]],
                replaced: "set[str]") -> List[CloseSpec]:
        return close_specs(project, closes_in, replaced, self._close_statuses)

    async def _names_free(self, user_id: str, project: Project, opens: Sequence[OpenSpec]) -> None:
        """No open takes a name of another project of the owner, of this project, of one of its other subprojects
        (closed ones too; one a new subproject replaces gives its names up) or of another open of this proposal."""
        replaced = {o.replaces for o in opens if o.replaces}
        view = project.model_copy(update={"subprojects": [c for c in project.subprojects if c.id not in replaced]})
        others = [p for p in await self._store.list_projects(user_id) if p.slug != project.slug]
        taken: Dict[str, str] = {}
        for i, spec in enumerate(opens):
            clash = (child_name_clash(view, spec.id, spec.title, spec.aliases)
                     or name_clash(others, "", spec.title, spec.aliases))
            for name in (spec.title, *spec.aliases):
                key = normalize(name)
                if clash is None and key in taken and taken[key] != spec.id:
                    clash = f"{name!r} is a name of two subprojects of this proposal"
                taken.setdefault(key, spec.id)
            if clash is not None:
                raise ProjectDraftRejected(f"opens[{i}]: {clash}; choose names nothing else of the owner's has")

    def _opens(self, project: Project, opens_in: Sequence[Mapping[str, Any]],
               closing: Sequence[CloseSpec]) -> List[OpenSpec]:
        specs: List[OpenSpec] = []
        placeholders: List[Subproject] = list(project.subprojects)
        for i, entry in enumerate(opens_in):
            where = f"opens[{i}]"
            title, aliases = str(entry.get("title") or ""), [str(a) for a in entry.get("aliases") or []]
            description, brief = str(entry.get("description") or ""), str(entry.get("brief") or "")
            project_type = str(entry.get("type") or "")
            mode = entry.get("mode") or None
            mode_reason = str(entry.get("mode_reason") or "")
            replaces = entry.get("replaces") or None
            problem = (title_problem(title) or aliases_problem(aliases) or purpose_problem(description)
                       or _brief_problem(brief) or _reason_problem("mode_reason", mode_reason))
            if problem is not None:
                raise ProjectDraftRejected(f"{where}: {problem}")
            self._child_template(project.slug, "S0", project_type, where)
            problem = mode_problem(project_type, mode)
            if problem is not None:
                raise ProjectDraftRejected(f"{where}: {problem}")
            sid = next_subproject_id(placeholders)
            placeholders.append(Subproject.model_construct(id=sid))
            specs.append(OpenSpec(id=sid, title=title, aliases=aliases, description=description, template=project_type,
                                  mode=mode, mode_reason=mode_reason if mode else None, brief=brief,
                                  replaces=str(replaces) if replaces else None))
        return specs

    def _child_template(self, slug: str, sid: str, project_type: str, where: str = "") -> ProjectTemplate:
        try:
            if project_type not in {t.value for t in self._packages.types}:
                raise TemplateError(f"type {project_type!r} is not built; one of "
                                    f"{sorted(t.value for t in self._packages.types)}")
            return self._packages.compose_child(f"{slug}-{sid.lower()}", project_type)
        except TemplateError as e:
            raise ProjectDraftRejected(f"{where + ': ' if where else ''}{e}") from None

    def _close_statuses(self, project_type: str) -> Tuple[str, ...]:
        try:
            return self._packages.type_package(project_type).pack.close_statuses
        except TemplateError:
            return ()

    @staticmethod
    def _texts(opens: Sequence[OpenSpec], closing: Sequence[CloseSpec], reason: str) -> Dict[str, str]:
        """Every model-written text of a proposal for the security check, each under its own name."""
        texts: Dict[str, str] = {"reason": reason}
        for i, o in enumerate(opens):
            texts.update({f"opens[{i}].title": o.title, f"opens[{i}].description": o.description,
                          f"opens[{i}].mode_reason": o.mode_reason or "", f"opens[{i}].brief": o.brief,
                          **{f"opens[{i}].aliases[{j}]": a for j, a in enumerate(o.aliases)}})
        for i, c in enumerate(closing):
            texts.update({f"closes[{i}].done": c.summary.done, f"closes[{i}].result": c.summary.result,
                          f"closes[{i}].ending": c.summary.ending})
        return {name: text for name, text in texts.items() if text}

    # ------------------------------------------------------------------------------------------------ moves

    async def _plan(self, user_id: str, project: Project, opens: Sequence[OpenSpec], closing: Sequence[CloseSpec],
                    moves_in: Sequence[Mapping[str, Any]], keys: Mapping[str, str]) -> MovePlan:
        if not moves_in:
            return MovePlan()
        templates = self._templates(project, opens)
        texts = await self._live_texts(user_id, project)
        for spec in opens:
            texts[spec.id] = self._skeleton(spec, templates[spec.id])
        closing_ids = {c.id for c in closing}
        requested: List[Tuple[str, str]] = []
        for i, entry in enumerate(moves_in):
            item, to = str(entry.get("item") or "").strip(), str(entry.get("to") or "").strip()
            target = "" if to == _PROJECT else keys.get(to, to)
            if not item or (target and (target not in templates or target in closing_ids)):
                raise ProjectDraftRejected(
                    f"moves[{i}]: to {to!r} names no place an item can move to; use {_PROJECT!r}, the id of an open "
                    "subproject that stays open, or the key of a subproject opened in this proposal")
            requested.append((item, target))
        plan = plan_moves(texts, templates, requested)
        if plan.problems:
            raise ProjectDraftRejected("the moves are refused, nothing was stored:\n" + "\n".join(
                f"- {p}" for p in plan.problems))
        return plan

    def _templates(self, project: Project, opens: Sequence[OpenSpec]) -> Dict[str, ProjectTemplate]:
        """The composed template of every contour: the project (`""`), each open child and each child the proposal
        opens."""
        try:
            parent = self._packages.compose(project.slug, project.template,
                                            [(m.name, m.composition_params()) for m in project.modules])
        except TemplateError as e:
            raise ProjectDraftRejected(f"the project's type could not be read: {e}") from None
        templates: Dict[str, ProjectTemplate] = {"": parent}
        for child in project.open_subprojects:
            templates[child.id] = self._child_template(project.slug, child.id, child.template)
        for spec in opens:
            templates[spec.id] = self._child_template(project.slug, spec.id, spec.template)
        return templates

    def _skeleton(self, spec: OpenSpec, template: ProjectTemplate) -> str:
        try:
            return child_skeleton(self._packages.type_package(spec.template).skeleton.get(STATE_FILE, ""), template,
                                  spec.brief)
        except TemplateError as e:
            raise ProjectDraftRejected(f"the new subproject's state file cannot start: {e}") from None

    async def _live_texts(self, user_id: str, project: Project) -> Dict[str, str]:
        texts = {"": (await self._read(user_id, project_folder(project.slug) + STATE_FILE))[0]}
        for child in project.open_subprojects:
            texts[child.id] = (await self._read(user_id, subproject_state_path(project.slug, child.id)))[0]
        return texts

    async def _read(self, user_id: str, path: str) -> Tuple[str, int]:
        """The live text and generation of a workspace file; ("", 0) when it is absent."""
        try:
            blob = await self._workspace_store.read(user_id, path)
        except FileNotFoundError:
            return "", 0
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation

    # ------------------------------------------------------------------------------------------------ the save

    async def apply(self, draft: ProjectDraft, code: str) -> ProjectReply:
        """Save the structure proposal `draft` (module docstring): the record only; `ProjectDraftRefused` otherwise.
        Backend errors propagate."""
        payload = draft.payload
        if not isinstance(payload, StructurePayload):
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft)
        user_id, slug = draft.user_id, draft.slug
        if await self._drafts.current_proposal(user_id, payload.origin) != code:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft)
        project = await self._store.get_project(user_id, slug)
        if project is None:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_NO_PROJECT, slug=slug)
        if project.archived is not None:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED,
                              reason="the project was closed, and a closed project keeps its parts")
        await self._manager.check(user_id, self._texts(payload.opens, payload.closes, draft.reason), None, draft)
        await self._record(draft, project, payload, code)
        logger.info("[ProjectStructure] %s of %s saved for %s: %d opened, %d closed, %d moves for the next fold",
                    draft.kind.value, slug, user_id[:8], len(payload.opens), len(payload.closes), len(payload.moves))
        return await self._reply(user_id, slug, moves=bool(payload.moves))

    async def _record(self, draft: ProjectDraft, project: Project, payload: StructurePayload, code: str) -> None:
        now = self._clock()
        generation = project.session.generation
        opens: List[Subproject] = []
        events: List[StructureEvent] = []
        try:
            for spec in payload.opens:
                modes = ([ProjectModeEntry(mode=spec.mode, since=now, generation=generation, proposal=code)]
                         if spec.mode else [])
                opens.append(Subproject(id=spec.id, title=spec.title, aliases=spec.aliases,
                                        description=spec.description, template=spec.template, modes=modes,
                                        created_at=now, generation=generation, proposal=code, replaces=spec.replaces))
                events.append(StructureEvent(kind=StructureEventKind.OPENED, subproject=spec.id, at=now,
                                             proposal=code, value=spec.mode, title=spec.title,
                                             template=spec.template, replaces=spec.replaces, brief=spec.brief))
            for move in payload.moves:
                events.append(StructureEvent(kind=StructureEventKind.MOVED, subproject=move.target, at=now,
                                             proposal=code, item=move.item, source=move.source, value=move.line))
            closes = {c.id: SubprojectClose(outcome=c.outcome, summary=c.summary, closed_at=now,
                                            generation=generation, proposal=code) for c in payload.closes}
            events.extend(StructureEvent(kind=StructureEventKind.CLOSED, subproject=c.id, at=now, proposal=code,
                                         value=c.outcome) for c in payload.closes)
        except ValueError as e:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED, reason=str(e)) from None
        outcome = await self._store.change_structure(draft.user_id, draft.slug, StructureChange(
            opens=tuple(opens), closes=closes, modes={}, names={}, events=tuple(events), proposal=code,
            expected_digest=payload.children_digest))
        refusals = {
            StructureOutcome.NO_PROJECT: (UIMessage.PROJECT_PROPOSAL_NO_PROJECT, {"slug": draft.slug}),
            StructureOutcome.ARCHIVED: (UIMessage.PROJECT_PROPOSAL_CHANGED,
                                        {"reason": "the project was closed, and a closed project keeps its parts"}),
            StructureOutcome.CHANGED: (UIMessage.PROJECT_PROPOSAL_CHANGED,
                                       {"reason": "the project's subprojects or a mode changed since the proposal"}),
            StructureOutcome.REFUSED: (UIMessage.PROJECT_PROPOSAL_CHANGED,
                                       {"reason": "the record's rules refuse the change as proposed"}),
        }
        if outcome in refusals:
            message, fields = refusals[outcome]
            raise self._stale(draft, message, **fields)

    async def _reply(self, user_id: str, slug: str, *, moves: bool) -> ProjectReply:
        """The tree after the change; with moves, the line that they are made at the project's next fold."""
        project = await self._store.get_project(user_id, slug)
        shown = display_name(slug, project.title if project is not None else None)
        open_children = project.open_subprojects if project is not None else []
        tree: Any = ("\n".join(f"{c.id} · {c.title} — {c.template}" + (f", {c.mode}" if c.mode else "")
                               for c in open_children) if open_children else UIMessage.PROJECT_STRUCTURE_TREE_EMPTY)
        reply = ProjectReply.of(UIMessage.PROJECT_STRUCTURE_SAVED, project=shown, tree=tree)
        return reply.then(UIMessage.PROJECT_STRUCTURE_MOVES_AT_FOLD) if moves else reply

    @staticmethod
    def _stale(draft: ProjectDraft, message: UIMessage, **fields: str) -> ProjectDraftRefused:
        return ProjectDraftRefused(SaveRefusal.STALE, draft, ProjectReply.of(message, **fields))
