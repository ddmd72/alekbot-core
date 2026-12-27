"""Smart's project-pilot path (`agents/core/smart_response_agent.py`): the owner's turn selects, the pointers ride the
keyed turn note, the pointed entries' text rides the run's request as its last keyed turn-local part (never a tool turn,
never stored, placed again in each run that points it), code events (a worker's result, the first run after a fold) ride
the TurnEvent header, a delegated result gets the guidance field and its body a keyed note after the tool results, and a
failed turn ends uncommitted. Real Smart, real pilot, real workspace service serving the stub tree, the
real project world of the prefix tests; only the model, the selector and the delegated specialist are scripted. Text
constants are referred to by name; the stub tree's entries are the harness's, not the shipped texts."""
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List

import pytest

from src.adapters.filesystem_playbook_loader import load_playbook
from src.agents.core.smart_response_agent import SmartResponseAgent
from src.domain.agent import AgentResponse, AgentStatus
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.llm import USER_TURN_SYSTEM_ANCHOR, ToolCall
from src.domain.coaching_hooks import ReadRoot, with_read_root
from src.domain.playbook import (
    GUIDANCE_FIELD_SENTENCE, PLACED_ENTRIES_HEADER, PLAYBOOK_ROOT, SELECTOR_POINTER_LINE, PlaybookEvent, PlaybookTrace,
)
from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, project_session_id
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY, TOOL_ACTIVITY_METADATA_KEY
from src.domain.system_fingerprint import wrap_system
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.workspace import WorkspaceReferences
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.infrastructure.workspace_tools import make_workspace_handler
from src.services.workspace_service import WorkspaceService
from tests.support.scripted_llm import ScriptedLLM, text, tools
from tests.support.tool_e2e import smart_message, smart_rig
from tests.unit.agents.core.project_prefix_world import (
    ACCOUNT, ANSWER, CHANNEL, OWN, ROOM, SLUG, USER, AccountPromptBuilder, PrefixWorld, Process, _Facts, _NoJobs,
    _NoPlace, _ProjectTexts, _Skills,
)
from tests.unit.agents.core.turn_key_world import KEY
from tests.unit.agents.test_project_keepalive_agent import Resolver
from tests.support.denied_profile import coordinator_denying
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

STUB = Path(__file__).resolve().parents[4] / "scripts" / "validation" / "playbook_pilot" / "stub_playbook"
PLAYBOOK = load_playbook(STUB)
COMMON, GOAL = "playbook/common/stub-common.md", "playbook/goal/stub-goal.md"
WORKER, DELEGATED, FOLD = ("playbook/common/events/worker-result.md", "playbook/common/events/delegated-result.md",
                           "playbook/common/events/after-fold.md")
DELIVER = tools(("deliver_response", {"response": ANSWER}))


def _line(path: str) -> str:
    """The selector pilot's pointer line (every world here builds the pilot without a ranker)."""
    return SELECTOR_POINTER_LINE.format(tag=PLAYBOOK.get(path).tag, path=path)


class _Specialist(AgentCoordinator):
    """The real coordinator's gates with the delegated specialist answered by a fixed result."""

    async def handle_delegation(self, intent, query, context, calling_agent_id):
        return AgentResponse.success(task_id="t", agent_id="specialist", result=f"specialist says: {query}")


class _Selector:
    def __init__(self, entries: List[str]) -> None:
        self.entries, self.calls = entries, []

    async def __call__(self, **kwargs: Any) -> List[str]:
        self.calls.append(kwargs)
        return list(self.entries)


class _PilotProcess(Process):
    """The prefix world's process whose Smart also holds the pilot and a workspace serving the playbook."""

    def __init__(self, world: "_PilotWorld", pilot: PlaybookPilot) -> None:
        super().__init__(world)
        self.pilot, self.builders = pilot, []

    def smart(self, llm) -> SmartResponseAgent:
        w = self.world
        builder = AccountPromptBuilder(w.account)
        self.builders.append(builder)
        return smart_rig(
            llm, user_id=USER, prompt_builder=builder, session_store=w.reader,
            resolver=Resolver(llm, w.provider, w.model, w.capabilities), user_timezone=w.zone,
            coordinator=_Specialist(), repository=_Facts(w.account), skill_service=_Skills(w.account),
            project_texts=_ProjectTexts(), project_management=_NoPlace(), long_turn_registry=_NoJobs(),
            project_prompts=self.prompts, turn_key_source=lambda: KEY, playbook_pilot=self.pilot,
            workspace_service=WorkspaceService(w.workspace).with_playbook(PLAYBOOK))


class _PilotWorld(PrefixWorld):
    """The prefix world with one scripted model per run, taken from `scripts` in order (default: just the answer)."""

    def __init__(self, selector: _Selector, **pilot_kw: Any) -> None:
        super().__init__()
        self.traces: List[PlaybookTrace] = []
        self.pilot = PlaybookPilot(PLAYBOOK, selector=selector, trace_sink=self.traces.append, **pilot_kw)
        self.process = _PilotProcess(self, self.pilot)
        self.scripts: List[List[Any]] = []
        self.llms: List[ScriptedLLM] = []
        self.responses: List[AgentResponse] = []

    async def create(self) -> "_PilotWorld":
        """The prefix world's project, of the `goal` type (the stub tree's type folder)."""
        await self.sessions.create_project(USER, SLUG, "goal", self.setting, state_snapshot="Roof: open")
        await self.store.set_bound_channel(USER, SLUG, ROOM)
        await self.bindings.save(ChannelBinding(channel_id=ROOM, agent_type="project", intent="project",
                                                created_by=USER, kind=BINDING_KIND_PROJECT, project_slug=SLUG))
        await self.state.save_primary(USER, "slack", "D0PRIMARY")
        return self

    async def route_message(self, message, process=None):
        llm = ScriptedLLM(self.scripts.pop(0) if self.scripts else [DELIVER])
        response = await (process or self.process).smart(llm).execute(message)
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
        self.llms.append(llm)
        self.requests.append(llm.requests[0])
        self.responses.append(response)
        return response


