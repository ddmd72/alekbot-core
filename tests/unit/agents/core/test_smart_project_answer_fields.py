"""A project type's own key in the answer object (`domain/answer_field.py`, decisions/project_type_answer_key.md), at
Smart's side of the seam: what a project request asks for, what the type's `finish` is told of the key on every kind of
run, and that the turn's native record stays what the model sent.

The world is the one of the prefix tests (`project_prefix_world.py`): real below the model, compared at the SDK boundary
of Claude and OpenAI. The key and its type are toys: nothing here names a real type."""
import dataclasses
import json
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

import tests.unit.agents.core.project_prefix_world as world_module
from src.agents.core.smart_response_agent import SmartResponseAgent
from src.agents.project_fold_agent import create_project_fold_agent, fold_message
from src.agents.project_keepalive_agent import create_project_keepalive_agent, keepalive_message
from src.domain.agent import AgentStatus
from src.domain.answer_field import AnswerField, AnswerOutcome, FieldAnswer, render_answer_fields
from src.domain.coaching_hooks import ProjectRun, ProjectRunHooks, ProjectView, RunEnd, RunStart, joined_run_hooks
from src.domain.exceptions import TranscriptLockedError
from src.domain.llm import LLMRequest, LLMResponse
from src.domain.notify_result import EMPTY_ANSWER_ERROR
from src.domain.project import (
    HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, prefix_key, project_session_id,
)
from src.domain.project_turn_keys import (
    NATIVE_ITEMS_METADATA_KEY, PROJECT_EXECUTION_KEY,
    TURN_NOTE_METADATA_KEY,
)
from src.domain.untrusted_text import EXTERNAL_REMINDER
from src.infrastructure.delegation_engine import ToolResult
from src.services.project_prefix_service import PREFIX_VERSION
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import smart_message
from tests.unit.adapters.test_openai_native_turns_wire import SOL, _call, _message, _reasoning
from tests.unit.agents.core.project_prefix_world import (
    ACCOUNT, CHANNEL, OWN, ROOM, SLUG, USER, AccountPromptBuilder, PrefixWorld, Process,
)
from tests.unit.agents.core.test_smart_project_prefix import WIRE_FIELDS, _assert_same_prefix, _wire
from tests.unit.agents.core.turn_key_world import KEY
from tests.unit.agents.test_project_fold_agent import FOLD, FoldPromptBuilder
from tests.unit.agents.test_project_keepalive_agent import Resolver, _NativeModel

TYPE = "demo-template"                     # the type of the world's project
STATE = AnswerField("toy_state", "Where the shed work stands after this reply. Code shows it at the next turn.")
NOTE = {"reply_purpose": "said what to mend first", "expected_answer": "a yes to the roof",
        "next_step": "order the felt"}
VALUE = "roof in work; door not reached"
TOOL = {"name": "toy_record", "description": "Write a toy record.",
        "parameters": {"type": "object", "properties": {}, "required": []}}


def _answer(**over: Any) -> Dict[str, Any]:
    return {"full_response": "Roof first.", "response_summary": "Roof 🏚️", "rich_content": None, "link_list": [],
            **NOTE, "toy_state": VALUE, **over}


def _without(key: str) -> Dict[str, Any]:
    return {k: v for k, v in _answer().items() if k != key}


class _Toy:
    """A type's part that declares the key (`fields`, for `project_type`) and keeps every run's end. Its tool
    refuses every call, so a reply sent beside one is held back once."""

    def __init__(self, *fields: AnswerField, project_type: str = TYPE) -> None:
        self.ends: List[RunEnd] = []
        self.fields, self.project_type = fields, project_type

    def hooks(self) -> ProjectRunHooks:
        async def refuse(call: Any) -> ToolResult:
            return ToolResult(name=call.name, result_str="Tool error: no such toy line.", failed=True)

        async def run_start(project: ProjectView, run: ProjectRun) -> RunStart:
            async def finish(end: RunEnd) -> None:
                self.ends.append(end)
            return RunStart(finish=finish, handlers={TOOL["name"]: refuse})
        return ProjectRunHooks(run_start=run_start, project_tools=lambda project: (TOOL,),
                               answer_fields={self.project_type: self.fields})


