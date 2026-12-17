"""The workspace's path gate (PROJECT_INBOX_RFC §4.2, §5 S5; decision workspace_cases_root.md).

Writes: a model command changes a project's folder `projects/<x>/` only in a run of that project; every other
run is refused, the main chat included (R1), and no run writes a file directly under `projects/` (R3). Reads: a run
bound to a project reads its own folder and nothing else (RP); a run of no project reads every folder. Background
writes and the owner's save are never gated. The path alone decides: no project list is read. Every refusal is a
`Tool note:`.

The run's project is a property of the execution (`domain.run_project`): set by `BaseAgent.process` and the queued-task
worker, read only where the rule applies. A service-level test opens the scope itself (`_run`); an agent-level test
goes through `process`, as production does, and the readers' own code is never told the project.

The owner Alex has two projects, "Dry garden shed" and "Herb bed"; `projects/recipes/` is a folder Alex does not count
as a project, which the path gate treats as one all the same (only code creates a folder under `projects/`).
"""
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock

import pytest

from src.domain.agent import AgentStatus
from src.domain.exceptions import WorkspaceRefused
from src.domain.project import PROJECT_RUN_SLUG_KEY
from src.domain.run_project import current_run_project, run_project_scope
from src.domain.workspace import (
    FOREIGN_PROJECT,
    WorkspaceCall,
    path_project,
)
from src.services.workspace_service import WorkspaceService
from tests.support.scripted_llm import ScriptedLLM, text, tool_results, tools
from tests.support.tool_e2e import FixedProjectPrompts, smart_message, smart_rig
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

ALEX = "alex"
SHED, HERB = "dry-garden-shed", "herb-bed"
SHED_NOTES = f"projects/{SHED}/notes.md"
HERB_NOTES = f"projects/{HERB}/notes.md"
HERB_OLD = f"projects/{HERB}/old.md"
RECIPES = "projects/recipes/basil.md"            # a subfolder that names no project the owner counts
TOP_LEVEL = "projects/watering.md"               # a top-level projects/ file (old data the move did not reach)
REFERENCE = "references/springfield-shops.md"


def _r1(path: str, project: str) -> str:
    """The head of R1: a run of no project writes under `projects/<project>/`."""
    return f"Tool note: {path} is under projects/{project}/; nothing was written."


def _rp(path: str, room: str) -> str:
    """The head of RP: a run of project `room` touches a path outside its own folder."""
    return f"Tool note: {path} is outside projects/{room}/, and this run belongs to project {room}."


def _world():
    store = InMemoryWorkspaceStore()
    for path, text_ in ((SHED_NOTES, "Roof felt: ordered."), (HERB_NOTES, "Basil: sown."), (RECIPES, "Pesto."),
                        (TOP_LEVEL, "Water at dusk."), (REFERENCE, "The hardware shop on Main Street.")):
        store.seed(ALEX, path, text_)
    store.seed(ALEX, HERB_OLD, "first")
    store.seed(ALEX, HERB_OLD, "second")
    return WorkspaceService(store), store, None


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


# --- writes (S5) --------------------------------------------------------------------------------------------------