async def _world(entries=(COMMON, GOAL)) -> _PilotWorld:
    selector = _Selector([e.removeprefix("playbook/") for e in entries])
    world = _PilotWorld(selector)
    world.selector = selector
    return await world.create()


def _carried_parts(request) -> List[str]:
    """Every text part of the turn's own user message (the owner's words, the keyed note, the event part)."""
    own = [m for m in request.messages if m.role == "user" and any(p.text for p in m.parts)][-1]
    return [p.text for p in own.parts if p.text]


def _carried(request) -> str:
    return "\n".join(_carried_parts(request))


def _results(request) -> List[str]:
    return [p.tool_response["response"]["result"] for m in request.messages for p in m.parts if p.tool_response]


def _viewed(request) -> List[str]:
    return [p.tool_call.args["path"] for m in request.messages for p in m.parts
            if p.tool_call and p.tool_call.name == "workspace"]


async def _bodies(paths, tree=PLAYBOOK) -> str:
    """The unkeyed text a run must carry for `paths`: the header, then each entry exactly as a model's own `view` of
    its path reads, separated by blank lines."""
    handler = make_workspace_handler(WorkspaceService(InMemoryWorkspaceStore()).with_playbook(tree), USER, "chat", None,
                                     WorkspaceReferences(), playbook=True)
    views = [(await handler(ToolCall(name="workspace", args={"command": "view", "path": p}))).result_str for p in paths]
    return "\n\n".join([PLACED_ENTRIES_HEADER, *views])


def _run_key(request) -> str:
    """The run's key, as the first keyed part of the turn's own user message (the turn note or the event header) has it."""
    return re.search(r'<system_note key="([^"]+)">', _carried(request)).group(1)


def _run_start_placement(request):
    """The run-start placement: the one placed part of the request, the last part of its last (user) message, turn-local."""
    last = request.messages[-1]
    (part,) = _placed_parts(request)
    assert last.role == "user" and part is last.parts[-1] and part.turn_local
    return part


class TestOwnersTurn:
    async def test_pointers_ride_the_turn_note_and_the_entries_ride_the_last_part_before_the_model_runs(self):
        world = await _world()
        request = await world.owner_turn(OWN[0])
        parts = _carried_parts(request)
        note = next(t for t in parts if _line(COMMON) in t)
        assert _line(GOAL) in note and "<system_note" in note                      # inside the keyed note
        assert _viewed(request) == [] and _results(request) == []                  # no synthetic view turn
        placed = _run_start_placement(request)                                      # the placement comes last
        assert placed.text == wrap_system(await _bodies([COMMON, GOAL]), _run_key(request))
        assert parts.index(note) < parts.index(placed.text)                         # after the pointer lines
        assert [c["owner_message"] for c in world.selector.calls] == [OWN[0]]

    async def test_the_pilot_profile_is_used_and_no_anchor_is_sent(self):
        world = await _world()
        request = await world.owner_turn(OWN[0])
        agent_types = [c["agent_type"] for c in world.process.builders[0].calls]
        assert agent_types == ["smart_project_pilot"]
        assert USER_TURN_SYSTEM_ANCHOR not in _carried(request)

    async def test_the_tools_name_the_playbook_and_the_guidance_field(self):
        world = await _world()
        request = await world.owner_turn(OWN[0])
        by_name = {t["name"]: t for t in request.tools}
        assert by_name["delegate_to_specialist"]["description"].endswith(GUIDANCE_FIELD_SENTENCE)
        assert "playbook/" in by_name["workspace"]["description"]

    async def test_the_stored_tool_activity_holds_no_placement(self):
        world = await _world()
        await world.owner_turn(OWN[0])
        assert not world.responses[0].metadata.get(TOOL_ACTIVITY_METADATA_KEY)   # no real tool ran: nothing is stored

    async def test_the_next_turn_of_the_generation_points_again_and_places_again_in_its_own_part(self):
        world = await _world()
        await world.owner_turn(OWN[0])
        request = await world.owner_turn(OWN[1])
        assert _line(GOAL) in _carried(request)
        history = "".join(p.text or "" for m in request.messages[:-1] for p in m.parts)
        assert OWN[0] in history and "<stub-" not in history and _viewed(request) == []   # the past turn shows no body
        placed = _run_start_placement(request)
        assert placed.text == wrap_system(await _bodies([COMMON, GOAL]), _run_key(request))
        assert world.traces[1].already_placed == [] and world.traces[1].placed == [COMMON, GOAL]

    async def test_the_selector_sees_the_bots_last_reply(self):
        world = await _world()
        await world.owner_turn(OWN[0])
        await world.owner_turn(OWN[1])
        assert world.selector.calls[1]["last_reply"] == "Roof first, then the door."

    async def test_a_fold_starts_a_new_generation_with_its_event_and_places_again(self):
        world = await _world(entries=())
        await world.owner_turn(OWN[0])
        await world.cut()
        world.selector.entries = ["goal/stub-goal.md"]
        request = await world.owner_turn(OWN[1])
        assert _line(FOLD) in _carried(request)
        placed = _run_start_placement(request)                       # the note's entry, then the event's
        assert placed.text == wrap_system(await _bodies([GOAL, FOLD]), _run_key(request))
        assert _viewed(request) == [] and world.traces[1].events == ["fold"]

    async def test_a_filtered_pointer_is_neither_carried_nor_placed(self):
        selector = _Selector(["common/stub-common.md", "goal/stub-goal.md"])
        world = _PilotWorld(selector, pointer_filter=lambda trace, path: path != COMMON)
        await world.create()
        request = await world.owner_turn(OWN[0])
        assert _line(COMMON) not in _carried(request) and _viewed(request) == []
        placed = _run_start_placement(request)
        assert placed.text == wrap_system(await _bodies([GOAL]), _run_key(request))
        assert world.traces[0].filtered == [COMMON]


