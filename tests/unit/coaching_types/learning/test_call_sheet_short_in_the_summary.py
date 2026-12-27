"""The sheet of a lesson's call under each message (`strands.py`, `views.py`, COACHING_PLATFORM_RFC §5.6.2): what the call is
for, what it looks for and what is still open, never the sheet itself, which stands whole where nothing is cut. Over the
store kit. Every value is invented."""
import pytest

from src.composition.coaching_setup import ServicesDeps, learning_services
from src.domain.coaching.summary import SUMMARY_MAX
from src.domain.coaching_types.learning.strands import call_sheet
from src.domain.coaching_types.learning.views import SHEET_BUDGET, SHEET_SECTION
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.programme_reader import ProgrammeReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_state_in_the_chat import ENDED, TWO
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

WIDE = "ж"
MOST = {"call_gives": WIDE * 300, "situation": WIDE * 2000, "settled": WIDE * 300, "by_ear": WIDE * 400, "manner": WIDE * 300,
        "pace": "slow", "look_for": [{"id": f"G0{n}", "moment": WIDE * 300} for n in range(1, 4)],
        "teach": [{"point": WIDE * 300, "model": WIDE * 300, "cue": WIDE * 300}] * 2}
WHOLE = ("Toy scene.", "Toy moment two.", "Toy manner.")


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


async def _now_page(world):
    services = learning_services(ServicesDeps(world.host.projects, world.host.store, world.host.guard))
    reader = ProgrammeReader(world.store, REGISTRY, {"learning": services})
    return await ClientPagesService(reader, world.store, clock=world.clock).read(USER, SLUG, "now.md")


async def test_an_open_lesson_says_what_its_call_is_for_and_looks_for_and_where_the_whole_stands(world):
    await world.wrote((await world.turn()).lesson("open", call_sheet=TWO))
    note = (await world.turn()).note
    assert f'call_gives: "{TWO["call_gives"]}"' in note and "look_for: G01, G02" in note and "client/now.md" in note
    assert not any(part in note for part in WHOLE)


async def test_after_the_lesson_what_the_call_left_open_is_said_beside_it(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", call_sheet=TWO, **ENDED))
    note = (await world.turn()).note
    assert "with nothing on record since its day: G02" in note and "look_for: G01, G02" in note
    assert not any(part in note for part in WHOLE)


async def test_where_nothing_is_cut_the_sheet_stands_whole(world):
    await world.wrote((await world.turn()).lesson("open", call_sheet=TWO))
    page = await _now_page(world)
    assert all(part in page for part in WHOLE)


async def test_a_sheet_at_every_limit_takes_the_room_of_nothing_else(world):
    await world.wrote((await world.turn()).lesson("open", call_sheet=MOST))
    turn = await world.turn()
    assert len(turn.note) < SUMMARY_MAX and "was cut" not in turn.note
    assert len(call_sheet(turn.start.programme.facts).encode()) < SHEET_BUDGET and SHEET_SECTION.whole is not None
