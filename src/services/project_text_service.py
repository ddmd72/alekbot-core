"""ProjectTextService — drafts of a project's owner texts and their application on the owner's save (decision
`project_owner_texts_by_draft.md`, PROJECT_CHANNELS_RFC §11).

The Brief (an owner-only section of `state.md`) and `rules.md` bind every later session, so the bot only drafts them:
Smart on an owner turn (`propose_project_text`) or the fold (`owner_drafts`). `draft` checks a proposal and stores it as
a project draft of kind `brief` or `rules` under a fresh code; the caller shows the owner the exact text with a Save
button and the command. `apply` is the one write either text takes, the applier of those two kinds that
`ProjectDraftService.save` dispatches to, reached only by the owner: the Save click (`ProjectDraftSaveChoice`, the
clicker resolved by IAM and checked against the project) or `$project save CODE` (the owner's own chat command).

Draft (refused with `ProjectDraftRejected`, nothing stored): the shape (`proposal_problem`); the project must exist and
its type compose; for the Brief, `state.md` must hold the section and the replaced document may not add a structural
defect (`check_state`); the text must differ from the current one; the text and the reason pass the security check as
UNTRUSTED (the rules sit in the cached system prompt as the project's own text). The draft records its base: the
`rules.md` generation, or the digest of the Brief body.

Apply (refused with `ProjectDraftRefused`, nothing written; a missing draft is the save's own refusal): the project is
gone or has no channel; the security check again; the target changed since the draft (the generation or the digest differs, or the
write meets another generation). Then:
- rules: `WorkspaceService.replace_owner_file` under the generation read; the project block reads `rules.md` by its
  generation, so the next message carries it.
- Brief: `state.md` is rewritten with only that section replaced, under the generation read (one retry when another
  writer, the fold, landed in between). The fold never changes the Brief and re-applies its own writes over the live
  text, so this write needs no fold to be absent. The prompt carries the generation's snapshot, not the live file, so
  the snapshot's Brief is replaced too (`ProjectStorePort.replace_state_snapshot`, which bumps the revision the block is
  keyed by); while a fold's output is stored the snapshot is left to that fold's cut, which reads the live `state.md`,
  and the owner is told the text applies once the fold is done (`SAVED_NEXT_FOLD`).
The save deletes the draft after the write (`ProjectDraftService`); a failed delete is logged (a second save then finds
its base moved: stale).
"""
import secrets
from typing import TYPE_CHECKING, Callable, Optional, Tuple

from ..domain.exceptions import ProjectDraftRefused, ProjectDraftRejected, WorkspaceConflict
from ..domain.project import Project, SnapshotReplace
from ..domain.project_composition import BRIEF_HEADING
from ..domain.project_draft import (
    DraftOrigin,
    ProjectDraft,
    ProjectDraftKind,
    ProjectDraftStored,
    SaveOutcome,
    SaveRefusal,
)
from ..domain.project_files import project_folder
from ..domain.project_fold import check_state, replace_section_body, section_body
from ..domain.project_owner_text import OwnerTextPayload, OwnerTextTarget, proposal_problem, text_digest
from ..domain.project_packages import ProjectPackages
from ..domain.project_prompt import project_rules_path
from ..domain.project_template import STATE_FILE, ProjectTemplate, SectionClass, TemplateError
from ..domain.prompt_v3.security import TrustZone
from ..ports.project_store_port import ProjectStorePort
from ..ports.project_draft_repository import ProjectDraftRepository
from ..ports.security_port import SecurityPort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .workspace_service import WorkspaceService

OWNER_TEXT_ORIGIN = "owner_text"


def _draw_code() -> str:
    return secrets.token_hex(2)


