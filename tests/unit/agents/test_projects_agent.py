"""The projects specialist (`agents/projects_agent.py`; alek-ops design project_conversational_management.md, slice S1)
over a scripted model and the world of `tests/support/project_management_world.py`: the gate before any model call,
the state block the model reads, the tools a place offers, the stored proposal and its delivery item, and the answer
composed from the tool record."""
import asyncio
from dataclasses import replace
from typing import Any, Dict, Iterator, Optional

import pytest

from src.agents.alek_gateway_agent import _commission
from src.agents.projects_agent import ProjectsAgent, compose_answer, refusal_reason
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.delegation_timestamp import strip_delegation_timestamp
from src.domain.llm import PROMPT_CACHE_BOUNDARY, MessagePart
from src.domain.project import AttachedModule, ProjectArchive, ProjectExecutionSetting
from src.domain.project_inbox import MAX_OPEN_ITEMS, OWNER_TEXT_KEY, inbox_item_id
from src.domain.project_inbox_sending import QUOTED_OWNER_WORDS_FIELD
from src.domain.project_proposal import ProjectPlaceKind
from src.domain.project_template import ProjectType
from src.domain.user import PerformanceTier
from src.domain.voice_errand import CALL_OWNER_WORDS_KEY, call_owner_words
from src.infrastructure.project_management_tools import declarations as project_management_declarations
from tests.support.project_inbox_items import T0, inbox_item
from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_receipt import PROJECT_DRAFT_DELIVERY
from src.domain.project_management_texts import (
    ANSWER_CUT_BEFORE_ANY_TOOL,
    ANSWER_UNAVAILABLE_PLACE,
    ANSWER_UNAVAILABLE_SYSTEM,
    ANSWER_UNAVAILABLE_TURN,
    ERROR_FAILED,
)
from src.infrastructure.agent_coordinator import AgentCoordinator
from src.infrastructure.agent_manifest import PROJECTS, VOICE_CALL_CHAIN
from tests.support.project_management_world import (
    DM, MAIN, P1, P2, SLUG, U, ManagementWorld, new_args, project_binding, unbound,
)
from tests.support.scripted_llm import RoutedLLM, ScriptedLLM, execution_context, text, tool_results, tools
from tests.support.tool_e2e import StubPromptBuilder
from tests.support.tool_fields import unused

# A model's new-project call carries a title: the tool refuses one without it. The service does not (a `$project`
# command creates an untitled project), so `new_args` stays untitled for the direct service calls.
TITLE = "Kitchen herbs"
DESCRIPTION = "A kitchen herb bed, planted by May"


def model_args(**over: Any) -> Dict[str, Any]:
    """`new_args` as the model sends them to propose_new_project: with a title and a description."""
    return new_args(**{"title": TITLE, "description": DESCRIPTION, **over})

PROMPT = "PROJECTS SPECIALIST PROMPT"
INSTRUCTION = "I want to plan a herb bed by May and remember what each herb needs."
_KEEP = object()


def rig(llm, world: Optional[ManagementWorld], *, service: Any = _KEEP, prompt_builder=None,
        monotonic=None) -> ProjectsAgent:
    agent = ProjectsAgent(
        config=AgentConfig(agent_id=f"{PROJECTS.agent_id}_{U}", agent_type=PROJECTS.agent_type, timeout_ms=120_000),
        execution_context=execution_context(llm, PROJECTS.agent_type),
        service=(world.service if world is not None else None) if service is _KEEP else service,
        prompt_builder=prompt_builder if prompt_builder is not None else StubPromptBuilder(PROMPT),
        **({"monotonic": monotonic} if monotonic is not None else {}))
    agent.coordinator = AgentCoordinator()
    return agent


def message(query: str = INSTRUCTION, *, channel: str = P1, channel_type: str = "channel",
            **over: Any) -> AgentMessage:
    ctx: Dict[str, Any] = {
        "user_id": U, "account_id": "a1", "session_id": f"{U}:{channel}", "origin_platform": "slack",
        "origin_channel_id": channel, "metadata": {"channel_type": channel_type}, "interactive_delivery": True,
        AgentCoordinator.CALL_CHAIN_KEY: [PROJECTS.agent_id],
    }
    for key, value in over.items():
        if value is None:
            ctx.pop(key, None)
        else:
            ctx[key] = value
    return AgentMessage.create(sender="coordinator", recipient=f"{PROJECTS.agent_id}_{U}", intent=AgentIntent.QUERY,
                               payload={"query": query, "intent": "manage_project"}, context=ctx)


@pytest.fixture
async def world(kit_db):
    return await ManagementWorld(kit_db).start()


def _tool_names(llm) -> list:
    return [t["name"] for t in llm.requests[0].tools]


# ------------------------------------------------------------------------------------------------ the gate

@pytest.mark.parametrize("over, line", [
    ({"interactive_delivery": None}, ANSWER_UNAVAILABLE_TURN),                                # not the owner's chat turn
    ({AgentCoordinator.CALL_CHAIN_KEY: ["smart_agent", PROJECTS.agent_id]}, ANSWER_UNAVAILABLE_TURN),
    ({"origin_platform": "telegram"}, ANSWER_UNAVAILABLE_TURN),
    ({"user_id": None}, ANSWER_UNAVAILABLE_TURN),
])
async def test_a_run_outside_the_owners_slack_turn_is_refused_before_any_model_call(world, over, line):
    llm = ScriptedLLM([])
    response = await rig(llm, world).execute(message(**over))
    assert (response.status, response.result, response.delivery_items) == (AgentStatus.SUCCESS, line, [])
    assert llm.requests == []


async def test_a_deployment_without_projects_says_so(world):
    llm = ScriptedLLM([])
    response = await rig(llm, None).execute(message())
    assert response.result == ANSWER_UNAVAILABLE_SYSTEM and llm.requests == []


async def test_a_place_where_projects_are_not_managed_is_refused(world):
    llm = ScriptedLLM([])
    response = await rig(llm, world).execute(message(channel="D0OTHER", channel_type="im"))
    assert response.result == ANSWER_UNAVAILABLE_PLACE and llm.requests == []


async def test_an_empty_instruction_is_a_failure(world):
    response = await rig(ScriptedLLM([]), world).execute(message("  "))
    assert response.status == AgentStatus.FAILED


async def test_a_prompt_that_cannot_be_built_is_a_failure(world):
    class Broken(StubPromptBuilder):
        async def build_for_agent(self, **kwargs: Any) -> str:  # type: ignore[override]
            raise RuntimeError("no token")
    llm = ScriptedLLM([])
    response = await rig(llm, world, prompt_builder=Broken()).execute(message())
    assert response.status == AgentStatus.FAILED and llm.requests == []


async def test_a_place_that_cannot_be_read_answers_the_error_line(world):
    async def boom(*args):
        raise RuntimeError("down")
    world.service.place = boom
    llm = ScriptedLLM([])
    response = await rig(llm, world).execute(message())
    assert response.result == ERROR_FAILED and llm.requests == []


async def test_a_cost_table_that_cannot_be_read_answers_the_error_line(world):
    async def boom(user_id):
        raise RuntimeError("down")
    world.service.cost_table = boom
    response = await rig(ScriptedLLM([]), world).execute(message())
    assert response.result == ERROR_FAILED


# ------------------------------------------------------------------------------------------------ what the model reads

async def test_the_model_reads_the_place_the_catalogue_and_the_cost_table_after_the_cache_boundary(world):
    builder = StubPromptBuilder(PROMPT)
    llm = ScriptedLLM([text("Tell me more about the bed.")])
    await rig(llm, world, prompt_builder=builder).execute(message())
    system = llm.requests[0].system_instruction
    head, state = system.split(PROMPT_CACHE_BOUNDARY)
    assert head.strip() == PROMPT
    assert [s in state for s in ("WHERE THIS TURN IS", "WHAT CAN BE BUILT", "MODELS AND THEIR COST")] == [True] * 3
    assert "The owner's main Smart setting: provider claude, tier balanced" in state
    assert builder.calls[0]["include_biographical"] is False and builder.calls[0]["include_directives"] is False
    assert llm.requests[0].messages[0].parts[0].text == INSTRUCTION
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_correction_reads_the_places_open_proposal_where_the_turn_is(world):
    await world.service.propose_new_project(U, unbound(), **new_args())
    llm = ScriptedLLM([text("ok")])
    await rig(llm, world).execute(message("Call it pond-plan instead."))
    state = llm.requests[0].system_instruction.split(PROMPT_CACHE_BOUNDARY)[1]
    where = state.split("WHAT CAN BE BUILT")[0]
    assert f"posted to the owner and not taken yet: a new project {SLUG}" in where and new_args()["brief"] in where
    assert llm.unanswered == 0 and llm.pending() == 0