# (command, args, the path the refusal names in a run of no project, the path it names in another project's run): a
# rename gates its source first, then its destination; a copy gates its destination as a write, then its source as a
# read. Another project's run may not touch references/ either, so its refusal of the rename onto herb-bed's folder
# names the source.
FOREIGN_WRITES = [
    ("create", {"path": f"projects/{HERB}/new.md", "content": "x"}, f"projects/{HERB}/new.md", f"projects/{HERB}/new.md"),
    ("str_replace", {"path": HERB_NOTES, "old_str": "sown", "new_str": "up"}, HERB_NOTES, HERB_NOTES),
    ("insert", {"path": HERB_NOTES, "insert_line": -1, "insert_text": "x"}, HERB_NOTES, HERB_NOTES),
    ("delete", {"path": HERB_NOTES}, HERB_NOTES, HERB_NOTES),
    ("rename", {"path": HERB_NOTES, "new_path": "references/herbs.md"}, HERB_NOTES, HERB_NOTES),      # the source
    ("rename", {"path": REFERENCE, "new_path": f"projects/{HERB}/shops.md"}, f"projects/{HERB}/shops.md",
     REFERENCE),                                                                                       # the destination
    ("copy", {"path": f"projects/{HERB}/shops.md", "source": REFERENCE}, f"projects/{HERB}/shops.md",
     f"projects/{HERB}/shops.md"),                                                                     # the destination
    ("restore", {"path": HERB_OLD, "generation": "GEN"}, HERB_OLD, HERB_OLD),
]
# The same commands kept inside herb-bed's own folder: the other side of each rename and copy is herb-bed's too, since
# herb-bed's own run touches nothing outside its folder.
HERB_SHOPS = f"projects/{HERB}/springfield-shops.md"
OWN_WRITES = [
    ("create", {"path": f"projects/{HERB}/new.md", "content": "x"}),
    ("str_replace", {"path": HERB_NOTES, "old_str": "sown", "new_str": "up"}),
    ("insert", {"path": HERB_NOTES, "insert_line": -1, "insert_text": "x"}),
    ("delete", {"path": HERB_NOTES}),
    ("rename", {"path": HERB_NOTES, "new_path": f"projects/{HERB}/herbs.md"}),
    ("rename", {"path": HERB_SHOPS, "new_path": f"projects/{HERB}/shops.md"}),
    ("copy", {"path": f"projects/{HERB}/shops.md", "source": HERB_SHOPS}),
    ("restore", {"path": HERB_OLD, "generation": "GEN"}),
]


def _args(store: InMemoryWorkspaceStore, args: Dict[str, Any]) -> Dict[str, Any]:
    if args.get("generation") == "GEN":
        return {**args, "generation": str(store.versions_of(ALEX, HERB_OLD)[0].generation)}
    return args


@pytest.mark.parametrize("room", [None, SHED], ids=["main-chat", "other-project"])
@pytest.mark.parametrize("command,args,named_unbound,named_bound", FOREIGN_WRITES)
async def test_every_mutating_command_on_another_projects_folder_is_refused(room, command, args, named_unbound,
                                                                           named_bound):
    svc, store, _ = _world()
    before = _versions(store)

    result = await _run(svc, room, command, _args(store, args))

    assert result.failed
    if room is None:
        assert result.text.startswith(_r1(named_unbound, HERB))
        assert f"delegate manage_project to put it in project {HERB}'s inbox" in result.text
    else:
        assert result.text.startswith(_rp(named_bound, room)) and "Nothing was written." in result.text
        if path_project(named_bound) == HERB:
            assert f"delegate manage_project to put it in project {HERB}'s inbox" in result.text
        else:
            assert f"This project's own work goes under projects/{room}/" in result.text
    assert _versions(store) == before


@pytest.mark.parametrize("command,args", OWN_WRITES)
async def test_the_same_commands_pass_in_the_projects_own_run(command, args):
    svc, store, _ = _world()
    store.seed(ALEX, HERB_SHOPS, "The hardware shop on Main Street.")

    result = await _run(svc, HERB, command, _args(store, args))

    assert not result.failed, result.text


@pytest.mark.parametrize("command,args", [
    ("create", {"path": "projects/recipes/thyme.md", "content": "Thyme tea."}),
    ("str_replace", {"path": RECIPES, "old_str": "Pesto", "new_str": "Pesto genovese"}),
    ("create", {"path": "projects/compost.md", "content": "Turn weekly."}),
    ("insert", {"path": TOP_LEVEL, "insert_line": -1, "insert_text": "Not at noon."}),
])
@pytest.mark.parametrize("room", [None, SHED])
async def test_a_subfolder_that_is_no_project_and_a_top_level_file_are_refused_and_cases_takes_them(room, command,
                                                                                                    args):
    """The path decides: `projects/recipes/` is a project's folder by construction (R1) and a file directly under
    projects/ is no one's (R3); a run of no project is pointed at cases/, where the same command then works. Another
    project's run touches neither (RP)."""
    svc, store, _ = _world()
    store.seed(ALEX, "cases/recipes/basil.md", "Pesto.")           # what the move left of the two old files
    store.seed(ALEX, "cases/watering.md", "Water at dusk.")
    before = _versions(store)
    path = args["path"]
    rest = path.removeprefix("projects/")

    result = await _run(svc, room, command, args)

    assert result.failed and _versions(store) == before
    if room is None:
        if "/" in rest:
            assert result.text.startswith(_r1(path, "recipes")) and f"write it at cases/{rest}." in result.text
        else:
            assert result.text.startswith(f"Tool note: {path} would sit directly under projects/")
            assert result.text.endswith(f"Write it at cases/{rest}.")
        moved = await _run(svc, None, command, {**args, "path": f"cases/{rest}"})
        assert not moved.failed, moved.text
    else:
        assert result.text.startswith(_rp(path, room)) and "Nothing was written." in result.text


