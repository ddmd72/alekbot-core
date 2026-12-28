"""`learner_record`, a Learning project's own record tool (`infrastructure/coaching_types/learning/learner_tool.py`):
its declaration from the project's composed template, its handler (bind_tutor, a turn's records in one call, a spoken
turn's refused word result, the phrase sheet), over the run's workspace session. Moved here with the tool from
`tests/unit/infrastructure/test_project_catalogue_tools.py` (COACHING_PLATFORM_RFC §6.2 row 18, P7)."""
import pytest

from src.domain.llm import ToolCall
from src.domain.project_catalogue_texts import CATALOGUE_TOOL, LEARNING_TOOL
from src.infrastructure.coaching_types.learning.learner_tool import build_learner_record_declaration
from src.infrastructure.project_catalogue_tools import make_record_handler, record_tool_declarations
from src.infrastructure.workspace_tools import WorkspaceSession
from tests.unit.infrastructure.test_project_catalogue_tools import TEMPLATE
from tests.unit.coaching_types.learning.test_words_ledger_service import SETTING, TODAY, USER, World


# --- learner_record (a Learning project's own tool) -------------------------------------------------------------------

def _learning_registries():
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    from src.domain.project_template import ProjectType
    return load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, []).registries()


def _declarations(registries):
    """A project's record tools as Smart declares them: the general ones, then `learner_record` (P7 cut it from
    `record_tool_declarations` into Learning's tool module; COACHING_PLATFORM_RFC §6.2 row 18)."""
    learner = build_learner_record_declaration(registries)
    return [*record_tool_declarations(registries), *([learner] if learner else [])]


def test_the_learner_tool_takes_the_kinds_meaning_fields_and_a_result_and_never_a_clock_field():
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
    from src.domain.coaching_types.learning.word_schedule import WORD_CODE_FIELDS
    decls = _declarations(_learning_registries())
    assert [d["name"] for d in decls] == [LEARNER_RECORD_TOOL]
    props = decls[0]["parameters"]["properties"]
    # no session kind and no open or close: the session record left (COACHING_PLATFORM_RFC §6.3 P5b1)
    # nor a journal, profile or target kind, nor the course map's ops: the old ledgers left (§6.3 P5b2)
    assert props["kind"]["enum"] == ["word", "block"]
    # the measures on a problem word are ops of their own (park, drop, reset); the model gives the measure, code moves the clock
    assert props["op"]["enum"] == ["add", "update", "park", "drop", "reset", "due_today", "topic_map", "send_sheet",
                                   "bind_tutor"]
    assert props["result"]["enum"] == ["pass", "fail"] and props["use"]["enum"] == ["say", "recognise"]
    assert {"word", "meaning", "measure"} <= set(props)
    # the topic map: a word's block, a block's topic, name and plan, and the lesson cap's asked_for_more
    assert {"block", "topic", "name", "plan", "asked_for_more"} <= set(props)
    assert props["plan"]["enum"] == ["open", "complete", "dropped"]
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
    assert [d["name"] for d in _declarations(TEMPLATE.registries())] == [CATALOGUE_TOOL, LEARNING_TOOL]


async def test_bind_tutor_goes_to_the_binding_and_every_other_op_to_the_records():
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
    from src.infrastructure.coaching_types.learning.learner_tool import make_learner_record_handler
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
    from src.domain.coaching_types.learning.learner_record_texts import (
        LEARNER_RECORD_TOOL,
        REASON_TUTOR_OWNER_ONLY,
        REASON_TUTOR_UNAVAILABLE,
    )
    from src.infrastructure.coaching_types.learning.learner_tool import make_learner_record_handler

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
    decl = _declarations(_learning_registries())[0]
    props = decl["parameters"]["properties"]
    records = props["records"]
    single = {name: prop for name, prop in props.items() if name != "records"}
    assert records["type"] == "array" and records["items"]["properties"] == single
    assert records["items"]["required"] == ["op"] and decl["parameters"]["required"] == []