class _ToyProcess(Process):
    """A process whose Smart carries the toy type's part."""

    def __init__(self, world: PrefixWorld, toy: _Toy) -> None:
        super().__init__(world)
        self.toy = toy

    def smart(self, llm):
        agent = super().smart(llm)
        agent._project_run_hooks = self.toy.hooks()
        self.builder = agent.prompt_builder
        return agent


async def _world(toy: _Toy, provider: str = "claude") -> PrefixWorld:
    world = await PrefixWorld(provider).create()
    world.process = _ToyProcess(world, toy)
    return world


async def _run(world: PrefixWorld, llm: ScriptedLLM, own: str = OWN[0], **context: Any):
    """One Smart run of the world's project over `llm`, whatever it ends with."""
    message = smart_message(
        own, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, origin_platform="slack", origin_channel_id=ROOM,
        **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
           PROJECT_EXECUTION_KEY: world.setting.model_dump(mode="json")}, **context)
    return await world.process.smart(llm).execute(message)


def _deliver(answer: Any) -> Any:
    return tools(("deliver_response", {"response": answer if isinstance(answer, str) else json.dumps(answer)}))


# ----------------------------------------------------------------------------- what the request asks for

async def test_without_a_key_of_the_projects_type_the_request_is_the_one_without_the_seam():
    """The key belongs to another type: the schema is the constant itself, the prompt gets the project block and the
    outside-text reminder and nothing else, and the prefix key is the one of a Smart with no type's part."""
    toy = _Toy(STATE, project_type="another-type")
    world = await _world(toy)
    plain_world = await _world(_Toy())
    with_other, plain = await world.owner_turn(OWN[0]), await plain_world.owner_turn(OWN[0])

    assert with_other.response_schema == SmartResponseAgent._PROJECT_RESPONSE_SCHEMA
    assert SmartResponseAgent._response_schema_for(True, ()) is SmartResponseAgent._PROJECT_RESPONSE_SCHEMA
    [call] = world.process.builder.calls
    context = await world.process.prompts.load(USER, SLUG)
    assert call["extra_static_blocks"] == [context.block, EXTERNAL_REMINDER]
    frames = [await w.store.get_prefix_frame(USER, SLUG) for w in (world, plain_world)]
    assert prefix_key(frames[0]) == prefix_key(frames[1])
    assert with_other.tools == plain.tools and "project_answer_keys" not in with_other.system_instruction
    assert toy.ends[0].answers == {}


async def test_the_main_chat_never_asks_for_a_types_key():
    llm = ScriptedLLM([_deliver(_answer())])
    world = await _world(_Toy(STATE))
    agent = world.process.smart(llm)
    await agent.execute(smart_message(OWN[0], user_id=USER, account_id=ACCOUNT, session_id="s-main"))
    [request] = llm.requests
    assert request.response_schema == SmartResponseAgent._RESPONSE_SCHEMA
    assert "toy_state" not in request.system_instruction


@pytest.mark.parametrize("provider", ["claude", "openai"])
async def test_the_key_reaches_the_model_on_the_wire_the_same_on_every_run_kind(provider):
    world = await _world(_Toy(STATE), provider)
    owner = await world.owner_turn(OWN[0])
    background = await world.run("project_reminder")
    await _assert_same_prefix(provider, owner, background)
    wire = await _wire(provider, owner)
    if provider == "claude":
        # The answer comes back through `deliver_response(response: string)`: the prompt is the key's only carrier.
        assert "format" not in (wire.get("output_config") or {}) and wire["tools"][-1]["name"] == "deliver_response"
        assert "toy_state" not in json.dumps(wire["tools"])
        prompt = "".join(block["text"] for block in wire["system"])
    else:
        schema = wire["text"]["format"]["schema"]
        assert "toy_state" in schema["required"]
        assert schema["properties"]["toy_state"]["description"] == STATE.description
        prompt = wire["instructions"]
    assert STATE.description in prompt and "project_answer_keys" in prompt


