"""Smart's record tools (decision project_catalogue_tool.md): declarations built from the project's composed template, a
handler that never raises, and the run's workspace session shared with the `workspace` tool, so the calls of one
response land in the order the model wrote them."""
import asyncio

import pytest

from src.domain.llm import ToolCall
from src.domain.project import AttachedModule
from src.domain.project_catalogue_texts import CATALOGUE_DESCRIPTION, CATALOGUE_TOOL, LEARNING_DESCRIPTION, LEARNING_TOOL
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
    world.store.seed(USER, "scratch/felt-quote.md", "Felt: 10 m², black.")
    session = WorkspaceSession()
    session.record_tools = frozenset({CATALOGUE_TOOL})
    call = world.call()

    async def record(name, args):
        return await world.service.catalogue_record(call, SLUG, name, args, TODAY)
    workspace = make_workspace_handler(world.service, USER, "chat", None, WorkspaceReferences(), session=session)
    catalogue = make_record_handler(record, session)
    # The engine creates a batch's tasks in emission order: the copy first, then its record.
    copy = asyncio.ensure_future(workspace(ToolCall(name="workspace", args={
        "command": "copy", "source": "workspace:scratch/felt-quote.md", "path": FELT_FILE})))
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



# --- learner_record (a Learning project's own tool) -------------------------------------------------------------------

def _learning_registries():
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    from src.domain.project_template import ProjectType
    return load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, []).registries()


def test_the_learner_tool_takes_the_kinds_meaning_fields_and_a_result_and_never_a_clock_field():
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
    from src.domain.word_schedule import WORD_CODE_FIELDS
    decls = record_tool_declarations(_learning_registries())
    assert [d["name"] for d in decls] == [LEARNER_RECORD_TOOL]
    props = decls[0]["parameters"]["properties"]
    assert props["kind"]["enum"] == ["word", "journal", "profile"]
    # the measures on a problem word are ops of their own (park, drop, reset); the model gives the measure, code moves the clock
    assert props["op"]["enum"] == ["add", "update", "park", "drop", "reset", "due_today", "bind_tutor"]
    assert props["result"]["enum"] == ["pass", "fail"] and props["use"]["enum"] == ["say", "recognise"]
    assert {"word", "meaning", "measure", "about", "entry", "language", "minutes_per_day", "window_start"} <= set(props)
    assert not set(WORD_CODE_FIELDS) & set(props) and "date" not in props
    assert {"parked_until", "dropped"} <= set(WORD_CODE_FIELDS) and not {"parked_until", "dropped"} & set(props)
    assert decls[0]["parameters"]["required"] == ["op"]
    assert [d["name"] for d in record_tool_declarations(TEMPLATE.registries())] == [CATALOGUE_TOOL, LEARNING_TOOL]


async def test_bind_tutor_goes_to_the_binding_and_every_other_op_to_the_records():
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
    from src.infrastructure.project_catalogue_tools import make_learner_record_handler
    from src.infrastructure.delegation_engine import ToolResult
    seen = []

    async def records(call):
        seen.append(call.args["op"])
        return ToolResult(name=call.name, result_str="Tool note: written.")

    async def bind():
        return "Tool note: the tutor is bound to vocabulario; palavras lost it."

    handler = make_learner_record_handler(records, bind)
    bound = await handler(ToolCall(name=LEARNER_RECORD_TOOL, args={"op": "bind_tutor"}))
    assert not bound.failed and bound.result_str == "Tool note: the tutor is bound to vocabulario; palavras lost it."
    assert not (await handler(ToolCall(name=LEARNER_RECORD_TOOL, args={"op": "due_today"}))).failed
    assert seen == ["due_today"]


async def test_bind_tutor_without_the_learner_or_with_a_failing_store_is_refused_and_never_raises():
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL, REASON_TUTOR_OWNER_ONLY, REASON_TUTOR_UNAVAILABLE
    from src.infrastructure.project_catalogue_tools import make_learner_record_handler

    async def records(call):
        raise AssertionError("bind_tutor never reaches the records")

    async def down():
        raise RuntimeError("store down")

    call = ToolCall(name=LEARNER_RECORD_TOOL, args={"op": "bind_tutor"})
    no_learner = await make_learner_record_handler(records, None)(call)
    assert no_learner.failed and no_learner.result_str.startswith("Tool note:") \
        and REASON_TUTOR_OWNER_ONLY in no_learner.result_str
    failing = await make_learner_record_handler(records, down)(call)
    assert failing.failed and REASON_TUTOR_UNAVAILABLE in failing.result_str


async def test_a_spoken_turn_refuses_a_words_result_and_passes_every_other_op_to_the_records():
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL, REASON_RESULT_SPOKEN
    from src.infrastructure.project_catalogue_tools import make_learner_record_handler
    from src.infrastructure.delegation_engine import ToolResult
    seen = []

    async def records(call):
        seen.append(call.args["op"])
        return ToolResult(name=call.name, result_str="Tool note: written.")

    result = {"kind": "word", "op": "update", "id": "W1", "result": "fail"}
    spoken = make_learner_record_handler(records, None, spoken=True)
    refused = await spoken(ToolCall(name=LEARNER_RECORD_TOOL, args=result))
    assert refused.failed and refused.result_str.startswith("Tool note:") and REASON_RESULT_SPOKEN in refused.result_str
    others = ({"kind": "word", "op": "add", "word": "o livro"},
              {"kind": "word", "op": "update", "id": "W1", "meaning": "the book"}, {"op": "due_today"})
    for args in others:
        assert not (await spoken(ToolCall(name=LEARNER_RECORD_TOOL, args=args))).failed
    assert seen == ["add", "update", "due_today"]
    typed = await make_learner_record_handler(records, None)(ToolCall(name=LEARNER_RECORD_TOOL, args=result))
    assert not typed.failed and seen == ["add", "update", "due_today", "update"]