@pytest.mark.parametrize("channel, channel_type, bound, names", [
    # An unbound channel gets no sending (PROJECT_INBOX_RFC §4.4).
    (P1, "channel", False, ["get_project", "list_projects", "propose_new_project", "propose_bind"]),
    # A project's close (ENGINEERING.md § 9) and its rename (§ 8 "Names") are offered in the main chat, by the project's
    # name, and in its own channel, the rename after the close; the inbox's send and withdrawal follow them
    # (PROJECT_INBOX_RFC §4.4: PRIMARY and PROJECT send).
    (DM, "im", False, ["get_project", "list_projects", "propose_new_project", "propose_close", "propose_rename",
                       "send_to_project_inbox", "withdraw_inbox_item"]),
    # S2-S5 (alek-ops design project_conversational_management.md): the project's own channel offers its changes (the
    # mode proposal of RFC D19 after the model's), then its close and rename, then the inbox's send (to another
    # project) and withdrawal.
    (P2, "channel", True, ["get_project", "list_projects", "propose_module_attach", "propose_module_detach",
                           "propose_model", "propose_mode", "propose_unbind", "propose_close", "propose_rename",
                           "send_to_project_inbox", "withdraw_inbox_item"]),
])
async def test_a_place_offers_its_own_tools(world, channel, channel_type, bound, names):
    if bound:
        await world.existing(bound_channel=P2)
    llm = ScriptedLLM([text("ok")])
    await rig(llm, world).execute(message(channel=channel, channel_type=channel_type))
    assert _tool_names(llm) == names


# ------------------------------------------------------------------------------------------------ the run

async def test_a_proposal_is_stored_and_posted_and_the_answer_carries_every_result_and_the_note(world):
    llm = ScriptedLLM([tools(("propose_new_project", model_args())), text("I proposed a herb-bed goal.")])
    response = await rig(llm, world).execute(message())
    [item] = response.delivery_items
    assert (item.type, item.data["code"], item.data["text"]) == (PROJECT_DRAFT_DELIVERY, "ab12", new_args()["brief"])
    assert world.stored_drafts()["u1:ab12"]["kind"] == ProjectDraftKind.CREATE.value
    (name, result), = tool_results(llm)
    assert name == "propose_new_project" and result.startswith(f"Tool note: Done. The proposal of project {SLUG}")
    assert response.result.endswith("The projects specialist's note:\nI proposed a herb-bed goal.")
    assert result in response.result
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_refused_proposal_reaches_the_model_and_posts_nothing(world):
    llm = ScriptedLLM([tools(("propose_new_project", model_args(slug="Bad Name"))), text("The name was refused.")])
    response = await rig(llm, world).execute(message())
    (_, result), = tool_results(llm)
    assert result.startswith("Tool note: proposal refused") and response.delivery_items == []
    assert world.stored_drafts() == {}


async def test_reads_and_a_bind_go_through_the_service(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("get_project", {"project": SLUG}), ("list_projects", {})),
                       tools(("propose_bind", {"project": SLUG, "reason": "You said this channel is for it."})),
                       text("Proposed to bind.")])
    response = await rig(llm, world).execute(message())
    results = dict(tool_results(llm))
    assert results["get_project"].startswith(f"Project {SLUG}: type goal")
    assert "only in the owner's main chat" in results["list_projects"]
    [item] = response.delivery_items
    assert world.stored_drafts()[f"u1:{item.data['code']}"]["kind"] == ProjectDraftKind.BIND.value
    assert llm.unanswered == 0 and llm.pending() == 0


def _clock(*values: float) -> Any:
    ticks: Iterator[float] = iter(values)
    return lambda: next(ticks, 1000.0)


async def test_a_run_past_its_soft_deadline_answers_from_what_ran(world):
    async def slow(request):
        await asyncio.sleep(30)
    llm = RoutedLLM(slow)
    response = await rig(llm, world, monotonic=_clock(0.0, 0.0)).execute(message())
    assert response.status == AgentStatus.SUCCESS and response.result == ANSWER_CUT_BEFORE_ANY_TOOL


async def test_a_model_error_after_a_proposal_still_posts_it(world):
    llm = ScriptedLLM([tools(("propose_new_project", model_args())), RuntimeError("model down"),
                       RuntimeError("model down"), RuntimeError("model down")])
    response = await rig(llm, world).execute(message())
    assert [i.data["code"] for i in response.delivery_items] == ["ab12"]
    assert response.result.endswith("the results above are what ran.")


def test_an_answer_with_nothing_in_it_says_so():
    assert compose_answer([], "", cut=False) == "Tool note: the projects specialist did nothing and said nothing."


# ------------------------------------------------------------------------------------------------ malformed calls, failing stores

async def test_malformed_tool_arguments_are_refused_and_store_nothing(world):
    llm = ScriptedLLM([tools(("propose_new_project", model_args(modules="learning")),
                             ("propose_new_project", model_args(thinking_effort=3)),
                             ("propose_bind", {"project": SLUG, "reason": 7})),
                       text("Nothing proposed.")])
    response = await rig(llm, world).execute(message())
    results = [r for _, r in tool_results(llm)]
    assert [r.startswith("Tool note: proposal refused") for r in results] == [True, True, True]
    assert "modules a list" in results[0] and "thinking_effort" in results[1] and "project and reason" in results[2]
    assert world.stored_drafts() == {} and response.delivery_items == []


async def test_a_store_or_read_that_fails_is_a_tool_error_not_a_proposal(world):
    await world.existing()

    async def boom(*args, **kwargs):
        raise RuntimeError("store down")
    world.drafts.store_draft = boom
    world.drafts.create_draft = boom
    world.store.get_snapshot = boom
    world.service.project_view = boom
    llm = ScriptedLLM([tools(("propose_new_project", model_args(slug="pond-plan")),
                             ("propose_bind", {"project": SLUG, "reason": "You said so."}),
                             ("get_project", {"project": SLUG})),
                       text("Something failed.")])
    response = await rig(llm, world).execute(message())
    assert [r for _, r in tool_results(llm)] == ["Tool error: the proposal could not be stored.",
                                                 "Tool error: the proposal could not be stored.",
                                                 "Tool error: the project could not be read just now."]
    assert response.delivery_items == []


# ------------------------------------------------------------------------------------------------ a project's channel

MODEL_CALL = {"provider": "openai", "tier": "eco", "thinking_effort": "low", "reason": "Short notes need no large model.",
              "trade_off": "Plainer answers for a twentieth of the price.", "offer_fresh_start": True}


async def test_the_projects_channel_offers_the_reads_and_the_changes_of_that_project(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([text("ok")])
    await rig(llm, world).execute(message(channel=P2))
    assert _tool_names(llm) == ["get_project", "list_projects", "propose_module_attach", "propose_module_detach",
                                "propose_model", "propose_mode", "propose_unbind", "propose_close", "propose_rename",
                                "send_to_project_inbox", "withdraw_inbox_item"]


async def test_each_change_is_stored_and_posted_with_its_kind(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_model", MODEL_CALL)),
                       tools(("propose_module_attach", {"module": {"name": "learning", "params": []},
                                                        "reason": "You keep returning to each herb's needs."})),
                       text("Proposed.")])
    response = await rig(llm, world).execute(message(channel=P2))
    assert [(i.data["kind"], i.data.get("fresh")) for i in response.delivery_items] == [("model", True),
                                                                                       ("attach", None)]
    assert all(r.startswith("Tool note: Done.") for _, r in tool_results(llm))
    llm2 = ScriptedLLM([tools(("propose_module_detach", {"module": "catalogue", "reason": "r"}),
                              ("propose_unbind", {"reason": "You want the channel back."})), text("Done.")])
    response = await rig(llm2, world).execute(message(channel=P2))
    results = [r for _, r in tool_results(llm2)]
    assert results[0].startswith("Tool note: proposal refused") and "its modules: none" in results[0]
    assert [i.data["kind"] for i in response.delivery_items] == ["unbind"]
    assert llm.unanswered == 0 and llm2.unanswered == 0


