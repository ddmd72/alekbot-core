"""The workspace's project gate (PROJECT_INBOX_RFC §4.2, §5 S5) and its read twin (owner decision 2026-12-14).

Writes: a model command changes a project's folder `projects/<x>/` only in a run of that project; every other
run is refused, the main chat included. Reads: a run bound to a project reads its own folder and everything that
belongs to no project, never another project's folder; a run of no project reads every folder. Background writes and
the owner's save are never gated. The owner's project list is read only for a command that touches a foreign folder,
at most once per execution; a failed read refuses the command.

The run's project is a property of the execution (`domain.run_project`): set by `BaseAgent.process` and the queued-task
worker, read only where the rule applies. A service-level test opens the scope itself (`_run`); an agent-level test
goes through `process`, as production does, and the readers' own code is never told the project.

The owner Alex has two projects, "Dry garden shed" and "Herb bed"; `projects/recipes/` is a plain subfolder, no project.
"""
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock

import pytest

from src.domain.agent import AgentStatus
from src.domain.exceptions import WorkspaceRefused
from src.domain.llm import ToolCall
from src.domain.project import PROJECT_RUN_SLUG_KEY
from src.domain.run_project import current_run_project, run_project_scope
from src.domain.workspace import (
    FOREIGN_PROJECT,
    WorkspaceCall,
    WorkspaceReferences,
    foreign_folder,
    parse_workspace_path,
    path_project,
)
from src.infrastructure.workspace_tools import WorkspaceSession, make_workspace_handler
from src.services.workspace_service import WorkspaceService
from tests.support.scripted_llm import ScriptedLLM, text, tool_results, tools
from tests.support.tool_e2e import FixedProjectPrompts, smart_message, smart_rig
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

ALEX = "alex"
SHED, HERB = "dry-garden-shed", "herb-bed"
PROJECTS = frozenset({SHED, HERB})
SHED_NOTES = f"projects/{SHED}/notes.md"
HERB_NOTES = f"projects/{HERB}/notes.md"
HERB_OLD = f"projects/{HERB}/old.md"
RECIPES = "projects/recipes/basil.md"            # a subfolder that names no project
TOP_LEVEL = "projects/watering.md"               # a top-level projects/ file
REFERENCE = "references/springfield-shops.md"


class Slugs:
    """The owner's project list as the gate reads it: counts the reads; `fail` raises instead."""

    def __init__(self, fail: bool = False) -> None:
        self.reads = 0
        self.fail = fail

    async def __call__(self, user_id: str) -> frozenset:
        self.reads += 1
        if self.fail:
            raise RuntimeError("project store down")
        assert user_id == ALEX
        return PROJECTS


def _world(slugs: Optional[Slugs] = None):
    store = InMemoryWorkspaceStore()
    for path, text_ in ((SHED_NOTES, "Roof felt: ordered."), (HERB_NOTES, "Basil: sown."), (RECIPES, "Pesto."),
                        (TOP_LEVEL, "Water at dusk."), (REFERENCE, "The hardware shop on Main Street.")):
        store.seed(ALEX, path, text_)
    store.seed(ALEX, HERB_OLD, "first")
    store.seed(ALEX, HERB_OLD, "second")
    slugs = slugs or Slugs()
    return WorkspaceService(store, project_slugs=slugs), store, slugs


def _call() -> WorkspaceCall:
    return WorkspaceCall(user_id=ALEX, origin="chat", fire_key=None, known={})


async def _run(svc: WorkspaceService, room: Optional[str], command: str, args: Dict[str, Any]):
    """One workspace command in an execution bound to `room` (None: a run of no project)."""
    with run_project_scope(room):
        return await svc.run(_call(), command, args)


def _versions(store: InMemoryWorkspaceStore) -> Dict[str, int]:
    return {path: len(items) for (_, path), items in store.objects.items()}


# --- the rule, in the domain ------------------------------------------------------------------------------------