async def test_the_refusal_says_whose_the_path_is_and_the_call_that_fixes_it():
    """Each refusal says whose the path is, why this run may not touch it, and the one route on: the target
    project's inbox through manage_project (or telling the owner), and for a run of no project a cases/ path only if
    the folder is no project of his (decision workspace_cases_root.md, R1 and RP)."""
    svc, _, _ = _world()
    bound = (await _run(svc, SHED, "str_replace", {"path": HERB_NOTES, "old_str": "sown", "new_str": "up"})).text
    unbound = (await _run(svc, None, "delete", {"path": HERB_NOTES})).text
    read = (await _run(svc, SHED, "view", {"path": HERB_NOTES})).text

    confined = (f"Tool note: {HERB_NOTES} is outside projects/{SHED}/, and this run belongs to project {SHED}. A "
                "project's run works only in its own folder, because the project's conversation should carry only "
                "the project's own work and people other than the owner may read its channel.")
    closing = (f" If a skill or reminder of this run names {HERB_NOTES}, tell the owner it points outside this "
               "project's folder.")
    assert bound == (f"{confined} Nothing was written. To give project {HERB} something, delegate manage_project to put "
                     f"it in project {HERB}'s inbox, where it waits for the owner in that project's channel; if this run "
                     f"cannot delegate manage_project, or it refuses, tell the owner what project {HERB} should get."
                     f"{closing}")
    assert unbound == (
        f"Tool note: {HERB_NOTES} is under projects/{HERB}/; nothing was written. projects/ holds only the folders of "
        "the owner's projects, each with or without a channel: view projects/ lists them, and open_projects names "
        f"them where it is shown. If {HERB} is one of his projects, reading its folder stays open to you and is part "
        "of your work, but only that project's own runs write it, because its conversation keeps the folder and "
        "folds into it, so a change written from here is one that conversation would never learn of and could "
        f"overwrite. To give project {HERB} what you meant to put there, delegate manage_project to put it in "
        f"project {HERB}'s inbox, where it waits for the owner's next word in the project's channel; if this run "
        f"cannot delegate manage_project, or it refuses, tell the owner what project {HERB} should get. Only if {HERB} "
        f"is not one of his projects, this is your own work: write it at cases/{HERB}/notes.md.")
    assert read == (f"{confined} Nothing was read. What this project needs from elsewhere reaches it through its inbox: "
                    "ask the owner to bring it here, or to send it to this project from his main chat or from the "
                    f"other project's channel.{closing}")
    assert "Basil" not in bound + unbound + read


@pytest.mark.parametrize("method", ["write_background", "replace_background", "append_background"])
async def test_background_writes_are_never_gated(method):
    svc, store, slugs = _world()
    kwargs = {"origin": "background:project_fold"} | ({} if method == "write_background" else {"fold_id": "f1"})

    await getattr(svc, method)(ALEX, f"projects/{HERB}/state.md", "## Focus\nBasil.", **kwargs)

    assert store.live_text(ALEX, f"projects/{HERB}/state.md") == "## Focus\nBasil."


async def test_the_owners_save_is_never_gated():
    svc, store, slugs = _world()

    await svc.replace_owner_file(ALEX, f"projects/{HERB}/rules.md", "Short lines.", origin="owner",
                                 expected_generation=0)

    assert store.live_text(ALEX, f"projects/{HERB}/rules.md") == "Short lines."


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

    named = args["source"].removeprefix("workspace:") if command == "copy" else args["path"]
    assert result.failed and result.text.startswith(_rp(named, SHED)) and "Nothing was read." in result.text
    assert "Basil" not in result.text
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


@pytest.mark.parametrize("path,allowed", [(RECIPES, False), (TOP_LEVEL, False), (REFERENCE, False),
                                          (SHED_NOTES, True)])
