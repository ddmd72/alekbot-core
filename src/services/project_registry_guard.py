"""ProjectRegistryGuard — which registry of a project a workspace path is (PROJECT_CHANNELS_RFC §5.7), so the workspace
tool checks the lines a write brings to it with the fold's own reader (`project_registry.check_written_lines`), and the
project's composed template, so the record tools find the registries they write (`catalogues`), and the course pack a
Learning profile's language selects (`course_pack`).

Why at the write. A registry line the fold cannot read used to surface only at the next fold, as a check the fold's
answer had to repair, long after the turn that wrote it. The agent that writes the line is the one that can fix it, so
the tool refuses the write and says which line and which shape. A catalogue's and Learning's records are now written by
the record tools, which build the line in code (decision `project_catalogue_tool.md`); the line check still guards a
registry the workspace tool writes.

A Learning project's course map is held at the write the same way (invariant 1, `course_record_write`): the workspace
tool checks a write to the targets registry `ledger_for` names (at most three slots, each an item of the project's map,
`targets_write_problems`), and refuses any command on `course_map.md` of a project whose template (`catalogues`) keeps
a targets registry, since only code writes the map (`WorkspaceService._refuse_course_map`).

A path is a registry when it is `projects/<slug>/<file>` of a project the user has and `<file>` is one of the registries
of that project's composed template. Anything else (no such project, a template that does not compose, any other file)
is not judged: None, and the write goes through as before. A template that does not compose is logged, since the fold
refuses that project too.
"""
from typing import FrozenSet, Optional

from ..domain.course_pack import CoursePack
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import LedgerFile, ProjectTemplate, TemplateError
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger

_PROJECTS_FOLDER = "projects"


class ProjectRegistryGuard:
    """The registry declaration (`LedgerFile`) a workspace path names, or None; a project's composed template."""

    def __init__(self, store: ProjectStorePort, packages: ProjectPackages) -> None:
        self._store = store
        self._packages = packages

    @property
    def projects(self) -> ProjectStorePort:
        """The project store the guard reads, for the workspace's other project reads (composition,
        `build_workspace_service`)."""
        return self._store

    @property
    def coaching_types(self) -> FrozenSet[str]:
        """The project types whose pack says `coaching: true` (`ProjectPackages.coaching_types`), for the skill
        filter's coaching class (composition, `SkillService`)."""
        return self._packages.coaching_types()

    async def mode_of(self, user_id: str, slug: str) -> Optional[str]:
        """The project's current mode (the last entry of its mode history), None when it has none or no such project."""
        project = await self._store.get_project(user_id, slug)
        return project.mode if project is not None else None

    def stage_level(self, project_type: str, mode: str) -> Optional[str]:
        """The level a project's mode corrects up to (the type's `stage_corrects`); None for a type with no table or a
        mode it does not list."""
        try:
            return self._packages.type_package(project_type).pack.stage_corrects.get(mode)
        except Exception:
            return None

    def course_pack(self, project_type: str, language: str) -> Optional[CoursePack]:
        """The course pack of `project_type` serving a profile's `language` (`ProjectPackages.course_pack`), for the
        seed a Learning profile write triggers (`WorkspaceService`); None when none serves it."""
        return self._packages.course_pack(project_type, language)

    async def ledger_for(self, user_id: str, path: str) -> Optional[LedgerFile]:
        """The registry `path` (a workspace path, no `workspace:` prefix) is, in the user's project; None otherwise."""
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != _PROJECTS_FOLDER:
            return None
        slug, relative = parts[1], "/".join(parts[2:])
        template = await self.catalogues(user_id, slug)
        if template is None:
            return None
        return next((ledger for ledger in template.registries() if ledger.path == relative), None)

    async def catalogues(self, user_id: str, slug: str) -> Optional[ProjectTemplate]:
        """The user's project's composed template, whose registries (its catalogues, Learning's files) the record tools
        write; None when there is no such project or its template does not compose (logged)."""
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return None
        try:
            return self._packages.compose(project.slug, project.template,
                                          [(m.name, m.composition_params()) for m in project.modules])
        except TemplateError as e:
            logger.warning("[ProjectRegistry] %s: the template does not compose; its registries are not judged: %s",
                           slug, e)
            return None
