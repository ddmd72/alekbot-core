"""Hook 8's wiring (COACHING_PLATFORM_RFC §5.7): the worker's `project_fold` runner asks the hook the graph builds over the
registered coaching types, the coaching store and the one programme reader. That it is the no-op while no type is
registered is `tests/unit/coaching/test_coaching_fold_records.py`."""
from types import SimpleNamespace

import src.composition.application_graph as application_graph
from src.domain.coaching.registry import CoachingRegistry
from src.domain.coaching_hooks import FoldRecords
from src.domain.project_packages import ProjectPackages
from src.services.coaching.kept_texts import KeptTexts
from src.services.coaching.sitting_service import SittingService
from tests.support import prod_graph as production
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY


async def test_the_fold_runner_asks_the_hook_built_from_the_graphs_store_and_reader(monkeypatch):
    built = []

    async def hook(user_id, project, moment):
        return FoldRecords("toy")

    def build(registry, store, reader, folds):
        built.append((registry, store, reader))
        return hook

    monkeypatch.setattr(application_graph, "coaching_fold_records", build)
    graph = await production.build(monkeypatch)
    try:
        assert graph.app.worker_handler._tasks["project_fold"]._records is hook
    finally:
        await graph.app.shutdown()
    [(registry, store, reader)] = built
    assert reader._store is store and reader._registry is registry


def test_the_types_whose_handoff_is_written_anew_are_the_registered_ones():
    container = SimpleNamespace(workspace_service=object(), workspace_store=object(), prompt_content_store=None, project_texts=None,
                                project_awaiting_answers=None)
    for registry, packages in ((REGISTRY, {"learning"}), (CoachingRegistry.build([]), set())):
        fold = application_graph._project_fold_task(
            container, SimpleNamespace(store=None, packages=ProjectPackages(types={}, modules={}), sessions=SimpleNamespace(hints_stay=frozenset({"toy"}))),
            SimpleNamespace(factory=None),
            SimpleNamespace(coaching_registry=registry, coaching_store=None), SimpleNamespace(read=None))
        assert fold.side.handoff_anew == packages and fold.side.hints_stay == {"toy"}


def test_the_switch_of_what_a_fold_writes_is_read_at_each_fold(monkeypatch):
    container = SimpleNamespace(workspace_service=object(), workspace_store=object(), prompt_content_store=None, project_texts=None,
                                project_awaiting_answers=None)
    fold = application_graph._project_fold_task(
        container, SimpleNamespace(store=None, packages=ProjectPackages(types={}, modules={}), sessions=SimpleNamespace(hints_stay=frozenset())),
        SimpleNamespace(factory=None), SimpleNamespace(coaching_registry=REGISTRY, coaching_store=None),
        SimpleNamespace(read=None))
    for value, on in (("off", False), ("on", True)):
        monkeypatch.setenv("PROJECT_FOLD_TYPE_WRITES", value)
        assert fold.side.writes_on() is on


async def test_the_folds_writer_ends_a_sitting_by_the_kernels_service_and_keeps_its_text(monkeypatch):
    graph = await production.build(monkeypatch)
    try:
        writer = graph.app.worker_handler._tasks["project_fold"]._writes.__self__
        ends = writer._ends
        assert ends._store is writer._store and isinstance(ends._sittings, SittingService)
        assert isinstance(ends._keep.__self__, KeptTexts)
    finally:
        await graph.app.shutdown()