@pytest.fixture
async def learner_world():
    from tests.unit.coaching_types.learning.test_words_ledger_service import LEARNING_SLUG
    w = World()
    await w.sessions.create_project(USER, LEARNING_SLUG, "learning", SETTING)
    return w


def _learner_handler(world, session, bind=None):
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
    from src.infrastructure.coaching_types.learning.learner_tool import make_learner_record_handler
    from tests.unit.coaching_types.learning.test_words_ledger_service import LEARNING_SLUG
    call = world.call(tools={LEARNER_RECORD_TOOL})

    async def record(name, args):
        return await world.words.learner_record(call, LEARNING_SLUG, name, args, TODAY)
    return make_learner_record_handler(make_record_handler(record, session), bind)


def _learner_call(**args):
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
    return ToolCall(name=LEARNER_RECORD_TOOL, args=args)


def _learner_text(world, name):
    from tests.unit.coaching_types.learning.test_words_ledger_service import LEARNING_SLUG
    return world.store.live_text(USER, f"projects/{LEARNING_SLUG}/{name}")


async def test_a_turns_records_in_one_call_are_all_written_in_order_and_answered_one_line_each(learner_world):
    session = WorkspaceSession()
    result = await _learner_handler(learner_world, session)(_learner_call(records=[
        {"kind": "word", "op": "add", "word": "das Haus", "meaning": "the house"},
        {"kind": "word", "op": "add", "word": "die Tür"},
        {"kind": "block", "op": "add", "topic": "Topic one", "name": "Block one"},
    ]))
    lines = result.result_str.splitlines()
    assert not result.failed and lines[0] == "Tool note: 3 records, answered in the order given: 3 written, 0 refused."
    assert lines[1].startswith("1. written: added W1 to words.md") and lines[2].startswith("2. written: added W2")
    assert lines[3].startswith("3. written: added B1 to topics.md") and len(lines) == 4
    words = _learner_text(learner_world, "words.md")
    assert "W1 · das Haus · the house" in words and "W2 · die Tür" in words
    assert "B1 · Topic one · Block one · open" in _learner_text(learner_world, "topics.md")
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
    from src.domain.coaching_types.learning.learner_record_texts import RECORDS_RESEND_ONLY_REFUSED
    handler = _learner_handler(learner_world, WorkspaceSession())
    mixed = await handler(_learner_call(records=[{"kind": "word", "op": "add", "word": "das Haus"},
                                                 {"kind": "word", "op": "add", "word": "das Haus"}]))
    clean = await handler(_learner_call(records=[{"kind": "word", "op": "add", "word": "die Tür"}]))
    assert mixed.result_str.splitlines()[-1] == RECORDS_RESEND_ONLY_REFUSED
    assert "send again only the ones marked refused" in RECORDS_RESEND_ONLY_REFUSED.lower()
    assert RECORDS_RESEND_ONLY_REFUSED not in clean.result_str


async def test_due_today_and_bind_tutor_are_refused_inside_records_and_the_rest_is_written(learner_world):
    from src.domain.coaching_types.learning.learner_record_texts import REASON_NOT_IN_RECORDS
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
    from src.domain.coaching_types.learning import learner_record_texts as texts
    result = await _learner_handler(learner_world, WorkspaceSession())(_learner_call(**args))
    assert result.failed and result.result_str == f"Tool note: nothing was written: {getattr(texts, reason)}."
    assert not _learner_text(learner_world, "words.md")


async def test_an_item_that_is_not_an_object_is_refused_alone(learner_world):
    from src.domain.coaching_types.learning.learner_record_texts import REASON_RECORD_NOT_OBJECT
    result = await _learner_handler(learner_world, WorkspaceSession())(_learner_call(records=[
        "das Haus", {"kind": "word", "op": "add", "word": "das Haus"}]))
    lines = result.result_str.splitlines()
    assert result.failed and lines[1] == f"1. refused: nothing was written: {REASON_RECORD_NOT_OBJECT}."
    assert lines[2].startswith("2. written: added W1")