async def test_a_bound_run_reads_its_own_folder_and_nothing_else(path, allowed):
    svc, _, _ = _world()

    result = await _run(svc, SHED, "view", {"path": path})

    if allowed:
        assert not result.failed, result.text
        assert "Roof felt: ordered." in result.text
    else:
        assert result.failed and result.text.startswith(_rp(path, SHED)) and "Nothing was read." in result.text
        assert not any(line in result.text for line in ("Pesto", "Water at dusk", "Main Street"))


@pytest.mark.parametrize("command,args", [
    ("view", {"path": ""}), ("view", {"path": "projects/"}), ("history", {"path": "projects/"}),
    ("grep", {"path": "", "pattern": "."}), ("grep", {"path": "projects/", "pattern": ".", "files_only": True}),
])
async def test_a_bound_runs_listing_and_search_leave_other_projects_out(command, args):
    svc, _, _ = _world()

    bound = await _run(svc, SHED, command, args)
    unbound = await _run(svc, None, command, args)

    assert not bound.failed and HERB not in bound.text and "Basil" not in bound.text
    assert "recipes" not in bound.text and "watering" not in bound.text and SHED in bound.text
    assert HERB in unbound.text and "recipes" in unbound.text


# --- the run's project, from the run's context (Smart) ------------------------------------------------------------

def _smart(llm, svc):
    return smart_rig(llm, user_id=ALEX, workspace_service=svc, project_prompts=FixedProjectPrompts((ALEX, HERB)))


@pytest.mark.parametrize("context,room,allowed", [
    ({}, None, False),                                                                          # the main chat
    ({"history_session_id": f"project:{ALEX}:{HERB}", "history_window": "full"}, HERB, True),  # the project's workroom
    ({"history_session_id": f"project:{ALEX}:{SHED}", "history_window": "full"}, SHED, False),  # another workroom
    ({"run_origin": "background:reminder", PROJECT_RUN_SLUG_KEY: HERB}, HERB, True),           # its reminder, main chat
    ({"run_origin": "background:reminder", PROJECT_RUN_SLUG_KEY: SHED}, SHED, False),
    ({"run_origin": "background:daily_email_review"}, None, False),                            # an ordinary background run
])
async def test_smart_binds_the_workspace_to_the_runs_project(context, room, allowed):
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
    refusal = _r1(HERB_NOTES, HERB) if room is None else _rp(HERB_NOTES, room)
    assert result.startswith(refusal) is not allowed
    assert (store.live_text(ALEX, HERB_NOTES) == "Basil: up.") is allowed
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_workroom_run_cannot_read_another_projects_files():
    svc, _, _ = _world()
    llm = ScriptedLLM([tools(("workspace", {"command": "view", "path": SHED_NOTES})), text("done")])
    message = smart_message("what about the roof?", user_id=ALEX, session_id=f"{ALEX}:C1",
                            history_session_id=f"project:{ALEX}:{HERB}", history_window="full")

    await _smart(llm, svc).process(message)

    (_, result), = tool_results(llm)
    assert result.startswith(_rp(SHED_NOTES, HERB)) and "Nothing was read." in result and "Roof felt" not in result
    assert llm.unanswered == 0 and llm.pending() == 0


# --- every other reader of a workspace ref ---------------------------------------------------------------------------
# Every `workspace:` ref read passes FileConversionService._read_workspace, which reads the execution's project. None of
# the readers below is told the project: the execution is (BaseAgent.process, the queued-task worker).

HERB_FILE = f"workspace:projects/{HERB}/files/sowing.txt"
SHED_FILE = f"workspace:projects/{SHED}/files/felt.txt"
LOOSE_FILE = "workspace:binary_files/springfield-map.txt"      # belongs to no project: closed to a project's run
HERB_IMAGE = f"workspace:projects/{HERB}/files/basil.png"
TEXTS = {HERB_FILE: "Basil in March.", SHED_FILE: "Felt: two rolls.", LOOSE_FILE: "Main Street."}
WORKROOM = {"history_session_id": f"project:{ALEX}:{SHED}", "history_window": "full"}
SHED_REMINDER = {"run_origin": "background:reminder", PROJECT_RUN_SLUG_KEY: SHED}


