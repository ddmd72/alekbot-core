"""Smart's record tools in a project run (decision project_catalogue_tool.md): `catalogue` and `learning` are declared on
every run of a project whose template has a catalogue or Learning, owner turn and background run alike (one tool list
per generation), never in the main chat and never for a project with neither; a call lands in the project's registry
with the run's provenance; once the run declares a record tool, the workspace refuses a text write to its registry."""
from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.project_history_reader import ProjectHistoryReader
from src.composition.project_setup import project_registries_source
from src.domain.agent import AgentStatus
from src.domain.project import AttachedModule
from src.domain.project_catalogue_texts import CATALOGUE_TOOL, LEARNING_TOOL
from src.domain.run_project import run_project_of, run_project_scope
from src.services.project_prompt_service import ProjectPromptService
from src.services.project_registry_guard import ProjectRegistryGuard
from src.services.project_session_service import ProjectSessionService
from src.services.workspace_service import WorkspaceService
from src.services.coaching_types.learning.words_ledger_service import WordsLedgerService
from src.composition.coaching_setup import learning_run_hooks
from tests.support.firestore_eval import EvalDb
from tests.support.scripted_llm import ScriptedLLM, tool_results, tools
from tests.unit.agents.core.test_smart_project_cache_prefix import (
    OWN, SETTING, SLUG, USER, ZONE, _owner_message, _system_message,
)
from tests.unit.agents.core.turn_key_world import KEY, HistorySessions, ProjectPromptBuilder
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

MATERIALS = f"projects/{SLUG}/materials.md"
HEAD = "# MA<n> · name · aliases · ref · use · description · status · first_seen · last_updated · provenance\n"
MATERIALS_MODULE = AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use"]})


class _World:
    def __init__(self) -> None:
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.workspace = InMemoryWorkspaceStore()
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: KEY)
        packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        self.prompts = ProjectPromptService(self.store, self.workspace, nonce_key=b"k" * 32,
                                            registries=project_registries_source(packages))
        guard = ProjectRegistryGuard(self.store, packages)
        self.service = WorkspaceService(self.workspace, registry_ledger=guard.ledger_for,
                                        registry_template=guard.catalogues)
        # learner_record's own service and Learning's hooks 1 and 2, as composition wires them (P8)
        self.words = WordsLedgerService(self.workspace, guard.catalogues)
        self.reader = ProjectHistoryReader(HistorySessions([]), self.sessions)

    async def run(self, message, *steps):
        llm = ScriptedLLM([*steps, tools(("deliver_response", {"response": "Roof first."}))])
        agent = smart_rig_for(self, llm)
        with run_project_scope(run_project_of(message.context)):
            response = await agent.execute(message)
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
        return llm


def smart_rig_for(world: _World, llm):
    from tests.support.tool_e2e import smart_rig
    return smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                     user_timezone=ZONE, project_prompts=world.prompts, workspace_service=world.service,
                     turn_key_source=lambda: KEY, project_run_hooks=learning_run_hooks(world.words, None))


async def _world(*modules: AttachedModule) -> _World:
    w = _World()
    await w.sessions.create_project(USER, SLUG, "goal", SETTING, modules=list(modules))
    return w


def _names(llm) -> list:
    return [t["name"] for t in llm.requests[0].tools]


async def test_an_owner_turn_and_a_background_run_both_declare_the_record_tools():
    world = await _world(MATERIALS_MODULE, AttachedModule(name="learning"))
    owner = _names(await world.run(_owner_message(OWN[0])))
    background = _names(await world.run(_system_message()))
    assert owner == background
    assert CATALOGUE_TOOL in owner and LEARNING_TOOL in owner


async def test_a_project_without_a_catalogue_or_learning_and_the_main_chat_declare_none():
    bare = _names(await (await _world()).run(_owner_message(OWN[0])))
    assert CATALOGUE_TOOL not in bare and LEARNING_TOOL not in bare and "workspace" in bare
    main = _names(await (await _world(MATERIALS_MODULE)).run(_owner_message(OWN[0], project=False)))
    assert CATALOGUE_TOOL not in main and LEARNING_TOOL not in main


async def test_only_learning_declares_only_its_tool():
    names = _names(await (await _world(AttachedModule(name="learning"))).run(_owner_message(OWN[0])))
    assert LEARNING_TOOL in names and CATALOGUE_TOOL not in names