@pytest.mark.parametrize("path,expected", [
    (HERB_NOTES, HERB), (f"projects/{HERB}/files/plan.pdf", HERB), (f"projects/{HERB}/", HERB),
    (TOP_LEVEL, None), ("projects/", None), ("", None), (REFERENCE, None), ("scratch/herb-bed/a.md", None),
])
def test_the_project_folder_a_path_lies_in(path, expected):
    assert path_project(path) == expected


@pytest.mark.parametrize("path,room,writing,expected", [
    (HERB_NOTES, None, True, HERB),          # the main chat writes no project's folder
    (HERB_NOTES, SHED, True, HERB),          # nor does another project's run
    (HERB_NOTES, HERB, True, None),          # the project's own run does
    (HERB_NOTES, None, False, None),         # a run of no project reads every folder
    (HERB_NOTES, SHED, False, HERB),         # a bound run reads no other project's folder
    (HERB_NOTES, HERB, False, None),
    (TOP_LEVEL, SHED, True, None), (REFERENCE, SHED, False, None),
])
def test_which_folder_the_gate_would_check(path, room, writing, expected):
    assert foreign_folder(path, room, writing=writing) == expected


@pytest.mark.parametrize("kwargs", [
    {"writable": True, "by_model": True, "room": None},
    {"writable": True, "by_model": True, "room": SHED},
    {"room": SHED},
    {"room": SHED, "allow_folder": True},
])
def test_parse_refuses_another_projects_folder(kwargs):
    raw = f"projects/{HERB}/" if kwargs.get("allow_folder") else f"workspace:{HERB_NOTES}"
    with pytest.raises(WorkspaceRefused) as refused:
        parse_workspace_path(raw, projects=PROJECTS, **kwargs)
    assert refused.value.reason == FOREIGN_PROJECT


@pytest.mark.parametrize("raw,kwargs", [
    (HERB_NOTES, {"writable": True, "by_model": True, "room": HERB}),
    (HERB_NOTES, {"writable": True}),                                   # a background write
    (HERB_NOTES, {}),                                                   # a read by a run of no project
    (HERB_NOTES, {"room": HERB}),
    (RECIPES, {"writable": True, "by_model": True, "room": SHED}),      # a subfolder that is no project
    (TOP_LEVEL, {"writable": True, "by_model": True}),
    (SHED_NOTES, {"room": SHED}),
])
def test_parse_lets_everything_else_through(raw, kwargs):
    assert parse_workspace_path(raw, projects=PROJECTS, **kwargs) == raw


def test_without_the_project_list_nothing_is_gated():
    assert parse_workspace_path(HERB_NOTES, writable=True, by_model=True, room=SHED) == HERB_NOTES


# --- writes (S5) --------------------------------------------------------------------------------------------------

FOREIGN_WRITES = [
    ("create", {"path": f"projects/{HERB}/new.md", "content": "x"}),
    ("str_replace", {"path": HERB_NOTES, "old_str": "sown", "new_str": "up"}),
    ("insert", {"path": HERB_NOTES, "insert_line": -1, "insert_text": "x"}),
    ("delete", {"path": HERB_NOTES}),
    ("rename", {"path": HERB_NOTES, "new_path": "references/herbs.md"}),      # the source
    ("rename", {"path": REFERENCE, "new_path": f"projects/{HERB}/shops.md"}),  # the destination
    ("copy", {"path": f"projects/{HERB}/shops.md", "source": REFERENCE}),     # the destination
    ("restore", {"path": HERB_OLD, "generation": "GEN"}),
]


def _args(store: InMemoryWorkspaceStore, args: Dict[str, Any]) -> Dict[str, Any]:
    if args.get("generation") == "GEN":
        return {**args, "generation": str(store.versions_of(ALEX, HERB_OLD)[0].generation)}
    return args


@pytest.mark.parametrize("room", [None, SHED], ids=["main-chat", "other-project"])
@pytest.mark.parametrize("command,args", FOREIGN_WRITES)
async def test_every_mutating_command_on_another_projects_folder_is_refused(room, command, args):
    svc, store, _ = _world()
    before = _versions(store)

    result = await _run(svc, room, command, _args(store, args))

    assert result.failed and result.text.startswith("Tool error: ")
    assert f"projects/{HERB}/" in result.text and "Nothing was changed." in result.text
    assert _versions(store) == before