class TestCodeEvents:
    async def test_a_workers_result_carries_its_pointer_on_the_header_and_selects_nothing(self):
        world = await _world()
        request = await world.run("external_task_delivery")
        assert _line(WORKER) in _carried(request)
        assert world.selector.calls == []                                 # not the owner's turn
        assert world.traces[0].events == ["worker_result"] and world.traces[0].owner_turn is False
        parts = _carried_parts(request)
        header = next(t for t in parts if _line(WORKER) in t)
        placed = _run_start_placement(request)
        assert placed.text == wrap_system(await _bodies([WORKER]), _run_key(request))
        assert parts.index(header) < parts.index(placed.text) and _viewed(request) == []

    async def test_a_background_run_without_an_event_changes_nothing(self):
        world = await _world()
        request = await world.run("project_reminder")
        assert _viewed(request) == [] and world.traces[0].events == []


    async def test_pointers_join_the_header_of_a_run_that_already_carries_an_event(self):
        world = await _world(entries=())
        await world.owner_turn(OWN[0])
        await world.cut()
        request = await world.run("draft_event")                           # a TurnEvent header, and the fold's pointer
        carried = _carried(request)
        assert _line(FOLD) in carried and world.traces[1].events == ["fold"]
        part = next(t for t in _carried_parts(request) if _line(FOLD) in t)
        assert part.index(_line(FOLD)) < part.index("</system_note>") < part.index("rules.md")   # inside the header
        assert "rules.md: the roof comes first" in carried


class TestDelegatedResult:
    async def test_the_result_carries_the_guidance_field_and_the_body_rides_a_note_after_it(self):
        world = await _world(entries=())
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              DELIVER])
        await world.owner_turn(OWN[2])
        second = world.llms[0].requests[1]
        [response] = [p.tool_response["response"] for m in second.messages for p in m.parts
                      if p.tool_response and p.tool_response["name"] == "delegate_to_specialist"]
        assert response["result"].endswith("specialist says: felt price") or "felt price" in response["result"]
        assert _line(DELEGATED) in response["guidance"]
        message = second.messages[-1]                                # the batch's results message, nothing after it
        assert message.role == "user" and [p.tool_response is not None for p in message.parts] == [True, False]
        note = message.parts[-1]
        assert note.text == wrap_system(await _bodies([DELEGATED]), _run_key(world.llms[0].requests[0]))
        # A project request (NATIVE_TURN_HISTORY_RFC §4.1): the note is turn context, never outside text.
        assert second.project_layout and note.turn_local and not note.third_party and _viewed(second) == []
        assert world.traces[0].guidance == [("search_web", [DELEGATED])]

    async def test_the_guidance_pointer_is_not_stored_with_the_turn(self):
        world = await _world(entries=())
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              DELIVER])
        await world.owner_turn(OWN[2])
        activity = world.responses[0].metadata[TOOL_ACTIVITY_METADATA_KEY]
        assert "felt price" in activity and _line(DELEGATED) not in activity


class TestTraceAndLedger:
    async def test_a_successful_turn_commits_its_trace(self):
        world = await _world()
        await world.owner_turn(OWN[0])
        [trace] = world.traces
        assert (trace.committed, trace.ended, trace.owner_turn, trace.slug) == (True, True, True, SLUG)

    async def test_a_failed_turn_ends_uncommitted_and_the_retry_places_the_entries_again(self):
        world = await _world()
        message = _owner_message(world, OWN[0], 1)
        llm = ScriptedLLM([RuntimeError("provider down")] * 6)
        response = await world.process.smart(llm).execute(message)
        assert response.status != AgentStatus.SUCCESS
        [trace] = world.traces
        assert (trace.committed, trace.ended) == (False, True)
        request = await world.owner_turn(OWN[1])                          # the retry places the entries again
        placed = _run_start_placement(request)
        assert placed.text == wrap_system(await _bodies([COMMON, GOAL]), _run_key(request))
        assert world.traces[1].placed == [COMMON, GOAL] and world.traces[1].already_placed == []

    async def test_without_a_pilot_a_project_turn_is_as_before(self):
        world = await _world()
        process = Process(world)                                           # the prefix world's own, pilot-less
        request = await world.owner_turn(OWN[0], process)
        assert world.selector.calls == [] and _viewed(request) == [] and world.traces == []
        assert USER_TURN_SYSTEM_ANCHOR in _carried(request)
        assert _line(COMMON) not in _carried(request)


def _owner_message(world: _PilotWorld, own: str, n: int):
    return smart_message(
        own, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, origin_platform="slack", origin_channel_id=ROOM,
        metadata={"channel_type": "channel"},
        **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
           PROJECT_EXECUTION_KEY: world.setting.model_dump(mode="json"), TURN_ID_CONTEXT_KEY: f"{ROOM}:f{n}"})


async def test_the_main_chat_never_runs_the_pilot():
    world = await _world()
    llm = ScriptedLLM([DELIVER])
    message = smart_message("hello there", user_id=USER, account_id=ACCOUNT, session_id=f"{USER}:D0MAIN")
    response = await world.process.smart(llm).execute(message)
    assert response.status == AgentStatus.SUCCESS
    assert world.traces == [] and world.selector.calls == []
    assert [c["agent_type"] for c in world.process.builders[0].calls] == ["smart"]


# -- a ranked pilot (PROJECT_PLAYBOOK_RANKING): chain pointers, the title and purpose, the project's slice ----------------

import functools  # noqa: E402

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files  # noqa: E402
from src.domain.chain_selection import TURN_START_INPUT, ChainSelection  # noqa: E402
from src.domain.moment_cut import Contour, cut  # noqa: E402
from src.domain.moment_index import MOMENT_EVENT_POINTERS, moment_tree  # noqa: E402
from src.domain.moment_playbook import load_moment_playbook  # noqa: E402
from src.domain.moment_vocabulary import ContourType  # noqa: E402

_FILES, _UPDATED = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
MOMENT_TREE = moment_tree(_FILES, _UPDATED)
_SHED = Contour(("Garden shed",), ContourType.GOAL)
SHED_CHAINS = cut(load_moment_playbook(_FILES), "moments", [_SHED], TURN_START_INPUT)
SHED_PURPOSE = "A dry garden shed, standing and locking by June."
AREA_ONLY = "playbook/moments/check-reported_by_owner-message_for_area-standard.md"