@pytest.mark.parametrize("call, fragment", [
    (("propose_model", {**MODEL_CALL, "offer_fresh_start": "yes"}), "offer_fresh_start must be true or false"),
    (("propose_model", {**MODEL_CALL, "thinking_effort": 2}), "thinking_effort must be text"),
    (("propose_model", {**MODEL_CALL, "trade_off": None}), "must be text"),
    (("propose_module_attach", {"module": "learning", "reason": "r"}), "module must be an object"),
    (("propose_unbind", {}), "reason must be text"),
])
async def test_a_malformed_change_is_refused_and_stores_nothing(world, call, fragment):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(call), text("Nothing proposed.")])
    await rig(llm, world).execute(message(channel=P2))
    (_, result), = tool_results(llm)
    assert result.startswith("Tool note: proposal refused") and fragment in result
    assert world.stored_drafts() == {}


async def test_a_change_the_store_cannot_keep_is_a_tool_error(world):
    await world.existing(bound_channel=P2)

    async def boom(*args, **kwargs):
        raise RuntimeError("store down")
    world.drafts.store_draft = boom
    llm = ScriptedLLM([tools(("propose_unbind", {"reason": "You want the channel back."})), text("Failed.")])
    await rig(llm, world).execute(message(channel=P2))
    assert [r for _, r in tool_results(llm)] == ["Tool error: the proposal could not be stored."]


# ------------------------------------------------------------------------------------------------ every tool field reaches the draft (P14)

NEW_PROJECT_CALL: Dict[str, Any] = {
    "slug": SLUG, "title": TITLE, "description": DESCRIPTION, "project_type": "goal",
    "mode": "goal-dispatcher", "mode_reason": "The bed is done when it is planted.",
    "modules": [{"name": "catalogue", "params": [{"name": "kind", "values": ["herb"]},
                                                 {"name": "fields", "values": ["sun", "water"]}]}],
    "brief": "Purpose: a herb bed by May.\nDone when: the bed is planted.\nOut of scope: -\nConstraints: -",
    "provider": "openai", "tier": "eco", "thinking_effort": "low",
    "type_reason": "It ends once the bed is planted.", "modules_reason": "You keep naming herbs and their needs.",
    "model_reason": "Short notes need no large model.",
}
BIND_CALL: Dict[str, Any] = {"project": SLUG, "reason": "You said this channel is for the herb bed."}


