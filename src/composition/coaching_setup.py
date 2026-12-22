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
| `learning_feed` | hook 6: a tutor call bound to an open Learning project gets the project's block, its opening and the `learnt_phrases` call-local tool | `VoiceCallSetupService` |
"""
from typing import Optional, Tuple

from ..adapters.filesystem_project_template_loader import load_yaml_text
from ..domain.coaching_hooks import Feed, FeedHook, LifecycleEvent, LifecycleHook, no_feed, no_lifecycle
from ..domain.coaching_types.learning.course_pack import CoursePack, parse_packs
from ..domain.coaching_types.learning.tutor_lesson_opening import OPENING_FIELD
from ..domain.coaching_types.learning.voice_learnt_phrases import learnt_phrases_tool
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import ProjectType
from ..domain.voice_mode import VoiceMode
from ..services.coaching_types.learning.tutor_binding_service import TutorBindingService
from ..services.coaching_types.learning.tutor_call_service import TutorCallService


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


def learning_feed(tutor_calls: Optional[TutorCallService]) -> FeedHook:
    """Hook 6's Learning part: a tutor call (`name`: the call's mode) bound to an open Learning project is a lesson, fed
    the project's block (appended to the instructions as data), its opening (the slug and the must-say list, kept on
    the call-kind record under `OPENING_FIELD` for the call's end) and, when it carries the learnt list, the
    `learnt_phrases` call-local tool with it (the relay declares and answers it from the config). Any other call, and
    a tutor call with no bound open project (`call_context` None, its failures included), gets nothing. The no-op
    default without the tutor call service (no workspace)."""
    if tutor_calls is None:
        return no_feed

    async def feed(user_id: str, name: str) -> Optional[Feed]:
        if name != VoiceMode.TUTOR.value:
            return None
        tutor = await tutor_calls.call_context(user_id)
        if tutor is None:
            return None
        return Feed(block=tutor.block, opening={OPENING_FIELD: tutor.opening.to_record()},
                    tools=(learnt_phrases_tool(tutor.learnt),) if tutor.learnt is not None else ())

    return feed