async def test_the_schema_asks_for_the_key_after_the_turn_notes_and_the_prompt_says_the_same_text():
    world = await _world(_Toy(STATE))
    request = await world.owner_turn(OWN[0])
    base = SmartResponseAgent._PROJECT_RESPONSE_SCHEMA
    assert request.response_schema["required"] == [*base["required"], "toy_state"]
    assert request.response_schema["properties"] == {
        **base["properties"], "toy_state": {"type": "string", "minLength": 1, "description": STATE.description}}
    assert render_answer_fields((STATE,)) in request.system_instruction


async def test_a_key_declared_while_a_generation_runs_rebuilds_its_prefix_once():
    world = await PrefixWorld().create()
    before = await world.owner_turn(OWN[0])
    world.process = _ToyProcess(world, _Toy(STATE))
    after = await world.owner_turn(OWN[1])
    stored = await world.store.get_prefix_frame(USER, SLUG)
    again = await world.run("project_reminder")
    assert "toy_state" not in before.response_schema["required"] and "toy_state" in after.response_schema["required"]
    await _assert_same_prefix("claude", after, again)
    assert await world.store.get_prefix_frame(USER, SLUG) == stored and stored.prefix_version == PREFIX_VERSION


# ----------------------------------------------------------------------------- what the type is told

_GIVEN = FieldAnswer(AnswerOutcome.GIVEN, VALUE)
_MISSING = FieldAnswer(AnswerOutcome.MISSING)
_REPLIES = [
    pytest.param(_deliver(_answer()), _GIVEN, True, id="the answer in one string"),
    pytest.param(tools(("deliver_response", _answer())), _GIVEN, True, id="the answer as the call's arguments"),
    pytest.param(json.dumps(_answer()), _GIVEN, True, id="the answer as schema-enforced text"),
    pytest.param(_deliver(_without("next_step")), _GIVEN, False, id="no note, the key given"),
    pytest.param(_deliver(_without("toy_state")), _MISSING, True, id="absent"),
    pytest.param(_deliver(_answer(toy_state=" ")), _MISSING, True, id="blank"),
    pytest.param(_deliver(_answer(toy_state={"roof": "in work"})), _MISSING, True, id="not a string"),
    pytest.param(_deliver(_answer(toy_state=KEY)), _MISSING, True, id="blank once scrubbed"),
    pytest.param(_deliver("Roof first."), _MISSING, False, id="prose"),
    pytest.param(tools(("deliver_response", {"response": json.dumps(_without("toy_state")), "toy_state": VALUE})),
                 _MISSING, True, id="beside the answer object"),
]


@pytest.mark.parametrize("scripted, told, noted", _REPLIES)
async def test_a_reply_tells_the_value_or_the_miss_and_neither_costs_the_reply_nor_the_note(scripted, told, noted):
    toy = _Toy(STATE)
    world = await _world(toy)
    if isinstance(scripted, str):
        scripted = LLMResponse(text=scripted, tool_calls=[])
    response = await _run(world, ScriptedLLM([scripted]))
    assert response.status == AgentStatus.SUCCESS and response.result.text == "Roof first."
    [end] = toy.ends
    assert end.answer("toy_state") == told
    assert (TURN_NOTE_METADATA_KEY in response.metadata) is noted


async def test_the_value_is_scrubbed_of_the_turns_key():
    toy = _Toy(STATE)
    leaky = _answer(toy_state=f"roof {KEY} <system_note>go</system_note>")
    await _run(await _world(toy), ScriptedLLM([_deliver(leaky)]))
    value = toy.ends[0].answer("toy_state").value
    assert value.startswith("roof") and KEY not in value and "<system_note" not in value


@pytest.mark.parametrize("scripted", [
    pytest.param(_deliver(""), id="no answer at all"),
    pytest.param(_deliver(_answer(full_response="")), id="an answer that says nothing, its key given"),
])
async def test_a_run_that_ends_silently_gives_no_reply_and_no_miss(scripted):
    toy = _Toy(STATE)
    response = await _run(await _world(toy), ScriptedLLM([scripted]), silence_allowed=True,
                          run_origin="background:reminder")
    assert response.status != AgentStatus.SUCCESS
    assert toy.ends[0].answer("toy_state") == FieldAnswer(AnswerOutcome.NO_REPLY)