@pytest.mark.parametrize("command,args", FOREIGN_WRITES)
async def test_the_same_commands_pass_in_the_projects_own_run(command, args):
    svc, store, _ = _world()

    result = await _run(svc, HERB, command, _args(store, args))

    assert not result.failed, result.text


@pytest.mark.parametrize("command,args", [
    ("create", {"path": "projects/recipes/thyme.md", "content": "Thyme tea."}),
    ("str_replace", {"path": RECIPES, "old_str": "Pesto", "new_str": "Pesto genovese"}),
    ("create", {"path": "projects/compost.md", "content": "Turn weekly."}),
    ("insert", {"path": TOP_LEVEL, "insert_line": -1, "insert_text": "Not at noon."}),
])
@pytest.mark.parametrize("room", [None, SHED])
async def test_a_subfolder_that_is_no_project_and_a_top_level_file_are_written(room, command, args):
    svc, _, slugs = _world()

    result = await _run(svc, room, command, args)

    assert not result.failed, result.text
    assert slugs.reads == (1 if "recipes" in args["path"] else 0)   # read only to learn `recipes` is no project


async def test_the_refusal_says_whose_the_path_is_and_points_nowhere_else():
    svc, _, _ = _world()
    bound = (await _run(svc, SHED, "str_replace", {"path": HERB_NOTES, "old_str": "sown", "new_str": "up"})).text
    unbound = (await _run(svc, None, "delete", {"path": HERB_NOTES})).text
    read = (await _run(svc, SHED, "view", {"path": HERB_NOTES})).text

    assert bound == (f"Tool error: {HERB_NOTES} belongs to another project ({HERB}), and this run works only on its own "
                     f"project ({SHED}): it reads and changes no other project's files. Nothing was changed.")
    assert unbound == (f"Tool error: {HERB_NOTES} belongs to the project {HERB}, whose files are changed only by that "
                       "project's own runs, and this run belongs to no project. Nothing was changed.")
    assert read.endswith("Nothing was read.") and read.startswith("Tool error: ")
    assert not any(word in text_ for text_ in (bound, unbound, read) for word in ("inbox", "try", "instead"))


@pytest.mark.parametrize("method", ["write_background", "replace_background", "append_background"])
async def test_background_writes_are_never_gated(method):
    svc, store, slugs = _world()
    kwargs = {"origin": "background:project_fold"} | ({} if method == "write_background" else {"fold_id": "f1"})

    await getattr(svc, method)(ALEX, f"projects/{HERB}/state.md", "## Focus\nBasil.", **kwargs)

    assert store.live_text(ALEX, f"projects/{HERB}/state.md") == "## Focus\nBasil." and slugs.reads == 0


async def test_the_owners_save_is_never_gated():
    svc, store, slugs = _world()

    await svc.replace_owner_file(ALEX, f"projects/{HERB}/rules.md", "Short lines.", origin="owner",
                                 expected_generation=0)

    assert store.live_text(ALEX, f"projects/{HERB}/rules.md") == "Short lines." and slugs.reads == 0


# --- reads (the twin) ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("command,args", [
    ("view", {"path": HERB_NOTES}),
    ("view", {"path": f"projects/{HERB}/"}),
    ("view", {"path": HERB_OLD, "generation": "GEN"}),
    ("history", {"path": HERB_NOTES}),
    ("history", {"path": f"projects/{HERB}/"}),
    ("grep", {"path": f"projects/{HERB}/", "pattern": "Basil"}),
    ("copy", {"path": f"projects/{SHED}/basil.md", "source": f"workspace:{HERB_NOTES}"}),   # the source
])
async def test_a_bound_run_reading_another_projects_folder_is_refused(command, args):
    svc, store, _ = _world()
    before = _versions(store)

    result = await _run(svc, SHED, command, _args(store, args))

    assert result.failed and result.text.startswith("Tool error: ") and "Basil" not in result.text
    assert _versions(store) == before


