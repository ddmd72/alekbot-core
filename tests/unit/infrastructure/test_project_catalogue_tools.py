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
    assert props["kind"]["enum"] == ["word", "block", "journal", "profile", "target", "session"]
    # the measures on a problem word are ops of their own (park, drop, reset); the model gives the measure, code moves the clock
    assert props["op"]["enum"] == ["add", "update", "park", "drop", "reset", "due_today", "topic_map", "send_sheet",
                                   "bind_tutor", "item_state", "course", "open", "close"]
    assert props["result"]["enum"] == ["pass", "fail"] and props["use"]["enum"] == ["say", "recognise"]
    assert {"word", "meaning", "measure", "about", "entry", "language", "minutes_per_day", "window_start"} <= set(props)
    # the topic map: a word's block, a block's topic, name and plan, and the lesson cap's asked_for_more
    assert {"block", "topic", "name", "plan", "asked_for_more"} <= set(props)
    assert props["plan"]["enum"] == ["open", "complete", "dropped"] and "lesson" in props["about"]["enum"]
    # a word's origin is code's (set from the run), never the model's
    assert "origin" in WORD_CODE_FIELDS and "origin" not in props
    assert not set(WORD_CODE_FIELDS) & set(props) and "date" not in props
    assert {"parked_until", "dropped"} <= set(WORD_CODE_FIELDS) and not {"parked_until", "dropped"} & set(props)
    # A batch call carries `records` and no top-level `op`, so the top level requires nothing (code refuses a call with
    # neither; a top-level anyOf is refused by Anthropic's input_schema); each item requires `op`, takes the single
    # call's parameters and, like it, never a clock field.
    assert decls[0]["parameters"]["required"] == []
    item = props["records"]["items"]
    assert props["records"]["type"] == "array" and item["type"] == "object" and item["required"] == ["op"]
    assert item["properties"] == {name: prop for name, prop in props.items() if name != "records"}
    assert not set(WORD_CODE_FIELDS) & set(item["properties"]) and "date" not in item["properties"]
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


# --- learner_record's records: a turn's records in one call --------------------------------------------------------

def test_records_takes_items_with_the_single_calls_parameters_and_neither_shape_is_required():
    decl = record_tool_declarations(_learning_registries())[0]
    props = decl["parameters"]["properties"]
    records = props["records"]
    single = {name: prop for name, prop in props.items() if name != "records"}
    assert records["type"] == "array" and records["items"]["properties"] == single
    assert records["items"]["required"] == ["op"] and decl["parameters"]["required"] == []


@pytest.fixture
async def learner_world():
    from tests.unit.services.test_workspace_service_catalogue_record import LEARNING_SLUG
    w = World()
    await w.sessions.create_project(USER, LEARNING_SLUG, "learning", SETTING)
    return w


def _learner_handler(world, session, bind=None):
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
    from src.infrastructure.project_catalogue_tools import make_learner_record_handler
    from tests.unit.services.test_workspace_service_catalogue_record import LEARNING_SLUG
    call = world.call(tools={LEARNER_RECORD_TOOL})

    async def record(name, args):
        return await world.service.catalogue_record(call, LEARNING_SLUG, name, args, TODAY)
    return make_learner_record_handler(make_record_handler(record, session), bind)


def _learner_call(**args):
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
    return ToolCall(name=LEARNER_RECORD_TOOL, args=args)


def _learner_text(world, name):
    from tests.unit.services.test_workspace_service_catalogue_record import LEARNING_SLUG
    return world.store.live_text(USER, f"projects/{LEARNING_SLUG}/{name}")


