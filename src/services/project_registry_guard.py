"""ProjectRegistryGuard — which registry of a project a workspace path is (PROJECT_CHANNELS_RFC §5.7), so the workspace
tool checks the lines a write brings to it with the fold's own reader (`project_registry.check_written_lines`).

Why at the write. A registry line the fold cannot read used to surface only at the next fold, as a check the fold's
answer had to repair, long after the turn that wrote it. The agent that writes the line is the one that can fix it, so
the tool refuses the write and says which line and which shape.

A path is a registry when it is `projects/<slug>/<file>` of a project the user has and `<file>` is one of the registries
of that project's composed template. Anything else (no such project, a template that does not compose, any other file)
is not judged: None, and the write goes through as before. A template that does not compose is logged, since the fold
refuses that project too.
"""
from typing import Optional

from ..domain.project_packages import ProjectPackages
from ..domain.project_template import LedgerFile, TemplateError
from ..ports.project_store_port import ProjectStorePort
from ..utils.logger import logger

_PROJECTS_FOLDER = "projects"


class ProjectRegistryGuard:
    """The registry declaration (`LedgerFile`) a workspace path names, or None."""

    def __init__(self, store: ProjectStorePort, packages: ProjectPackages) -> None:
        self._store = store
        self._packages = packages

    async def ledger_for(self, user_id: str, path: str) -> Optional[LedgerFile]:
        """The registry `path` (a workspace path, no `workspace:` prefix) is, in the user's project; None otherwise."""
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != _PROJECTS_FOLDER:
            return None
        slug, relative = parts[1], "/".join(parts[2:])
        project = await self._store.get_project(user_id, slug)
        if project is None:
            return None
        try:
            template = self._packages.compose(project.slug, project.template,
                                              [(m.name, m.composition_params()) for m in project.modules])
        except TemplateError as e:
            logger.warning("[ProjectRegistry] %s: the template does not compose; the write is not checked: %s",
                           slug, e)
            return None
        return next((ledger for ledger in template.registries() if ledger.path == relative), None)