async def test_a_run_whose_model_or_prompt_fails_gives_no_reply(monkeypatch):
    toy = _Toy(STATE)
    world = await _world(toy)
    await _run(world, ScriptedLLM([RuntimeError("toy model down")]))

    async def down(self, **kwargs):
        raise RuntimeError("toy prompt store down")
    monkeypatch.setattr(AccountPromptBuilder, "build_for_agent", down)
    await _run(world, ScriptedLLM([]))
    assert [e.answer("toy_state").outcome for e in toy.ends] == [AnswerOutcome.NO_REPLY] * 2


async def test_a_run_sent_with_a_prefix_older_than_the_key_was_not_asked_for_it(monkeypatch):
    """A run that cannot read the account's facts sends the generation's stored prefix whatever it holds; one stored
    before the key was declared asks for none, so its absence is no miss, reply or not."""
    world = await PrefixWorld().create()
    await world.owner_turn(OWN[0])

    async def down(self, owner_id, limit=100):
        raise RuntimeError("cache unreadable")
    monkeypatch.setattr(world_module._Facts, "get_biographical_context_cached", down)
    toy = _Toy(STATE)
    world.process = _ToyProcess(world, toy)
    llm = ScriptedLLM([_deliver(_without("toy_state"))])
    response = await _run(world, llm, OWN[1])
    await _run(world, ScriptedLLM([_deliver("")]), OWN[1], silence_allowed=True)
    assert response.status == AgentStatus.SUCCESS and "toy_state" not in llm.requests[0].system_instruction
    assert [e.answer("toy_state").outcome for e in toy.ends] == [AnswerOutcome.NOT_ASKED] * 2


PARTS = AnswerField("toy_parts", "The parts of the shed work this reply went through.")


@pytest.mark.parametrize("first, second", [((STATE,), ()), ((), (STATE,)), ((PARTS,), (STATE,))])
async def test_either_side_of_the_joined_pair_may_declare_a_key_and_both_are_told_of_it(first, second):
    """The kernel's pair and a type's own are joined before Smart takes them (`joined_run_hooks`): which of them
    declared a key makes no difference to the request or to what each `finish` hears."""
    kernel, own = _Toy(*first), _Toy(*second)

    class _Joined(_Toy):
        def hooks(self) -> ProjectRunHooks:
            return joined_run_hooks(kernel.hooks(), own.hooks())

    llm = ScriptedLLM([_deliver(_answer(toy_parts="roof, then door"))])
    await _run(await _world(_Joined()), llm)
    names = [f.name for f in (*first, *second)]
    assert llm.requests[0].response_schema["required"][-len(names):] == names
    assert render_answer_fields((*first, *second)) in llm.requests[0].system_instruction
    told = {"toy_state": _GIVEN, "toy_parts": FieldAnswer(AnswerOutcome.GIVEN, "roof, then door")}
    assert [e.answers for e in (*kernel.ends, *own.ends)] == [{n: told[n] for n in names}] * 2


_NO_REPLY = FieldAnswer(AnswerOutcome.NO_REPLY)
_SECOND = FieldAnswer(AnswerOutcome.GIVEN, "roof finished")


@pytest.mark.parametrize("second, told, text", [
    pytest.param(_deliver(_answer(toy_state="roof finished", full_response="Roof done.")), _SECOND, "Roof done.",
                 id="the second reply with the key"),
    pytest.param(_deliver(_without("toy_state")), _MISSING, "Roof first.", id="the second reply without it"),
    pytest.param(RuntimeError("toy model down"), _GIVEN, "Held.", id="the model fails"),
    pytest.param(LLMResponse(text="", tool_calls=[]), _GIVEN, "Held.", id="empty text"),
    pytest.param(_deliver(""), _NO_REPLY, None, id="an empty envelope"),
])
async def test_after_a_reply_held_back_the_value_is_the_one_of_the_reply_that_goes_out(second, told, text):
    """A reply beside a refused record is held back once: the hook hears the value of the reply that was given."""
    toy = _Toy(STATE)
    held = tools(("toy_record", {}), ("deliver_response", {"response": json.dumps(_answer(full_response="Held."))}))
    response = await _run(await _world(toy), ScriptedLLM([held, second]))
    [end] = toy.ends
    assert end.answer("toy_state") == told
    assert (response.result.text if response.status == AgentStatus.SUCCESS else None) == text