async def test_a_spoken_turn_refuses_a_words_result_and_passes_every_other_op_to_the_records():
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL, REASON_RESULT_SPOKEN
    from src.infrastructure.coaching_types.learning.learner_tool import make_learner_record_handler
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
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL, REASON_RESULT_SPOKEN
    from src.infrastructure.coaching_types.learning.learner_tool import make_learner_record_handler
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
    props = _declarations(_learning_registries())[0]["parameters"]["properties"]
    assert "block" in props["kind"]["enum"] and "topic_map" in props["op"]["enum"]
    assert {"block", "topic", "name"} <= set(props) and props["plan"]["enum"] == ["open", "complete", "dropped"]
    assert props["asked_for_more"]["type"] == "boolean" and "origin" not in props
    assert props["records"]["items"]["properties"]["asked_for_more"] == props["asked_for_more"]


async def test_topic_map_is_a_call_of_its_own_never_an_item_of_records():
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL, REASON_NOT_IN_RECORDS
    from src.infrastructure.coaching_types.learning.learner_tool import make_learner_record_handler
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
    props = _declarations(_learning_registries())[0]["parameters"]["properties"]
    assert "send_sheet" in props["op"]["enum"]
    assert props["scope"]["enum"] == ["lesson", "block", "topic", "ids"]
    assert props["ids"]["type"] == "array" and props["ids"]["items"] == {"type": "string"}
    item = props["records"]["items"]["properties"]
    assert item["scope"] == props["scope"] and item["ids"] == props["ids"]


def test_without_a_words_file_the_learner_tool_offers_no_sheet_scope_since_a_sheet_is_drawn_from_the_words():
    from src.domain.project_registry import RegistryRole
    files = [f for f in _learning_registries() if f.role is not RegistryRole.WORDS]
    props = _declarations(files)[0]["parameters"]["properties"]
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


async def test_a_sheet_sent_alone_carries_its_file_and_one_with_nothing_to_send_carries_none(learner_world):
    handler = _learner_handler(learner_world, WorkspaceSession())
    await handler(_learner_call(kind="block", op="add", topic="Topic one", name="Block one"))
    empty = await handler(_learner_call(op="send_sheet", scope="lesson"))
    assert not empty.failed and empty.delivery_items == [] and "nothing to send again" in empty.result_str
    await handler(_learner_call(kind="word", op="add", word="phrase 1", meaning="meaning 1", block="B1"))
    sent = await handler(_learner_call(op="send_sheet", scope="block", block="B1"))
    assert not sent.failed and [i.data["data"]["filename"] for i in sent.delivery_items] == ["phrases-B1.md"]


async def test_an_empty_sheet_in_records_is_answered_as_written_so_the_batch_is_not_sent_again(learner_world):
    from src.domain.coaching_types.learning.learner_record_texts import RECORDS_RESEND_ONLY_REFUSED
    handler = _learner_handler(learner_world, WorkspaceSession())
    await handler(_learner_call(kind="block", op="add", topic="Topic one", name="Block one"))
    result = await handler(_learner_call(records=[
        {"kind": "word", "op": "add", "word": "das Haus"},                   # no block: not on B1's sheet
        {"op": "send_sheet", "scope": "block", "block": "B1"},
    ]))
    lines = result.result_str.splitlines()
    assert not result.failed and result.delivery_items == [] and RECORDS_RESEND_ONLY_REFUSED not in result.result_str
    assert lines[2].startswith("2. written: no phrase matches") and "nothing to send again" in lines[2]


# --- the spoken-turn rule (COACHING_PLATFORM_RFC §5.6.2, ruling 16): moved here from Smart in P7 ---------------------