async def test_a_turns_records_in_one_call_are_all_written_in_order_and_answered_one_line_each(learner_world):
    session = WorkspaceSession()
    result = await _learner_handler(learner_world, session)(_learner_call(records=[
        {"kind": "word", "op": "add", "word": "das Haus", "meaning": "the house"},
        {"kind": "word", "op": "add", "word": "die Tür"},
        {"kind": "journal", "op": "add", "about": "call", "entry": "ten minutes of free talk"},
    ]))
    lines = result.result_str.splitlines()
    assert not result.failed and lines[0] == "Tool note: 3 records, answered in the order given: 3 written, 0 refused."
    assert lines[1].startswith("1. written: added W1 to words.md") and lines[2].startswith("2. written: added W2")
    assert lines[3].startswith("3. written: added J1 to journal.md") and len(lines) == 4
    words = _learner_text(learner_world, "words.md")
    assert "W1 · das Haus · the house" in words and "W2 · die Tür" in words
    assert f"J1 · {TODAY.isoformat()} · call · ten minutes of free talk" in _learner_text(learner_world, "journal.md")
    assert not session.lock.locked()


async def test_a_refused_record_never_stops_the_others_and_fails_the_call(learner_world):
    result = await _learner_handler(learner_world, WorkspaceSession())(_learner_call(records=[
        {"kind": "word", "op": "add", "word": "das Haus"},
        {"kind": "word", "op": "add", "word": "das Haus"},
        {"kind": "word", "op": "add", "word": "der Tisch"},
    ]))
    lines = result.result_str.splitlines()
    assert result.failed and lines[0] == "Tool note: 3 records, answered in the order given: 2 written, 1 refused."
    assert lines[1].startswith("1. written: added W1")
    assert lines[2].startswith("2. refused: nothing was written: this word is already W1")
    assert lines[3].startswith("3. written: added W2")
    assert "W2 · der Tisch" in _learner_text(learner_world, "words.md")


async def test_a_batch_with_a_refused_record_says_to_send_again_only_the_refused_ones(learner_world):
    from src.domain.learner_record_texts import RECORDS_RESEND_ONLY_REFUSED
    handler = _learner_handler(learner_world, WorkspaceSession())
    mixed = await handler(_learner_call(records=[{"kind": "word", "op": "add", "word": "das Haus"},
                                                 {"kind": "word", "op": "add", "word": "das Haus"}]))
    clean = await handler(_learner_call(records=[{"kind": "word", "op": "add", "word": "die Tür"}]))
    assert mixed.result_str.splitlines()[-1] == RECORDS_RESEND_ONLY_REFUSED
    assert "send again only the ones marked refused" in RECORDS_RESEND_ONLY_REFUSED.lower()
    assert RECORDS_RESEND_ONLY_REFUSED not in clean.result_str


async def test_due_today_and_bind_tutor_are_refused_inside_records_and_the_rest_is_written(learner_world):
    from src.domain.learner_record_texts import REASON_NOT_IN_RECORDS
    bound = []

    async def bind():
        bound.append(True)
        return "Tool note: bound."
    result = await _learner_handler(learner_world, WorkspaceSession(), bind)(_learner_call(records=[
        {"op": "due_today"}, {"op": "bind_tutor"}, {"kind": "word", "op": "add", "word": "das Brot"}]))
    lines = result.result_str.splitlines()
    assert result.failed and bound == []
    assert lines[1] == f"1. refused: nothing was written: {REASON_NOT_IN_RECORDS}."
    assert lines[2] == f"2. refused: nothing was written: {REASON_NOT_IN_RECORDS}."
    assert lines[3].startswith("3. written: added W1") and "W1 · das Brot" in _learner_text(learner_world, "words.md")


async def test_a_single_record_call_is_answered_as_before(learner_world):
    result = await _learner_handler(learner_world, WorkspaceSession())(_learner_call(
        kind="word", op="add", word="das Haus", records=[]))
    assert not result.failed and result.result_str.startswith("Tool note: added W1 to words.md, now: W1 · das Haus")