class _Ranker:
    def __init__(self, chains) -> None:
        self.chains, self.calls = tuple(chains), []

    async def __call__(self, **kwargs: Any) -> ChainSelection:
        self.calls.append(kwargs)
        return ChainSelection(chains=self.chains)


class _RecordingWorkspace(WorkspaceService):
    """The real workspace service that remembers the calls it was given (the slice Smart handed the handler)."""
    def __init__(self, store) -> None:
        super().__init__(store)
        self.calls: List[Any] = []

    def with_playbook(self, playbook):
        served = _RecordingWorkspace(self._store)
        served._read_roots = with_read_root(served._read_roots, ReadRoot(PLAYBOOK_ROOT, playbook))
        return served

    async def run(self, call, command, args):
        self.calls.append(call)
        return await super().run(call, command, args)


class _RankedProcess(_PilotProcess):
    def smart(self, llm) -> SmartResponseAgent:
        w = self.world
        self.workspace = _RecordingWorkspace(w.workspace).with_playbook(MOMENT_TREE)
        return smart_rig(
            llm, user_id=USER, prompt_builder=AccountPromptBuilder(w.account), session_store=w.reader,
            resolver=Resolver(llm, w.provider, w.model, w.capabilities), user_timezone=w.zone,
            coordinator=_Specialist(), repository=_Facts(w.account), skill_service=_Skills(w.account),
            project_texts=_ProjectTexts(), project_management=_NoPlace(), long_turn_registry=_NoJobs(),
            project_prompts=self.prompts, turn_key_source=lambda: KEY, playbook_pilot=self.pilot,
            workspace_service=self.workspace)


class _RankedWorld(_PilotWorld):
    def __init__(self, ranker: _Ranker) -> None:
        super().__init__(_Selector([]))
        self.ranker = ranker
        self.pilot = PlaybookPilot(MOMENT_TREE, ranker=ranker, trace_sink=self.traces.append,
                                   slicer=functools.partial(moment_tree, _FILES, _UPDATED),
                                   event_pointers=MOMENT_EVENT_POINTERS)
        self.process = _RankedProcess(self, self.pilot)

    async def create(self) -> "_RankedWorld":
        await super().create()
        await self.store.set_names(USER, SLUG, "Garden shed", [], expected_title=None, expected_aliases=[],
                                   description=SHED_PURPOSE, expected_description=None)
        return self


class TestRankedTurn:
    async def test_run_start_cards_ride_one_markdown_block_after_the_message_and_nothing_points_them(self):
        from src.domain.moment_pointer import RUN_START_ORDER, full_card, hints_block
        ranker = _Ranker(SHED_CHAINS[:2])
        world = await _RankedWorld(ranker).create()
        request = await world.owner_turn(OWN[0])
        expected = hints_block("the owner's message that opened this turn", (), [
            full_card(c.moment.path, MOMENT_TREE.get(c.moment.path).text, f"{i + 1} of 2")
            for i, c in enumerate(ranker.chains)], RUN_START_ORDER)
        last = request.messages[-1].parts[-1]
        assert last.turn_local and last.text == wrap_system(expected, _run_key(request))
        carried = _carried(request)
        assert carried.count("## Behaviour hints for") == 1 and PLACED_ENTRIES_HEADER not in carried
        assert "Before answering" not in carried and "Rank:" not in carried                  # no pointer line
        assert all(c.moment.path not in carried.replace(last.text, "") for c in ranker.chains)
        assert _viewed(request) == []

    async def test_the_ranker_gets_the_titled_contour_and_the_purpose_from_the_record(self):
        world = await _RankedWorld(_Ranker([])).create()
        await world.owner_turn(OWN[0])
        (call,) = world.ranker.calls
        assert call["contours"] == [_SHED] and call["purposes"] == {("Garden shed",): SHED_PURPOSE}
        assert "owner_message" not in call and list(call["pieces"]) == [owner_text_input(OWN[0])]
        assert call["account_id"] == ACCOUNT
        assert (world.traces[0].title, world.traces[0].description) == ("Garden shed", SHED_PURPOSE)

    async def test_the_workspace_refuses_a_moment_outside_the_projects_slice(self):
        world = await _RankedWorld(_Ranker(SHED_CHAINS[:1])).create()
        await world.owner_turn(OWN[0])
        workspace = world.process.workspace
        call = next(c for c in workspace.calls if c.playbook_tree is not None)
        assert AREA_ONLY not in call.playbook_tree.files and AREA_ONLY in MOMENT_TREE.files
        refused = await workspace.run(call, "view", {"path": AREA_ONLY})
        assert refused.failed
        served = await workspace.run(call, "view", {"path": SHED_CHAINS[0].moment.path})
        assert not served.failed


# -- the ranking of the run's start pieces and of tool results (chain ranking S3) --------------------------------------

from src.domain.billing import current_ledger  # noqa: E402
from src.domain.project_inbox import (  # noqa: E402
    InboxAddressee, InboxItem, InboxSource, InboxSourceKind, InboxWhose, items_to_context,
)
from src.domain.run_inputs import InputShape, owner_text_input  # noqa: E402
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS  # noqa: E402
from src.infrastructure.playbook_tool_inputs import result_natures_by_intent  # noqa: E402


class _SpyRanker(_Ranker):
    """A ranker that records whether the execution's billing ledger was open at the call."""
    def __init__(self, chains) -> None:
        super().__init__(chains)
        self.ledger_open: List[bool] = []

    async def __call__(self, **kwargs: Any) -> ChainSelection:
        self.ledger_open.append(current_ledger() is not None)
        return await super().__call__(**kwargs)


class _ThroughProcess:
    """A world whose runs enter Smart through `process`, as the coordinator does: it opens the execution's billing scope."""
    async def route_message(self, message, process=None):
        llm = ScriptedLLM(self.scripts.pop(0) if self.scripts else [DELIVER])
        response = await (process or self.process).smart(llm).process(message)
        assert response.status == AgentStatus.SUCCESS and llm.pending() == 0 and llm.unanswered == 0
        self.llms.append(llm)
        self.requests.append(llm.requests[0])
        self.responses.append(response)
        return response


