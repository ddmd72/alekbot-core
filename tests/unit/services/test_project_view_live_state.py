"""The projects specialist's `project_view` reads the project's live `state.md`, not the generation's snapshot: a Brief
the owner saved mid-session (written to the live file only; the snapshot takes it at the fold) shows at once. It is a
tool result, not the project's cached prompt, so the read costs no cache."""
import pytest

from src.domain.project_catalogue import section_text
from src.domain.project_files import project_folder
from src.domain.project_fold import replace_section_body
from src.domain.project_template import STATE_FILE
from tests.support.project_management_world import BRIEF, PACKAGES, SLUG, U, ManagementWorld, new_args, primary

NEW_BRIEF = "Purpose: a herb bed and a cold frame by May.\nDone when: both are planted.\nOut of scope: -\nConstraints: -"
STATE = project_folder(SLUG) + STATE_FILE


@pytest.fixture
async def world(kit_db):
    return await ManagementWorld(kit_db).start()


async def test_the_view_shows_the_brief_saved_mid_session_while_the_snapshot_keeps_the_old_one(world):
    await world.service.propose_new_project(U, primary(), **new_args())
    await world.saves.save(U, "ab12")
    template = PACKAGES.compose(SLUG, "goal", [("learning", {})])
    live = world.ws.live_text(U, STATE)
    world.ws.seed(U, STATE, replace_section_body(live, template, "Brief", NEW_BRIEF))   # the owner's Brief save

    view = await world.service.project_view(U, primary(), SLUG)
    assert f"Brief (state.md as it stands now: a saved Brief at once, the rest as of the last fold):\n{NEW_BRIEF}" in view and BRIEF not in view
    assert section_text(await world.store.get_state_snapshot(U, SLUG), "Brief") == BRIEF


async def test_a_project_without_a_live_state_file_shows_empty_sections(world):
    await world.existing()
    view = await world.service.project_view(U, primary(), SLUG)
    assert "Passport (state.md as it stands now: a saved Brief at once, the rest as of the last fold):\n-" in view and "Brief (state.md as it stands now: a saved Brief at once, the rest as of the last fold):\n-" in view