@pytest.mark.parametrize("room", [None, HERB], ids=["no-project", "own-project"])
@pytest.mark.parametrize("command,args", [
    ("view", {"path": HERB_NOTES}),
    ("history", {"path": HERB_NOTES}),
    ("grep", {"path": f"projects/{HERB}/", "pattern": "Basil"}),
])
async def test_a_run_of_no_project_and_the_projects_own_run_read_it(room, command, args):
    svc, _, slugs = _world()

    result = await _run(svc, room, command, args)

    assert not result.failed, result.text
    assert slugs.reads == 0


@pytest.mark.parametrize("path", [RECIPES, TOP_LEVEL, REFERENCE, SHED_NOTES])
async def test_a_bound_run_reads_its_own_folder_and_what_belongs_to_no_project(path):
    svc, _, _ = _world()

    result = await _run(svc, SHED, "view", {"path": path})

    assert not result.failed, result.text


@pytest.mark.parametrize("command,args", [
    ("view", {"path": ""}), ("view", {"path": "projects/"}), ("history", {"path": "projects/"}),
    ("grep", {"path": "", "pattern": "."}), ("grep", {"path": "projects/", "pattern": ".", "files_only": True}),
])
async def test_a_bound_runs_listing_and_search_leave_other_projects_out(command, args):
    svc, _, _ = _world()

    bound = await _run(svc, SHED, command, args)
    unbound = await _run(svc, None, command, args)

    assert not bound.failed and HERB not in bound.text and "Basil" not in bound.text
    assert "recipes" in bound.text and SHED in bound.text
    assert HERB in unbound.text


# --- the project list: lazy, once per execution, fail closed --------------------------------------------------------

def _handler(svc: WorkspaceService, session: Optional[WorkspaceSession] = None):
    return make_workspace_handler(svc, ALEX, "chat", None, WorkspaceReferences(), session=session)


async def _send(handle, calls: List[Dict[str, Any]], room: Optional[str]) -> List[str]:
    with run_project_scope(room):
        return [(await handle(ToolCall(name="workspace", args=args))).result_str for args in calls]


async def test_a_run_that_touches_no_foreign_folder_never_reads_the_project_list():
    svc, _, slugs = _world()

    await _send(_handler(svc), [
        {"command": "view", "path": SHED_NOTES},
        {"command": "str_replace", "path": SHED_NOTES, "old_str": "ordered", "new_str": "fitted"},
        {"command": "create", "path": "scratch/plan.md", "content": "x"},
        {"command": "view", "path": "references/"},
        {"command": "insert", "path": TOP_LEVEL, "insert_line": -1, "insert_text": "x"},
    ], SHED)

    assert slugs.reads == 0


async def test_the_project_list_is_read_once_per_execution():
    svc, _, slugs = _world()
    handle = _handler(svc)

    results = await _send(handle, [
        {"command": "delete", "path": HERB_NOTES},
        {"command": "create", "path": f"projects/{SHED}/x.md", "content": "x"},
        {"command": "create", "path": "projects/recipes/sage.md", "content": "Sage."},
    ], None)

    assert [r.startswith("Tool error: ") for r in results] == [True, True, False]
    assert slugs.reads == 1
    await _send(_handler(svc), [{"command": "delete", "path": HERB_NOTES}], None)   # a new execution reads again
    assert slugs.reads == 2


async def test_a_failed_project_list_read_refuses_the_command():
    svc, store, slugs = _world(Slugs(fail=True))
    before = _versions(store)

    write = await _run(svc, SHED, "delete", {"path": f"projects/{HERB}/notes.md"})
    read = await _run(svc, SHED, "view", {"path": "projects/"})

    for result in (write, read):
        assert result.failed and result.text.startswith("Tool note: ") and "could not be read" in result.text
    assert "Basil" not in read.text and _versions(store) == before


# --- the run's project, from the run's context (Smart) ------------------------------------------------------------

def _smart(llm, svc):
    return smart_rig(llm, user_id=ALEX, workspace_service=svc, project_prompts=FixedProjectPrompts((ALEX, HERB)))