class _ScopedWorld(_ThroughProcess, _RankedWorld):
    pass


class _RankedResultWorld(_ThroughProcess, _RankedWorld):
    def __init__(self, ranker: _Ranker, result_ranker: _Ranker) -> None:
        super().__init__(ranker)
        self.result_ranker = result_ranker
        self.pilot = PlaybookPilot(MOMENT_TREE, ranker=ranker, result_ranker=result_ranker,
                                   result_natures=result_natures_by_intent(ALL_DESCRIPTORS),
                                   trace_sink=self.traces.append,
                                   slicer=functools.partial(moment_tree, _FILES, _UPDATED),
                                   event_pointers=MOMENT_EVENT_POINTERS)
        self.process = _RankedProcess(self, self.pilot)


class TestRankedRunStart:
    async def test_a_reminders_run_ranks_its_checkpoint_inside_the_billing_scope(self):
        ranker = _SpyRanker([])
        world = await _ScopedWorld(ranker).create()
        await world.run("project_reminder")
        (call,) = ranker.calls
        assert [p.shape for p in call["pieces"]] == [InputShape.CHECKPOINT]
        assert ranker.ledger_open == [True]

    async def test_an_owner_turn_with_a_held_owner_words_item_ranks_two_pieces(self):
        ranker = _SpyRanker([])
        world = await _ScopedWorld(ranker).create()
        item = InboxItem(item_id="i1", user_id=USER, account_id=ACCOUNT, addressee=InboxAddressee(ref=SLUG),
                         source=InboxSource(kind=InboxSourceKind.MAIN_CHAT, turn_id="t1"),
                         whose=InboxWhose.OWNER_WORDS, quoted_owner_words="The shed stands by June.",
                         text="Alex said the shed stands by June.",
                         created_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
        message = smart_message(
            OWN[0], user_id=USER, account_id=ACCOUNT, session_id=CHANNEL, origin_platform="slack",
            origin_channel_id=ROOM, metadata={"channel_type": "channel"}, project_inbox=items_to_context([item]),
            **{HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
               PROJECT_EXECUTION_KEY: world.setting.model_dump(mode="json"), TURN_ID_CONTEXT_KEY: f"{ROOM}:1"})
        await world.route_message(message)
        (call,) = ranker.calls
        assert [p.shape for p in call["pieces"]] == [InputShape.OWNER_TEXT, InputShape.RELAYED_WORDS]
        assert call["pieces"][0].text == OWN[0] and ranker.ledger_open == [True]

    async def test_a_ranked_delegate_result_is_ranked_in_the_billing_scope_and_no_note_follows_its_tool_turn(self):
        from src.domain.moment_pointer import short_card
        result = _SpyRanker(SHED_CHAINS[:1])
        world = await _RankedResultWorld(_Ranker([]), result).create()
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              DELIVER])
        await world.owner_turn(OWN[2])
        second = world.llms[0].requests[1]
        [response] = [p.tool_response["response"] for m in second.messages for p in m.parts
                      if p.tool_response and p.tool_response["name"] == "delegate_to_specialist"]
        chain = SHED_CHAINS[0]
        assert short_card(chain.moment.path, chain.moment.when, "1 of 1") in response["guidance"].split("\n")
        tool_turn = second.messages[-1]
        assert tool_turn.parts[-1].tool_response and [p for p in tool_turn.parts if p.text] == []
        assert _viewed(second) == []
        assert result.ledger_open == [True] and result.calls[0]["piece"].value == "web-search"

    async def test_an_in_run_pick_reaches_the_tool_turn_as_one_line_in_one_block_with_the_event_card(self):
        from src.domain.moment_pointer import IN_RUN_ORDER, full_card, hints_block, short_card
        chain = SHED_CHAINS[0]
        world = await _RankedResultWorld(_Ranker([]), _SpyRanker([chain])).create()
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              DELIVER])
        await world.owner_turn(OWN[2])
        second = world.llms[0].requests[1]
        [response] = [p.tool_response["response"] for m in second.messages for p in m.parts
                      if p.tool_response and p.tool_response["name"] == "delegate_to_specialist"]
        (event,) = MOMENT_EVENT_POINTERS[PlaybookEvent.DELEGATED_RESULT]
        assert response["guidance"] == hints_block('the search_web result "felt price"', [
            full_card(event, MOMENT_TREE.get(event).text)],
            [short_card(chain.moment.path, chain.moment.when, "1 of 1")], IN_RUN_ORDER)
        texts = "".join(p.text or "" for m in second.messages for p in m.parts)
        assert chain.moment.text.strip()[-40:] not in texts and "## Behaviour hints" not in texts   # no note after it



def _placed_parts(request) -> List[Any]:
    """The text parts of the request that carry placed entries (the header is their mark)."""
    return [p for m in request.messages for p in m.parts if p.text and PLACED_ENTRIES_HEADER in p.text]


def _history_text(request) -> str:
    """Everything the request holds before the turn's own user message."""
    return "".join(p.text or "" for m in request.messages[:-1] for p in m.parts)


