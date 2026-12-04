"""The projects specialist (`agents/projects_agent.py`; alek-ops design project_conversational_management.md, slice S1)
over a scripted model and the world of `tests/support/project_management_world.py`: the gate before any model call,
the state block the model reads, the tools a place offers, the stored proposal and its delivery item, and the answer
composed from the tool record."""
import asyncio
from typing import Any, Dict, Iterator, Optional

import pytest

from src.agents.projects_agent import ProjectsAgent, compose_answer
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentStatus
from src.domain.llm import PROMPT_CACHE_BOUNDARY
from src.domain.project import AttachedModule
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
from src.infrastructure.agent_manifest import PROJECTS
from tests.support.project_management_world import DM, P1, P2, SLUG, U, ManagementWorld, new_args, unbound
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
    (P1, "channel", False, ["get_project", "list_projects", "propose_new_project", "propose_bind"]),
    # A project's close (ENGINEERING.md § 9) and its rename (§ 8 "Names") are offered in the main chat, by the project's
    # name, and in its own channel, the rename last.
    (DM, "im", False, ["get_project", "list_projects", "propose_new_project", "propose_close", "propose_rename"]),
    # S2-S5 (alek-ops design project_conversational_management.md): the project's own channel offers its four changes,
    # then its close.
    (P2, "channel", True, ["get_project", "list_projects", "propose_module_attach", "propose_module_detach",
                           "propose_model", "propose_unbind", "propose_close", "propose_rename"]),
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
                                "propose_model", "propose_unbind", "propose_close", "propose_rename"]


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
    # NAMED_PROJECT_CALL (names, below) sends the optional title and aliases NEW_PROJECT_CALL leaves out.
    assert unused("projects", "propose_new_project", [NEW_PROJECT_CALL, NAMED_PROJECT_CALL]) == []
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
    assert unused("projects", "propose_close", [CLOSE_CALL]) == []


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
    assert unused("projects", "propose_rename", [RENAME_CALL]) == []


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