async def test_every_field_of_a_new_project_proposal_is_stored_in_its_draft(world):
    llm = ScriptedLLM([tools(("propose_new_project", NEW_PROJECT_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message())
    draft = world.stored_drafts()["u1:ab12"]
    assert (draft["kind"], draft["slug"], draft["reason"]) == ("create", SLUG, NEW_PROJECT_CALL["type_reason"])
    payload = draft["payload"]
    assert payload["project_type"] == "goal"
    assert payload["modules"] == [{"name": "catalogue", "params": {"kind": "herb", "fields": ["sun", "water"]}}]
    assert payload["brief"] == NEW_PROJECT_CALL["brief"]
    assert payload["execution"] == {"provider": "openai", "tier": "eco", "thinking_effort": "low"}
    assert {k: payload[k] for k in ("type_reason", "modules_reason", "model_reason")} == {
        k: NEW_PROJECT_CALL[k] for k in ("type_reason", "modules_reason", "model_reason")}
    assert payload["channel"] == {"platform": "slack", "channel_id": P1, "channel_type": "channel"}
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_every_field_of_a_bind_proposal_is_stored_in_its_draft(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_bind", BIND_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message())
    [draft] = world.stored_drafts().values()
    assert (draft["kind"], draft["slug"], draft["reason"]) == ("bind", SLUG, BIND_CALL["reason"])
    assert draft["payload"]["channel"] == {"platform": "slack", "channel_id": P1, "channel_type": "channel"}
    assert llm.unanswered == 0 and llm.pending() == 0


def test_the_scripted_calls_use_every_declared_field():
    # NAMED_PROJECT_CALL (names, below) sends the optional title and aliases NEW_PROJECT_CALL leaves out;
    # owner_named_model has a test of its own, below (a type with a model of its own).
    assert unused("projects", "propose_new_project",
                  [NEW_PROJECT_CALL, NAMED_PROJECT_CALL, {"owner_named_model": True}]) == []
    assert unused("projects", "propose_bind", [BIND_CALL]) == []


# ------------------------------------------------------------------------------------------------ every field of a change reaches its draft (P14)

ATTACH_CALL: Dict[str, Any] = {
    "module": {"name": "catalogue", "params": [{"name": "kind", "values": ["herb"]},
                                              {"name": "fields", "values": ["sun", "water"]}]},
    "reason": "You keep naming herbs and what each one needs.",
}
DETACH_CALL: Dict[str, Any] = {"module": "catalogue:kind=herb,fields=sun,water", "reason": "You stopped tracking the herbs."}
UNBIND_CALL: Dict[str, Any] = {"reason": "You want this channel back for other talk."}


async def test_every_field_of_an_attach_and_a_detach_proposal_is_stored_in_its_draft(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_module_attach", ATTACH_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message(channel=P2))
    [attach] = world.stored_drafts().values()
    assert (attach["kind"], attach["reason"]) == ("attach", ATTACH_CALL["reason"])
    catalogue = {"name": "catalogue", "params": {"kind": "herb", "fields": ["sun", "water"]}}
    assert attach["payload"]["module"] == catalogue and attach["payload"]["expected"] == []
    await world.store.attach_module(U, SLUG, AttachedModule(**catalogue), expected_count=0)
    llm2 = ScriptedLLM([tools(("propose_module_detach", DETACH_CALL)), text("Proposed.")])
    await rig(llm2, world).execute(message(channel=P2))
    [detach] = [d for d in world.stored_drafts().values() if d["kind"] == "detach"]
    assert detach["reason"] == DETACH_CALL["reason"] and detach["payload"]["module"] == catalogue
    assert detach["payload"]["files"] == ["herb.md"]
    assert llm.unanswered == 0 and llm.pending() == 0 and llm2.unanswered == 0 and llm2.pending() == 0


async def test_every_field_of_a_model_and_an_unbind_proposal_is_stored_in_its_draft(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_model", MODEL_CALL), ("propose_unbind", UNBIND_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message(channel=P2))
    drafts = {d["kind"]: d for d in world.stored_drafts().values()}
    model = drafts["model"]
    assert model["reason"] == MODEL_CALL["reason"]
    assert model["payload"]["execution"] == {"provider": "openai", "tier": "eco", "thinking_effort": "low"}
    assert (model["payload"]["trade_off"], model["payload"]["fresh_offered"]) == (MODEL_CALL["trade_off"], True)
    assert (drafts["unbind"]["reason"], drafts["unbind"]["payload"]["channel_id"]) == (UNBIND_CALL["reason"], P2)
    assert llm.unanswered == 0 and llm.pending() == 0


def test_the_change_calls_use_every_declared_field():
    assert unused("projects", "propose_module_attach", [ATTACH_CALL]) == []
    assert unused("projects", "propose_module_detach", [DETACH_CALL]) == []
    assert unused("projects", "propose_model", [MODEL_CALL]) == []
    assert unused("projects", "propose_unbind", [UNBIND_CALL]) == []


# ---------------------------------------------------------------------------------------------- the owner's close (P14)

CLOSE_CALL: Dict[str, Any] = {"outcome": "reached", "reason": "You said the bed is planted."}


async def test_a_close_is_offered_in_the_projects_channel_and_the_main_chat_only(world):
    await world.existing(bound_channel=P2)
    offered = {}
    for channel, channel_type in ((P2, "channel"), (DM, "im"), (P1, "channel")):
        llm = ScriptedLLM([text("ok")])
        await rig(llm, world).execute(message(channel=channel, channel_type=channel_type))
        offered[channel] = "propose_close" in _tool_names(llm)
        if channel == DM:
            [close] = [t for t in llm.requests[0].tools if t["name"] == "propose_close"]
            assert "project" in close["parameters"]["required"]
    assert offered == {P2: True, DM: True, P1: False}


async def test_every_field_of_a_close_proposal_is_stored_in_its_draft(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_close", CLOSE_CALL)), text("Proposed.")])
    response = await rig(llm, world).execute(message(channel=P2))
    [draft] = world.stored_drafts().values()
    assert (draft["kind"], draft["slug"], draft["reason"]) == ("archive", SLUG, CLOSE_CALL["reason"])
    assert (draft["payload"]["outcome"], draft["payload"]["channel_id"]) == ("reached", P2)
    assert [i.data["kind"] for i in response.delivery_items] == ["archive"]
    llm2 = ScriptedLLM([tools(("propose_close", {**CLOSE_CALL, "outcome": "dropped", "project": SLUG})),
                        text("Proposed.")])
    await rig(llm2, world).execute(message(channel=DM, channel_type="im"))
    [by_name] = [d for d in world.stored_drafts().values() if d["payload"]["outcome"] == "dropped"]
    assert (by_name["slug"], by_name["payload"]["channel_id"]) == (SLUG, None)
    assert llm.unanswered == 0 and llm.pending() == 0 and llm2.unanswered == 0 and llm2.pending() == 0


def test_the_close_call_uses_every_declared_field():
    # PROJECT_CLOSE_CALL (SP8, below) sends the closes of the open subprojects (`subproject_closes`).
    assert unused("projects", "propose_close", [CLOSE_CALL, PROJECT_CLOSE_CALL]) == []


# ------------------------------------------------------------------------------------------------ names (P14)

NAMED_PROJECT_CALL: Dict[str, Any] = {**NEW_PROJECT_CALL, "slug": "garden-shed", "title": "Garden shed",
                                      "aliases": ["shed", "the hut"]}
RENAME_CALL: Dict[str, Any] = {"title": "Herb bed", "aliases": ["herbs"], "reason": "You call it the herb bed.",
                               "description": "A herb bed by the kitchen door, planted by May"}


async def test_the_title_and_aliases_of_a_new_project_proposal_are_stored_in_its_draft(world):
    llm = ScriptedLLM([tools(("propose_new_project", NAMED_PROJECT_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message())
    draft = world.stored_drafts()["u1:ab12"]
    assert (draft["slug"], draft["title"]) == ("garden-shed", NAMED_PROJECT_CALL["title"])
    assert (draft["payload"]["title"], draft["payload"]["aliases"]) == (
        NAMED_PROJECT_CALL["title"], NAMED_PROJECT_CALL["aliases"])
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_every_field_of_a_rename_proposal_is_stored_in_its_draft(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_rename", RENAME_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message(channel=P2))
    [draft] = world.stored_drafts().values()
    assert (draft["kind"], draft["slug"], draft["reason"]) == ("rename", SLUG, RENAME_CALL["reason"])
    assert (draft["payload"]["title"], draft["payload"]["aliases"]) == (RENAME_CALL["title"], RENAME_CALL["aliases"])
    assert (draft["payload"]["previous_title"], draft["payload"]["previous_aliases"]) == (None, [])
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_rename_is_offered_in_the_projects_channel_and_the_main_chat_only(world):
    await world.existing(bound_channel=P2)
    offered = {}
    for channel, channel_type in ((P2, "channel"), (DM, "im"), (P1, "channel")):
        llm = ScriptedLLM([text("ok")])
        await rig(llm, world).execute(message(channel=channel, channel_type=channel_type))
        offered[channel] = "propose_rename" in _tool_names(llm)
        if channel == DM:
            [rename] = [t for t in llm.requests[0].tools if t["name"] == "propose_rename"]
            assert "project" in rename["parameters"]["required"]
    assert offered == {P2: True, DM: True, P1: False}


@pytest.mark.parametrize("call, line", [
    ({**NAMED_PROJECT_CALL, "title": 7}, "title must be text"),
    ({**NAMED_PROJECT_CALL, "aliases": "shed"}, "aliases must be a list of texts"),
    ({k: v for k, v in NAMED_PROJECT_CALL.items() if k != "title"}, "title is missing: add the project's title"),
    ({**NAMED_PROJECT_CALL, "title": "  "}, "title is missing: add the project's title"),
])
async def test_names_missing_or_of_the_wrong_type_are_refused_before_anything_is_stored(world, call, line):
    llm = ScriptedLLM([tools(("propose_new_project", call)), text("Refused.")])
    await rig(llm, world).execute(message())
    assert world.stored_drafts() == {}
    assert any(line in str(result) for _, result in tool_results(llm))
    assert llm.unanswered == 0 and llm.pending() == 0


def test_the_rename_call_uses_every_declared_field():
    # CHILD_RENAME_CALL (SP8, below) names the subproject it renames.
    assert unused("projects", "propose_rename", [RENAME_CALL, CHILD_RENAME_CALL]) == []


# ------------------------------------------------------------------------------------------------ the description (P14)

async def test_the_description_of_a_new_project_proposal_is_stored_in_its_draft_and_required(world):
    llm = ScriptedLLM([tools(("propose_new_project", NAMED_PROJECT_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message())
    [draft] = world.stored_drafts().values()
    assert draft["payload"]["description"] == NAMED_PROJECT_CALL["description"] == DESCRIPTION
    assert llm.unanswered == 0 and llm.pending() == 0


@pytest.mark.parametrize("call, line", [
    ({k: v for k, v in NAMED_PROJECT_CALL.items() if k != "description"}, "description is missing: add one sentence"),
    ({**NAMED_PROJECT_CALL, "description": " "}, "description is missing: add one sentence"),
    ({**NAMED_PROJECT_CALL, "description": 7}, "description must be text"),
    ({**NAMED_PROJECT_CALL, "description": "A shed.\nWith a roof."}, "description holds a line break"),
])
async def test_a_new_project_without_a_well_formed_description_is_refused_before_anything_is_stored(world, call, line):
    llm = ScriptedLLM([tools(("propose_new_project", call)), text("Refused.")])
    await rig(llm, world).execute(message())
    assert world.stored_drafts() == {}
    assert any(line in str(result) for _, result in tool_results(llm))
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_the_description_of_a_rename_proposal_is_stored_in_its_draft_and_may_be_left_out(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_rename", RENAME_CALL)), text("Proposed.")])
    response = await rig(llm, world).execute(message(channel=P2))
    [draft] = world.stored_drafts().values()
    assert (draft["payload"]["description"], draft["payload"]["previous_description"]) == (
        RENAME_CALL["description"], None)
    assert [i.data.get("description") for i in response.delivery_items] == [RENAME_CALL["description"]]
    llm2 = ScriptedLLM([tools(("propose_rename", {**RENAME_CALL, "description": 3})), text("Refused.")])
    await rig(llm2, world).execute(message(channel=P2))
    assert any("description must be text" in str(result) for _, result in tool_results(llm2))
    assert llm.unanswered == 0 and llm.pending() == 0 and llm2.unanswered == 0 and llm2.pending() == 0


# ------------------------------------------------------------------------------------------------ the inbox (PROJECT_INBOX_RFC §4.4, S3)
# A project's files are written only from its own channel; anything else is handed to its inbox. The provenance (the
# source, whose words) is set by code from the run's context and the delegation payload, never by a tool argument.

SHED, GARDEN = "garden-shed", "community-garden"
OWNER_WORDS = "The roofing felt arrived today, put it into the garden shed plan."
QUOTE = "the roofing felt arrived today"
ATTACHMENT_LABEL = '[File: "felt-invoice.pdf"]'
# The file goes with the item as a copy code keeps in the target project's folder (decision workspace_cases_root.md):
# the source is a file of the bot's own, which every send below from a run of no project may read.
FELT_INVOICE = "cases/felt-invoice.md"
FELT_INVOICE_TEXT = "Invoice: roofing felt, 10 m², paid."
SEND_CALL: Dict[str, Any] = {"project": SHED, "text": "The roofing felt (10 m²) arrived today; it waits by the door.",
                             "file_ref": f"workspace:{FELT_INVOICE}"}
WITHDRAW_CALL: Dict[str, Any] = {"project": SHED, "item": "0123abcd"}
# A call as the Alek gateway routes it: Lelik's request and the call's lines, and the commission Smart reads built from
# them by the gateway itself (its header, the caveat line, the call's lines, Lelik's note).
CALL_REQUEST = "[Dec 04, 09:00 UTC] Tell the garden-shed project the door hinge is broken."
CALL_LINES = [{"role": "user", "text": "How are the roses in the north bed?"},
              {"role": "lelik", "text": "They were pruned in March."},
              {"role": "user", "text": "The shed door hinge snapped this morning."},
              {"role": "lelik", "text": "Shall I tell the garden-shed project?"},
              {"role": "user", "text": "Yes, and say the roofing felt is by the door."}]
CALL_NOTE = "he wants it fixed before the weekend"
COMMISSION = _commission(CALL_REQUEST, CALL_NOTE, CALL_LINES)


def _inbox_docs(world, slug: str = SHED) -> Dict[str, Any]:
    return world.db.collection(f"eval_projects/{U}:{slug}/project_inbox").docs


def chat_message(*, channel: str = DM, channel_type: str = "im", quoted: Optional[str] = None,
                 **over: Any) -> AgentMessage:
    """The owner's chat turn as the specialist gets it: his own words under the owner-text key, the turn's parts with a
    code-written attachment label, the turn id, and the quote Smart passed in the payload."""
    msg = message(channel=channel, channel_type=channel_type, **{
        OWNER_TEXT_KEY: OWNER_WORDS, "turn_id": "slack:Ev1",
        "current_message_parts": [MessagePart(text=OWNER_WORDS), MessagePart(text=ATTACHMENT_LABEL)], **over})
    if quoted is not None:       # the field as Smart's delegation sends it; the coordinator spreads it into the payload
        msg.payload.update({"quoted_owner_words": quoted})
    return msg


def voice_message(**over: Any) -> AgentMessage:
    return message(**{"interactive_delivery": None, "run_origin": "voice:ask_alek", "turn_id": "voice:call-1",
                      "current_message_parts": [MessagePart(text=COMMISSION)],
                      CALL_OWNER_WORDS_KEY: call_owner_words(strip_delegation_timestamp(CALL_REQUEST), CALL_LINES),
                      AgentCoordinator.CALL_CHAIN_KEY: [*VOICE_CALL_CHAIN, PROJECTS.agent_id], **over})


def background_message(**over: Any) -> AgentMessage:
    return message(**{"interactive_delivery": None, "run_origin": "background:daily_email_review", **over})


async def _two_projects(world) -> None:
    await world.existing(slug=SHED)
    await world.existing(slug=GARDEN)
    world.ws.seed(U, FELT_INVOICE, FELT_INVOICE_TEXT)


def test_the_inbox_tools_name_no_source_and_no_whose_in_any_place():
    for kind in ProjectPlaceKind:
        for proposals in (True, False):
            tools_here = {t["name"]: t for t in project_management_declarations(
                kind, ["goal"], [], ["claude"], ["low"], proposals=proposals)}
            if "send_to_project_inbox" in tools_here:
                assert set(tools_here["send_to_project_inbox"]["parameters"]["properties"]) == {
                    "project", "text", "file_ref"}
            if "withdraw_inbox_item" in tools_here:
                assert set(tools_here["withdraw_inbox_item"]["parameters"]["properties"]) == {"project", "item"}


@pytest.mark.parametrize("build, place_tools", [
    (lambda: voice_message(), ["list_projects", "send_to_project_inbox", "withdraw_inbox_item"]),
    # VOICE is decided before any platform: a call relayed from anywhere is served.
    (lambda: voice_message(origin_platform="telegram"), ["list_projects", "send_to_project_inbox",
                                                         "withdraw_inbox_item"]),
    (lambda: background_message(), ["list_projects", "send_to_project_inbox"]),
    (lambda: background_message(run_origin="background:execute_reminder", origin_platform="telegram"),
     ["list_projects", "send_to_project_inbox"]),
    (lambda: message(channel=P1), ["get_project", "list_projects", "propose_new_project", "propose_bind"]),  # unbound
])
async def test_a_call_and_a_background_run_get_the_inbox_and_a_channel_bound_to_nothing_does_not(
        world, build, place_tools):
    llm = ScriptedLLM([text("ok")])
    await rig(llm, world).execute(build())
    assert _tool_names(llm) == place_tools
    if "propose_bind" not in place_tools:      # a run that cannot propose reads where it is, no catalogue or costs
        state = llm.requests[0].system_instruction.split(PROMPT_CACHE_BOUNDARY)[1]
        assert state.strip().startswith("WHERE THIS TURN IS\n") and "WHAT CAN BE BUILT" not in state


async def test_a_telegram_primary_chat_is_offered_the_reads_and_the_inbox_only(world):
    await world.state.save_primary(U, "telegram", "T100")
    llm = ScriptedLLM([text("ok")])
    await rig(llm, world).execute(message(channel="T100", channel_type="private", origin_platform="telegram"))
    assert _tool_names(llm) == ["get_project", "list_projects", "send_to_project_inbox", "withdraw_inbox_item"]
    assert "proposed only in Slack" in llm.requests[0].system_instruction
    llm2 = ScriptedLLM([text("ok")])                 # a Telegram chat that is not his primary: refused as before
    response = await rig(llm2, world).execute(message(channel="T200", channel_type="private",
                                                      origin_platform="telegram"))
    assert response.result == ANSWER_UNAVAILABLE_TURN and llm2.requests == []


@pytest.mark.parametrize("over, reason", [
    ({"interactive_delivery": None, "run_origin": "voice:ask_alek",
      AgentCoordinator.CALL_CHAIN_KEY: [*VOICE_CALL_CHAIN, PROJECTS.agent_id], "origin_platform": "telegram"}, None),
    ({"interactive_delivery": None, "run_origin": "background:execute_reminder"}, None),
    ({"interactive_delivery": None, "run_origin": "voice:ask_alek",
      AgentCoordinator.CALL_CHAIN_KEY: [*VOICE_CALL_CHAIN, "smart_agent", PROJECTS.agent_id]}, "not_top_level"),
    ({"interactive_delivery": None, "run_origin": "voice:ask_alek"}, "not_top_level"),   # not reached through a call
    ({"interactive_delivery": None, "run_origin": "background:execute_reminder",
      AgentCoordinator.CALL_CHAIN_KEY: ["smart_agent", PROJECTS.agent_id]}, "not_top_level"),
    ({"interactive_delivery": None, "run_origin": "chat"}, "no_turn"),
    ({"origin_platform": "telegram"}, None),          # a chat turn off Slack passes here; the place decides after
])
def test_the_gate_admits_a_call_and_a_background_run_by_their_exact_chain(over, reason):
    assert refusal_reason(message(**over).context, True) == reason


async def test_a_send_from_the_main_chat_stores_every_field_and_marks_the_quoted_words_as_the_owners(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), text("Handed over.")])
    response = await rig(llm, world).execute(chat_message(quoted=QUOTE))
    [doc] = _inbox_docs(world).values()
    copy = f"projects/{SHED}/inbox/{doc['item_id'][:8]}-felt-invoice.md"     # the copy the item names, not the source
    assert (doc["text"], doc["file_ref"], doc["state"]) == (SEND_CALL["text"], f"workspace:{copy}", "new")
    assert world.ws.live_text(U, copy) == FELT_INVOICE_TEXT and world.ws.live_text(U, FELT_INVOICE) == FELT_INVOICE_TEXT
    assert (doc["whose"], doc["quoted_owner_words"]) == ("owner_words", QUOTE)
    assert doc["source"] == {"kind": "main_chat", "ref": "", "turn_id": "slack:Ev1"}
    assert (doc["addressee"], doc["user_id"], doc["account_id"]) == (
        {"kind": "project", "ref": SHED, "subproject": None}, U, "a1")         # sent to no subproject
    (_, result), = tool_results(llm)
    assert result.startswith(f"Tool note: Done. Item {doc['item_id'][:8]} is in the inbox of project {SHED}")
    assert "the owner's own words" in result and "until the project has a channel again" in result
    assert result in response.result and response.delivery_items == []
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_quote_that_matches_only_a_code_written_part_of_the_turn_is_the_senders_judgement(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), text("Handed over.")])
    await rig(llm, world).execute(chat_message(quoted=ATTACHMENT_LABEL))
    [doc] = _inbox_docs(world).values()
    assert (doc["whose"], doc["quoted_owner_words"]) == ("sender_judgement", "")
    (_, result), = tool_results(llm)
    assert "the sender's judgement" in result and "not in his message as he wrote them" in result


async def test_a_voice_send_is_the_owners_words_with_only_his_own_call_lines_as_the_quote(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("send_to_project_inbox", {"project": SHED, "text": "The door hinge is broken."})),
                       text("Handed over.")])
    msg = voice_message()
    msg.payload[QUOTED_OWNER_WORDS_FIELD] = COMMISSION       # a model's quote of the whole commission counts for nothing
    await rig(llm, world).execute(msg)
    [doc] = _inbox_docs(world).values()
    assert (doc["whose"], doc["quoted_owner_words"]) == (
        "owner_words", "The shed door hinge snapped this morning.\nYes, and say the roofing felt is by the door.")
    for not_his in ("Lelik", "[Asked by", "Shall I tell", CALL_NOTE, "Tell the garden-shed project", "roses",
                    "pruned"):
        assert not_his not in doc["quoted_owner_words"]
    assert doc["source"] == {"kind": "voice", "ref": "", "turn_id": "voice:call-1"}
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_call_with_no_line_of_his_quotes_lelik_s_request_alone_as_his_words(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("send_to_project_inbox", {"project": SHED, "text": "The door hinge is broken."})),
                       text("Handed over.")])
    lelik_only = [{"role": "lelik", "text": "Shall I tell the garden-shed project?"}]
    await rig(llm, world).execute(voice_message(**{
        "current_message_parts": [MessagePart(text=_commission(CALL_REQUEST, CALL_NOTE, lelik_only))],
        CALL_OWNER_WORDS_KEY: call_owner_words(strip_delegation_timestamp(CALL_REQUEST), lelik_only)}))
    [doc] = _inbox_docs(world).values()
    assert (doc["whose"], doc["quoted_owner_words"]) == (
        "owner_words", "Tell the garden-shed project the door hinge is broken.")
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_background_send_is_the_senders_judgement_whatever_the_payload_says(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("list_projects", {}), ("send_to_project_inbox", SEND_CALL)), text("Handed over.")])
    msg = background_message(**{OWNER_TEXT_KEY: OWNER_WORDS, "run_fire_key": "reminder:7@2026-12-04T09:00:00+00:00"})
    msg.payload[QUOTED_OWNER_WORDS_FIELD] = QUOTE
    await rig(llm, world).execute(msg)
    [doc] = _inbox_docs(world).values()
    assert (doc["whose"], doc["quoted_owner_words"]) == ("sender_judgement", "")
    assert doc["source"] == {"kind": "background", "ref": "background:daily_email_review",
                             "turn_id": "reminder:7@2026-12-04T09:00:00+00:00"}
    listed = dict(tool_results(llm))["list_projects"]
    assert listed.startswith("The owner's open projects, by name:") and "type goal" not in listed


async def test_another_projects_channel_and_a_background_run_find_a_project_by_its_exact_name_only(world):
    await _two_projects(world)
    await world.existing(bound_channel=P2)            # herb-bed's workroom
    near = {"project": "garden", "text": "The north bed gets roses in March."}
    for msg in (chat_message(channel=P2, channel_type="channel"), background_message()):
        llm = ScriptedLLM([tools(("send_to_project_inbox", near)), text("Asked.")])
        await rig(llm, world).execute(msg)
        (_, result), = tool_results(llm)
        assert result.startswith("Tool note: not sent — the owner has no project named exactly 'garden'")
        assert SHED not in result and GARDEN not in result
    llm = ScriptedLLM([tools(("send_to_project_inbox", near)), text("Asked.")])
    await rig(llm, world).execute(chat_message())
    (_, result), = tool_results(llm)
    assert "the owner may mean one of these" in result and SHED in result and GARDEN in result
    assert _inbox_docs(world) == {} and _inbox_docs(world, GARDEN) == {}


async def test_a_send_from_another_projects_channel_names_that_project_as_its_source(world):
    await _two_projects(world)
    await world.existing(bound_channel=P2)
    # No file: herb-bed's run reads nothing outside its own folder, and the file is not what this test is about.
    no_file = {k: v for k, v in SEND_CALL.items() if k != "file_ref"}
    llm = ScriptedLLM([tools(("send_to_project_inbox", no_file)), text("Handed over.")])
    await rig(llm, world).execute(chat_message(channel=P2, channel_type="channel", quoted=QUOTE))
    [doc] = _inbox_docs(world).values()
    assert doc["source"] == {"kind": "project", "ref": SLUG, "turn_id": "slack:Ev1"} and doc["whose"] == "owner_words"


async def test_a_closed_project_the_rooms_own_project_an_empty_text_and_a_full_inbox_are_refused(world):
    await _two_projects(world)
    await world.existing(bound_channel=P2)            # herb-bed's workroom
    await world.store.archive_project(U, GARDEN, ProjectArchive(outcome="reached", archived_at=T0))
    for n in range(MAX_OPEN_ITEMS):
        await world.inbox.put(inbox_item(f"note {n}", user_id=U, slug=SHED, sender_turn=f"chat:old-{n}"))
    calls = [{"project": GARDEN, "text": "The north bed gets roses in March."},
             {"project": SLUG, "text": "Basil goes by the window."},
             {"project": SHED, "text": "   "},
             {"project": SHED, "text": "The door hinge is broken."}]
    llm = ScriptedLLM([tools(*(("send_to_project_inbox", c) for c in calls)), text("Refused.")])
    await rig(llm, world).execute(chat_message(channel=P2, channel_type="channel"))
    results = [r for _, r in tool_results(llm)]
    assert all(r.startswith("Tool note: not sent — ") and r.endswith("Nothing was stored.") for r in results)
    assert f"closed on {T0.date().isoformat()} as reached; a closed project takes nothing" in results[0]
    assert f"this run is project {SLUG}'s own" in results[1]
    assert "the text is empty" in results[2]
    assert f"already has {MAX_OPEN_ITEMS} items waiting" in results[3]
    assert _inbox_docs(world, GARDEN) == {} and _inbox_docs(world, SLUG) == {}
    assert len(_inbox_docs(world)) == MAX_OPEN_ITEMS


async def test_a_retried_send_stores_one_item_and_each_result_lists_this_runs_items(world):
    await _two_projects(world)
    other = {"project": SHED, "text": "The door hinge is broken."}
    llm = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), tools(("send_to_project_inbox", SEND_CALL)),
                       tools(("send_to_project_inbox", other)), text("Handed over.")])
    await rig(llm, world).execute(chat_message())
    first, again, second = [r for _, r in tool_results(llm)]
    labels = sorted(doc["item_id"][:8] for doc in _inbox_docs(world).values())
    assert len(labels) == 2
    felt = next(d["item_id"][:8] for d in _inbox_docs(world).values() if d["text"] == SEND_CALL["text"])
    assert again.startswith("Tool note: already sent.") and f"Items this turn has sent to that project: {felt}." in again
    assert all(label in second for label in labels) and first.startswith("Tool note: Done.")
    # A later turn (another turn id) sending the same words is a new item.
    llm2 = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), text("Handed over.")])
    await rig(llm2, world).execute(chat_message(turn_id="slack:Ev2"))
    assert len(_inbox_docs(world)) == 3