@pytest.mark.parametrize("project_type, owner_present, spoken, inbox, expected", [
    ("learning", True, True, False, (True, True)),       # the learner's voice note: a note, and no word result
    ("learning", True, True, True, (True, False)),       # with a voice tutor call's account shown: the call's results
    ("learning", True, False, False, (False, False)),    # a typed turn
    ("learning", False, True, False, (False, False)),    # a run without the owner
    ("goal", True, True, False, (False, False)),         # another project type
    (None, True, True, False, (False, False)),           # no project
])
def test_a_spoken_learning_turn_gets_the_note_and_its_word_results_are_refused_unless_a_call_is_shown(
        project_type, owner_present, spoken, inbox, expected):
    from src.domain.project_inbox import PROJECT_INBOX_KEY, items_to_context
    from src.domain.project_turn_keys import SPOKEN_TURN_KEY
    from src.infrastructure.coaching_types.learning.learner_tool import spoken_learning_turn
    from tests.unit.agents.core.test_smart_learning_spoken_turn import _tutor_summary
    context = {SPOKEN_TURN_KEY: True} if spoken else {}
    if inbox:
        context[PROJECT_INBOX_KEY] = items_to_context([_tutor_summary()])
    assert spoken_learning_turn(project_type, owner_present, context) == expected


def test_learnings_hook_2_declares_learner_record_only_with_its_registries_and_its_writer():
    # P8: Smart declares every tool hook 2 returns (COACHING_PLATFORM_RFC §5.7 row 2), so Learning's part gives
    # `learner_record` only for a project with Learning's registries and only when the words ledger's service exists
    # (built with the workspace store, which also gives the run its record binding).
    from src.composition.coaching_setup import learning_run_hooks
    from src.domain.coaching_hooks import ProjectView
    from src.services.coaching_types.learning.words_ledger_service import WordsLedgerService
    registries = tuple(_learning_registries())
    learning = ProjectView(slug="vokabeln", project_type="learning", registries=registries)
    words = WordsLedgerService(None, None)   # never called here: the declaration reads the view alone
    [declaration] = learning_run_hooks(words, None).project_tools(learning)
    assert declaration == build_learner_record_declaration(registries)
    assert learning_run_hooks(None, None).project_tools(learning) == ()
    assert learning_run_hooks(words, None).project_tools(ProjectView(slug="shed", project_type="goal")) == ()


# --- the lesson: part of the tool only once Learning is a registered coaching type ----------------------------------

def _with_a_lesson():
    from src.domain.coaching_types.learning.boxes import LESSON
    from tests.unit.coaching_types.learning.test_learning_records import LEARNING
    taken = LEARNING.box(LESSON).evidence_kinds
    kinds = tuple(k for k in LEARNING.vocabulary.evidence_kinds if k.id in taken)
    return build_learner_record_declaration(_learning_registries(), kinds), kinds


def test_a_course_declares_the_lesson_and_leaves_every_parameter_there_was_as_it_was():
    from src.domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_UNCAPPED
    from src.domain.coaching_types.learning.lesson_texts import LESSON_DESCRIPTION, LESSON_PARAMS
    plain = build_learner_record_declaration(_learning_registries())
    course, _ = _with_a_lesson()
    before, props = plain["parameters"]["properties"], course["parameters"]["properties"]
    assert course["description"] == LEARNER_RECORD_UNCAPPED + LESSON_DESCRIPTION
    assert props["op"]["enum"] == [*before["op"]["enum"], "lesson"]
    added = {"action", "evidence", "lesson_plan", "line_ran", "stopped", "stopped_words", "line", "homework",
             "call_sheet", "call_steps", "asked_once", "next_line", "day", "why"}
    assert set(props) - set(before) == added and added <= set(LESSON_PARAMS)
    assert set(before) - set(props) == {"asked_for_more"}         # the lesson's plan says how much is new
    assert all(props[name] == before[name] for name in set(before) - {"op", "kind", "records", "asked_for_more"})
    assert before["records"]["items"]["properties"] == {n: p for n, p in before.items() if n != "records"}
    assert set(props["records"]["items"]["properties"]) == set(props) - {"records"}     # described once: see below
    assert props["action"]["enum"] == ["open", "record", "close", "report"]
    assert props["line_ran"]["enum"] == ["yes", "cut_short"]
    assert props["call_steps"]["type"] == props["homework"]["type"]             # one text, with nothing declared of its inside
    assert set(props["call_steps"]) == {"type", "description"} and "At most 3000 characters" in props["call_steps"]["description"]


