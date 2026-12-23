"""What the client asked to work on, brought and likes (`requests`, `material`, `interests`) is a list each
(COACHING_PLATFORM_RFC §5.2.3): written through the coach's tool, a second entry erases none and one is ended alone; the
summary, the pages and a sitting's plan know each by its id."""
import pytest

from src.domain.coaching.facts import Facts
from src.domain.coaching.names import HOW_COACHED, INTERESTS, MATERIAL, REQUESTS, EntryStatus
from src.domain.coaching.pages import about_page, for_client_page
from src.domain.coaching.projection import DocName
from src.domain.coaching.strands import ASKED_MAX, HOW_MAX
from src.domain.coaching.summary import RunKind, SummaryInput, render_summary
from src.domain.coaching.switches import Switches
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, SLUG, USER, value
from tests.unit.coaching.write_world import World, item

LISTS = ((REQUESTS, "req"), (MATERIAL, "mat"), (INTERESTS, "like"))


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


async def _held(world, name):
    read = await world.store.read_projection(USER, SLUG, (name,))
    doc = read.docs.get(DocName(name))
    return tuple(doc.values) if doc is not None else ()


async def _two(world, name, prefix):
    """Two entries, the first of them ended."""
    for text in ("toy one", "toy two"):
        answer = await world.write("client_message", item("add", attribute=name, value=text))
        assert not answer.failed, answer.text
    ended = await world.write("client_message", item("set", attribute=name, key=f"{prefix}-1", fields={"status": "ended"}))
    assert not ended.failed, ended.text


@pytest.mark.parametrize("name, prefix", LISTS)
async def test_a_second_entry_erases_none_and_one_is_ended_alone(world, name, prefix):
    await _two(world, name, prefix)
    assert {v.key: (v.fields["text"], v.status) for v in await _held(world, name)} == {
        f"{prefix}-1": ("toy one", EntryStatus.ENDED.value), f"{prefix}-2": ("toy two", EntryStatus.OPEN.value)}


@pytest.mark.parametrize("name", [name for name, _ in LISTS])
async def test_a_write_that_names_no_entry_is_refused_and_changes_nothing(world, name):
    await world.write("client_message", item("add", attribute=name, value="toy one"))
    answer = await world.write("client_message", item("set", attribute=name, value="toy two"))
    assert answer.failed and f"{name} is a list: add" in answer.text
    assert [v.fields["text"] for v in await _held(world, name)] == ["toy one"]


async def test_the_summary_names_the_open_ones_by_their_ids_and_the_pages_say_which_ended(world):
    values = {}
    for name, prefix in LISTS:
        await _two(world, name, prefix)
        values[name] = await _held(world, name)
    d = toy.descriptor()
    text = render_summary(SummaryInput(descriptor=d, switches=Switches(), facts=Facts(DAY, values=values)), RunKind.CHAT).text
    assert 'requests: req-2 "toy two"; interests: like-2 "toy two"' in text and "toy one" not in text
    for page in (about_page(values, d), for_client_page(values, d)):
        for name, prefix in LISTS:
            [first] = [line for line in page.split("\n") if f"{name}:{prefix}-1 " in line]
            [second] = [line for line in page.split("\n") if f"{name}:{prefix}-2 " in line]
            assert "ended" in first and "ended" not in second


# ----------------------------------------------------------------------------- the client's own words, whole


LONG = "toy start " + "toy middle " * 15 + "but never toy end"            # what turns it round stands at its end


def _said(name, prefix, *texts_):
    return {name: tuple(value(f"val-{n}", name, {"text": text}, key=f"{prefix}-{n}", status="open")
                        for n, text in enumerate(texts_, 1))}


def _summary(values, kind=RunKind.CHAT):
    return render_summary(SummaryInput(descriptor=toy.descriptor(), switches=Switches(), facts=Facts(DAY, values=values)), kind)


def _line(summary, start):
    return next((line for line in summary.text.split("\n") if line.startswith(start)), "")