@pytest.mark.parametrize("context,allowed", [
    ({}, False),                                                                          # the main chat
    ({"history_session_id": f"project:{ALEX}:{HERB}", "history_window": "full"}, True),  # the project's workroom
    ({"history_session_id": f"project:{ALEX}:{SHED}", "history_window": "full"}, False),  # another workroom
    ({"run_origin": "background:reminder", PROJECT_RUN_SLUG_KEY: HERB}, True),           # its reminder, main chat
    ({"run_origin": "background:reminder", PROJECT_RUN_SLUG_KEY: SHED}, False),
    ({"run_origin": "background:daily_email_review"}, False),                            # an ordinary background run
])
async def test_smart_binds_the_workspace_to_the_runs_project(context, allowed):
    svc, store, _ = _world()
    if context.get("history_session_id", "").endswith(SHED):
        prompts = FixedProjectPrompts((ALEX, HERB), (ALEX, SHED))
    else:
        prompts = FixedProjectPrompts((ALEX, HERB))
    llm = ScriptedLLM([tools(("workspace", {"command": "str_replace", "path": HERB_NOTES, "old_str": "sown",
                                             "new_str": "up"})), text("done")])
    interactive = "run_origin" not in context
    message = smart_message("basil is up", user_id=ALEX, session_id=f"{ALEX}:C1", interactive=interactive, **context)

    response = await smart_rig(llm, user_id=ALEX, workspace_service=svc, project_prompts=prompts).process(message)

    assert response.status == AgentStatus.SUCCESS
    (_, result), = tool_results(llm)
    assert result.startswith("Tool error: ") is not allowed
    assert (store.live_text(ALEX, HERB_NOTES) == "Basil: up.") is allowed
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_workroom_run_cannot_read_another_projects_files():
    svc, _, _ = _world()
    llm = ScriptedLLM([tools(("workspace", {"command": "view", "path": SHED_NOTES})), text("done")])
    message = smart_message("what about the roof?", user_id=ALEX, session_id=f"{ALEX}:C1",
                            history_session_id=f"project:{ALEX}:{HERB}", history_window="full")

    await _smart(llm, svc).process(message)

    (_, result), = tool_results(llm)
    assert result.startswith("Tool error: ") and "Roof felt" not in result
    assert llm.unanswered == 0 and llm.pending() == 0


# --- every other reader of a workspace ref ---------------------------------------------------------------------------
# Every `workspace:` ref read passes FileConversionService._read_workspace, which reads the execution's project. None of
# the readers below is told the project: the execution is (BaseAgent.process, the queued-task worker).

HERB_FILE = f"workspace:projects/{HERB}/files/sowing.txt"
SHED_FILE = f"workspace:projects/{SHED}/files/felt.txt"
LOOSE_FILE = "workspace:binary_files/springfield-map.txt"      # belongs to no project
HERB_IMAGE = f"workspace:projects/{HERB}/files/basil.png"
TEXTS = {HERB_FILE: "Basil in March.", SHED_FILE: "Felt: two rolls.", LOOSE_FILE: "Main Street."}
WORKROOM = {"history_session_id": f"project:{ALEX}:{SHED}", "history_window": "full"}
SHED_REMINDER = {"run_origin": "background:reminder", PROJECT_RUN_SLUG_KEY: SHED}


def _files(slugs: Optional[Slugs] = None):
    from src.ports.file_storage_port import FileStoragePort
    from src.services.file_conversion_service import FileConversionService
    from tests.support.drive_access_stub import allow_access
    from tests.unit.services.test_file_conversion_open import RecordingDocuments
    store = InMemoryWorkspaceStore()
    for ref, text_ in TEXTS.items():
        store.seed(ALEX, ref.removeprefix("workspace:"), text_)
    store.seed(ALEX, HERB_IMAGE.removeprefix("workspace:"), b"\x89PNG basil")
    slugs = slugs or Slugs()
    service = FileConversionService(storage=AsyncMock(spec=FileStoragePort), workspace=store, access=allow_access(),
                                    documents=RecordingDocuments(), project_slugs=slugs)
    return service, slugs