def test_the_note_of_an_evidence_says_how_much_of_it_is_kept_in_both_tools():
    from src.domain.coaching.names import MAX_EVIDENCE_NOTE
    from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
    from tests.unit.coaching_types.learning.test_learning_records import LEARNING
    course, _ = _with_a_lesson()
    lesson = course["parameters"]["properties"]["evidence"]["items"]["properties"]
    observe = build_coaching_declaration(LEARNING)["parameters"]["properties"]["records"]["items"]["properties"]
    for fields in (lesson, observe):
        assert f"up to {MAX_EVIDENCE_NOTE} characters" in fields["note"]["description"]


def test_a_course_takes_the_lessons_plan_and_why_it_stopped_and_has_no_cap_of_phrases():
    from src.domain.coaching.api import plan_schema
    from src.domain.coaching_types.learning.lesson_texts import LESSON_DESCRIPTION, LESSON_PARAMS
    plain = build_learner_record_declaration(_learning_registries())
    course, _ = _with_a_lesson()
    props, before = course["parameters"]["properties"], plain["parameters"]["properties"]
    assert set(props) - set(before) == {"action", "evidence", "lesson_plan", "line_ran", "stopped", "stopped_words", "line",
                                        "homework", "call_sheet", "call_steps", "asked_once", "next_line", "day",
                                        "why"} <= set(LESSON_PARAMS) | {"why"}
    assert set(before) - set(props) == {"asked_for_more"} and "asked_for_more" in plain["description"]
    assert course["description"].endswith(LESSON_DESCRIPTION) and "asked_for_more" not in course["description"]
    # the plan's piece is the kernel's, in the course's own word, each part owing its turns, with what a language course
    # adds said before it
    piece = plan_schema("lesson", turns=True)
    assert props["lesson_plan"]["properties"]["parts"]["items"]["required"] == ["name", "text", "turns"]
    assert {k: v for k, v in props["lesson_plan"].items() if k != "description"} == {
        k: v for k, v in piece.items() if k != "description"}
    assert props["lesson_plan"]["description"] == LESSON_PARAMS["lesson_plan"] + piece["description"]
    assert props["stopped"]["enum"] == ["too_much", "stuck", "outside"]


def test_the_tool_of_a_project_without_a_course_is_byte_for_byte_what_it_was():
    import json
    from hashlib import sha256
    tool = build_learner_record_declaration(_learning_registries())
    # The one key added since: which arguments an adapter may send as text (decisions/claude_list_arguments_as_text.md).
    assert tool.pop("text_arguments") == ["records"]
    # The one sentence changed since: a miss in a call takes the place of the day's pass, in every project.
    said = ("a later one. In a call's review two answers count beside a pass of that day: another pass is kept as the day the "
            "word was said right in a call and moves no schedule, and a miss takes the pass's place, because a word missed where "
            "it was needed is not known yet. ")
    before = ("a later one, except a pass in a call's review, which it keeps as the day the word was said right in a call and "
              "which moves no schedule. ")
    assert tool["description"].count(said) == 1
    tool["description"] = tool["description"].replace(said, before)
    declared = json.dumps(tool, ensure_ascii=False, sort_keys=True)
    assert sha256(declared.encode()).hexdigest() == (
        "b06895c4e808547e56c7b1fe9ad28504227040a3e196ad93318a4ba0e70abfb5")


async def test_an_object_with_nothing_in_it_is_not_given(learner_world):
    """A model may fill in every declared parameter empty: a plan of empty fields beside `records` refuses nothing."""
    handler = _learner_handler(learner_world, WorkspaceSession())
    result = await handler(_learner_call(lesson_plan={"why": "", "parts": []}, records=[
        {"kind": "block", "op": "add", "topic": "Topic one", "name": "Block one"}]))
    assert not result.failed, result.result_str