class TestPlacedBodiesRideTheRunOnly:
    async def test_the_owners_turn_carries_the_bodies_as_its_last_keyed_turn_local_part(self):
        world = await _world()
        request = await world.owner_turn(OWN[0])
        assert [c for m in request.messages for p in m.parts if (c := p.tool_call) and c.name == "workspace"] == []
        last = request.messages[-1]
        part = last.parts[-1]
        assert part.turn_local and "<system_note" in part.text and PLACED_ENTRIES_HEADER in part.text
        assert "<stub-common>" in part.text and "<stub-goal>" in part.text
        assert part.text.index("<stub-common>") < part.text.index("<stub-goal>")
        pointer_idx = next(i for i, p in enumerate(last.parts) if p.text and _line(GOAL) in p.text)
        assert pointer_idx < len(last.parts) - 1 and _placed_parts(request) == [part]

    async def test_the_stored_activity_holds_no_placed_body(self):
        world = await _world()
        await world.owner_turn(OWN[0])
        activity = world.responses[0].metadata.get(TOOL_ACTIVITY_METADATA_KEY) or ""
        assert "<stub-goal>" not in activity and "playbook/" not in activity

    async def test_the_next_turn_shows_no_body_in_history_and_places_it_again_in_its_own_part(self):
        world = await _world()
        await world.owner_turn(OWN[0])
        request = await world.owner_turn(OWN[1])
        assert "<stub-goal>" not in _history_text(request)
        assert "<stub-goal>" in _placed_parts(request)[-1].text
        assert world.traces[1].already_placed == [] and world.traces[1].placed == [COMMON, GOAL]

    async def test_a_delegated_result_gets_the_guidance_field_and_a_keyed_note_in_the_same_message_once_per_run(self):
        world = await _world(entries=())
        script = [tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                  tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price again"})),
                  DELIVER]
        world.scripts.append(script)
        await world.owner_turn(OWN[2])
        second, third = world.llms[0].requests[1], world.llms[0].requests[2]
        message = second.messages[-1]
        assert message.role == "user" and message.parts[0].tool_response
        assert _line(DELEGATED) in message.parts[0].tool_response["response"]["guidance"]
        note = message.parts[-1]
        assert note.text and "<system_note" in note.text and "<delegated-result>" in note.text
        assert [p for p in third.messages[-1].parts if p.text and "<delegated-result>" in p.text] == []
        assert "<delegated-result>" in "".join(p.text or "" for p in third.messages[-3].parts)   # the first note stays
        activity = world.responses[0].metadata[TOOL_ACTIVITY_METADATA_KEY]
        assert "felt price" in activity and "<delegated-result>" not in activity

    async def test_a_history_not_ending_with_a_user_message_places_nothing_and_suppresses_no_later_placement(
            self, monkeypatch, caplog):
        original = SmartResponseAgent._sanitize_tool_history

        def ending_with_model(self, history):
            from src.domain.llm import Message, MessagePart
            return [*original(self, history), Message(role="model", parts=[MessagePart(text="earlier")])]

        monkeypatch.setattr(SmartResponseAgent, "_sanitize_tool_history", ending_with_model)
        world = await _world()
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              DELIVER])
        with caplog.at_level("WARNING"):
            await world.owner_turn(OWN[2])
        first, second = world.llms[0].requests[0], world.llms[0].requests[1]
        assert _placed_parts(first) == [] and world.traces[0].placed == [DELEGATED]
        assert len([r for r in caplog.records if "pilot bodies not attached" in r.getMessage()]) == 1
        assert "<delegated-result>" in second.messages[-1].parts[-1].text   # the in-run placement still happens

    async def test_a_history_not_ending_with_a_user_message_and_nothing_pointed_goes_on_without_a_warning(
            self, monkeypatch, caplog):
        original = SmartResponseAgent._sanitize_tool_history

        def ending_with_model(self, history):
            from src.domain.llm import Message, MessagePart
            return [*original(self, history), Message(role="model", parts=[MessagePart(text="earlier")])]

        monkeypatch.setattr(SmartResponseAgent, "_sanitize_tool_history", ending_with_model)
        world = await _world(entries=())                  # the selector points at nothing
        with caplog.at_level("WARNING"):
            await world.owner_turn(OWN[2])
        [first] = world.llms[0].requests
        assert world.responses[0].status == AgentStatus.SUCCESS and world.responses[0].result.text
        assert world.traces[0].note_pointers == [] and world.traces[0].event_pointers == []
        assert _placed_parts(first) == [] and world.traces[0].placed == []
        assert [r for r in caplog.records if "pilot bodies not attached" in r.getMessage()] == []

    async def test_every_card_of_a_run_stays_in_the_later_requests_in_order_of_arrival(self):
        class _Sequence(_Ranker):
            """The result ranker answers one new chain per result: the first, then the second."""
            async def __call__(self, **kwargs: Any) -> ChainSelection:
                self.calls.append(kwargs)
                return ChainSelection(chains=(SHED_CHAINS[len(self.calls) - 1],))

        start = _Ranker(SHED_CHAINS[2:3])
        world = await _RankedResultWorld(start, _Sequence([])).create()
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt delivery"})),
                              DELIVER])
        await world.owner_turn(OWN[2])
        third = world.llms[0].requests[2]
        (start,) = [p for m in third.messages for p in m.parts if p.text and "## Behaviour hints for" in p.text]
        fields = [p.tool_response["response"]["guidance"] for m in third.messages for p in m.parts
                  if p.tool_response and p.tool_response["name"] == "delegate_to_specialist"]
        assert start.turn_local and f"### 1 of 1 · {SHED_CHAINS[2].moment.path}" in start.text   # run start: placed
        assert len(fields) == 2                                  # each tool turn keeps its own block, in order
        for field, chain in zip(fields, SHED_CHAINS[:2]):
            assert field.split("\n")[-1] == f"- 1 of 1 · When: {chain.moment.when} · {chain.moment.path}"
        def where(found) -> int:
            return next(i for i, m in enumerate(third.messages) if any(found(p) for p in m.parts))
        order = [where(lambda p: p is start), *(where(lambda p, f=f: bool(p.tool_response) and p.tool_response[
            "response"].get("guidance") == f) for f in fields)]
        assert order == sorted(order) and len(set(order)) == 3

    async def test_the_bots_own_view_of_an_entry_stays_in_the_stored_activity(self):
        world = await _world(entries=())
        world.scripts.append([tools(("workspace", {"command": "view", "path": GOAL})), DELIVER])
        await world.owner_turn(OWN[2])
        assert "<stub-goal>" in world.responses[0].metadata[TOOL_ACTIVITY_METADATA_KEY]

    async def test_a_failed_turn_then_a_retry_places_the_bodies_again_as_its_own_part(self):
        world = await _world()
        message = _owner_message(world, OWN[0], 1)
        response = await world.process.smart(ScriptedLLM([RuntimeError("provider down")] * 6)).execute(message)
        assert response.status != AgentStatus.SUCCESS
        request = await world.owner_turn(OWN[1])
        assert len(_placed_parts(request)) == 1 and "<stub-goal>" in _placed_parts(request)[0].text

    async def test_the_ranked_run_start_body_rides_the_last_part_and_is_not_stored(self):
        ranker = _Ranker(SHED_CHAINS[:2])
        world = await _RankedWorld(ranker).create()
        request = await world.owner_turn(OWN[0])
        (part,) = [p for m in request.messages for p in m.parts if p.text and "## Behaviour hints for" in p.text]
        assert part is request.messages[-1].parts[-1] and part.turn_local
        assert [c.args for m in request.messages for p in m.parts if (c := p.tool_call)] == []
        assert "playbook/" not in (world.responses[0].metadata.get(TOOL_ACTIVITY_METADATA_KEY) or "")

    async def test_a_ranked_in_run_chain_body_is_never_placed_and_its_line_is_not_stored(self):
        result = _SpyRanker(SHED_CHAINS[:1])
        world = await _RankedResultWorld(_Ranker([]), result).create()
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})),
                              DELIVER])
        await world.owner_turn(OWN[2])
        second = world.llms[0].requests[1]
        assert [p for p in second.messages[-1].parts if p.text] == []           # no note after the tool turn
        assert SHED_CHAINS[0].moment.path in second.messages[-1].parts[-1].tool_response["response"]["guidance"]
        assert "playbook/" not in world.responses[0].metadata[TOOL_ACTIVITY_METADATA_KEY]