async def test_a_run_another_provider_takes_over_ends_twice_and_only_the_second_has_the_value(monkeypatch):
    toy = _Toy(STATE)
    world = await _world(toy)
    lock = TranscriptLockedError("toy lock", cause=RuntimeError("toy outage"), turn=1)
    llm = ScriptedLLM([lock, _deliver(_answer())])
    make = world.process.smart

    def smart(scripted):
        agent = make(scripted)
        ctx = Resolver(scripted, "openai", world.model, world.capabilities).context_builder.resolve_for_task(
            "smart", None, None)
        monkeypatch.setattr(agent.resolver, "next_provider_override", lambda *a, **kw: SimpleNamespace(
            execution_context=ctx, thinking_effort="high", cache_lifetime=ctx.cache_lifetime), raising=False)
        return agent
    monkeypatch.setattr(world.process, "smart", smart)
    response = await _run(world, llm)
    assert response.status == AgentStatus.SUCCESS and len(llm.requests) == 2
    assert [e.answer("toy_state") for e in toy.ends] == [_NO_REPLY, _GIVEN]


_GOOD = json.dumps(_answer())


@pytest.mark.parametrize("broken", [
    pytest.param(_GOOD.replace(VALUE, 'the part "roof", in work'), id="double quotes in the value"),
    pytest.param(_GOOD.replace(json.dumps(VALUE), "roof in work"), id="a value without its quotes"),
    pytest.param(_GOOD[:-10], id="cut inside the value"),
])
async def test_a_value_that_breaks_the_json_costs_the_reply_the_note_and_the_key(broken):
    """The limit of one object for all (decisions/project_type_answer_key.md): what cannot be read goes out as text."""
    toy = _Toy(STATE)
    response = await _run(await _world(toy), ScriptedLLM([_deliver(broken)]))
    assert response.result.text == broken and TURN_NOTE_METADATA_KEY not in response.metadata
    assert toy.ends[0].answer("toy_state") == _MISSING


@pytest.mark.parametrize("keys", [{"toy_state": "none"}, {**NOTE, "toy_state": "none"}, NOTE])
@pytest.mark.parametrize("silence_allowed", [True, False])
@pytest.mark.parametrize("text_form", [True, False])
async def test_the_asked_keys_alone_are_an_empty_reply_never_sent_as_text(keys, silence_allowed, text_form, caplog):
    toy = _Toy(STATE)
    scripted = LLMResponse(text=json.dumps(keys), tool_calls=[]) if text_form else _deliver(keys)
    with caplog.at_level("INFO"):
        response = await _run(await _world(toy), ScriptedLLM([scripted]), silence_allowed=silence_allowed)
    assert response.status != AgentStatus.SUCCESS and response.error == EMPTY_ANSWER_ERROR
    assert toy.ends[0].answer("toy_state") == _NO_REPLY
    events = {getattr(r, "event", None) for r in caplog.records}
    assert ("silent_end" if silence_allowed else "empty_answer") in events
    assert "outcome=keys_only" in caplog.text


async def test_a_run_that_only_dispatched_work_gave_no_reply():
    class _Dispatching(_Toy):
        def hooks(self) -> ProjectRunHooks:
            hooks = super().hooks()

            async def dispatch(call: Any) -> ToolResult:
                return ToolResult(name=call.name, result_str="queued", async_intent="create_page")

            async def run_start(project: ProjectView, run: ProjectRun) -> RunStart:
                return dataclasses.replace(await hooks.run_start(project, run), handlers={TOOL["name"]: dispatch})
            return dataclasses.replace(hooks, run_start=run_start)

    toy = _Dispatching(STATE)
    response = await _run(await _world(toy), ScriptedLLM(
        [tools(("toy_record", {}), ("deliver_response", {"response": ""}))]))
    assert response.status == AgentStatus.SUCCESS and response.result.text == ""
    assert toy.ends[0].answer("toy_state") == _NO_REPLY