def _files():
    from src.ports.file_storage_port import FileStoragePort
    from src.services.file_conversion_service import FileConversionService
    from tests.support.drive_access_stub import allow_access
    from tests.unit.services.test_file_conversion_open import RecordingDocuments
    store = InMemoryWorkspaceStore()
    for ref, text_ in TEXTS.items():
        store.seed(ALEX, ref.removeprefix("workspace:"), text_)
    store.seed(ALEX, HERB_IMAGE.removeprefix("workspace:"), b"\x89PNG basil")
    service = FileConversionService(storage=AsyncMock(spec=FileStoragePort), workspace=store, access=allow_access(),
                                    documents=RecordingDocuments())
    return service, None


def _ctx(**extra: Any) -> Dict[str, Any]:
    return {"user_id": ALEX, "account_id": "a1", **extra}


def _bound(context: Dict[str, Any]):
    """The scope an execution with this context runs in (what BaseAgent.process opens)."""
    from src.domain.run_project import run_project_of
    return run_project_scope(run_project_of(_ctx(**context)))


@pytest.mark.parametrize("context,ref,allowed", [
    (WORKROOM, HERB_FILE, False), (SHED_REMINDER, HERB_FILE, False),
    (WORKROOM, SHED_FILE, True), (WORKROOM, LOOSE_FILE, False),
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
        assert params["file_note"].startswith(_rp(ref.removeprefix("workspace:"), SHED))
        assert "Nothing was read." in params["file_note"] and TEXTS[ref] not in params["file_note"]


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
    assert params.get("file_note", "").startswith(_rp(HERB_FILE.removeprefix("workspace:"), SHED)) is not allowed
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
    (WORKROOM, SHED_FILE, True), (WORKROOM, LOOSE_FILE, False),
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
        assert response.result.startswith(_rp(ref.removeprefix("workspace:"), SHED))
        assert TEXTS[ref] not in response.result and "Nothing was read." in response.result


@pytest.mark.parametrize("context,allowed", [(WORKROOM, False), ({}, True)])
async def test_send_file_to_user_reads_as_the_runs_project_may_read_it(context, allowed):
    from src.infrastructure.agent_manifest import Intent
    service, _ = _files()
    notification = AsyncMock()
    notification.notify_file_bytes.return_value = True

    response = await _file_agent(service, notification).process(
        _file_message(Intent.SEND_FILE_TO_USER, HERB_FILE, context))

    assert response.status == AgentStatus.SUCCESS
    assert response.result.startswith(_rp(HERB_FILE.removeprefix("workspace:"), SHED)) is not allowed
    assert notification.notify_file_bytes.await_count == (1 if allowed else 0)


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

    assert refused.result.startswith(_rp(HERB_FILE.removeprefix("workspace:"), SHED))
    assert current_run_project() is None and TEXTS[HERB_FILE] in after.result


async def test_an_execution_inside_a_bound_run_stays_bound():
    with run_project_scope(SHED):
        with run_project_scope(HERB):
            assert current_run_project() == SHED
        with run_project_scope(None):
            assert current_run_project() == SHED
    assert current_run_project() is None


# --- the cases/ root and the path gate (decision workspace_cases_root.md) ------------------------------------------
# The bot's own long-running work lives in cases/; projects/ holds only the owner's projects, and the path alone says
# whose a file is. A run of no project reads everything and writes no project's folder; a project's run works only in
# its own folder. The owner has two projects, "garden-shed" and "kitchen-garden"; the bot's own case is the weekend in
# Coimbra.

GARDEN, KITCHEN = "garden-shed", "kitchen-garden"
GARDEN_NOTES, GARDEN_STATE = f"projects/{GARDEN}/notes.md", f"projects/{GARDEN}/state.md"
KITCHEN_PLAN = f"projects/{KITCHEN}/plan.md"
CASE = "cases/coimbra-weekend.md"
OUTSIDE_GARDEN = {                      # a path a garden-shed run may not touch, and a line only it holds
    CASE: "Train to Coimbra on Friday.",
    "references/hardware-shops.md": "Example Hardware Co. on Main Street.",
    "scratch/felt-draft.md": "Draft: felt quotes.",
    "binary_files/street-map.png": b"\x89PNG street map",
    KITCHEN_PLAN: "Option C: two raised beds and a strawberry tub.",
    "projects/old-list.md": "An old list.",
}


def _cases_world():
    store = InMemoryWorkspaceStore()
    store.seed(ALEX, GARDEN_NOTES, "Felt: two rolls arriving.")
    store.seed(ALEX, GARDEN_STATE, "## Focus\nThe roof.")
    for path, data in OUTSIDE_GARDEN.items():
        store.seed(ALEX, path, data)
    return WorkspaceService(store), store


def _secret(path: str) -> str:
    data = OUTSIDE_GARDEN[path]
    return data if isinstance(data, str) else "street map"


@pytest.mark.parametrize("command,args", [
    ("view", {"path": GARDEN_NOTES}),
    ("view", {"path": f"projects/{GARDEN}/"}),
    ("history", {"path": GARDEN_NOTES}),
    ("grep", {"path": f"projects/{GARDEN}/", "pattern": "Felt"}),
])
async def test_a_run_of_no_project_reads_every_file_of_a_projects_folder(command, args):
    svc, _ = _cases_world()

    result = await _run(svc, None, command, args)

    assert not result.failed, result.text
    assert "notes.md" in result.text


async def test_a_run_of_no_project_copies_a_projects_file_into_its_own_cases():
    svc, store = _cases_world()

    result = await _run(svc, None, "copy", {"path": "cases/shed-felt.md", "source": f"workspace:{GARDEN_NOTES}"})

    assert not result.failed, result.text
    assert store.live_text(ALEX, "cases/shed-felt.md") == "Felt: two rolls arriving."
    assert store.live_text(ALEX, GARDEN_NOTES) == "Felt: two rolls arriving."


@pytest.mark.parametrize("command,args", [
    ("create", {"path": f"projects/{GARDEN}/roofers.md", "content": "Two quotes."}),
    ("str_replace", {"path": GARDEN_NOTES, "old_str": "arriving", "new_str": "here"}),
    ("insert", {"path": GARDEN_NOTES, "insert_line": -1, "insert_text": "Robin helps."}),
    ("delete", {"path": GARDEN_NOTES}),
    ("rename", {"path": GARDEN_NOTES, "new_path": "cases/shed.md"}),
    ("rename", {"path": CASE, "new_path": f"projects/{GARDEN}/coimbra.md"}),
    ("copy", {"path": f"projects/{GARDEN}/coimbra.md", "source": f"workspace:{CASE}"}),
])
async def test_a_run_of_no_project_writes_no_projects_folder_and_is_told_the_two_ways_on(command, args):
    svc, store = _cases_world()
    before = _versions(store)

    result = await _run(svc, None, command, args)

    named = args["new_path"] if command == "rename" and args["path"] == CASE else args["path"]
    assert result.failed and result.text.startswith(f"Tool note: {named} is under projects/{GARDEN}/; nothing was written.")
    assert f"write it at cases/{named.removeprefix('projects/')}" in result.text
    assert f"delegate manage_project to put it in project {GARDEN}'s inbox" in result.text
    assert _versions(store) == before


@pytest.mark.parametrize("room", [None, GARDEN])
async def test_no_run_writes_a_file_directly_under_projects(room):
    svc, store = _cases_world()

    result = await _run(svc, room, "create", {"path": "projects/coimbra-weekend.md", "content": "Train on Friday."})

    assert result.failed and result.text.startswith("Tool note: ")
    if room is None:
        assert "would sit directly under projects/" in result.text
        assert result.text.endswith("Write it at cases/coimbra-weekend.md.")
    else:
        assert f"is outside projects/{GARDEN}/" in result.text
    assert store.versions_of(ALEX, "projects/coimbra-weekend.md") == []


@pytest.mark.parametrize("command,args", [
    ("view", {"path": GARDEN_NOTES}),
    ("grep", {"path": f"projects/{GARDEN}/", "pattern": "Felt"}),
    ("history", {"path": GARDEN_NOTES}),
    ("create", {"path": f"projects/{GARDEN}/roofers.md", "content": "Two quotes."}),
    ("str_replace", {"path": GARDEN_NOTES, "old_str": "arriving", "new_str": "here"}),
    ("copy", {"path": f"projects/{GARDEN}/felt-copy.md", "source": f"workspace:{GARDEN_NOTES}"}),
])
async def test_a_projects_run_reads_and_writes_its_own_folder(command, args):
    svc, _ = _cases_world()

    result = await _run(svc, GARDEN, command, args)

    assert not result.failed, result.text


@pytest.mark.parametrize("path", list(OUTSIDE_GARDEN))
@pytest.mark.parametrize("command", ["view", "grep", "history", "copy"])
async def test_a_projects_run_reads_nothing_outside_its_folder(command, path):
    svc, store = _cases_world()
    before = _versions(store)
    args: Dict[str, Any] = {"path": path}
    if command == "grep":
        args["pattern"] = "a"
    if command == "copy":
        args = {"path": f"projects/{GARDEN}/files/took.png" if path.endswith(".png") else f"projects/{GARDEN}/took.md",
                "source": f"workspace:{path}"}

    result = await _run(svc, GARDEN, command, args)

    assert result.failed
    assert result.text.startswith(f"Tool note: {path} is outside projects/{GARDEN}/, and this run belongs to project "
                                  f"{GARDEN}.")
    assert "Nothing was read." in result.text and "through its inbox" in result.text
    assert result.text.endswith(f"If a skill or reminder of this run names {path}, tell the owner it points outside "
                                "this project's folder.")
    assert _secret(path) not in result.text
    assert _versions(store) == before


@pytest.mark.parametrize("path", ["cases/", "references/", "scratch/", "binary_files/", f"projects/{KITCHEN}/"])
async def test_a_projects_run_lists_no_other_folder(path):
    svc, _ = _cases_world()

    result = await _run(svc, GARDEN, "view", {"path": path})

    assert result.failed and f"is outside projects/{GARDEN}/" in result.text


@pytest.mark.parametrize("path,tail", [
    (f"projects/{KITCHEN}/beds.md", f"delegate manage_project to put it in project {KITCHEN}'s inbox, where it waits "
                                    "for the owner in that project's channel"),
    ("cases/roof.md", f"This project's own work goes under projects/{GARDEN}/ (a binary file under "
                      f"projects/{GARDEN}/files/)"),
    ("projects/roof.md", f"This project's own work goes under projects/{GARDEN}/"),
])
async def test_a_projects_refused_write_says_where_the_thing_goes(path, tail):
    svc, store = _cases_world()

    result = await _run(svc, GARDEN, "create", {"path": path, "content": "x"})

    assert result.failed and "Nothing was written." in result.text and tail in result.text
    assert store.versions_of(ALEX, path) == []


@pytest.mark.parametrize("command,args", [
    ("view", {"path": ""}), ("view", {"path": "projects/"}), ("history", {"path": ""}),
    ("history", {"path": "projects/"}), ("grep", {"path": "", "pattern": "."}),
    ("grep", {"path": "projects/", "pattern": ".", "files_only": True}),
])
async def test_a_projects_run_sees_only_its_own_folder_in_the_whole_workspace(command, args):
    svc, _ = _cases_world()

    result = await _run(svc, GARDEN, command, args)

    assert not result.failed, result.text
    assert GARDEN in result.text
    for path in OUTSIDE_GARDEN:
        assert path.rsplit("/", 1)[-1] not in result.text and _secret(path) not in result.text
    if command == "view":
        assert result.text.startswith(f"workspace (project {GARDEN}'s folder) — 2 files — this run belongs to project "
                                      f"{GARDEN} and works only in projects/{GARDEN}/")


async def test_a_run_of_no_project_writing_a_projects_state_reads_the_gate_not_the_fold_note():
    svc, store = _cases_world()

    outside = await _run(svc, None, "str_replace", {"path": GARDEN_STATE, "old_str": "roof", "new_str": "door"})
    inside = await _run(svc, GARDEN, "str_replace", {"path": GARDEN_STATE, "old_str": "roof", "new_str": "door"})

    assert outside.text.startswith(f"Tool note: {GARDEN_STATE} is under projects/{GARDEN}/; nothing was written.")
    assert "fold" not in outside.text.split(";")[0]
    assert inside.text.startswith(f"Tool note: {GARDEN_STATE} is written by the project's fold")
    assert store.live_text(ALEX, GARDEN_STATE) == "## Focus\nThe roof."


@pytest.mark.parametrize("room", [None, KITCHEN])
async def test_code_and_the_owner_still_write_a_projects_folder_from_any_run(room):
    svc, store = _cases_world()

    with run_project_scope(room):
        await svc.write_background(ALEX, f"projects/{GARDEN}/external_tasks/roofers.md", "Two quotes.",
                                   origin="background:external_task:t1")
        await svc.replace_owner_file(ALEX, f"projects/{GARDEN}/rules.md", "Ask Clara over 150 EUR.", origin="owner",
                                     expected_generation=0)

    assert store.live_text(ALEX, f"projects/{GARDEN}/external_tasks/roofers.md") == "Two quotes."
    assert store.live_text(ALEX, f"projects/{GARDEN}/rules.md") == "Ask Clara over 150 EUR."


GARDEN_ROOM = {"history_session_id": f"project:{ALEX}:{GARDEN}", "history_window": "full"}
CLOSED_REFS = ["workspace:cases/coimbra-weekend.md", "workspace:references/hardware-shops.md",
               "workspace:scratch/felt-draft.md", "workspace:binary_files/street-map.txt",
               f"workspace:projects/{KITCHEN}/plan.md", "workspace:projects/old-list.md"]


def _cases_files():
    from src.ports.file_storage_port import FileStoragePort
    from src.services.file_conversion_service import FileConversionService
    from tests.support.drive_access_stub import allow_access
    from tests.unit.services.test_file_conversion_open import RecordingDocuments
    store = InMemoryWorkspaceStore()
    for ref in CLOSED_REFS:
        store.seed(ALEX, ref.removeprefix("workspace:"), "Kept outside the shed.")
    store.seed(ALEX, f"projects/{GARDEN}/files/felt.txt", "Felt: two rolls.")
    return FileConversionService(storage=AsyncMock(spec=FileStoragePort), workspace=store, access=allow_access(),
                                 documents=RecordingDocuments())


@pytest.mark.parametrize("ref", CLOSED_REFS)
async def test_a_projects_runs_prefetch_reads_nothing_outside_its_folder(ref):
    service = _cases_files()

    with _bound(GARDEN_ROOM):
        fetched = await service.prefetch(ref, ALEX, "a1", deadline_at=1_900_000_000.0)

    assert not fetched.content
    assert fetched.note.startswith(f"Tool note: {ref.removeprefix('workspace:')} is outside projects/{GARDEN}/")


@pytest.mark.parametrize("context,allowed", [(GARDEN_ROOM, False), ({}, True)])
async def test_open_file_on_binary_files_is_closed_to_a_projects_run(context, allowed):
    from src.infrastructure.agent_manifest import Intent
    service = _cases_files()

    response = await _file_agent(service).process(
        _file_message(Intent.OPEN_FILE, "workspace:binary_files/street-map.txt", context))

    assert response.status == AgentStatus.SUCCESS
    assert ("Kept outside the shed." in response.result) is allowed
    assert response.result.startswith("Tool note: binary_files/street-map.txt is outside") is not allowed


@pytest.mark.parametrize("context,allowed", [(GARDEN_ROOM, False), ({}, True)])
async def test_a_skill_drafts_from_file_in_scratch_is_closed_to_a_projects_run(context, allowed):
    from src.domain.prompt_v3.security import RiskLevel, ValidationResult
    from src.domain.skill import Skill, SkillFileChange
    from src.ports.security_port import SecurityPort
    from src.ports.skill_repository import SkillRepository
    from src.services.skill_service import SkillService
    repo = AsyncMock(spec=SkillRepository)
    repo.list_current.return_value = []
    repo.create_draft.return_value = True
    security = AsyncMock(spec=SecurityPort)
    security.validate.side_effect = lambda text, context, zone=None: ValidationResult(
        sanitized_text=text, risk_level=RiskLevel.SAFE, risk_score=0.0, patterns_detected=[], action_taken="passed",
        metadata={})
    skills = SkillService(repository=repo, security_port=security, file_conversion=_cases_files())
    draft = Skill(name="felt", description="Use when laying felt.", body="Lay it dry.")

    with _bound(context):
        try:
            await skills.draft(ALEX, draft, [SkillFileChange(path="references/felt.md",
                                                             from_file="workspace:scratch/felt-draft.md")])
        except WorkspaceRefused as refused:
            assert not allowed and refused.reason == FOREIGN_PROJECT

    assert (repo.create_draft.await_count == 1) is allowed
