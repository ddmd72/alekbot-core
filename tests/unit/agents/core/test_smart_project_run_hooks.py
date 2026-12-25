"""Hooks 1 and 2 at Smart's call sites (COACHING_PLATFORM_RFC §5.7; P8): `project_tools` is asked for the project's own
tool declarations, the same on every run kind of a generation, and they join the record tools; `run_start` is told the
project and the run (who, the context, the host's record binding when the project writes records) before the pilot's
turn, its handlers answer its tools, writing through the run's workspace session, its summary lines end the owner's
words keyed in the system's voice, and a text write to a registry its tool writes is refused. A toy type part over a
Goal project's catalogue: nothing here names a real type."""
import re
from dataclasses import replace
from typing import Any, Dict, List, Tuple

import pytest

from src.domain.answer_field import AnswerField
from src.domain.coaching_hooks import COACHING_DAY_RUN_ORIGIN, ProjectRun, ProjectRunHooks, ProjectView, RunStart
from src.domain.llm import ToolCall
from src.domain.playbook import GUIDANCE_FIELD_SENTENCE
from src.domain.project_awaiting_answers_texts import AWAITING_ANSWERS_TITLE
from src.domain.system_fingerprint import wrap_system
from src.domain.workspace import WorkspaceCall, WorkspaceResult
from src.infrastructure.delegation_engine import ToolResult
from src.infrastructure.hand_over_tool import build_hand_over_tool_declaration, hand_over_intents
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.services.workspace_service import WorkspaceService
from tests.support.denied_profile import delegate_tool
from tests.support.scripted_llm import ScriptedLLM, tool_results, tools
from tests.unit.agents.core.project_prefix_world import ACCOUNT, AccountPromptBuilder, Process
from tests.unit.agents.core.test_smart_playbook_pilot import DELIVER, PLAYBOOK, _PilotWorld, _Selector
from tests.unit.agents.core.test_smart_project_cache_prefix import OWN, SLUG, USER, _owner_message, _system_message
from tests.unit.agents.core.test_smart_project_catalogue import HEAD, MATERIALS, MATERIALS_MODULE, _world
from tests.unit.agents.core.turn_key_world import KEY

TOY = "toy_record"
TOY_DECLARATION = {"name": TOY, "description": "Write a toy record.",
                   "parameters": {"type": "object", "properties": {"line": {"type": "string"}}, "required": []}}
SUMMARY = ("Code's first summary line.", "Code's second summary line.")


class _Toy:
    """A type's part: declares `toy_record` for a project with registries, and binds its handler to the run through
    the host's record binding; records what each hook was told."""

    def __init__(self) -> None:
        self.views: List[ProjectView] = []
        self.runs: List[ProjectRun] = []
        self.writes: List[Tuple[WorkspaceCall, str, str, Dict[str, Any]]] = []

    def hooks(self) -> ProjectRunHooks:
        return ProjectRunHooks(run_start=self.run_start, project_tools=self.project_tools)

    def project_tools(self, project: ProjectView) -> Tuple[Dict[str, Any], ...]:
        self.views.append(project)
        return (TOY_DECLARATION,) if project.registries else ()

    async def write(self, call: WorkspaceCall, slug: str, tool: str, args: Any, today) -> WorkspaceResult:
        self.writes.append((call, slug, tool, dict(args)))
        return WorkspaceResult(text=f"Tool note: toy line {args.get('line')} kept.")

    async def run_start(self, project: ProjectView, run: ProjectRun) -> RunStart:
        self.runs.append(run)
        handlers = {}
        if run.record is not None:
            inner = run.record(self.write)

            async def handle(call: ToolCall) -> ToolResult:
                result = await inner(call)
                return ToolResult(name=call.name, result_str=f"{result.result_str} (toy)")
            handlers[TOY] = handle
        return RunStart(summary=SUMMARY if run.owner_present else (), handlers=handlers)


async def _run(world, toy: _Toy, message, *steps):
    from src.domain.agent import AgentStatus
    from src.domain.run_project import run_project_of, run_project_scope
    from tests.support.tool_e2e import smart_rig
    from tests.unit.agents.core.test_smart_project_cache_prefix import ZONE
    from tests.unit.agents.core.turn_key_world import ProjectPromptBuilder
    llm = ScriptedLLM([*steps, tools(("deliver_response", {"response": "Roof first."}))])
    agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                      user_timezone=ZONE, project_prompts=world.prompts, workspace_service=world.service,
                      turn_key_source=lambda: KEY, project_run_hooks=toy.hooks())
    with run_project_scope(run_project_of(message.context)):
        response = await agent.execute(message)
    assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
    return llm