@pytest.mark.parametrize("args, reason", [
    ({"op": "add", "records": [{"kind": "word", "op": "add", "word": "das Haus"}]}, "REASON_RECORDS_ALONE"),
    ({"records": "das Haus"}, "REASON_RECORDS_NOT_LIST"),
])
async def test_a_records_call_that_is_not_a_list_of_records_alone_writes_nothing(learner_world, args, reason):
    from src.domain import learner_record_texts as texts
    result = await _learner_handler(learner_world, WorkspaceSession())(_learner_call(**args))
    assert result.failed and result.result_str == f"Tool note: nothing was written: {getattr(texts, reason)}."
    assert not _learner_text(learner_world, "words.md")


async def test_an_item_that_is_not_an_object_is_refused_alone(learner_world):
    from src.domain.learner_record_texts import REASON_RECORD_NOT_OBJECT
    result = await _learner_handler(learner_world, WorkspaceSession())(_learner_call(records=[
        "das Haus", {"kind": "word", "op": "add", "word": "das Haus"}]))
    lines = result.result_str.splitlines()
    assert result.failed and lines[1] == f"1. refused: nothing was written: {REASON_RECORD_NOT_OBJECT}."
    assert lines[2].startswith("2. written: added W1")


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


async def test_a_spoken_turn_refuses_a_words_result_sent_as_an_item_of_records_and_writes_the_rest():
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL, REASON_RESULT_SPOKEN
    from src.infrastructure.project_catalogue_tools import make_learner_record_handler
    from src.infrastructure.delegation_engine import ToolResult
    seen = []

    async def records(call):
        seen.append(call.args["op"])
        return ToolResult(name=call.name, result_str="Tool note: written.")

    spoken = make_learner_record_handler(records, None, spoken=True)
    result = await spoken(ToolCall(name=LEARNER_RECORD_TOOL, args={"records": [
        {"kind": "word", "op": "update", "id": "W1", "result": "fail"},
        {"kind": "word", "op": "add", "word": "o livro"}]}))
    lines = result.result_str.splitlines()
    assert result.failed and seen == ["add"]
    assert lines[1].startswith("1. refused:") and REASON_RESULT_SPOKEN in lines[1]
    assert lines[2].startswith("2. written:")


def test_the_learner_tool_takes_blocks_topic_map_and_asked_for_more_and_never_the_words_origin():
    props = record_tool_declarations(_learning_registries())[0]["parameters"]["properties"]
    assert "block" in props["kind"]["enum"] and "topic_map" in props["op"]["enum"]
    assert {"block", "topic", "name"} <= set(props) and props["plan"]["enum"] == ["open", "complete", "dropped"]
    assert props["asked_for_more"]["type"] == "boolean" and "origin" not in props
    assert props["records"]["items"]["properties"]["asked_for_more"] == props["asked_for_more"]


async def test_topic_map_is_a_call_of_its_own_never_an_item_of_records():
    from src.domain.learner_record_texts import LEARNER_RECORD_TOOL, REASON_NOT_IN_RECORDS
    from src.infrastructure.project_catalogue_tools import make_learner_record_handler
    from src.infrastructure.delegation_engine import ToolResult
    seen = []

    async def records(call):
        seen.append(call.args["op"])
        return ToolResult(name=call.name, result_str="Tool note: 0 topics.")

    handle = make_learner_record_handler(records, None)
    alone = await handle(ToolCall(name=LEARNER_RECORD_TOOL, args={"op": "topic_map"}))
    batched = await handle(ToolCall(name=LEARNER_RECORD_TOOL, args={"records": [{"op": "topic_map"}]}))
    assert not alone.failed and seen == ["topic_map"]
    assert batched.failed and REASON_NOT_IN_RECORDS in batched.result_str


# --- send_sheet: an item of records that reads the items before it, its file carried out on the tool result ----------

def test_the_learner_tool_takes_send_sheet_with_its_scope_and_ids():
    props = record_tool_declarations(_learning_registries())[0]["parameters"]["properties"]
    assert "send_sheet" in props["op"]["enum"]
    assert props["scope"]["enum"] == ["lesson", "block", "topic", "ids"]
    assert props["ids"]["type"] == "array" and props["ids"]["items"] == {"type": "string"}
    item = props["records"]["items"]["properties"]
    assert item["scope"] == props["scope"] and item["ids"] == props["ids"]