async def test_a_record_call_lands_with_the_runs_provenance_and_the_workspace_refuses_the_registry():
    world = await _world(MATERIALS_MODULE)
    world.workspace.seed(USER, MATERIALS, HEAD)
    add = {"kind": "materials", "op": "add", "name": "Roofing felt quote", "ref": "https://example.org/felt",
           "use": "price the roof"}
    insert = {"command": "insert", "path": MATERIALS, "insert_line": -1, "insert_text": "MA2 · x"}
    llm = await world.run(_system_message(), tools((CATALOGUE_TOOL, add), ("workspace", insert)))
    results = dict(tool_results(llm))
    assert results[CATALOGUE_TOOL].startswith("Tool note: added MA1 to materials.md")
    assert "use catalogue to add or change a record" in results["workspace"]
    (line,) = [x for x in world.workspace.live_text(USER, MATERIALS).split("\n") if x.startswith("MA")]
    assert line.startswith("MA1 · Roofing felt quote · - · https://example.org/felt · price the roof · - · active · ")
    assert line.endswith(" · worker")   # the delivered task's run


async def test_the_owners_turn_records_the_owners_word_and_learning_lands_in_its_file():
    world = await _world(MATERIALS_MODULE, AttachedModule(name="learning"))
    material = {"kind": "materials", "op": "add", "name": "Shed plan", "ref": "drive:dr1:abc"}
    review = {"kind": "review", "op": "add", "item": "Shed roof pitch", "key_idea": "felt needs a slope"}
    llm = await world.run(_owner_message(OWN[1]), tools((CATALOGUE_TOOL, material), (LEARNING_TOOL, review)))
    results = dict(tool_results(llm))
    assert results[CATALOGUE_TOOL].startswith("Tool note: added MA1") and results[CATALOGUE_TOOL].endswith(" · owner")
    assert results[LEARNING_TOOL].startswith("Tool note: added Q1 to review.md")
    assert world.workspace.versions_of(USER, f"projects/{SLUG}/review.md")[-1].origin == "chat"


async def test_a_template_that_does_not_compose_ships_neither_the_tools_nor_the_procedure_naming_them():
    from src.composition.project_setup import project_skill_source

    world = await _world(MATERIALS_MODULE, MATERIALS_MODULE)   # one kind twice: the texts read, the template refuses
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    world.prompts = ProjectPromptService(world.store, world.workspace, project_skill_source(packages),
                                         nonce_key=b"k" * 32, registries=project_registries_source(packages))
    context = await world.prompts.load(USER, SLUG)
    assert context.registries == () and not context.has_skill
    assert "catalogue tool" not in context.block
    assert CATALOGUE_TOOL not in _names(await world.run(_owner_message(OWN[0])))


async def test_a_generation_whose_prefix_predates_the_tools_keeps_the_workspace_writing_its_registries():
    """The stored prefix wins for the whole generation (§5.3): stored before the tools existed, it declares none, and
    the workspace then checks the registry's lines as before instead of pointing to a tool the run does not have."""
    from src.services.project_prefix_service import ProjectPrefixService

    class _Degraded(ProjectPrefixService):
        async def prefix_for(self, user_id, slug, candidate, *, degraded=False):
            return await super().prefix_for(user_id, slug, candidate, degraded=True)

    world = await _world(MATERIALS_MODULE)
    world.workspace.seed(USER, MATERIALS, HEAD)
    world.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=b"k" * 32,
                                         prefixes=ProjectPrefixService(world.store))
    assert CATALOGUE_TOOL not in _names(await world.run(_owner_message(OWN[0])))   # the prefix, stored without them
    packages = load_project_packages(PROJECT_PACKAGES_ROOT)
    world.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=b"k" * 32,
                                         prefixes=_Degraded(world.store), registries=project_registries_source(packages))
    line = "MA1 · Shed plan · - · drive:dr1:abc · - · - · active · 2026-12-08 · 2026-12-08 · owner"
    insert = {"command": "insert", "path": MATERIALS, "insert_line": -1, "insert_text": line}
    llm = await world.run(_owner_message(OWN[1]), tools(("workspace", insert)))
    assert CATALOGUE_TOOL not in _names(llm)
    assert dict(tool_results(llm))["workspace"].startswith("inserted 1 line")