def _names(llm) -> list:
    return [t["name"] for t in llm.requests[0].tools]


async def test_the_types_tool_is_declared_on_every_run_kind_and_its_handler_writes_through_the_runs_session():
    world, toy = await _world(MATERIALS_MODULE), _Toy()
    owner = await _run(world, toy, _owner_message(OWN[0]), tools((TOY, {"line": "one"})))
    background = await _run(world, toy, _system_message(), tools((TOY, {"line": "two"})))
    assert _names(owner) == _names(background) and TOY in _names(owner)
    assert _names(owner).index("catalogue") < _names(owner).index(TOY)         # after the general record tools
    assert [v.slug for v in toy.views] == [SLUG, SLUG] and toy.views[0] == toy.views[1]
    assert [r.path for r in toy.views[0].registries] == ["materials.md"]
    assert dict(tool_results(owner))[TOY] == "Tool note: toy line one kept. (toy)"
    [(first, slug, tool, args), (second, _, _, _)] = toy.writes
    assert (slug, tool, args) == (SLUG, TOY, {"line": "one"})
    assert (first.user_id, first.origin) == (USER, "chat") and second.origin.startswith("background:")


async def test_run_start_is_told_who_runs_and_the_context_and_gets_no_record_binding_without_registries():
    world, toy = await _world(MATERIALS_MODULE), _Toy()
    message = _owner_message(OWN[0])
    await _run(world, toy, message)
    [run] = toy.runs
    assert (run.user_id, run.owner_present, run.record is not None) == (USER, True, True)
    assert run.context is message.context
    bare_world, bare = await _world(), _Toy()
    names = _names(await _run(bare_world, bare, _system_message()))
    assert TOY not in names and bare.runs[0].record is None and bare.runs[0].owner_present is False


async def test_the_summary_ends_the_owners_words_keyed_and_a_run_without_it_has_none():
    world, toy = await _world(MATERIALS_MODULE), _Toy()
    owner = await _run(world, toy, _owner_message(OWN[0]))
    last = [m for m in owner.requests[0].messages if m.role == "user"][-1]
    texts = [p.text for p in last.parts if p.text]
    assert texts[-2:] == [wrap_system(SUMMARY[0], KEY), wrap_system(SUMMARY[1], KEY)]
    background = await _run(world, toy, _system_message())
    assert not any(SUMMARY[0] in (p.text or "") for m in background.requests[0].messages for p in m.parts)


async def test_a_text_write_to_a_registry_is_refused_once_the_types_tool_is_declared_too():
    world, toy = await _world(MATERIALS_MODULE), _Toy()
    world.workspace.seed(USER, MATERIALS, HEAD)
    insert = {"command": "insert", "path": MATERIALS, "insert_line": -1, "insert_text": "MA2 · x"}
    llm = await _run(world, toy, _system_message(), tools(("workspace", insert)))
    assert "use catalogue to add or change a record" in dict(tool_results(llm))["workspace"]


class _Always(_Toy):
    """A type part that declares its tool on every project, registries or not, and gives a handler only when the run
    writes records (as `_Toy`)."""

    def project_tools(self, project: ProjectView) -> Tuple[Dict[str, Any], ...]:
        self.views.append(project)
        return (TOY_DECLARATION,)


class _NoHandler(_Toy):
    """A type part that declares its tool and binds no handler to the run."""

    async def run_start(self, project: ProjectView, run: ProjectRun) -> RunStart:
        self.runs.append(run)
        return RunStart()


async def test_a_declared_type_tool_hook_1_gives_no_handler_is_answered_as_an_unknown_tool():
    world, toy = await _world(MATERIALS_MODULE), _NoHandler()
    llm = await _run(world, toy, _owner_message(OWN[0]), tools((TOY, {"line": "one"})))
    assert TOY in _names(llm) and toy.writes == []
    assert dict(tool_results(llm))[TOY].startswith(f"Tool error: unknown tool '{TOY}'")


async def test_a_type_tool_on_a_project_with_no_registries_is_declared_as_the_type_gives_it():
    # COACHING_PLATFORM_RFC §5.7 row 2: the declarations come from the type and template only; the host filters none.
    # The run writes no record (no registries), so the type binds no handler and the call is an unknown tool's.
    world, toy = await _world(), _Always()
    owner = await _run(world, toy, _owner_message(OWN[0]), tools((TOY, {"line": "one"})))
    background = await _run(world, toy, _system_message())
    assert TOY in _names(owner) and _names(owner) == _names(background)
    assert [r.record for r in toy.runs] == [None, None] and toy.views[0].registries == ()
    assert dict(tool_results(owner))[TOY].startswith(f"Tool error: unknown tool '{TOY}'") and toy.writes == []


