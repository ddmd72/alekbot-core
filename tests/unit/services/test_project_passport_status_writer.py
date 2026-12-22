"""The public Passport writer (`ProjectCommandService.passport_status_writer`, COACHING_PLATFORM_RFC §5.4.5, §5.7):
the status line of a project's Passport set in the live `state.md` and in the snapshot, stamped as a status write; a
missing project, a Passport with no status line and a failed read leave everything as it is and never raise."""
import pytest

from src.domain.project_command import parse_project_command
from src.domain.project_fold import passport_status
from src.domain.project_files import STATUS_ORIGIN
from tests.support.project_management_world import P1, PACKAGES, U, ManagementWorld

SLUG = "toy-drills"
PATH = f"projects/{SLUG}/state.md"
TEMPLATE = PACKAGES.compose(SLUG, "goal", [])


@pytest.fixture
async def world(kit_db):
    w = await ManagementWorld(kit_db).start()
    await w.commands.run(U, "slack", P1, "channel", parse_project_command(f"project {SLUG} goal-dispatcher"))
    return w


def _with_status(state: str, status: str) -> str:
    head = "## Passport\nWritten by code at the first fold."
    assert head in state
    return state.replace(head, f"## Passport\nname: {SLUG}\ntype: goal\nstatus: {status}\nlast fold: 2026-11-10")


async def _folded(world, status: str) -> None:
    text = _with_status(world.files()[PATH], status)
    world.ws.seed(U, PATH, text, origin="background:project_fold")
    await world.store.replace_state_snapshot(U, SLUG, lambda snapshot: _with_status(snapshot, status))


async def test_the_writer_sets_the_status_line_in_the_file_and_the_snapshot_stamped_as_a_status_write(world):
    await _folded(world, "active")
    await world.commands.passport_status_writer(U, SLUG, "paused")
    assert passport_status(world.files()[PATH], TEMPLATE) == "paused"
    assert world.ws.versions_of(U, PATH)[-1].origin == STATUS_ORIGIN
    assert passport_status(await world.store.get_state_snapshot(U, SLUG), TEMPLATE) == "paused"


async def test_a_passport_that_already_says_it_is_not_written_again(world):
    await _folded(world, "paused")
    before = len(world.ws.versions_of(U, PATH))
    await world.commands.passport_status_writer(U, SLUG, "paused")
    assert len(world.ws.versions_of(U, PATH)) == before


async def test_a_never_folded_passport_and_a_missing_project_are_left_alone(world):
    before = world.files()
    await world.commands.passport_status_writer(U, SLUG, "paused")
    await world.commands.passport_status_writer(U, "no-such-project", "paused")
    assert world.files() == before


async def test_a_failed_project_read_is_logged_and_never_raised(world, monkeypatch, caplog):
    await _folded(world, "active")

    async def down(user_id, slug):
        raise RuntimeError("store down")
    monkeypatch.setattr(world.store, "get_project", down)
    await world.commands.passport_status_writer(U, SLUG, "paused")
    assert passport_status(world.files()[PATH], TEMPLATE) == "active"
    assert "not written, the project was not read" in caplog.text