async def test_items_resting_on_one_quote_are_two_when_their_texts_differ_and_one_when_the_text_is_sent_again(world):
    """RFC §4.3: the id of an item marked as the owner's words holds its normalised text beside the checked quote, so
    two different items resting on one quote stay two, and the same text sent again in the turn stores nothing new."""
    await _two_projects(world)
    other = {**SEND_CALL, "text": "The door hinge needs a new screw."}
    llm = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), tools(("send_to_project_inbox", other)),
                       tools(("send_to_project_inbox", {**SEND_CALL, "text": "  the roofing FELT (10 m²) arrived "
                                                                         "today; it waits by the door."})),
                       text("Handed over.")])
    await rig(llm, world).execute(chat_message(quoted=QUOTE))
    assert sorted(d["text"] for d in _inbox_docs(world).values()) == sorted([SEND_CALL["text"], other["text"]])
    assert all(d["quoted_owner_words"] == QUOTE for d in _inbox_docs(world).values())
    assert [r.startswith("Tool note: already sent.") for _, r in tool_results(llm)] == [False, False, True]
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_an_item_still_waiting_is_withdrawn_on_the_owners_request_and_only_once(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), text("Handed over.")])
    await rig(llm, world).execute(chat_message(quoted=QUOTE))
    [doc] = _inbox_docs(world).values()
    withdraw = {"project": SHED, "item": doc["item_id"][:8]}
    llm2 = ScriptedLLM([tools(("withdraw_inbox_item", withdraw)), tools(("withdraw_inbox_item", withdraw)),
                        text("Withdrawn.")])
    await rig(llm2, world).execute(chat_message(turn_id="slack:Ev2"))
    done, again = [r for _, r in tool_results(llm2)]
    assert done.startswith(f"Tool note: Done. Item {withdraw['item']} was withdrawn")
    assert again.startswith("Tool note: nothing withdrawn — no item")
    [stored] = _inbox_docs(world).values()
    assert (stored["state"], stored["drop_reason"]) == ("dropped", "owner")
    assert llm2.unanswered == 0 and llm2.pending() == 0