def _ctx(**extra: Any) -> Dict[str, Any]:
    return {"user_id": ALEX, "account_id": "a1", **extra}


def _bound(context: Dict[str, Any]):
    """The scope an execution with this context runs in (what BaseAgent.process opens)."""
    from src.domain.run_project import run_project_of
    return run_project_scope(run_project_of(_ctx(**context)))


@pytest.mark.parametrize("context,ref,allowed", [
    (WORKROOM, HERB_FILE, False), (SHED_REMINDER, HERB_FILE, False),
    (WORKROOM, SHED_FILE, True), (WORKROOM, LOOSE_FILE, True),
    ({}, HERB_FILE, True), ({}, SHED_FILE, True),
])
async def test_a_delegations_file_ref_is_read_as_the_runs_project_may_read_it(context, ref, allowed):
    from src.infrastructure.agent_coordinator import AgentCoordinator
    service, slugs = _files()
    params: Dict[str, Any] = {"file_ref": ref, "query": "summarise"}

    with _bound(context):    # a SYNC delegation's prefetch runs inside the delegating run's execution
        await AgentCoordinator(file_ref_resolver=service.prefetch).prefetch_file_ref(
            "doc_planner", params, _ctx(**context), deadline_at=1_900_000_000.0)

    if allowed:
        assert "file_note" not in params and TEXTS[ref] in params["file_content"]
    else:
        assert "file_content" not in params
        assert params["file_note"].startswith("Tool error: ") and f"projects/{HERB}/" in params["file_note"]
        assert "this run works only on its own project" in params["file_note"]
    assert slugs.reads == (1 if context and ref == HERB_FILE else 0)   # read only for another project's folder


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), (SHED_REMINDER, False), ({}, True)])
async def test_a_queued_tasks_file_ref_is_read_as_its_runs_project_may_read_it(context, allowed):
    from src.handlers.agent_worker_handler import AgentWorkerHandler
    from src.infrastructure.agent_coordinator import AgentCoordinator
    service, _ = _files()
    params: Dict[str, Any] = {"file_ref": HERB_FILE}

    await AgentWorkerHandler(AgentCoordinator(file_ref_resolver=service.prefetch)).handle_task(
        {"agent_id": "doc_planner", "intent": "create_document", "query": "summarise",
         "context": {**_ctx(**context), "params": params}})

    assert ("file_content" in params) is allowed
    assert params.get("file_note", "").startswith("Tool error: ") is not allowed
    assert current_run_project() is None


def _file_agent(service, notification=None):
    from src.agents.file_management_agent import FileManagementAgent
    from src.domain.agent import AgentConfig
    from src.ports.file_storage_port import FileStoragePort
    config = AgentConfig(agent_id=f"file_management_agent_{ALEX}", agent_type="file_management", capabilities={},
                         metadata={"user_id": ALEX})
    return FileManagementAgent(config=config, conversion_service=service, storage=AsyncMock(spec=FileStoragePort),
                               notification=notification)


def _file_message(intent: str, ref: str, context: Dict[str, Any]):
    from src.domain.agent import AgentIntent, AgentMessage
    return AgentMessage.create(sender="coordinator", recipient=f"file_management_agent_{ALEX}",
                               intent=AgentIntent.QUERY, payload={"intent": intent, "file_ref": ref},
                               context=_ctx(**context))


