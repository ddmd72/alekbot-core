"""The coaching types' wiring (COACHING_PLATFORM_RFC §4.1, §6.2): what a type package brings to the host, built here,
the one place outside the types that imports them. Learning is the only type; it is not registered as a coaching
programme in this build (`project_setup.REGISTERED_COACHING_TYPES`), so its projects are refused at creation and at
reopen, and what is wired here serves the projects that still exist.

A type package imports from the kernel only its api (wall rule 2), never the hooks' shapes: the small adapters here
turn Learning's own parts into the hooks' callables (`domain/coaching_hooks.py`), each built where the host service
that calls it is built.

| Function | What it gives | Host service |
|---|---|---|
| `learning_packs` | Learning's course packs, parsed from the plain text the loader carries (`TypePackage.pack_files`): a pack that does not parse refuses startup (§6.2 rows 1, 10, 24) | `build_project_basis` |
| `learning_lifecycle` | hook 5: a close releases the voice tutor's binding to the project, whatever its type (owner decision R3) | `ProjectCommandService` |
"""
from typing import Optional, Tuple

from ..adapters.filesystem_project_template_loader import load_yaml_text
from ..domain.coaching_hooks import LifecycleEvent, LifecycleHook, no_lifecycle
from ..domain.coaching_types.learning.course_pack import CoursePack, parse_packs
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import ProjectType
from ..services.coaching_types.learning.tutor_binding_service import TutorBindingService


def learning_packs(packages: ProjectPackages) -> Tuple[CoursePack, ...]:
    """Learning's course packs, parsed from its package's `packs/` text; none when no Learning package is loaded.
    TemplateError (startup refused) when a pack does not parse or two claim one name."""
    package = packages.types.get(ProjectType.LEARNING)
    return parse_packs(package.pack_files, load_yaml_text) if package is not None else ()


def learning_lifecycle(binding: Optional[TutorBindingService]) -> LifecycleHook:
    """Hook 5's Learning part: a close releases the voice tutor's binding to the closed project (`release` never
    raises); a create and a reopen do nothing. The no-op default without the binding service (no user repository)."""
    if binding is None:
        return no_lifecycle

    async def lifecycle(event: LifecycleEvent, user_id: str, slug: str, project_type: str) -> None:
        if event is LifecycleEvent.CLOSED:      # the voice tutor's binding goes with its project (owner, R3)
            await binding.release(user_id, slug)

    return lifecycle
