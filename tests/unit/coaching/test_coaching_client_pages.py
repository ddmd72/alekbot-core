"""The `client/` pages service (COACHING_PLATFORM_RFC §5.3.3) over the store kit and the toy type, after writes through
the write tool: the pages render the records in force, the listings name the months and the attempts' gate folders,
`history <page>` groups every value of the page's attributes newest first and stops at `VIEW_MAX_BYTES`, and a
project with no programme or a path that is no page is refused with a tool note. Every value is invented."""
from datetime import timedelta

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.exceptions import WorkspaceRefused
from src.domain.workspace import VIEW_MAX_BYTES
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import MORNING, REGISTRY, World, item


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


def _pages(world: World, days: int = 0) -> ClientPagesService:
    reader = ProgrammeReader(world.store, REGISTRY, {toy.PACKAGE: world.services})
    return ClientPagesService(reader, world.store, clock=lambda: MORNING + timedelta(days=days, hours=2))


async def test_the_pages_show_the_records_in_force_each_line_led_by_its_id(world):
    await world.write("intake", item("set", attribute="self_view", value="toy view one"))
    await world.write("intake", item("set", attribute="bound_for", value="intake"))
    await world.write("intake", item("note", topic="footing", text="toy note text"))
    pages = _pages(world)
    about = await pages.read(USER, SLUG, "about.md")
    assert "val-1 value self_view · toy view one" in about           # a page shows the value whole, unquoted
    assert "bound_for" not in about
    assert "val-2 value bound_for" in await pages.read(USER, SLUG, "programme.md")
    assert "note-1 note topic footing · toy note text" in await pages.read(USER, SLUG, "notes.md")
    now = await pages.read(USER, SLUG, "now.md")
    assert now.startswith(texts.SUMMARY_HEADER) and texts.anchor_line("intake", "toy-intake", False) not in now


async def test_for_client_carries_no_standing_and_no_engagement(world):
    await world.write("intake", item("set", attribute="toy:level", fields={"grade": 2}, standing="stated"))
    await world.write("intake", item("set", attribute="engagement", value="toy engagement text"))
    page = await _pages(world).read(USER, SLUG, "for-client.md")
    assert "toy:level" in page and "standing" not in page and "toy engagement text" not in page


async def test_the_root_and_folder_listings_name_the_pages_months_and_type_pages(world):
    pages = _pages(world, days=40)
    root = await pages.listing(USER, SLUG, "")
    assert root[:6] == ("index.md", "now.md", "for-client.md", "about.md", "programme.md", "notes.md")
    assert "gear.md" in root and root[-2:] == ("sittings/", "evidence/")
    assert await pages.listing(USER, SLUG, "sittings/") == ("sittings/2027-03.md", "sittings/2027-04.md")


async def test_a_month_page_holds_that_months_evidence(world):
    await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 3, "side": "left"},
                                     about=["toy:level"]))
    pages = _pages(world, days=40)
    assert "ev-1 evidence toy:drill" in await pages.read(USER, SLUG, "evidence/2027-03.md")
    assert "ev-1 " not in await pages.read(USER, SLUG, "evidence/2027-04.md")


async def test_history_groups_a_pages_values_newest_first_and_filters_by_pattern(world):
    for text in ("toy view one", "toy view two", "toy view three"):
        await world.write("intake", item("set", attribute="self_view", value=text))
    pages = _pages(world)
    history = await pages.history(USER, SLUG, "about.md", "")
    lines = history.split("\n")
    assert lines[0] == texts.history_group("self_view", "")
    assert history.index("toy view three") < history.index("toy view two") < history.index("toy view one")
    only = await pages.history(USER, SLUG, "about.md", "VIEW TWO")
    assert "toy view two" in only and "toy view one" not in only


async def test_history_stops_at_the_view_budget_and_says_so(world):
    for n in range(130):
        await world.write("intake", item("set", attribute="self_view", value=f"toy view {n:03d} " + "toy " * 220))
    history = await _pages(world).history(USER, SLUG, "about.md", "")
    assert len(history.encode("utf-8")) <= VIEW_MAX_BYTES + len(texts.history_cut(VIEW_MAX_BYTES)) + 2
    assert history.rstrip("\n").endswith(texts.history_cut(VIEW_MAX_BYTES))
    assert "toy view 129" in history and "toy view 000" not in history


async def test_a_path_that_is_no_page_and_a_project_without_a_programme_are_refused(world):
    pages = _pages(world)
    for path in ("nothing.md", "evidence/unit-u9-a1/left-1.md", "evidence/2026-01.md"):
        with pytest.raises(WorkspaceRefused) as refused:
            await pages.read(USER, SLUG, path)
        assert refused.value.reason == "not_found"
    with pytest.raises(WorkspaceRefused) as no_root:
        await pages.read(USER, "another-slug", "index.md")
    assert str(no_root.value) == texts.NO_CLIENT_ROOT
    with pytest.raises(WorkspaceRefused):
        await pages.history(USER, SLUG, "now.md.bak", "")


async def test_a_type_page_is_rendered_by_the_type_from_the_records_in_force(world):
    await world.write("intake", item("add", attribute="toy:kit", fields={"item": "toy pad"}))
    assert await _pages(world).read(USER, SLUG, "gear.md") == "val-1 kit toy pad"


async def test_an_attempts_gate_pages_are_listed_and_read_through_the_service_with_the_conclusions_citation(world):
    """Review (P12): the gate pages through the service (§5.3.3): `evidence/` lists the attempt's folder, the folder
    lists its windows, and a window holds the attempt's evidence and says whether `unit_result` cites one of them."""
    from tests.support.coaching_store_kit import drill, value
    from src.domain.coaching.names import UNIT, UNIT_RESULT
    await world.kit.append(value("val-1", UNIT, {"id": "u1", "attempt": 1}, minute=0, by="engine"))
    await world.kit.append(drill("ev-1", minute=5, side="left"), drill("ev-2", minute=6, side="right"))
    await world.kit.append(value("val-2", UNIT_RESULT, {"unit": "u1", "attempt": 1, "result": "met"}, minute=9,
                                 by="toy:retest_check"))
    pages = _pages(world)
    assert "evidence/unit-u1-a1/" in await pages.listing(USER, SLUG, "evidence/")
    windows = await pages.listing(USER, SLUG, "evidence/unit-u1-a1/")
    assert windows == ("evidence/unit-u1-a1/left-1.md", "evidence/unit-u1-a1/right-1.md")
    left = await pages.read(USER, SLUG, "evidence/unit-u1-a1/left-1.md")
    assert texts.window_header(1, 1) in left and "ev-1 evidence toy:drill" in left and "ev-2 " not in left
    assert "toy question one" not in left                     # a gate page never shows `asked_text`
    assert "cited by val-2: no" in left
