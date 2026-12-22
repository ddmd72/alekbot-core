"""Smart's record tools (decision project_catalogue_tool.md): declarations built from the project's composed template, a
handler that never raises, and the run's workspace session shared with the `workspace` tool, so the calls of one
response land in the order the model wrote them."""
import asyncio

import pytest

from src.domain.llm import ToolCall
from src.domain.project import AttachedModule
from src.domain.project_catalogue_texts import CATALOGUE_DESCRIPTION, CATALOGUE_TOOL, LEARNING_DESCRIPTION, LEARNING_TOOL
from src.domain.run_project import run_project_scope
from src.domain.workspace import WorkspaceReferences, WorkspaceResult
from src.infrastructure.project_catalogue_tools import (
    build_catalogue_declaration,
    build_learning_declaration,
    make_record_handler,
    record_tool_declarations,
)
from src.infrastructure.workspace_tools import WorkspaceSession, make_workspace_handler
from tests.unit.domain.project_type_fixtures import AREA, GOAL, compose
from tests.unit.services.test_workspace_service_catalogue_record import (
    FELT_FILE, MATERIALS, SETTING, SLUG, TODAY, USER, World,
)

TEMPLATE = compose(GOAL, ("catalogue", {"kind": "materials", "fields": ("ref", "use")}),
                   ("catalogue", {"kind": "suppliers", "fields": ("contact", "use")}), ("learning", {}))


def test_the_catalogue_tool_names_the_projects_kinds_and_says_which_kinds_use_each_own_field():
    decl = build_catalogue_declaration(TEMPLATE.registries())
    props = decl["parameters"]["properties"]
    assert decl["name"] == CATALOGUE_TOOL and decl["description"] == CATALOGUE_DESCRIPTION
    assert props["kind"]["enum"] == ["materials", "suppliers"] and props["op"]["enum"] == ["add", "update"]
    assert list(props) == ["kind", "op", "id", "name", "aliases", "description", "ref", "use", "contact", "status",
                           "member_word"]
    assert props["ref"]["description"].startswith("materials: where the material is")
    assert props["use"]["description"].startswith("materials, suppliers: what the material is for")
    assert props["contact"]["description"] == "suppliers: the record's contact, one line of text."
    assert props["aliases"]["type"] == "array" and props["status"]["enum"] == ["active", "inactive"]
    assert decl["parameters"]["required"] == ["kind", "op"]


def test_the_learning_tool_takes_the_meaning_fields_and_never_the_ones_code_owns():
    decl = build_learning_declaration(TEMPLATE.registries())
    props = decl["parameters"]["properties"]
    assert decl["name"] == LEARNING_TOOL and decl["description"] == LEARNING_DESCRIPTION
    assert props["kind"]["enum"] == ["review", "mistakes"]
    assert set(props) == {"kind", "op", "id", "item", "key_idea", "topic", "result", "ref", "cause", "what", "why",
                          "correct_approach", "prevention_rule", "status", "seen_again"}
    assert props["cause"]["enum"] == ["concept", "method", "careless", "misread", "time"]
    assert props["seen_again"]["type"] == "boolean"


def test_a_project_without_a_catalogue_or_learning_gets_no_record_tool():
    assert record_tool_declarations(compose(AREA).registries()) == []
    assert [d["name"] for d in record_tool_declarations(TEMPLATE.registries())] == [CATALOGUE_TOOL, LEARNING_TOOL]
    only_learning = compose(GOAL, ("learning", {})).registries()
    assert [d["name"] for d in record_tool_declarations(only_learning)] == [LEARNING_TOOL]


async def test_the_handler_never_raises_and_releases_the_lock():
    session = WorkspaceSession()

    async def boom(name, args):
        raise RuntimeError("down")
    result = await make_record_handler(boom, session)(ToolCall(name=CATALOGUE_TOOL, args={"kind": "materials"}))
    assert result.failed and result.result_str.startswith("Tool note: nothing was written: the project's files")
    assert not session.lock.locked()


async def test_a_written_records_generation_joins_the_session():
    session = WorkspaceSession()

    async def ok(name, args):
        return WorkspaceResult(text="Tool note: added MA1", generations={MATERIALS: 7})
    result = await make_record_handler(ok, session)(ToolCall(name=CATALOGUE_TOOL, args={}))
    assert not result.failed and session.generations == {MATERIALS: 7}


@pytest.fixture
async def world():
    w = World()
    await w.sessions.create_project(USER, SLUG, "goal", SETTING, modules=[
        AttachedModule(name="catalogue", params={"kind": "materials", "fields": ["ref", "use"]})])
    return w


async def test_a_copy_and_its_record_in_one_batch_land_in_the_order_written(world):
    # The project's own run copies a file that reached it through its inbox: a project's folder is written only by
    # its own runs, which read nothing outside it.
    inbox_copy = f"projects/{SLUG}/inbox/0a1b2c3d-felt-quote.md"
    world.store.seed(USER, inbox_copy, "Felt: 10 m², black.")
    session = WorkspaceSession()
    session.record_tools = frozenset({CATALOGUE_TOOL})
    call = world.call()

    async def record(name, args):
        return await world.service.catalogue_record(call, SLUG, name, args, TODAY)
    workspace = make_workspace_handler(world.service, USER, "chat", None, WorkspaceReferences(), session=session)
    catalogue = make_record_handler(record, session)
    # The engine creates a batch's tasks in emission order: the copy first, then its record.
    with run_project_scope(SLUG):        # each task copies the run's context, as the engine's tasks do
        copy = asyncio.ensure_future(workspace(ToolCall(name="workspace", args={
            "command": "copy", "source": f"workspace:{inbox_copy}", "path": FELT_FILE})))
        add = asyncio.ensure_future(catalogue(ToolCall(name=CATALOGUE_TOOL, args={
            "kind": "materials", "op": "add", "name": "Roofing felt quote", "ref": f"workspace:{FELT_FILE}"})))
    copied, added = await asyncio.gather(copy, add)
    assert not copied.failed and not added.failed, (copied.result_str, added.result_str)
    assert f"MA1 · Roofing felt quote · - · workspace:{FELT_FILE} · " in world.store.live_text(USER, MATERIALS)
    assert set(session.generations) == {FELT_FILE, MATERIALS}


def test_the_catalogue_schema_has_member_word_as_an_optional_boolean():
    decl = build_catalogue_declaration(TEMPLATE.registries())
    prop = decl["parameters"]["properties"]["member_word"]
    assert prop["type"] == "boolean" and prop["description"].startswith("true when what you write rests on the word")
    assert "member_word" not in decl["parameters"]["required"]


def test_the_learning_schema_has_no_member_word():
    assert "member_word" not in build_learning_declaration(TEMPLATE.registries())["parameters"]["properties"]