# -- the run's live message text -------------------------------------------------------------------------------------

from src.domain.llm import MessagePart  # noqa: E402


def _message_with(parts, text=""):
    message = smart_message(text, user_id=USER, account_id=ACCOUNT, session_id=CHANNEL)
    message.context["current_message_parts"] = parts
    return message


class TestLiveMessageText:
    def test_the_payload_text_wins(self):
        message = _message_with([MessagePart(text="[System: a reminder]")], text="The felt is ordered.")
        assert SmartResponseAgent._live_message_text(message, "The felt is ordered.") == "The felt is ordered."

    def test_a_blank_payload_gives_the_last_part_that_has_text(self):
        parts = [MessagePart(text="first words"), MessagePart(text="[System: shed roof due]"),
                 MessagePart(text="  "), MessagePart(file_data={"uri": "drive:x:1", "mime_type": "image/png"}),
                 {"text": 7}]
        assert SmartResponseAgent._live_message_text(_message_with(parts), " ") == "[System: shed roof due]"

    def test_a_dict_part_is_read_like_a_message_part(self):
        assert SmartResponseAgent._live_message_text(_message_with([{"text": "from a dict"}]), "") == "from a dict"

    @pytest.mark.parametrize("parts", [[], [MessagePart(text=" ")], [MessagePart(file_data={"uri": "u"})]])
    def test_no_part_with_text_gives_an_empty_string(self, parts):
        assert SmartResponseAgent._live_message_text(_message_with(parts), "") == ""


class TestModeReachesThePilot:
    async def test_the_records_current_mode_is_the_traces_and_the_rankers(self):
        from datetime import datetime, timezone
        from src.domain.project import project_record_id
        from src.domain.project_mode import ProjectModeEntry
        ranker = _Ranker([])
        world = await _RankedWorld(ranker).create()
        entry = ProjectModeEntry(mode="goal-dispatcher", since=datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc),
                                 generation=0)
        await world.db.collection("eval_projects").document(project_record_id(USER, SLUG)).update(
            {"modes": [entry.model_dump()]})
        await world.owner_turn(OWN[0])
        assert world.traces[0].mode == "goal-dispatcher"
        assert ranker.calls[0]["contours"] == [Contour(("Garden shed",), ContourType.GOAL, "goal-dispatcher")]


class TestSubprojectsReachThePilot:
    async def test_the_open_children_of_the_record_reach_begin_and_a_hint_names_the_part_it_was_ranked_for(self):
        from datetime import datetime, timezone
        from src.domain.project import project_record_id
        from src.domain.project_mode import ProjectModeEntry
        from src.domain.subproject import Subproject
        t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
        child = Subproject(id="S1", title="Kitchen garden", description="Beds on the lawn for radishes and peas.",
                           template="goal", modes=[ProjectModeEntry(mode="goal-shaping", since=t0, generation=0)],
                           created_at=t0, generation=0, proposal="K7")
        kitchen = Contour(("Garden shed", "Kitchen garden"), ContourType.GOAL, "goal-shaping")
        ranker = _Ranker(cut(load_moment_playbook(_FILES), "moments", [kitchen], TURN_START_INPUT)[:1])
        world = await _RankedWorld(ranker).create()
        await world.db.collection("eval_projects").document(project_record_id(USER, SLUG)).update(
            {"subprojects": [child.model_dump()]})
        request = await world.owner_turn(OWN[0])
        assert [s.id for s in world.traces[0].subprojects] == ["S1"]
        assert [c.path for c in ranker.calls[0]["contours"]] == [("Garden shed",), ("Garden shed", "Kitchen garden")]
        assert " · for the subproject Kitchen garden [S1]" in _carried(request)
        # The suffix sits on the card's own heading, and a card for one part needs no for-each line.
        from src.domain.moment_pointer import FOR_EACH
        (chain,) = ranker.chains
        heading = f"### 1 of 1 · {chain.moment.path} · for the subproject Kitchen garden [S1]"
        assert heading in _carried(request).split("\n") and FOR_EACH not in _carried(request)