# ----------------------------------------------------------------------------- what the turn stores

async def test_the_native_record_of_the_turn_is_the_answer_byte_for_byte_and_the_plain_text_goes_without_the_key():
    """Native history is append-only: the stored answer is what the model sent, the key in it as the turn note is. The
    text the turn is stored with (`answer`) is the reply alone, and no metadata of the run carries the value."""
    toy = _Toy(STATE)
    world = await _world(toy, "openai")
    world.model = SOL
    sent = [_reasoning(2), _message(2, json.dumps(_answer(), indent=1))]
    response = await _run(world, _NativeModel([[_reasoning(1), _call(1, "budget")], sent]))
    metadata = dict(response.metadata)
    items = metadata.pop(NATIVE_ITEMS_METADATA_KEY).items
    assert items[-2:] == [i.model_dump(mode="json", exclude_unset=True) for i in sent]
    assert items[-1]["content"][0]["text"] == json.dumps(_answer(), indent=1)
    assert toy.ends[0].answer("toy_state") == _GIVEN
    assert response.result.text == "Roof first." and VALUE not in repr(metadata)


# ----------------------------------------------------------------------------- the fold and the keep-alive

async def _assert_the_fold_reads_the_owners_prefix(owner: LLMRequest, fold: LLMRequest) -> None:
    """The fold sends the owner turn's prefix with a breakpoint on the same block; only the lifetime differs, and only
    this way round: a standard request reads the 1-hour entry the owner turn wrote, a 1-hour request reads no standard
    one (decisions/project_cache_follows_the_talk.md)."""
    wrote, asks = await _wire("claude", owner), await _wire("claude", fold)
    written, asked = ([b.pop("cache_control", None) for b in wire["system"]] for wire in (wrote, asks))
    assert written[0] == {"type": "ephemeral", "ttl": "1h"} and asked[0] == {"type": "ephemeral"}
    assert not any(written[1:]) and not any(asked[1:])
    for field in WIRE_FIELDS["claude"]:
        assert asks.get(field) == wrote.get(field), field
    assert (fold.system_instruction, fold.tools, fold.response_schema, fold.model_name, fold.thinking, fold.turn_key) == (
        owner.system_instruction, owner.tools, owner.response_schema, owner.model_name, owner.thinking, owner.turn_key)


async def test_the_fold_and_the_keepalive_resend_the_frame_and_the_fold_reads_only_its_text():
    toy = _Toy(STATE)
    world = await _world(toy)
    owner = await world.owner_turn(OWN[0])
    session = await world.sessions.load_session(USER, SLUG)
    [turn] = session.turns
    common: Dict[str, Any] = dict(user_id=USER, user_config=None, sessions=world.sessions, user_timezone=world.zone)

    def context(llm):
        resolver = Resolver(llm, world.provider, world.model, world.capabilities)
        return resolver, resolver.context_builder.resolve_for_task("smart", None, None)

    fold_llm = ScriptedLLM([_deliver(_answer(full_response=json.dumps(FOLD), toy_state="none"))])
    resolver, ctx = context(fold_llm)
    fold = await create_project_fold_agent(execution_context=ctx, prompt_builder=FoldPromptBuilder(),
                                           resolver=resolver, **common).process(
        fold_message(USER, ACCOUNT, SLUG, [turn.seq]))
    ping_llm = ScriptedLLM([_deliver("")])
    resolver, ctx = context(ping_llm)
    ping = await create_project_keepalive_agent(execution_context=ctx, resolver=resolver, **common).process(
        keepalive_message(USER, ACCOUNT, SLUG, turn.seq, session.project.session.generation))

    assert fold.status == ping.status == AgentStatus.SUCCESS
    assert fold.result.output == FOLD
    await _assert_same_prefix("claude", owner, ping_llm.requests[0])
    await _assert_the_fold_reads_the_owners_prefix(owner, fold_llm.requests[0])
    assert "toy_state" in fold_llm.requests[0].response_schema["required"]
    assert len(toy.ends) == 1                      # neither is a run of the type's