class _Serial(_Toy):
    """A type part whose handler is bound to the run through the host's serial binding (`ProjectRun.serial`), not its
    record binding: what the kernel's `coaching` tool does."""

    async def run_start(self, project: ProjectView, run: ProjectRun) -> RunStart:
        self.runs.append(run)

        async def handle(call: ToolCall) -> ToolResult:
            return ToolResult(name=call.name, result_str=f"Tool note: toy line {call.args.get('line')} kept.")
        return RunStart(handlers={TOY: run.serial(handle)} if run.serial is not None else {})


async def test_run_start_is_told_the_zone_origin_and_generation_and_binds_a_handler_to_the_runs_session():
    from tests.unit.agents.core.test_smart_project_cache_prefix import ZONE
    world, toy = await _world(MATERIALS_MODULE), _Serial()
    llm = await _run(world, toy, _owner_message(OWN[0]), tools((TOY, {"line": "one"})))
    [run] = toy.runs
    project = await world.prompts.load(USER, SLUG)          # what Smart reads the generation from
    assert (run.zone, run.run_origin) == (ZONE, "chat") and run.serial is not None
    assert project is not None and run.generation == project.generation
    assert dict(tool_results(llm))[TOY] == "Tool note: toy line one kept."


# ----------------------------------------------------------------------------- a room of its own (`own_room`)
# decisions/course_own_room.md: the type alone decides it, so the request's prefix is one whoever starts the run, with the
# project pilot or without it. The world is the prefix tests', its project of the `goal` type the stub playbook knows.

STEP, HANDED, PERSONAL = "toy-step", "hand-over-mail", "shed-check"
DIRECTIVE = "Answer in short paragraphs"
FORMAT = "    output_format {\n        toy_state: the state\n    }"
LEFT_OUT = {"draft_skill", "awaiting_answers"}


class _RoomSkills:
    async def list_skills(self, user_id, project_type=None):
        from src.domain.skill import Skill
        scoped = [Skill(name=n, description=f"Use for {n}.", body="Look at the roof first.", project_types=["goal"])
                  for n in (STEP, HANDED)]
        return [*scoped, Skill(name=PERSONAL, description="When the shed is checked", body="Look.", version=1)]


class _RoomFacts:
    async def get_biographical_context_cached(self, owner_id: str, limit: int = 100):
        return [{"text": "Alex lives at 12 Oak Street in Springfield"}, {"text": DIRECTIVE, "directive": True}]


class _RoomProcess(Process):
    """A process whose Smart serves the `goal` type, in a room of its own (`own`) or not, over a prompt whose tokens
    read `tokens`; `pilot`: the project pilot is on."""

    def __init__(self, world, own: bool, pilot: bool, tokens: str) -> None:
        super().__init__(world)
        self.own, self.pilot, self.tokens = own, pilot, tokens
        self.builders: List[Any] = []

    def smart(self, llm):
        agent = super().smart(llm)
        builder = _RoomBuilder(self.world.account, self.tokens)
        self.builders.append(builder)
        fields = (AnswerField("toy_state", "Where the shed work stands after this reply."),)
        agent.prompt_builder, agent.repository, agent.skill_service = builder, _RoomFacts(), _RoomSkills()
        agent.workspace_service = WorkspaceService(self.world.workspace).with_playbook(PLAYBOOK)
        agent._project_awaiting_answers = self.world.asks
        agent._playbook_pilot = PlaybookPilot(PLAYBOOK, selector=_Selector([])) if self.pilot else None
        agent._project_run_hooks = ProjectRunHooks(answer_fields={"goal": fields},
                                                   own_room=frozenset({"goal"} if self.own else ()))
        return agent


class _RoomBuilder(AccountPromptBuilder):
    """The prefix world's builder over the profile's text; a template asked for again after it was dropped is counted."""

    def __init__(self, account, tokens: str) -> None:
        super().__init__(replace(account, tokens=tokens))
        self.dropped: List[Tuple[Any, ...]] = []

    def invalidate_agent_prompt(self, agent_type, account_id=None, user_id=None) -> None:
        self.dropped.append((agent_type, account_id, user_id))


async def _room(*, own: bool = True, pilot: bool = False, tokens: str = FORMAT):
    world = _PilotWorld(_Selector([]))
    world.asks = _Asks()
    await world.create()
    world.process = _RoomProcess(world, own, pilot, tokens)
    return world