@pytest.mark.parametrize("kind", list(RunKind))
def test_every_run_reads_a_long_wish_on_how_to_be_coached_to_its_end(kind):
    assert f'wish-1 "{LONG}"' in _line(_summary(_said(HOW_COACHED, "wish", LONG), kind), "HOW")


@pytest.mark.parametrize("kind", list(RunKind))
def test_wishes_past_their_budget_are_left_out_whole_and_the_line_after_them_says_so(kind):
    summary = _summary(_said(HOW_COACHED, "wish", LONG, "toy " * 300, LONG, "toy short"), kind)
    line = _line(summary, "HOW")
    assert line.endswith(f'coached: wish-1 "{LONG}" · wish-3 "{LONG}" · wish-4 "toy short"') and len(line) <= HOW_MAX
    assert "section `with the client` was cut" in summary.text and "with the client" in summary.cut


def test_a_wish_longer_than_the_whole_budget_leaves_the_line_that_says_where_it_is():
    summary = _summary(_said(HOW_COACHED, "wish", "toy " * 300))
    assert _line(summary, "HOW") == "" and "section `with the client` was cut" in summary.text


def test_an_open_request_is_whole_or_named_by_its_id_and_the_other_groups_stay():
    liked = _said(INTERESTS, "like", "toy theme")
    whole = _line(_summary(_said(REQUESTS, "req", LONG, LONG) | liked), "ASKED FOR")
    assert whole.count(f'"{LONG}"') == 2 and whole.endswith('interests: like-1 "toy theme"')
    summary = _summary(_said(REQUESTS, "req", LONG, "toy " * 300, "toy short", "toy fourth") | liked)
    line = _line(summary, "ASKED FOR")
    assert f'req-1 "{LONG}" · req-3 "toy short" · req-2: too long to show here, whole on that page · 1 more; interests' in line
    assert len(line) <= ASKED_MAX and "asked for" not in summary.cut


def test_a_reminder_reads_the_open_wishes_and_no_request():
    ended = {HOW_COACHED: (value("val-9", HOW_COACHED, {"text": "toy over"}, key="wish-9", status="ended"),)}
    assert "HOW" not in _summary(ended, RunKind.REMINDER).text
    text = _summary(_said(HOW_COACHED, "wish", "toy one") | _said(REQUESTS, "req", "toy ask"), RunKind.REMINDER).text
    assert text.endswith('HOW → client/about.md · wants to be coached: wish-1 "toy one"') and "toy ask" not in text


def test_a_request_at_the_edge_of_the_room_never_pushes_another_group_out():
    """One character more and it goes by its id: every request and the interests keep their place at every length."""
    shown = set()
    for length in range(640, 900, 5):
        summary = _summary(_said(REQUESTS, "req", "y" * length, "toy short") | _said(INTERESTS, "like", "toy theme"))
        line = _line(summary, "ASKED FOR")
        assert "req-1" in line and "req-2" in line and line.endswith('interests: like-1 "toy theme"'), length
        assert len(line) < ASKED_MAX and "asked for" not in summary.cut, length
        shown.add("y" * length in line)
    assert shown == {True, False}


@pytest.mark.parametrize("kind", list(RunKind))
def test_wishes_that_outgrow_their_room_show_the_newest_and_leave_out_the_oldest(kind):
    values = {HOW_COACHED: tuple(value(f"val-{n}", HOW_COACHED, {"text": f"toy {n} " + "y" * 200}, minute=n, key=f"wish-{n}",
                                       status="open") for n in range(1, 7))}
    summary = _summary(values, kind)
    line = _line(summary, "HOW")
    assert [f"wish-{n}" in line for n in range(1, 7)] == [False, False, False, True, True, True]
    assert line.index("wish-6") < line.index("wish-5") < line.index("wish-4") and len(line) <= HOW_MAX
    assert "section `with the client` was cut" in summary.text and "client/now.md holds it whole" in summary.text
