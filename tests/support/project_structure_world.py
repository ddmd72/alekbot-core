"""The world of a subprojects test (cards SP7, SP8): the Area "Home at 12 Oak Street" (slug `oak-street`, mode
`area-topic`, bound to the channel `C0PROJ1`) with two topics and a recurring check in its state file, over
`ManagementWorld`, with the structure service and the save that dispatches the three structure kinds to it."""
from datetime import datetime, timezone

from src.domain.project_draft import ProjectDraftKind
from src.domain.subproject import subproject_state_path
from src.domain.project_fold import insert_items, item_lines
from src.domain.project_proposal import NewProject
from src.services.project_draft_service import ProjectDraftService
from src.services.project_structure_service import ProjectStructureService
from tests.support.project_management_world import BRIEF, MAIN, P1, PACKAGES, U, ManagementWorld, in_project, project_binding

SLUG = "oak-street"
STATE = f"projects/{SLUG}/state.md"
S1_FILE = subproject_state_path(SLUG, "S1")
PLACE = in_project(SLUG, P1)
AREA = PACKAGES.compose(SLUG, "area")
SHED = dict(title="Garden shed", aliases=["shed"], description="A dry garden shed, felt 10 m2",
            project_type="goal", mode="goal-dispatcher", mode_reason="The shed is clear and so is the way to it.",
            brief="Purpose: a dry shed.\nDone when: the roof is on.", moves=[], reason="The shed is a goal of its own.")


class Oak:
    """The world with the Area's record, its channel and its state file, and the structure service over them."""

    def __init__(self, world: ManagementWorld) -> None:
        self.world = world
        self.codes = [f"k7{i:02d}" for i in range(1, 30)]
        self.service = ProjectStructureService(
            store=world.store, packages=PACKAGES, drafts=world.drafts, workspace=world.commands._workspace,
            workspace_store=world.ws, manager=world.service,
            clock=lambda: datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc))
        kinds = (ProjectDraftKind.SUBPROJECT, ProjectDraftKind.RESTRUCTURE, ProjectDraftKind.CLOSE_SUBPROJECT)
        self.saves = ProjectDraftService(world.drafts, {kind: self.service for kind in kinds})
        # The kinds the management service applies, for the changes of a part and the close with its parts.
        self.manage = ProjectDraftService(world.drafts, {ProjectDraftKind.MODE: world.service,
                                                         ProjectDraftKind.RENAME: world.service,
                                                         ProjectDraftKind.ARCHIVE: world.service})

    async def start(self) -> "Oak":
        world = self.world
        world.codes[:] = self.codes
        made = await world.commands.create_unbound(U, SLUG, NewProject(
            project_type="area", modules=(), brief=BRIEF, execution=MAIN, title="Home at 12 Oak Street",
            mode="area-topic"))
        assert made.done
        await world.adapter.save(project_binding(P1, U, SLUG))
        await world.store.set_bound_channel(U, SLUG, P1)
        text = world.ws.live_text(U, STATE)
        text = insert_items(text, AREA, "Topics", ["T3 · garden shed · topics/garden-shed.md", "T4 · gutters · -"])
        text = insert_items(text, AREA, "Recurring checks", ["RC1 · clean the gutters · 6m · -"])
        world.ws.seed(U, STATE, text)
        return self

    async def record(self):
        return await self.world.store.get_project(U, SLUG)

    def topics(self):
        return [i for i, _ in item_lines(self.world.ws.live_text(U, STATE), AREA, "Topics")]

    async def propose(self, **over):
        return await self.service.propose_subproject(U, PLACE, **{**SHED, **over})

    async def press(self, stored):
        return await self.saves.save(U, stored.code)


KITCHEN = dict(title="Kitchen garden", aliases=["veg beds"], description="Raised beds by the south fence",
               project_type="goal", mode="goal-shaping", mode_reason="The family has not chosen the beds yet.",
               brief="Purpose: a kitchen garden.\nDone when: the beds are planted.", moves=[],
               reason="The kitchen garden is a goal of its own.")
FENCE = dict(title="Fence", aliases=[], description="A new fence on the north side", project_type="goal",
             mode="goal-dispatcher", mode_reason="The fence is clear.", brief="Purpose: a fence.", moves=[],
             reason="The fence is a goal of its own.")


async def three_parts(oak: "Oak") -> None:
    """S1 Garden shed and S2 Kitchen garden open, S3 Fence opened and closed as reached with its summary."""
    for fields in (SHED, KITCHEN, FENCE):
        await oak.press(await oak.propose(**fields))
    summary = dict(done="The posts are set.", result="A fence on the north side.", ending="Finished in autumn.")
    await oak.press(await oak.service.propose_close_subproject(
        U, PLACE, subproject="S3", outcome="reached", summary=summary, reason="The fence stands."))
