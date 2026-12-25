"""Hook 7, what a coaching programme puts into the project block (COACHING_PLATFORM_RFC §5.7): that its project has pages
of its own. The host asks when it builds a generation's block.

A programme's project has its pages (`client/`), so the answer names that root (`PromptParts.read_root`): the block's
folder line then says that it stands beside the project's folder. No root record: no pages, and none is named. No text of
the programme's stands in the block (`decisions/coaching_texts_read_from_pages.md`): the unit's plan and the type's
reference texts are pages, read when a step needs them.

**A failed read raises**: whether there are pages is then not known, and the host, which catches it
(`ProjectPromptService`), runs the turn on a block that is neither held nor stored; the next turn asks again.

Public interface:
    PromptPartsReader(store, registry)
        .parts(user_id, project) -> PromptParts          the hook (`PromptPartsHook`); none for a project of no
                                                         registered coaching type, which costs no read
"""
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching_hooks import CLIENT_ROOT, PromptParts
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort


class PromptPartsReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry) -> None:
        self._store = store
        self._registry = registry

    async def parts(self, user_id: str, project: Project) -> PromptParts:
        if not self._registry.is_coaching(project.template):
            return PromptParts()
        root = await self._store.read_root(user_id, project.slug)
        return PromptParts(read_root=CLIENT_ROOT) if root is not None else PromptParts()
