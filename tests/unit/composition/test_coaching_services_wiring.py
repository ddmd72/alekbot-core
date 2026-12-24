"""The types' services are built once and shared (COACHING_PLATFORM_RFC §5.5.8, §5.7), on the real application graph:
with the toy registered, the programme reader, the `client/` pages, the kernel's after-write dispatch and the engine's
reader hold one mapping, built once from the graph's own stores; with no type registered it is empty and the graph
serves nothing of the kernel's."""
from dataclasses import dataclass
from typing import Any, List

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import ServicesDeps, TypeEntry, build_coaching_services
from src.domain.coaching.validation import TypeAssets
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.engine_reader import EngineReader
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support import graph_walk, prod_graph
from tests.support.shipped_coaching_types import take_registration_back


@dataclass
class Holders:
    dispatch: List[Any]
    engine: List[Any]
    readers: List[Any]
    pages: List[Any]


def _holders(app: Any) -> Holders:
    found = Holders([], [], [], [])
    kinds = ((AfterWriteDispatch, found.dispatch), (EngineReader, found.engine), (ProgrammeReader, found.readers),
             (ClientPagesService, found.pages))
    for node in graph_walk.walk(app):
        for cls, into in kinds:
            if isinstance(node.obj, cls):
                into.append(node.obj)
    return found


@pytest.mark.slow
async def test_with_a_type_registered_every_holder_has_the_one_mapping(monkeypatch):
    built: List[ServicesDeps] = []

    def services(deps: ServicesDeps) -> toy.ToyServices:
        built.append(deps)
        return toy.ToyServices()

    monkeypatch.setattr(coaching_setup, "COACHING_TYPES", (TypeEntry(toy.PACKAGE, lambda data: toy.descriptor(), services),))
    monkeypatch.setattr(coaching_setup, "_host_assets",
                        lambda packages, entries: {toy.PACKAGE: TypeAssets(skills=toy.SKILLS, texts=toy.TEXTS)})
    graph = await prod_graph.build(monkeypatch)
    try:
        app = graph.app
        assert len(built) == 1                                      # one instance per process, for every programme
        assert built[0].workspace_store is app.container.workspace_store is not None
        held = _holders(app)
        [reader], [dispatch], [engine] = held.readers, held.dispatch, held.engine
        assert held.pages and all(p._reader is reader for p in held.pages)      # `client/` reads through the one reader
        assert list(reader._services) == [toy.PACKAGE]
        assert dispatch._services is reader._services and engine._services is reader._services
    finally:
        await graph.app.shutdown()


@pytest.mark.slow
async def test_with_no_type_registered_the_mapping_is_empty_and_there_are_no_client_pages(monkeypatch):
    take_registration_back(monkeypatch)
    graph = await prod_graph.build(monkeypatch)
    try:
        held = _holders(graph.app)
        [reader], [dispatch], [engine] = held.readers, held.dispatch, held.engine
        assert reader._services == {} and held.pages == []
        assert dispatch._services is reader._services and engine._services is reader._services
    finally:
        await graph.app.shutdown()


def test_a_type_without_io_of_its_own_brings_no_services():
    deps = ServicesDeps(projects=object(), workspace_store=None, registry_guard=object())
    entries = (TypeEntry("toy", lambda data: toy.descriptor()), TypeEntry("other", lambda data: toy.descriptor(), lambda d: d))
    assert build_coaching_services(deps, entries) == {"other": deps}