class TestRunStartReachesThePilot:
    """Hook 1's answer reaches the pilot's turn (COACHING_PLATFORM_RFC §5.7, P8): `RunStart.cards` are the run's code
    signals and `RunStart.return_gap_days` its owner-return gap; the no-op hook hands neither."""

    @staticmethod
    async def _begin_kwargs(hooks=None):
        from src.domain.code_signal import CodeSignal
        world = await _world()
        seen = []
        begin = world.pilot.begin

        async def spy(**kwargs):
            seen.append(kwargs)
            return await begin(**kwargs)
        world.pilot.begin = spy
        smart = world.process.smart

        def with_hooks(llm):
            agent = smart(llm)
            if hooks is not None:
                agent._project_run_hooks = hooks(CodeSignal)
            return agent
        world.process.smart = with_hooks
        await world.owner_turn(OWN[0])
        (kwargs,) = seen
        return kwargs, world.traces[0]

    async def test_the_types_cards_and_gap_are_the_turns(self):
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart

        def hooks(signal):
            async def run_start(project, run):
                return RunStart(cards=(signal("stub", "A pending fact about the roof.", "R1"),), return_gap_days=3)
            return ProjectRunHooks(run_start=run_start)
        kwargs, trace = await self._begin_kwargs(hooks)
        assert [(s.kind, s.subject) for s in kwargs["signals"]] == [("stub", "R1")]
        assert kwargs["return_gap_days"] == 3 and trace.signals == ["stub"]

    async def test_a_coaching_day_run_ranks_its_event_once_and_carries_the_card_into_its_one_message(self, monkeypatch):
        from src.domain.code_signal import CodeSignal
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart
        from src.domain.turn_event import TurnEvent
        from src.services.coaching.day_task import DAY_FRAME, ORIGIN_DETAIL
        from src.services.user_notification_service import NotificationKind
        from tests.unit.agents.core import project_prefix_world
        monkeypatch.setitem(project_prefix_world._NOTIFY, "day_message", dict(
            system_alert=DAY_FRAME, kind=NotificationKind.REMINDER, origin_detail=ORIGIN_DETAIL, framing_suffix="",
            suppress_transient_retry=True, project_slug=SLUG,
            turn_event=TurnEvent("toy header", ("row: practice", "toy practice"))))
        start, result = _SpyRanker(SHED_CHAINS[:1]), _SpyRanker(SHED_CHAINS[1:2])
        world = await _RankedResultWorld(start, result).create()
        smart, signal = world.process.smart, CodeSignal("stub", "A pending fact about the roof.")

        async def run_start(project, run):
            return RunStart(cards=(signal,))

        def with_hooks(llm):
            agent = smart(llm)
            agent._project_run_hooks = ProjectRunHooks(run_start=run_start)
            return agent
        world.process.smart = with_hooks
        world.scripts.append([tools(("delegate_to_specialist", {"intent": "search_web", "query": "felt price"})), DELIVER])
        request = await world.run("day_message", world.process)
        (call,) = start.calls
        assert [(p.shape, p.text) for p in call["pieces"]] == [(InputShape.DAY_TASK, "row: practice\ntoy practice")]
        assert tuple(call["signals"]) == (signal,) and result.calls == []
        assert _carried(request).count("## Behaviour hints for the day's message") == 1
        assert SHED_CHAINS[0].moment.path in _carried(request)

    async def test_what_the_run_was_started_for_reaches_the_pilot_and_gives_a_project_without_a_text_for_it_nothing(self):
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart
        from src.domain.playbook import PlaybookEvent

        async def run_start(project, run):
            return RunStart(events=(PlaybookEvent.COMEBACK,))
        kwargs, trace = await self._begin_kwargs(lambda signal: ProjectRunHooks(run_start=run_start))
        assert tuple(kwargs["events"]) == (PlaybookEvent.COMEBACK,) and "comeback" in trace.events
        assert trace.event_pointers == [] and not trace.start_settled
        kwargs, trace = await self._begin_kwargs()
        assert tuple(kwargs["events"]) == () and "comeback" not in trace.events

    async def test_the_no_op_hook_hands_no_card_and_no_gap(self):
        kwargs, trace = await self._begin_kwargs()
        assert tuple(kwargs["signals"]) == () and kwargs["return_gap_days"] is None and trace.signals == []

    async def test_where_a_course_stands_is_the_rankers_too_and_no_other_projects_summary_is(self):
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart

        def hooks(programme):
            async def run_start(project, run):
                return RunStart(summary=("Unit 2, lesson 3.", "Said by voice."), programme=programme)
            return lambda signal: ProjectRunHooks(run_start=run_start)
        kwargs, trace = await self._begin_kwargs(hooks(object()))
        assert kwargs["learning_state"] == trace.learning_state == ("Unit 2, lesson 3.", "Said by voice.")
        kwargs, trace = await self._begin_kwargs(hooks(None))
        assert tuple(kwargs["learning_state"]) == trace.learning_state == ()

    async def test_the_ranker_is_not_told_what_the_requests_own_block_is_behind_on(self):
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart

        async def run_start(project, run):
            return RunStart(summary=("Unit 2, lesson 3.",), programme=object(),
                            summary_for=lambda holds: ("Unit 2, lesson 3.\nThe plan above is an older version.",))
        kwargs, trace = await self._begin_kwargs(lambda signal: ProjectRunHooks(run_start=run_start))
        assert kwargs["learning_state"] == trace.learning_state == ("Unit 2, lesson 3.",)

    async def test_the_pilot_is_told_that_a_sitting_is_open_as_the_runs_start_says(self):
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart

        def hooks(is_open):
            async def run_start(project, run):
                return RunStart(sitting_open=is_open)
            return lambda signal: ProjectRunHooks(run_start=run_start)
        for is_open in (True, False):
            kwargs, trace = await self._begin_kwargs(hooks(is_open))
            assert kwargs["sitting_open"] is trace.sitting_open is is_open

    async def test_the_mode_of_a_runs_start_goes_before_the_projects_own_which_stands_without_one(self):
        from src.domain.coaching_hooks import ProjectRunHooks, RunStart

        def hooks(mode):
            async def run_start(project, run):
                return RunStart(mode=mode)
            return lambda signal: ProjectRunHooks(run_start=run_start)
        own = (await self._begin_kwargs())[0]["mode"]
        given = [(await self._begin_kwargs(hooks(mode)))[0]["mode"] for mode in ("goal-mapping", None)]
        assert own != "goal-mapping" and given == ["goal-mapping", own]
