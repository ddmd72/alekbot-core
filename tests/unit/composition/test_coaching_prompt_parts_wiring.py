"""Hook 7's wiring (COACHING_PLATFORM_RFC §5.7): the project basis builds it over the registered coaching types and the
coaching store, and the graph's one project prompt service asks it. With no type registered it is the no-op; here the toy
type stands in the registry."""
from types import SimpleNamespace

import src.composition.project_setup as project_setup
from src.config.environment import EnvironmentConfig
from src.domain.coaching_hooks import PromptPart, PromptParts, no_prompt_parts
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from tests.fixtures.coaching_types import toy
from tests.support import prod_graph as production
from tests.support.firestore_eval import EvalDb
from tests.support.shipped_coaching_types import take_registration_back
from tests.unit.coaching.write_world import REGISTRY
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore


async def test_the_basis_reads_the_coaching_store_for_a_registered_types_project_and_is_a_no_op_with_none(monkeypatch):
    take_registration_back(monkeypatch)
    assert project_setup.build_project_basis(EvalDb(), EnvironmentConfig()).prompt_parts is no_prompt_parts
    monkeypatch.setattr(project_setup, "build_coaching_kernel", lambda packages, packs=None: REGISTRY)
    basis = project_setup.build_project_basis(EvalDb(), EnvironmentConfig())
    asked = []

    async def read_root(user_id, slug):
        asked.append((user_id, slug))

    monkeypatch.setattr(basis.coaching_store, "read_root", read_root)
    assert await basis.prompt_parts("u1", SimpleNamespace(slug="balance-drills", template=toy.PACKAGE)) == PromptParts()
    assert asked == [("u1", "balance-drills")]


async def test_the_graphs_project_prompt_service_asks_the_basis_hook(monkeypatch):
    async def hook(user_id, project):
        return PromptParts((PromptPart("toy_plan", "what the toy plans", f"for {project.slug}"),), ("toy_plan=1",))

    monkeypatch.setattr(project_setup, "coaching_prompt_parts", lambda registry, store: hook)
    graph = await production.build(monkeypatch)
    try:
        await graph.app.projects.sessions.create_project("u1", "balance-drills", "journal", ProjectExecutionSetting(
            provider="claude", tier=PerformanceTier.PERFORMANCE))
        service = graph.app.container.project_prompts
        monkeypatch.setattr(service, "_workspace", InMemoryWorkspaceStore())        # the bucket is the network's
        ctx = await service.load("u1", "balance-drills")
        assert "for balance-drills" in ctx.block and ctx.block_holds == ("toy_plan=1",)
    finally:
        await graph.app.shutdown()