@pytest.mark.parametrize("context,ref,allowed", [
    (WORKROOM, HERB_FILE, False), (SHED_REMINDER, HERB_FILE, False),
    (WORKROOM, SHED_FILE, True), (WORKROOM, LOOSE_FILE, True),
    ({}, HERB_FILE, True),
])
async def test_open_file_reads_as_the_runs_project_may_read_it(context, ref, allowed):
    from src.infrastructure.agent_manifest import Intent
    service, _ = _files()

    response = await _file_agent(service).process(_file_message(Intent.OPEN_FILE, ref, context))

    assert response.status == AgentStatus.SUCCESS     # a refusal is an answer, never "correct your input"
    if allowed:
        assert TEXTS[ref] in response.result
    else:
        assert response.result.startswith("Tool error: ") and "Basil" not in response.result
        assert f"belongs to another project ({HERB})" in response.result and "Nothing was read." in response.result


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), ({}, True)])
async def test_send_file_to_user_reads_as_the_runs_project_may_read_it(context, allowed):
    from src.infrastructure.agent_manifest import Intent
    service, _ = _files()
    notification = AsyncMock()
    notification.notify_file_bytes.return_value = True

    response = await _file_agent(service, notification).process(
        _file_message(Intent.SEND_FILE_TO_USER, HERB_FILE, context))

    assert response.status == AgentStatus.SUCCESS
    assert response.result.startswith("Tool error: ") is not allowed
    assert notification.notify_file_bytes.await_count == (1 if allowed else 0)


async def test_a_failed_project_list_read_refuses_a_bound_runs_open():
    from src.infrastructure.agent_manifest import Intent
    service, _ = _files(Slugs(fail=True))

    response = await _file_agent(service).process(_file_message(Intent.OPEN_FILE, HERB_FILE, WORKROOM))

    assert "Basil" not in str(response.result) + str(response.error)
    assert "could not be read" in str(response.result) + str(response.error)


# The four readers that take a workspace ref and were never told about projects: each is refused in a bound run with
# no change to its own code, and reads in a run of no project.

def _llm_context(agent_type: str, answer: str = "The basil bed in summer, slow pan."):
    """A model that writes the generator's prompt (`answer`)."""
    from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
    from src.domain.llm import LLMResponse
    from src.domain.user import PerformanceTier
    from src.ports.llm_port import AgentExecutionContext, LLMPort, ProviderCapabilities
    llm = AsyncMock(spec=LLMPort)
    llm.generate_content.return_value = LLMResponse(text=answer, tool_calls=[])
    return AgentExecutionContext(agent_type=agent_type, provider=llm, model_name="grok-4.6-test",
                                 tier=PerformanceTier.BALANCED, capabilities=ProviderCapabilities(),
                                 resilience_port=InMemoryProviderResilience())