async def test_an_item_withdrawn_in_a_turn_and_sent_again_in_it_is_not_sent_again_and_the_result_says_so(world):
    await _two_projects(world)
    label = inbox_item_id("slack:Ev1", SHED, QUOTE, SEND_CALL["text"])[:8]
    llm = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)),
                       tools(("withdraw_inbox_item", {"project": SHED, "item": label})),
                       tools(("send_to_project_inbox", SEND_CALL)),
                       tools(("withdraw_inbox_item", {"project": SHED, "item": "felt"})), text("Done.")])
    await rig(llm, world).execute(chat_message(quoted=QUOTE))
    sent, withdrawn, resent, unknown = [r for _, r in tool_results(llm)]
    assert sent.startswith(f"Tool note: Done. Item {label} ") and withdrawn.startswith(f"Tool note: Done. Item {label}")
    assert resent.startswith(f"Tool note: not sent again. Item {label}, with this same text, was withdrawn")
    assert "earlier in this turn" in resent and "next message in the project's channel" not in resent
    [stored] = _inbox_docs(world).values()
    assert (stored["state"], stored["drop_reason"]) == ("dropped", "owner")
    assert unknown.startswith("Tool note: nothing withdrawn") and "or 'felt' is not an item's label" in unknown
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_call_s_result_says_its_item_is_withdrawn_on_the_call_or_later_by_its_label_in_his_main_chat(world):
    await _two_projects(world)
    llm = ScriptedLLM([tools(("send_to_project_inbox", {"project": SHED, "text": "The door hinge is broken."})),
                       text("Handed over.")])
    await rig(llm, world).execute(voice_message())
    (_, result), = tool_results(llm)
    assert ("it can be withdrawn while it waits: on this call when he asks, or later by its label in his main chat"
            in result)
    llm2 = ScriptedLLM([tools(("send_to_project_inbox", SEND_CALL)), text("Handed over.")])
    await rig(llm2, world).execute(chat_message(turn_id="slack:Ev3"))
    (_, chat_result), = tool_results(llm2)
    assert "it can be withdrawn by its label while it waits" in chat_result
    assert llm.unanswered == 0 and llm2.unanswered == 0 and llm.pending() == llm2.pending() == 0


