"""What a type's page reads beside the facts (`src/services/coaching/page_reads.py`, COACHING_PLATFORM_RFC §5.3.3,
§5.5.5): each kind of read reaches the renderer, within its bound, only when that page is opened; a run's start performs
none of them; startup refuses a read of anything the type does not declare. On the toy's `sides.md`, over the store
kit. Every value is invented."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import coaching_kernel
from src.domain.coaching import summary_texts as texts
from src.domain.coaching.api import Page, PageExtra, PageRead, PageSource, ProgrammeRef
from src.domain.coaching.facts import Facts
from src.domain.coaching.names import RecordKind
from src.domain.coaching.records import PackCopy, PackPart
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_calls import CommitNames, CommitWrites
from src.domain.coaching.validation import TypeAssets, descriptor_problems, services_problems
from src.domain.coaching_hooks import ProjectRun, ProjectView
from src.domain.project_template import TemplateError
from src.domain.exceptions import WorkspaceRefused
from src.services.coaching import client_pages, page_reads
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.page_reads import Once, read_page_extra
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, drill, env, value
from tests.unit.coaching.write_world import DAY, MORNING, Clock, World

ASSETS = TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)
PAGED = toy.paged_descriptor()
REGISTRY = CoachingRegistry.build([TypeRegistration(PAGED, assets=ASSETS)])
COURSE = ProgrammeRef(USER, SLUG)


@pytest.fixture
async def world(kit_db):
    w = World(kit_db)
    await w.root()
    return w


def _pages(world, days=0):
    reader = ProgrammeReader(world.store, REGISTRY, {toy.PACKAGE: world.services})
    return ClientPagesService(reader, world.store, clock=lambda: MORNING + timedelta(days=days, hours=2))


async def _open(world, days=0):
    return (await _pages(world, days).read(USER, SLUG, "sides.md")).split("\n")[:-1]


async def _copied(world, serves="start", version=1, minute=0, **parts):
    """A pack copy with its parts, written as the kernel's commit writes them."""
    def apply(reads):
        rid = f"pc-{reads.allocate('pack_copy')}"
        copy = PackCopy(envelope=env(rid, RecordKind.PACK_COPY, DAY, minute, by="engine"), pack="balance",
                        pack_version=version, serves=serves, parts=tuple(parts))
        return CommitWrites(records=(copy,), pack_parts=tuple(PackPart(p, r) for p, r in parts.items()))
    await world.store.commit(USER, SLUG, CommitNames(counters=("pack_copy",)), apply)


async def _filled(world):
    await world.kit.append(value("val-901", "toy:skill_label", {"label": "new"}, key="heel-walk"),
                           value("val-902", "toy:skill_label", {"label": "shaky"}, minute=1, key="one-leg"),
                           drill("ev-901", on=DAY), drill("ev-902", on=DAY + timedelta(days=10)),
                           replace(drill("ev-903", on=DAY + timedelta(days=9)), evidence_kind="toy:remark",
                                   fields={"text": "toy remark"}),
                           replace(drill("ev-904", on=DAY + timedelta(days=15)), evidence_kind="toy:remark",
                                   fields={"text": "toy remark"}))
    await _copied(world, **{"drills-left": ({"id": "D1"}, {"id": "D2"})})
    world.services.log = ({"id": "row-1"},)


async def test_the_page_shows_what_each_of_its_reads_gave_and_no_more(world):
    await _filled(world)
    assert await _open(world, days=15) == [      # the drill of day 0 and the remark of day 9 are past their windows
        "label heel-walk new", "label one-leg shaky", "toy:drill ev-902", "toy:remark ev-904", "drills-left D1",
        "drills-left D2", "log row-1"]
    assert world.services.log_asked == [(COURSE, "log", page_reads.PAGE_READ_LIMIT + 1)]
    assert "toy:drill ev-901" in await _open(world, days=14)               # the window's first day is in it
    assert "toy:remark ev-904" not in await _open(world, days=14)          # nothing of a later day


async def test_an_empty_programme_opens_the_page_with_nothing_read(world):
    assert await _open(world) == [""]
    await _copied(world, **{"drills-left": ({"id": "D1"},)})
    await world.kit.append(value("val-901", "frame", {"value": "toy:first_stand"}, by="plan"))
    await _copied(world, serves="toy:first_stand", version=2, minute=5, **{"drills-right": ({"id": "D9"},)})
    assert await _open(world) == ["drills-right D9"]                    # the copy that serves the frame in force