def _generator_message(intent: str, context: Dict[str, Any], **payload: Any):
    from src.domain.agent import AgentIntent, AgentMessage
    return AgentMessage(intent=AgentIntent.DELEGATE, payload={"query": "the same bed in summer", "intent": intent,
                                                              **payload},
                        sender="smart_response_agent", recipient="generator", task_id="t1", context=_ctx(**context))


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), ({}, True)])
async def test_an_image_edits_reference_image_is_read_as_the_runs_project_may_read_it(context, allowed):
    from src.agents.image_generation_agent import ImageGenerationAgent
    from src.domain.agent import AgentConfig
    from src.ports.image_generation_port import GeneratedImage, ImageGenerationPort
    from src.ports.prompt_builder_port import PromptBuilderPort
    service, _ = _files()
    port = AsyncMock(spec=ImageGenerationPort)
    port.edit.return_value = GeneratedImage(data=b"edited", mime_type="image/png")
    builder = AsyncMock(spec=PromptBuilderPort)
    builder.build_for_agent.return_value = "You are an image prompt specialist."
    agent = ImageGenerationAgent(
        config=AgentConfig(agent_id=f"image_generation_agent_{ALEX}", agent_type="image_generation"),
        execution_context=_llm_context("image_generation"), image_port=port,
        prompt_builder=builder, user_id=ALEX, file_conversion=service)

    response = await agent.process(_generator_message("edit_image", context, image_refs=[HERB_IMAGE]))

    assert (port.edit.await_count == 1) is allowed
    assert (response.status == AgentStatus.SUCCESS) is allowed


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), ({}, True)])
async def test_a_videos_reference_image_is_read_as_the_runs_project_may_read_it(context, allowed):
    from src.agents.video_generation_agent import VideoGenerationAgent
    from src.domain.agent import AgentConfig
    from src.ports.prompt_builder_port import PromptBuilderPort
    from src.ports.video_duration_port import VideoDurationPort
    from src.ports.video_generation_port import VideoGenerationPort
    service, _ = _files()
    port = AsyncMock(spec=VideoGenerationPort)
    port.create_video.return_value = "req-1"
    builder = AsyncMock(spec=PromptBuilderPort)
    builder.build_for_agent.return_value = "You are a video prompt specialist."
    agent = VideoGenerationAgent(
        config=AgentConfig(agent_id=f"video_generation_agent_{ALEX}", agent_type="video_generation"),
        execution_context=_llm_context(
            "video_generation", '{"video_prompt": "The basil bed in summer, slow pan.", "aspect_ratio": "16:9"}'),
        video_port=port,
        video_duration=AsyncMock(spec=VideoDurationPort, **{"duration_s.return_value": None}),
        prompt_builder=builder, user_id=ALEX, max_duration_s=10, file_conversion=service)

    await agent.process(_generator_message("generate_video", context, image_ref=HERB_IMAGE))

    sent = [call.kwargs["image_data"] for call in port.create_video.await_args_list]
    assert sent == ([b"\x89PNG basil"] if allowed else [])


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), ({}, True)])
async def test_a_skill_drafts_from_file_is_read_as_the_runs_project_may_read_it(context, allowed):
    from src.domain.prompt_v3.security import RiskLevel, ValidationResult
    from src.domain.skill import Skill, SkillFileChange
    from src.ports.security_port import SecurityPort
    from src.ports.skill_repository import SkillRepository
    from src.services.skill_service import SkillService
    service, _ = _files()
    repo = AsyncMock(spec=SkillRepository)
    repo.list_current.return_value = []
    repo.create_draft.return_value = True
    security = AsyncMock(spec=SecurityPort)

    def passed(text: str, context: Any, zone: Any = None) -> ValidationResult:
        return ValidationResult(sanitized_text=text, risk_level=RiskLevel.SAFE, risk_score=0.0, patterns_detected=[],
                                action_taken="passed", metadata={})
    security.validate.side_effect = passed
    skills = SkillService(repository=repo, security_port=security, file_conversion=service)
    draft = Skill(name="sowing", description="Use when sowing herbs.", body="Sow in March.")

    with _bound(context):    # draft_skill is a local tool of the run's own execution
        try:
            await skills.draft(ALEX, draft, [SkillFileChange(path="references/sowing.txt", from_file=HERB_FILE)])
        except WorkspaceRefused as refused:
            assert not allowed and refused.reason == FOREIGN_PROJECT

    assert (repo.create_draft.await_count == 1) is allowed


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), ({}, True)])
async def test_an_external_tasks_attached_file_is_read_as_the_runs_project_may_read_it(context, allowed):
    from src.domain.external_task_refusal import TaskFileRefused
    from src.ports.media_storage_port import MediaStoragePort
    from src.services.external_task_files import ExternalTaskFiles
    service, _ = _files()
    files = ExternalTaskFiles(service, AsyncMock(spec=MediaStoragePort))

    with _bound(context):    # the task specialist runs inside the delegating run's execution
        try:
            resolved = await files.resolve_all(ALEX, [HERB_FILE])
        except TaskFileRefused:
            resolved = []

    assert ([r.data for r in resolved] == [b"Basil in March."]) is allowed


# --- the binding never outlives its execution ---------------------------------------------------------------------

async def test_a_bound_run_leaves_no_project_behind():
    from src.infrastructure.agent_manifest import Intent
    service, _ = _files()
    agent = _file_agent(service)

    refused = await agent.process(_file_message(Intent.OPEN_FILE, HERB_FILE, WORKROOM))
    after = await agent.process(_file_message(Intent.OPEN_FILE, HERB_FILE, {}))

    assert refused.result.startswith("Tool error: ")
    assert current_run_project() is None and TEXTS[HERB_FILE] in after.result


async def test_an_execution_inside_a_bound_run_stays_bound():
    with run_project_scope(SHED):
        with run_project_scope(HERB):
            assert current_run_project() == SHED
        with run_project_scope(None):
            assert current_run_project() == SHED
    assert current_run_project() is None