def test_the_inbox_calls_use_every_declared_field():
    assert unused("projects", "send_to_project_inbox", [SEND_CALL]) == []
    assert unused("projects", "withdraw_inbox_item", [WITHDRAW_CALL]) == []
    assert unused("delegate", "manage_project", [{QUOTED_OWNER_WORDS_FIELD: QUOTE}]) == []


# ------------------------------------------------------------------------------------------------ mode (P14)

MODE_CALL: Dict[str, Any] = {"mode": "goal-dispatcher", "reason": "The result is now stated with its test."}


async def test_the_mode_and_its_reason_of_a_new_project_proposal_are_stored_in_its_draft(world):
    call = {**NEW_PROJECT_CALL, "mode": "goal-shaping", "mode_reason": "The shed is not specified yet."}
    llm = ScriptedLLM([tools(("propose_new_project", call)), text("Proposed.")])
    await rig(llm, world).execute(message())
    payload = world.stored_drafts()["u1:ab12"]["payload"]
    assert (payload["mode"], payload["mode_reason"]) == ("goal-shaping", "The shed is not specified yet.")
    assert llm.unanswered == 0 and llm.pending() == 0


@pytest.mark.parametrize("call", [
    {k: v for k, v in NEW_PROJECT_CALL.items() if k != "mode"},
    {**NEW_PROJECT_CALL, "mode": 7},
    {**NEW_PROJECT_CALL, "mode": "area-topic"},
])
async def test_a_new_project_without_a_well_formed_mode_is_refused_before_anything_is_stored(world, call):
    llm = ScriptedLLM([tools(("propose_new_project", call)), text("Refused.")])
    await rig(llm, world).execute(message())
    assert world.stored_drafts() == {}
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_every_field_of_a_mode_proposal_is_stored_in_its_draft(world):
    await world.existing(bound_channel=P2)
    llm = ScriptedLLM([tools(("propose_mode", MODE_CALL)), text("Proposed.")])
    await rig(llm, world).execute(message(channel=P2))
    [draft] = world.stored_drafts().values()
    assert (draft["kind"], draft["slug"], draft["reason"]) == ("mode", SLUG, MODE_CALL["reason"])
    assert (draft["payload"]["mode"], draft["payload"]["previous"]) == ("goal-dispatcher", None)
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_a_mode_proposal_is_offered_in_the_projects_channel_only(world):
    await world.existing(bound_channel=P2)
    offered = {}
    for channel, channel_type in ((P2, "channel"), (DM, "im"), (P1, "channel")):
        llm = ScriptedLLM([text("ok")])
        await rig(llm, world).execute(message(channel=channel, channel_type=channel_type))
        offered[channel] = "propose_mode" in _tool_names(llm)
    assert offered == {P2: True, DM: False, P1: False}


def test_the_mode_call_uses_every_declared_field():
    # CHILD_MODE_CALL (SP8, below) names the subproject whose mode it proposes.
    assert unused("projects", "propose_mode", [MODE_CALL, CHILD_MODE_CALL]) == []


# ------------------------------------------------------------------------------------------------ subprojects (SP7)
# The Area "Home at 12 Oak Street" in its own channel: the structure tools are served with the structure service.

SUBPROJECT_CALL: Dict[str, Any] = {
    "title": "Garden shed", "aliases": ["shed"], "description": "A dry garden shed, felt 10 m2", "type": "goal",
    "mode": "goal-dispatcher", "mode_reason": "The shed is clear and so is the way to it.",
    "brief": "Purpose: a dry shed.\nDone when: the roof is on.",
    "moves": [{"item": "T3", "to": "new"}], "reason": "The shed is a goal of its own.",
}
RESTRUCTURE_CALL: Dict[str, Any] = {
    "opens": [{"key": "kit", "title": "Shed kit", "aliases": ["kit"], "description": "A bought shed kit",
               "type": "goal", "mode": "goal-engineer", "mode_reason": "The way is not known.",
               "brief": "Purpose: a kit shed.", "replaces": "S1"}],
    "closes": [{"subproject": "S1", "outcome": "dropped", "done": "The frame stands.",
                "result": "A shed with a roof.", "ending": "Given up for a cheaper kit."}],
    "moves": [{"item": "T4", "to": "kit"}], "reason": "A kit is cheaper.",
}
CLOSE_SUBPROJECT_CALL: Dict[str, Any] = {
    "subproject": "S1", "outcome": "reached", "done": "The roof is on.", "result": "A dry shed.",
    "ending": "Finished before the frost.", "reason": "The shed stands.",
}


def structure_rig(llm, oak) -> ProjectsAgent:
    agent = ProjectsAgent(
        config=AgentConfig(agent_id=f"{PROJECTS.agent_id}_{U}", agent_type=PROJECTS.agent_type, timeout_ms=120_000),
        execution_context=execution_context(llm, PROJECTS.agent_type), service=oak.world.service,
        prompt_builder=StubPromptBuilder(PROMPT), structure=oak.service)
    agent.coordinator = AgentCoordinator()
    return agent


@pytest.fixture
async def oak(kit_db):
    from tests.support.project_structure_world import Oak
    return await Oak(await ManagementWorld(kit_db).start()).start()


async def test_every_field_of_a_subproject_proposal_is_stored_in_its_draft(oak):
    llm = ScriptedLLM([tools(("propose_subproject", SUBPROJECT_CALL)), text("Proposed.")])
    response = await structure_rig(llm, oak).execute(message())
    [draft] = oak.world.stored_drafts().values()
    assert (draft["kind"], draft["reason"]) == ("subproject", SUBPROJECT_CALL["reason"])
    [opened] = draft["payload"]["opens"]
    assert (opened["id"], opened["title"], opened["aliases"], opened["description"], opened["template"],
            opened["mode"], opened["mode_reason"], opened["brief"]) == (
        "S1", "Garden shed", ["shed"], SUBPROJECT_CALL["description"], "goal", "goal-dispatcher",
        SUBPROJECT_CALL["mode_reason"], SUBPROJECT_CALL["brief"])
    # The id the item takes in S1 is decided at the next fold (owner decision 2026-12-07): the draft holds none.
    assert draft["payload"]["moves"] == [{"item": "T3", "source": "", "target": "S1", "target_heading": "Notes",
                                          "line": "T3 · garden shed · topics/garden-shed.md"}]
    assert [item.type for item in response.delivery_items] == [PROJECT_DRAFT_DELIVERY]
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_every_field_of_a_restructure_proposal_is_stored_in_its_draft(oak):
    await oak.press(await oak.propose())
    llm = ScriptedLLM([tools(("propose_restructure", RESTRUCTURE_CALL)), text("Proposed.")])
    await structure_rig(llm, oak).execute(message())
    [draft] = [d for d in oak.world.stored_drafts().values() if d["kind"] == "restructure"]
    [opened] = draft["payload"]["opens"]
    assert (opened["id"], opened["title"], opened["aliases"], opened["description"], opened["template"], opened["mode"],
            opened["mode_reason"], opened["brief"], opened["replaces"]) == (
        "S2", "Shed kit", ["kit"], "A bought shed kit", "goal", "goal-engineer", "The way is not known.",
        "Purpose: a kit shed.", "S1")
    [closed] = draft["payload"]["closes"]
    assert (closed["id"], closed["outcome"], closed["summary"]) == (
        "S1", "replaced", {"done": "The frame stands.", "result": "A shed with a roof.",
                           "ending": "Given up for a cheaper kit."})
    assert [(m["item"], m["target"]) for m in draft["payload"]["moves"]] == [("T4", "S2")]
    assert draft["reason"] == "A kit is cheaper."
    assert llm.unanswered == 0 and llm.pending() == 0