class _Asks:
    """The awaiting-answers list, counting its reads."""

    def __init__(self) -> None:
        self.reads = 0

    async def list_open(self, user_id, slug):
        self.reads += 1
        return []


def _day_run(monkeypatch) -> str:
    from tests.unit.agents.core import project_prefix_world as prefix_world
    monkeypatch.setitem(prefix_world._NOTIFY, "day_run", {
        **prefix_world._NOTIFY["project_reminder"], "fire_key": None,
        "origin_detail": COACHING_DAY_RUN_ORIGIN.removeprefix("background:")})
    return "day_run"


async def test_an_own_room_sends_one_prefix_for_every_run_kind_with_the_pilot_or_without_it(monkeypatch):
    kinds = ("project_reminder", "tutor_call", _day_run(monkeypatch))
    sent = []
    for pilot in (False, True):
        for kind in ("owner_turn", *kinds):         # each a generation's first request: it builds the prefix itself
            sent.append(await (await _room(pilot=pilot)).run(kind))

    def system(request) -> str:
        return re.sub(r'nonce="\w+"', 'nonce="n"', request.system_instruction)    # drawn from the project's record
    for r in sent:
        assert (r.tools, r.response_schema) == (sent[0].tools, sent[0].response_schema)
        assert system(r) == system(sent[0])


@pytest.mark.parametrize("pilot", [False, True])
async def test_what_an_own_room_changes_and_what_the_same_project_has_without_it(pilot):
    own, other = await _room(pilot=pilot), await _room(own=False, pilot=pilot)
    room, plain = await own.owner_turn(OWN[0]), await other.owner_turn(OWN[0])
    names, before = ([t["name"] for t in r.tools] for r in (room, plain))
    assert LEFT_OUT <= set(before) and names == [n for n in before if n not in LEFT_OUT]
    assert "propose_project_text" in names
    offered = delegate_tool(room.tools)["description"]
    assert offered == build_hand_over_tool_declaration(hand_over_intents())["description"]
    assert GUIDANCE_FIELD_SENTENCE not in offered

    [call], [was] = own.process.builders[0].calls, other.process.builders[0].calls
    assert call["agent_type"] == "smart_course" and was["agent_type"] != "smart_course"
    assert [f["text"] for f in call["biographical_facts"]] == [DIRECTIVE] and len(was["biographical_facts"]) == 2
    assert call.get("include_location", True) and call.get("include_directives", True)
    assert f"- {STEP} —" in call["skills_catalog"]
    assert HANDED not in call["skills_catalog"] and PERSONAL not in call["skills_catalog"]
    assert all(f"- {n} —" in was["skills_catalog"] for n in (STEP, HANDED, PERSONAL))

    assert "project_answer_keys" not in room.system_instruction and "project_answer_keys" in plain.system_instruction
    assert room.response_schema == plain.response_schema and "toy_state" in room.response_schema["required"]
    told = ["\n".join(p.text or "" for p in r.messages[-1].parts) for r in (room, plain)]
    assert AWAITING_ANSWERS_TITLE not in told[0] and AWAITING_ANSWERS_TITLE in told[1]
    assert (own.asks.reads, other.asks.reads) == (0, 1)


async def test_an_own_rooms_use_skill_still_loads_a_skill_its_catalogue_does_not_list():
    world = await _room()
    world.scripts.append([tools(("use_skill", {"name": PERSONAL})), tools(("use_skill", {"name": "toy-guess"})), DELIVER])
    await world.owner_turn(OWN[0])
    loaded, missed = [result for _, result in tool_results(world.llms[0])]
    assert f'[Skill "{PERSONAL}" v1]' in loaded
    assert all(name in missed for name in (STEP, HANDED, PERSONAL))


@pytest.mark.parametrize("tokens", [
    pytest.param("SYSTEM", id="no output format"),
    pytest.param("    output_format {\n    }", id="a format that does not name the type's key"),
])
async def test_an_own_rooms_turn_fails_on_a_prompt_without_its_answer_form_and_drops_the_cached_one(tokens):
    from src.domain.agent import AgentStatus
    world = await _room(tokens=tokens)
    llm = ScriptedLLM([])
    message = _owner_message(OWN[0])
    message.context.update(user_id=USER, account_id=ACCOUNT)
    response = await world.process.smart(llm).execute(message)
    assert response.status == AgentStatus.FAILED and "smart_course" in response.error
    assert llm.requests == [] and await world.store.get_prefix_frame(USER, SLUG) is None
    assert world.process.builders[0].dropped == [("smart_course", ACCOUNT, USER)]