async def test_a_read_over_its_limit_gives_the_first_and_the_page_says_so(world, monkeypatch):
    monkeypatch.setattr(page_reads, "PAGE_READ_LIMIT", 1)
    monkeypatch.setattr(client_pages, "PAGE_READ_LIMIT", 1)
    await _filled(world)
    lines = await _open(world)
    assert "label heel-walk new" in lines and not any("one-leg" in line for line in lines)
    assert lines[-1] == texts.page_cut(("toy:skill_label",), 1) and "log row-1" in lines
    world.services.log = ({"id": "row-1"}, {"id": "row-2"})
    lines = await _open(world)
    assert lines[-1] == texts.page_cut(("toy:skill_label", "log"), 1) and "log row-1" in lines and "log row-2" not in lines


async def test_a_record_this_version_cannot_show_still_tells_a_cut_page(world, monkeypatch):
    """The key left out may be the readable one: the page holds one label and says there are more."""
    monkeypatch.setattr(page_reads, "PAGE_READ_LIMIT", 1)
    monkeypatch.setattr(client_pages, "PAGE_READ_LIMIT", 1)
    await _filled(world)
    world.kit.raw("coaching_current/toy:skill_label/keys")["one-leg"]["values"][0]["kind"] = "a later kind"
    lines = await _open(world)
    assert "label heel-walk new" in lines and lines[-1] == texts.page_cut(("toy:skill_label",), 1)


async def test_a_page_costs_its_own_reads_and_another_page_none_of_them(world):
    await _filled(world)
    world.kit.meter.take()
    await _pages(world).read(USER, SLUG, "gear.md")
    plain = world.kit.meter.take()
    await _open(world)
    # two keys; four evidence records from the first day on; one copy and its part; the one it does not name costs nothing
    assert world.kit.meter.take() == plain + 2 + 4 + 1 + 1
    assert len(world.services.log_asked) == 1


async def test_a_runs_start_performs_no_page_read(world, monkeypatch):
    """The same start with and without the page, and none of the reads a page makes."""
    await _filled(world)
    plain = CoachingRegistry.build([TypeRegistration(toy.descriptor(), assets=ASSETS)])
    context = {"current_message_parts": [SimpleNamespace(text="Toy answer one.")]}
    run = ProjectRun(user_id=USER, owner_present=True, context=context, zone="Europe/Berlin", run_origin="chat")
    costs = []
    for registry in (plain, REGISTRY):
        kernel = coaching_kernel(registry, world.store, {toy.PACKAGE: world.services}, clock=Clock())
        world.kit.meter.take()
        start = await kernel.hooks.run_start(ProjectView(slug=SLUG, project_type=toy.PACKAGE), run)
        assert start.summary
        costs.append(world.kit.meter.take())
    assert costs[1] <= costs[0]                     # the second start finds the day's contact written
    assert world.services.log_asked == []

    async def refused(*args, **kwargs):
        raise AssertionError("a page's read at a run's start")

    monkeypatch.setattr(world.store, "values_by_key", refused)
    monkeypatch.setattr(world.store, "read_pack_part", refused)
    await kernel.hooks.run_start(ProjectView(slug=SLUG, project_type=toy.PACKAGE), run)


async def test_a_failed_read_fails_the_page(world):
    async def down(programme, name, limit):
        raise RuntimeError("toy ledger down")
    world.services.ledger = down
    with pytest.raises(RuntimeError, match="toy ledger down"):
        await _open(world)
    facts = (await ProgrammeReader(world.store, REGISTRY).read(USER, SLUG, toy.PACKAGE, DAY, DAY)).facts
    with pytest.raises(ValueError, match="no services read the ledger 'log'"):
        await read_page_extra(world.store, None, COURSE, toy.SIDES_PAGE.reads, facts, DAY, Once())
    assert await read_page_extra(world.store, None, COURSE, (), facts, DAY, Once()) == PageExtra()


# ----------------------------------------------------------------------------- the declaration

def _reading(*reads):
    page = Page("sides.md", lambda facts, extra: "", reads=reads)
    return replace(PAGED, views=replace(PAGED.views, pages=toy.VIEWS.pages + (page,)))


@pytest.mark.parametrize("reads, problem", [
    ((PageRead(PageSource.ATTRIBUTE, "toy:level"),), "'toy:level' is no attribute of open keys (the facts hold every other)"),
    ((PageRead(PageSource.ATTRIBUTE, "toy:mood"),), "'toy:mood' is no attribute of open keys (the facts hold every other)"),
    ((PageRead(PageSource.ATTRIBUTE, "toy:skill_label", days=3),), "'toy:skill_label': a window of days is for evidence alone"),
    ((PageRead(PageSource.EVIDENCE, "toy:hop", days=3),), "undeclared evidence kind 'toy:hop'"),
    ((PageRead(PageSource.EVIDENCE, "toy:drill"),), "'toy:drill': a window of 1 to 140 days"),
    ((PageRead(PageSource.EVIDENCE, "toy:drill", days=141),), "'toy:drill': a window of 1 to 140 days"),
    ((PageRead(PageSource.PACK_PART, "drills"),), "the pack has no part 'drills'"),
    ((PageRead(PageSource.PACK_PART, "drills-<side>"),), "the pack has no part 'drills-<side>'"),
    ((PageRead(PageSource.LEDGER, "log"),) * 2, "'ledger log' is read twice"),
])
def test_startup_refuses_a_read_of_what_the_type_does_not_declare(reads, problem):
    assert descriptor_problems(_reading(*reads), ASSETS) == (f"page sides.md: reads: {problem}",)