class ProjectTextService:
    """See the module docstring. `workspace` makes the writes (its owner write and its background replace); `drafts` is
    the one project draft store."""

    def __init__(self, *, drafts: ProjectDraftRepository, store: ProjectStorePort, packages: ProjectPackages,
                 workspace_store: WorkspaceStorePort, workspace: "WorkspaceService", security: SecurityPort,
                 code_source: Callable[[], str] = _draw_code) -> None:
        self._drafts = drafts
        self._store = store
        self._packages = packages
        self._workspace_store = workspace_store
        self._workspace = workspace
        self._security = security
        self._code_source = code_source

    def brief_heading(self, project_type: str) -> str:
        """The heading of a type's owner-only section (`Brief`; `Standard` in an Area); the core's default for a type no
        package holds."""
        try:
            return self._packages.type_package(project_type).pack.brief_heading
        except TemplateError:
            return BRIEF_HEADING

    async def draft(self, user_id: str, slug: str, target: OwnerTextTarget, text: str, reason: str, *,
                    origin: DraftOrigin, fold_id: Optional[str] = None) -> ProjectDraftStored:
        """Check and store a draft (module docstring); `ProjectDraftRejected` with the one-line reason otherwise."""
        problem = proposal_problem(target, text, reason)
        if problem is not None:
            raise ProjectDraftRejected(problem)
        project = await self._store.get_project(user_id, slug)
        if project is None:
            raise ProjectDraftRejected(f"there is no project {slug}")
        template, heading = self._template(project)
        if target is OwnerTextTarget.RULES:
            current, generation = await self._read(user_id, project_rules_path(slug))
            base = str(generation)
        else:
            state, _ = await self._read(user_id, project_folder(slug) + STATE_FILE)
            current = self._brief_of(state, template, heading)
            base = text_digest(current)
            new_state = replace_section_body(state, template, heading, text) or state
            before = {(v.check, v.detail) for v in check_state(state, template)}
            added = [v for v in check_state(new_state, template) if (v.check, v.detail) not in before]
            if added:
                raise ProjectDraftRejected(f"the new text would break state.md: {added[0].detail}")
        if text.strip("\n") == current.strip("\n"):
            raise ProjectDraftRejected(f"the text is the same as the current {target.value}")
        await self._check(user_id, slug, text, reason, ProjectDraftRejected)
        draft = ProjectDraft(user_id=user_id, slug=slug, kind=ProjectDraftKind(target.value), origin=origin,
                             reason=reason, generation=project.session.generation, fold_id=fold_id,
                             payload=OwnerTextPayload(text=text, base=base, heading=heading))
        code = await self._drafts.store_draft(draft, self._code_source)
        if code is None:
            logger.error("[ProjectText] no free draft code for %s", user_id[:8])
            raise RuntimeError("could not allocate a draft code")
        logger.info("[ProjectText] drafted %s of %s for %s (%s)", target.value, slug, user_id[:8], origin.value)
        return ProjectDraftStored(code=code, draft=draft)

    async def apply(self, draft: ProjectDraft, code: str) -> SaveOutcome:
        """Write the `brief` or `rules` draft `code` (module docstring); `ProjectDraftRefused` otherwise. Backend errors
        propagate."""
        project = await self._store.get_project(draft.user_id, draft.slug)
        if project is None or project.bound_channel is None or project.archived is not None:
            raise ProjectDraftRefused(SaveRefusal.NO_PROJECT, draft)
        await self._check(draft.user_id, draft.slug, draft.payload.text, draft.reason, None, draft)
        if draft.kind is ProjectDraftKind.RULES:
            return await self._save_rules(draft.user_id, draft)
        return await self._save_brief(draft.user_id, code, draft, self._template(project)[0])

    # ------------------------------------------------------------------------------------------------ the writes

    async def _save_rules(self, user_id: str, draft: ProjectDraft) -> SaveOutcome:
        path = project_rules_path(draft.slug)
        _, generation = await self._read(user_id, path)
        if str(generation) != draft.payload.base:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft)
        try:
            await self._workspace.replace_owner_file(user_id, path, draft.payload.text, origin=OWNER_TEXT_ORIGIN,
                                                     expected_generation=generation)
        except WorkspaceConflict:
            raise ProjectDraftRefused(SaveRefusal.STALE, draft) from None
        return SaveOutcome.SAVED

    async def _save_brief(self, user_id: str, code: str, draft: ProjectDraft,
                          template: ProjectTemplate) -> SaveOutcome:
        path = project_folder(draft.slug) + STATE_FILE
        heading, text = draft.payload.heading, draft.payload.text
        for _ in range(2):
            state, generation = await self._read(user_id, path)
            body = section_body(state, template, heading)
            new_state = replace_section_body(state, template, heading, text)
            if body is None or new_state is None or text_digest(body) != draft.payload.base:
                raise ProjectDraftRefused(SaveRefusal.STALE, draft)
            try:
                await self._workspace.replace_background(user_id, path, new_state, origin=OWNER_TEXT_ORIGIN,
                                                         fold_id=f"owner:{code}", expected_generation=generation)
                break
            except WorkspaceConflict:
                continue
        else:
            logger.warning("[ProjectText] %s changed twice while the brief of %s was saved", path, user_id[:8])
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft)
        replaced = await self._store.replace_state_snapshot(
            user_id, draft.slug, lambda snapshot: replace_section_body(snapshot, template, heading, text))
        if replaced is SnapshotReplace.REPLACED:
            return SaveOutcome.SAVED
        logger.info("[ProjectText] snapshot of %s not replaced (%s); the next fold carries the brief", draft.slug,
                    replaced.value)
        return SaveOutcome.SAVED_NEXT_FOLD

    # ------------------------------------------------------------------------------------------------ helpers

    def _template(self, project: Project) -> Tuple[ProjectTemplate, str]:
        """The project's composed template and its owner-only section's heading (the Brief, under its type's name)."""
        try:
            template = self._packages.compose(project.slug, project.template,
                                              [(m.name, m.composition_params()) for m in project.modules])
        except TemplateError as e:
            logger.error("[ProjectText] template of %s not composed: %s", project.record_id, e)
            raise ProjectDraftRejected(f"the project's type could not be read: {e}") from e
        heading = next((s.heading for s in template.sections if s.section_class is SectionClass.OWNER_ONLY), None)
        if heading is None:
            raise ProjectDraftRejected("the project's type has no brief section")
        return template, heading

    @staticmethod
    def _brief_of(state: str, template: ProjectTemplate, heading: str) -> str:
        body = section_body(state, template, heading)
        if body is None:
            raise ProjectDraftRejected(f"state.md has no section '## {heading}' now; the next fold restores it")
        return body

    async def _read(self, user_id: str, path: str) -> Tuple[str, int]:
        """The live text and generation of a workspace file; ("", 0) when it is absent."""
        try:
            blob = await self._workspace_store.read(user_id, path)
        except FileNotFoundError:
            return "", 0
        return blob.data.decode("utf-8", errors="replace"), blob.entry.generation

    async def _check(self, user_id: str, slug: str, text: str, reason: str,
                     rejected: Optional[type], draft: Optional[ProjectDraft] = None) -> None:
        """The security check on the text and the reason, as UNTRUSTED: a draft raises `rejected` (the drafter
        fixes it); a save raises `ProjectDraftRefused(REJECTED)`."""
        for name, value in (("text", text), ("reason", reason)):
            try:
                result = await self._security.validate(value, context=f"project_text_{name}_user_{user_id[:8]}",
                                                       zone=TrustZone.UNTRUSTED)
                flagged = result.action_taken != "passed"
                detail = str(result.patterns_detected)
            except ValueError as e:       # the regex and composite adapters raise on HIGH and CRITICAL
                flagged, detail = True, str(e)
            if flagged:
                logger.warning("[ProjectText] %s of a draft for %s flagged: %s", name, slug, detail)
                if rejected is not None:
                    raise rejected(f"the {name} was flagged by the security check")
                raise ProjectDraftRefused(SaveRefusal.REJECTED, draft)

