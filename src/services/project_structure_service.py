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

The save (`apply`) runs four steps, each idempotent by the draft's code, so a repeated press finishes what a crash left
(the draft stays until the applier returns):
 1. read the record and every file a move touches; a moved item's line that is not the one the proposal read refuses the
    save (`PROJECT_PROPOSAL_CHANGED`), unless an event of this proposal is stored already (step 3 was done);
 2. write each new child's file (skeleton, Brief, the items moved into it) stamped `structure:<code>`, created only;
 3. one transaction on the record (`ProjectStorePort.change_structure`): the children opened and closed and the events;
 4. remove the moved items from the files they left and insert those moved into existing children (stamped likewise).
The record comes before the source edits, so a crash between 3 and 4 leaves an item in two contours, which the next fold
refuses loudly (`ITEM_ID_DUPLICATE`) until the re-press finishes step 4; the reverse order could lose an item from every
contour the family reads.

Public interface:
    ProjectStructureService
"""
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from pydantic import ValidationError

from ..domain.exceptions import ProjectDraftRefused, ProjectDraftRejected, WorkspaceConflict, WorkspaceRefused
from ..domain.project import Project, children_digest, text_digest
from ..domain.project_draft import ProjectDraft, ProjectDraftKind, ProjectDraftStored, SaveRefusal
from ..domain.project_files import project_folder
from ..domain.project_fold import item_lines
from ..domain.project_mode import ProjectModeEntry, mode_problem
from ..domain.project_names import aliases_problem, display_name, title_problem
from ..domain.project_owner_text import BRIEF_MAX_CHARS, REASON_MAX_CHARS
from ..domain.project_packages import ProjectPackages
from ..domain.project_proposal import CloseSpec, MoveSpec, OpenSpec, ProjectPlace, StructurePayload
from ..domain.project_template import STATE_FILE, ProjectTemplate, TemplateError
from ..domain.project_command import ProjectReply
from ..domain.subproject import (
    MAX_OPEN_SUBPROJECTS,
    REPLACED_OUTCOME,
    StructureChange,
    StructureEvent,
    StructureEventKind,
    StructureOutcome,
    Subproject,
    SubprojectClose,
    SubprojectSummary,
    next_subproject_id,
    purpose_problem,
    subproject_state_path,
)
from ..domain.subproject_moves import MovePlan, child_skeleton, edit_contour, family_free_ids, plan_moves
from ..domain.ui_messages import UIMessage
from ..ports.project_draft_repository import ProjectDraftRepository
from ..ports.project_store_port import ProjectStorePort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .project_management_service import ProjectManagementService
    from .workspace_service import WorkspaceService

STRUCTURE_ORIGIN = "structure"
_NEW = "new"
_PROJECT = "project"
_HEADING_LINE = "## "


def child_path(slug: str, sid: str) -> str:
    """The workspace path of a child's state file: `subproject_state_path` with the id in lower case, since a workspace
    path takes lower case only (`parse_workspace_path`)."""
    return subproject_state_path(slug, sid.lower())


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(code: str) -> str:
    return f"structure:{code}"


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
                 workspace: "WorkspaceService", workspace_store: WorkspaceStorePort,
                 manager: "ProjectManagementService", clock: Callable[[], datetime] = _now) -> None:
        self._store = store
        self._packages = packages
        self._drafts = drafts
        self._workspace = workspace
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
        await self._manager.check(user_id, self._texts(opens, closing, reason), ProjectDraftRejected)
        keys = {key: spec.id for entry, spec in zip(opens_in, opens)
                if (key := str(entry.get("key") or (_NEW if len(opens_in) == 1 else "")))}
        plan = await self._plan(user_id, project, opens, closing, moves_in, keys)
        payload = StructurePayload(
            opens=opens, closes=closing, moves=plan.moves, stays=plan.stays, children_digest=children_digest(project),
            channel_id=place.channel_id, origin=place.origin)
        essentials = {"opens": [o.model_dump(mode="json") for o in opens],
                      "closes": [c.model_dump(mode="json") for c in closing],
                      "moves": [[m.item, m.target, m.new_item] for m in plan.moves],
                      "stays": [s.item for s in plan.stays], "digest": payload.children_digest}
        return await self._manager.store_change(project, kind, reason, payload, place, essentials)

    def _closes(self, project: Project, closes_in: Sequence[Mapping[str, Any]],
                replaced: "set[str]") -> List[CloseSpec]:
        specs: List[CloseSpec] = []
        seen: set = set()
        for i, entry in enumerate(closes_in):
            sid = str(entry.get("subproject") or "")
            child = project.subproject(sid)
            if child is None or not child.is_open or sid in seen:
                open_ids = ", ".join(c.id for c in project.open_subprojects) or "none"
                raise ProjectDraftRejected(f"closes[{i}]: {sid!r} is not an open subproject named once; open ones: "
                                           f"{open_ids}")
            seen.add(sid)
            outcome = str(entry.get("outcome") or "")
            if sid in replaced:
                outcome = REPLACED_OUTCOME      # code's word: a child an open replaces is closed as replaced
            else:
                allowed = self._close_statuses(child.template)
                if outcome not in allowed:
                    raise ProjectDraftRejected(
                        f"closes[{i}]: outcome {outcome!r} does not close a {child.template}; "
                        + (f"one of {list(allowed)}" if allowed else "a subproject of this type cannot be closed"))
            try:
                summary = SubprojectSummary(done=str(entry.get("done") or ""), result=str(entry.get("result") or ""),
                                            ending=str(entry.get("ending") or ""))
            except ValidationError as e:
                raise ProjectDraftRejected(f"closes[{i}]: {e.errors()[0]['msg']}") from None
            specs.append(CloseSpec(id=sid, outcome=outcome, summary=summary))
        missing = replaced - seen
        if missing:
            raise ProjectDraftRejected(f"replaces names {sorted(missing)}, which the proposal does not close: close "
                                       "the replaced subproject in the same proposal, with its summary")
        return specs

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
        free = family_free_ids(templates, texts, await self._log_text(user_id, project.slug))
        plan = plan_moves(texts, templates, requested, free)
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
            texts[child.id] = (await self._read(user_id, child_path(project.slug, child.id)))[0]
        return texts

    async def _log_text(self, user_id: str, slug: str) -> str:
        return (await self._read(user_id, project_folder(slug) + "log.md"))[0]

    async def _read(self, user_id: str, path: str) -> Tuple[str, int]:
        """The live text and generation of a workspace file; ("", 0) when it is absent."""
        try:
            blob = await self._workspace_store.read(user_id, path)
        except FileNotFoundError:
            return "", 0
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation

    # ------------------------------------------------------------------------------------------------ the save

    async def apply(self, draft: ProjectDraft, code: str) -> ProjectReply:
        """Save the structure proposal `draft` (module docstring); `ProjectDraftRefused` otherwise. Backend errors
        propagate."""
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
        done = any(event.proposal == code for event in project.structure)
        if payload.moves and project.pending_fold_id is not None and not done:
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_CHANGE_FOLD_PENDING, slug=slug))
        templates = self._payload_templates(draft, project, payload)
        contours = {m.source for m in payload.moves} | {m.target for m in payload.moves}
        new = {o.id for o in payload.opens}
        current: Dict[str, Tuple[str, int]] = {}
        for contour in contours - new:
            path = project_folder(slug) + STATE_FILE if not contour else child_path(slug, contour)
            current[contour] = await self._read(user_id, path)
        if not done:
            self._check_lines(draft, payload, templates, current)
        # Step 2: each new child's file, created only.
        skeletons = {o.id: self._skeleton(o, templates[o.id]) for o in payload.opens}
        for spec in payload.opens:
            text = edit_contour(spec.id, skeletons[spec.id], templates[spec.id], payload.moves)
            if not done:
                await self._write(draft, child_path(slug, spec.id), text, code, 0)
        # Step 3: the record.
        await self._record(draft, project, payload, code)
        # Step 4: the files the moved items left, and the existing children they entered.
        for contour in sorted(contours - new):
            text, generation = current[contour]
            edited = edit_contour(contour, text, templates[contour], payload.moves)
            if edited != text:
                await self._edit(draft, contour, templates[contour], payload.moves, edited, code, generation)
        logger.info("[ProjectStructure] %s of %s saved for %s", draft.kind.value, slug, user_id[:8])
        return await self._reply(user_id, slug)

    def _payload_templates(self, draft: ProjectDraft, project: Project,
                           payload: StructurePayload) -> Dict[str, ProjectTemplate]:
        """The templates of every contour the saved proposal can touch; ProjectDraftRejected cannot happen for a
        proposal already checked, so a template that no longer composes is a stale proposal."""
        try:
            return self._templates(project, payload.opens)
        except ProjectDraftRejected as e:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED, reason=str(e)) from None

    def _check_lines(self, draft: ProjectDraft, payload: StructurePayload, templates: Mapping[str, ProjectTemplate],
                     current: Mapping[str, Tuple[str, int]]) -> None:
        """A moved item's line must still be the one the proposal read, in the file it was read from."""
        for move in payload.moves:
            text, _ = current[move.source]
            lines = {item: line for item, line in self._item_lines(text, templates[move.source])}
            if text_digest(lines.get(move.item, "")) != move.line_digest:
                raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED,
                                  reason=f"item {move.item} changed or left since the proposal")

    @staticmethod
    def _item_lines(text: str, template: ProjectTemplate) -> List[Tuple[str, str]]:
        return [pair for section in template.itemised_sections()
                for pair in item_lines(text, template, section.heading)]

    async def _write(self, draft: ProjectDraft, path: str, text: str, code: str, generation: int) -> None:
        try:
            await self._workspace.replace_background(draft.user_id, path, text, origin=STRUCTURE_ORIGIN,
                                                     fold_id=_stamp(code), expected_generation=generation)
        except WorkspaceConflict:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED,
                              reason=f"{path} was written by something else meanwhile") from None
        except WorkspaceRefused as e:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED, reason=str(e)) from None

    async def _edit(self, draft: ProjectDraft, contour: str, template: ProjectTemplate, moves: Sequence[MoveSpec],
                    edited: str, code: str, generation: int) -> None:
        """Write one contour's edited text; a conflict re-reads the file once and edits the new text (the edit is
        idempotent), as the Brief's save does."""
        slug = draft.slug
        path = project_folder(slug) + STATE_FILE if not contour else child_path(slug, contour)
        try:
            await self._write(draft, path, edited, code, generation)
        except ProjectDraftRefused:
            text, generation = await self._read(draft.user_id, path)
            again = edit_contour(contour, text, template, moves)
            if again != text:
                await self._write(draft, path, again, code, generation)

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
                                             proposal=code, value=spec.mode))
            for move in payload.moves:
                events.append(StructureEvent(kind=StructureEventKind.MOVED, subproject=move.target, at=now,
                                             proposal=code, item=move.item, new_item=move.new_item,
                                             source=move.source))
            closes = {c.id: SubprojectClose(outcome=c.outcome, summary=c.summary, closed_at=now,
                                            generation=generation, proposal=code) for c in payload.closes}
            events.extend(StructureEvent(kind=StructureEventKind.CLOSED, subproject=c.id, at=now, proposal=code,
                                         value=c.outcome) for c in payload.closes)
        except ValueError as e:
            raise self._stale(draft, UIMessage.PROJECT_PROPOSAL_CHANGED, reason=str(e)) from None
        outcome = await self._store.change_structure(draft.user_id, draft.slug, StructureChange(
            opens=tuple(opens), closes=closes, modes={}, names={}, events=tuple(events), proposal=code,
            expected_digest=payload.children_digest, moves=bool(payload.moves)))
        if outcome is StructureOutcome.FOLD_PENDING:
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft,
                                      ProjectReply.of(UIMessage.PROJECT_CHANGE_FOLD_PENDING, slug=draft.slug))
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

    async def _reply(self, user_id: str, slug: str) -> ProjectReply:
        project = await self._store.get_project(user_id, slug)
        shown = display_name(slug, project.title if project is not None else None)
        open_children = project.open_subprojects if project is not None else []
        tree: Any = ("\n".join(f"{c.id} · {c.title} — {c.template}" + (f", {c.mode}" if c.mode else "")
                               for c in open_children) if open_children else UIMessage.PROJECT_STRUCTURE_TREE_EMPTY)
        return ProjectReply.of(UIMessage.PROJECT_STRUCTURE_SAVED, project=shown, tree=tree)

    @staticmethod
    def _stale(draft: ProjectDraft, message: UIMessage, **fields: str) -> ProjectDraftRefused:
        return ProjectDraftRefused(SaveRefusal.STALE, draft, ProjectReply.of(message, **fields))