def test_the_toys_page_is_clean_and_its_ledger_is_one_its_services_name():
    assert descriptor_problems(PAGED, ASSETS) == ()
    services = toy.ToyServices()
    assert services_problems(PAGED, services) == ()
    services.ledger_names = ()
    [problem] = services_problems(PAGED, services)
    assert problem == "a page reads the ledger 'log', which the services do not name"
    with pytest.raises(TemplateError, match="toy: its pages read log and it brings no services"):
        coaching_kernel(REGISTRY, store=None)


async def test_a_types_pages_in_a_folder_are_listed_in_it_and_the_root_names_the_folder_once(world):
    pages = tuple(Page(name, lambda facts, extra: "") for name in ("sides.md", "toy-parts/one.md", "toy-parts/two.md"))
    paged = replace(PAGED, views=replace(PAGED.views, pages=pages))
    registry = CoachingRegistry.build([TypeRegistration(paged, assets=ASSETS)])
    served = ClientPagesService(ProgrammeReader(world.store, registry, {toy.PACKAGE: world.services}), world.store,
                                clock=lambda: MORNING)
    top = await served.listing(USER, SLUG, "")
    assert [name for name in top if name.startswith(("sides", "toy-"))] == ["sides.md", "toy-parts/"]
    assert await served.listing(USER, SLUG, "toy-parts/") == ("toy-parts/one.md", "toy-parts/two.md")
    with pytest.raises(WorkspaceRefused):
        await served.listing(USER, SLUG, "toy-others/")


async def test_what_falls_due_is_read_the_earliest_first_however_long_ago_it_was_set(world):
    for n, (key, days) in enumerate((("heel-walk", 40), ("one-leg", 5), ("side-step", 60))):
        await world.kit.append(value(f"val-90{n}", "toy:skill_label", {"label": "new", "again": DAY + timedelta(days=days)},
                                     minute=n, key=key))
    await world.kit.append(value("val-910", "toy:skill_label", {"label": "new"}, minute=8, key="toe-stand"))
    read = PageRead(PageSource.DUE_VALUES, "toy:skill_label")
    facts = Facts(day=DAY + timedelta(days=200))                                    # long after the last was written
    extra = await read_page_extra(world.store, None, COURSE, (read,), facts, DAY, Once())
    assert [v.key for v in extra.values["toy:skill_label"]] == ["one-leg", "heel-walk", "side-step"] and extra.cut == ()


async def test_a_read_of_what_falls_due_stops_at_its_limit_and_says_so(world, monkeypatch):
    monkeypatch.setattr("src.services.coaching.page_reads.DUE_READ_LIMIT", 2)
    for n in range(4):
        await world.kit.append(value(f"val-90{n}", "toy:skill_label", {"label": "new", "again": DAY + timedelta(days=n)},
                                     minute=n, key=f"step-{n}"))
    world.kit.meter.take()
    read = PageRead(PageSource.DUE_VALUES, "toy:skill_label")
    extra = await read_page_extra(world.store, None, COURSE, (read,), Facts(day=DAY), DAY, Once())
    assert [v.key for v in extra.values["toy:skill_label"]] == ["step-0", "step-1"]
    assert extra.cut == ("toy:skill_label",) and world.kit.meter.take() == 3


@pytest.mark.parametrize("read, problem", [
    (PageRead(PageSource.DUE_VALUES, "toy:check_result"), "'toy:check_result' declares no date its values fall due on"),
    (PageRead(PageSource.DUE_VALUES, "toy:skill_label", days=14), "'toy:skill_label': a window of days is for evidence alone"),
    *((read, "'toy:skill_label': the keys of a line are for a read of what falls due, and made by the kernel") for read in (
        PageRead(PageSource.ATTRIBUTE, "toy:skill_label", line_keys=lambda line: ()),
        PageRead(PageSource.DUE_VALUES, "toy:skill_label", keys=("one-leg",)))),
])
def test_startup_refuses_a_read_of_what_never_falls_due(read, problem):
    assert descriptor_problems(_reading(read), ASSETS) == (f"page sides.md: reads: {problem}",)