async def test_every_field_of_a_close_subproject_proposal_is_stored_in_its_draft(oak):
    await oak.press(await oak.propose())
    llm = ScriptedLLM([tools(("propose_close_subproject", CLOSE_SUBPROJECT_CALL)), text("Proposed.")])
    await structure_rig(llm, oak).execute(message())
    [draft] = [d for d in oak.world.stored_drafts().values() if d["kind"] == "close_subproject"]
    [closed] = draft["payload"]["closes"]
    assert (closed["id"], closed["outcome"], closed["summary"]["done"], closed["summary"]["result"],
            closed["summary"]["ending"], draft["reason"]) == (
        "S1", "reached", "The roof is on.", "A dry shed.", "Finished before the frost.", "The shed stands.")


async def test_a_refused_structure_proposal_says_why_and_stores_nothing(oak):
    call = {**SUBPROJECT_CALL, "description": "x" * 151}
    llm = ScriptedLLM([tools(("propose_subproject", call)), text("Refused.")])
    response = await structure_rig(llm, oak).execute(message())
    assert "purpose is 151 characters, over the cap of 150" in response.result
    assert oak.world.stored_drafts() == {} and response.delivery_items == []


async def test_the_structure_tools_are_offered_in_the_projects_channel_only_and_only_with_the_service(oak):
    names = ("propose_subproject", "propose_restructure", "propose_close_subproject")
    offered = {}
    for channel, channel_type in ((P1, "channel"), (DM, "im")):
        llm = ScriptedLLM([text("ok")])
        await structure_rig(llm, oak).execute(message(channel=channel, channel_type=channel_type))
        offered[channel] = [name in _tool_names(llm) for name in names]
    assert offered == {P1: [True] * 3, DM: [False] * 3}
    llm = ScriptedLLM([text("ok")])
    await rig(llm, oak.world).execute(message())
    assert [name in _tool_names(llm) for name in names] == [False] * 3


def test_the_structure_calls_use_every_declared_field():
    assert unused("projects", "propose_subproject", [SUBPROJECT_CALL]) == []
    assert unused("projects", "propose_restructure", [RESTRUCTURE_CALL]) == []
    assert unused("projects", "propose_close_subproject", [CLOSE_SUBPROJECT_CALL]) == []


# ------------------------------------------------------------------------------------------------ child changes (SP8)

CHILD_MODE_CALL: Dict[str, Any] = {"mode": "goal-engineer", "subproject": "S1",
                                   "reason": "The way to the roof is not known any more."}
CHILD_RENAME_CALL: Dict[str, Any] = {"title": "Tool shed", "aliases": ["shed"], "subproject": "S1",
                                     "description": "A dry tool shed by the south fence",
                                     "reason": "He calls it the tool shed now."}
PROJECT_CLOSE_CALL: Dict[str, Any] = {
    "outcome": "closed", "reason": "He stops keeping the house for good.",
    "subproject_closes": [{"subproject": "S1", "outcome": "reached", "done": "The roof is on.",
                           "result": "A dry shed.", "ending": "Finished before the frost."}],
}
GET_PART_CALL: Dict[str, Any] = {"project": "oak-street", "subproject": "S1", "closed_subprojects": True}


async def test_a_subprojects_mode_and_names_are_stored_in_their_drafts(oak):
    await oak.press(await oak.propose())
    llm = ScriptedLLM([tools(("propose_mode", CHILD_MODE_CALL), ("propose_rename", CHILD_RENAME_CALL)),
                       text("Proposed.")])
    await structure_rig(llm, oak).execute(message())
    drafts = {d["kind"]: d for d in oak.world.stored_drafts().values() if d["kind"] in ("mode", "rename")}
    assert (drafts["mode"]["payload"]["mode"], drafts["mode"]["payload"]["subproject"],
            drafts["mode"]["payload"]["previous"]) == ("goal-engineer", "S1", "goal-dispatcher")
    rename = drafts["rename"]["payload"]
    assert (rename["title"], rename["aliases"], rename["subproject"], rename["description"],
            rename["previous_title"]) == ("Tool shed", ["shed"], "S1", "A dry tool shed by the south fence",
                                          "Garden shed")
    assert drafts["mode"]["reason"] == CHILD_MODE_CALL["reason"] and drafts["rename"]["reason"] == CHILD_RENAME_CALL["reason"]


async def test_the_close_of_a_project_with_open_subprojects_carries_their_summaries_and_is_refused_without(oak):
    await oak.press(await oak.propose())
    llm = ScriptedLLM([tools(("propose_close", {k: v for k, v in PROJECT_CLOSE_CALL.items()
                                                if k != "subproject_closes"})), text("Refused.")])
    refused = await structure_rig(llm, oak).execute(message())
    assert "subproject_closes lacks S1" in refused.result and oak.world.stored_drafts() == {}
    llm = ScriptedLLM([tools(("propose_close", PROJECT_CLOSE_CALL)), text("Proposed.")])
    await structure_rig(llm, oak).execute(message())
    [draft] = [d for d in oak.world.stored_drafts().values() if d["kind"] == "archive"]
    [close] = draft["payload"]["subproject_closes"]
    assert (draft["payload"]["outcome"], close["id"], close["outcome"], close["summary"]) == (
        "closed", "S1", "reached", {"done": "The roof is on.", "result": "A dry shed.",
                                    "ending": "Finished before the frost."})
    assert draft["payload"]["children_digest"]


async def test_get_project_reads_a_part_and_lists_the_closed_ones(oak):
    await oak.press(await oak.propose())
    llm = ScriptedLLM([tools(("get_project", GET_PART_CALL)), text("Read.")])
    response = await structure_rig(llm, oak).execute(message())
    assert "Subproject S1 of project" in response.result and "Closed subprojects: none" not in response.result


# ------------------------------------------------------------------------------------------------ a type with a model of its own

@pytest.mark.parametrize("named, runs_on, reason", [
    (True, ("openai", "eco", "low"), NEW_PROJECT_CALL["model_reason"]),
    (False, ("claude", "performance", "high"), "")])
async def test_the_owners_named_model_is_stored_and_any_other_gives_way_to_the_types_own(world, named, runs_on, reason):
    own = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
    world.service._packages = replace(world.service._packages, default_executions={ProjectType.GOAL: own})
    llm = ScriptedLLM([tools(("propose_new_project", {**NEW_PROJECT_CALL, "owner_named_model": named})),
                       text("Proposed.")])
    await rig(llm, world).execute(message())
    payload = world.stored_drafts()["u1:ab12"]["payload"]
    assert (tuple(payload["execution"][k] for k in ("provider", "tier", "thinking_effort")), payload["model_reason"]) == (
        runs_on, reason)


@pytest.mark.parametrize("project_type,offered", [("goal", ["catalogue", "learning"]), ("learning", ["catalogue"])])
async def test_a_projects_channel_offers_only_the_modules_its_type_takes(world, project_type, offered):
    await world.sessions.create_project(U, SLUG, project_type, MAIN)
    await world.adapter.save(project_binding(P2))
    await world.store.set_bound_channel(U, SLUG, P2)
    llm = ScriptedLLM([text("ok")])
    await rig(llm, world).execute(message(channel=P2))
    [request] = llm.requests
    attach = next(t for t in request.tools if t["name"] == "propose_module_attach")
    assert attach["parameters"]["properties"]["module"]["properties"]["name"]["enum"] == offered
    state = request.system_instruction.split(PROMPT_CACHE_BOUNDARY)[1]
    assert [name for name in ("catalogue", "learning") if f"- module {name}:" in state] == offered