def test_without_a_words_file_the_learner_tool_offers_no_sheet_scope_since_a_sheet_is_drawn_from_the_words():
    from src.domain.project_registry import RegistryRole
    files = [f for f in _learning_registries() if f.role is not RegistryRole.WORDS]
    props = record_tool_declarations(files)[0]["parameters"]["properties"]
    assert "asked_for_more" in props
    assert "scope" not in props and "ids" not in props


async def test_a_sheet_sent_as_the_last_item_of_records_holds_the_phrases_the_earlier_items_added(learner_world):
    handler = _learner_handler(learner_world, WorkspaceSession())
    block = await handler(_learner_call(kind="block", op="add", topic="Topic one", name="Block one"))
    assert not block.failed, block.result_str
    result = await handler(_learner_call(records=[
        {"kind": "word", "op": "add", "word": "phrase 1", "meaning": "meaning 1", "block": "B1"},
        {"kind": "word", "op": "add", "word": "phrase 2", "meaning": "meaning 2", "block": "B1"},
        {"op": "send_sheet", "scope": "lesson"},
    ]))
    lines = result.result_str.splitlines()
    assert not result.failed and lines[3].startswith('3. written: the sheet "Topic one · Block one · ')
    [item] = result.delivery_items
    content = item.data["data"]["content"]
    assert "phrase 1\nmeaning 1\n" in content and "phrase 2\nmeaning 2\n" in content
    assert " · lesson · lesson of B1 Block one on " in _learner_text(learner_world, "journal.md")


async def test_a_sheet_sent_alone_carries_its_file_and_one_with_nothing_to_send_carries_none(learner_world):
    handler = _learner_handler(learner_world, WorkspaceSession())
    await handler(_learner_call(kind="block", op="add", topic="Topic one", name="Block one"))
    empty = await handler(_learner_call(op="send_sheet", scope="lesson"))
    assert not empty.failed and empty.delivery_items == [] and "nothing to send again" in empty.result_str
    await handler(_learner_call(kind="word", op="add", word="phrase 1", meaning="meaning 1", block="B1"))
    sent = await handler(_learner_call(op="send_sheet", scope="block", block="B1"))
    assert not sent.failed and [i.data["data"]["filename"] for i in sent.delivery_items] == ["phrases-B1.md"]


async def test_an_empty_sheet_in_records_is_answered_as_written_so_the_batch_is_not_sent_again(learner_world):
    from src.domain.learner_record_texts import RECORDS_RESEND_ONLY_REFUSED
    handler = _learner_handler(learner_world, WorkspaceSession())
    await handler(_learner_call(kind="block", op="add", topic="Topic one", name="Block one"))
    result = await handler(_learner_call(records=[
        {"kind": "journal", "op": "add", "about": "note", "entry": "a short contact"},
        {"op": "send_sheet", "scope": "block", "block": "B1"},
    ]))
    lines = result.result_str.splitlines()
    assert not result.failed and result.delivery_items == [] and RECORDS_RESEND_ONLY_REFUSED not in result.result_str
    assert lines[2].startswith("2. written: no phrase matches") and "nothing to send again" in lines[2]


def test_the_learner_tool_declares_the_session_ops_and_their_own_parameter_names():
    props = record_tool_declarations(_learning_registries())[0]["parameters"]["properties"]
    assert "session" in props["kind"]["enum"] and {"open", "close"} <= set(props["op"]["enum"])
    assert props["session_plan"]["type"] == "array" and props["session_plan"]["items"] == {"type": "string"}
    assert {"session_kind", "outcome", "why", "item"} <= set(props)
    # a block's plan is its own string field: the session's plan did not take its name
    assert props["plan"]["enum"] == ["open", "complete", "dropped"]
    # the open meaning says the kind is not needed on the item the open session is on
    assert "not needed" in props["session_kind"]["description"]