def test_a_lessons_answer_takes_the_boxs_kinds_and_their_fields_but_the_one_code_fills():
    course, kinds = _with_a_lesson()
    answer = course["parameters"]["properties"]["evidence"]["items"]
    assert answer["properties"]["kind"]["enum"] == [k.id for k in kinds] and answer["required"] == ["kind"]
    fields = answer["properties"]["fields"]["properties"]
    assert set(fields) == {f.name for k in kinds for f in k.fields} - {"pack_version"}
    assert fields["help"]["enum"] == ["alone", "with_help", "not_done"]


def _described(schema):
    """The paths of a schema that carry a description of their own."""
    found = [()] if "description" in schema else []
    for name, prop in schema.get("properties", {}).items():
        found += [(name, *path) for path in _described(prop)]
    return found + ([("[]", *path) for path in _described(schema["items"])] if "items" in schema else [])


def test_a_course_describes_each_parameter_once_and_the_items_of_records_say_where():
    from src.domain.coaching_types.learning.lesson_texts import RECORDS_ITEM_WITH_LESSON
    course, _ = _with_a_lesson()
    props = course["parameters"]["properties"]
    item = props["records"]["items"]
    assert _described(item) == [()] and item["description"] == RECORDS_ITEM_WITH_LESSON
    assert "top-level parameters" in item["description"] and item["required"] == ["op"]
    assert set(item["properties"]) == set(props) - {"records"}
    assert all(p.get("description") for p in props.values())                # each is described at the top level

    def bare(schema):
        kept = {k: v for k, v in schema.items() if k != "description"}
        return {**kept, **({"properties": {n: bare(p) for n, p in kept["properties"].items()}} if "properties" in kept else {}),
                **({"items": bare(kept["items"])} if "items" in kept else {})}

    assert item["properties"] == {n: bare(p) for n, p in props.items() if n != "records"}      # the types and enums hold


def test_the_spoken_note_of_a_project_without_a_course_is_byte_for_byte_what_it_was():
    from hashlib import sha256
    from src.domain.coaching_types.learning.learner_record_texts import SPOKEN_TURN_ASK, SPOKEN_TURN_NOTE
    assert SPOKEN_TURN_NOTE.endswith(SPOKEN_TURN_ASK) and "ask the learner to type a short answer" in SPOKEN_TURN_ASK
    assert sha256(SPOKEN_TURN_NOTE.encode()).hexdigest() == (
        "a7eff9feabbe8f80b9c94941397ead8660fa629f8fdbcaf394cab4f5b33eab06")


async def test_a_block_whose_theme_changed_is_renamed_and_its_next_sheet_is_headed_by_the_new_one(learner_world):
    handler = _learner_handler(learner_world, WorkspaceSession())
    await handler(_learner_call(kind="block", op="add", topic="Topic one", name="Block one"))
    await handler(_learner_call(kind="word", op="add", word="phrase 1", meaning="meaning 1", block="B1"))
    renamed = await handler(_learner_call(kind="block", op="update", id="B1", topic="Topic two", name="Block two"))
    assert not renamed.failed, renamed.result_str
    sent = await handler(_learner_call(op="send_sheet", scope="block", block="B1"))
    [sheet] = sent.delivery_items
    assert "Topic two · Block two" in sent.result_str + sheet.data["data"]["content"]
    assert "Topic one" not in sent.result_str + sheet.data["data"]["content"]


def test_only_a_courses_tool_says_when_a_block_is_renamed_and_what_is_to_recognise():
    course, _ = _with_a_lesson()
    plain = build_learner_record_declaration(_learning_registries())
    ops = [tool["parameters"]["properties"]["op"]["description"] for tool in (course, plain)]
    assert ["recognise" in op and "phrase sheet" in op for op in ops] == [True, False]
