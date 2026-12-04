"""Smart's delegate tool offers only the intents available on the user's profile, the external task specialist's intent
included (CONFIG_OVERRIDE_HIERARCHY_RFC §3); the gate in `handle_delegation` stays the enforcement. Alex Doe is
`usr-1`, Clara is `usr-2`."""
import pytest

from src.agents.core.smart_response_agent import _EXTERNAL_TASKS_OFFER
from src.domain.agent import AgentStatus
from src.domain.intent_access_texts import no_intents_line
from src.domain.project_proposal import ProjectPlace, ProjectPlaceKind
from src.domain.user import UserBotConfig
from src.infrastructure.agent_manifest import SMART_RESPONSE, Intent
from tests.support.denied_profile import coordinator_denying, delegate_intents, delegate_tool
from tests.support.scripted_llm import ScriptedLLM, text
from tests.support.tool_e2e import smart_message, smart_rig

QUEUE = Intent.WORK_WITH_EXTERNAL_TASKS


async def _offered(coordinator, user_id="usr-1", flag=False) -> dict:
    llm = ScriptedLLM([text("ok")])
    agent = smart_rig(llm, user_id=user_id, coordinator=coordinator,
                      user_config=UserBotConfig(external_tasks_enabled=flag))
    await agent.execute(smart_message("hello", user_id=user_id, account_id="acc-1", session_id=f"{user_id}:C1",
                                      origin_platform="slack", origin_channel_id="C1"))
    return delegate_tool(llm.requests[0].tools)


async def test_an_intent_denied_to_the_user_is_not_offered_and_the_rest_is():
    coordinator = coordinator_denying({"usr-1": {Intent.SEARCH_MEMORY}})
    full = [i["name"] for i in coordinator.get_available_intents_for(SMART_RESPONSE)]
    assert Intent.SEARCH_MEMORY in full

    tool = await _offered(coordinator)

    assert delegate_intents(tool) == [name for name in full if name != Intent.SEARCH_MEMORY]


async def test_a_user_with_no_denies_gets_the_declaration_built_from_the_registry():
    coordinator = coordinator_denying({"usr-1": {Intent.SEARCH_MEMORY}})
    agent = smart_rig(ScriptedLLM([]), coordinator=coordinator)
    expected = agent._get_tool_declarations(False)

    assert [await _offered(coordinator, "usr-2")] == expected


async def test_the_task_queue_intent_is_offered_to_a_flagged_user_who_has_it():
    tool = await _offered(coordinator_denying({}), flag=True)

    assert QUEUE in delegate_intents(tool)


async def test_the_task_queue_intent_denied_to_the_user_is_not_offered_though_the_flag_is_on():
    coordinator = coordinator_denying({"usr-1": {QUEUE}})
    own = [i["name"] for i in coordinator.get_available_intents_for(SMART_RESPONSE)]

    tool = await _offered(coordinator, flag=True)

    assert delegate_intents(tool) == own


async def test_the_task_queue_intent_is_still_offered_to_another_flagged_user():
    coordinator = coordinator_denying({"usr-1": {QUEUE}})

    assert QUEUE in delegate_intents(await _offered(coordinator, "usr-2", flag=True))


async def test_with_every_intent_denied_the_delegate_tool_is_declared_with_no_intent():
    coordinator = coordinator_denying({})
    names = [i["name"] for i in coordinator.get_available_intents_for(SMART_RESPONSE)]
    llm = ScriptedLLM([text("ok")])
    agent = smart_rig(llm, user_id="usr-1", coordinator=coordinator_denying({"usr-1": names}))

    response = await agent.execute(smart_message("hello", user_id="usr-1", account_id="acc-1", session_id="usr-1:C1",
                                                 origin_platform="slack", origin_channel_id="C1"))

    assert response.status == AgentStatus.SUCCESS
    tool = delegate_tool(llm.requests[0].tools)
    assert delegate_intents(tool) == []
    assert f"Commissions (values for `intent`):\n{no_intents_line()}\n\n" in tool["description"]


def test_without_a_user_the_eval_scripts_call_offers_the_whole_registry():
    coordinator = coordinator_denying({"usr-1": {Intent.SEARCH_MEMORY}})
    agent = smart_rig(ScriptedLLM([]), coordinator=coordinator)

    (tool,) = agent._get_tool_declarations(True)

    assert delegate_intents(tool) == [
        i["name"] for i in [*coordinator.get_available_intents_for(SMART_RESPONSE),
                            *coordinator.get_available_intents_for(_EXTERNAL_TASKS_OFFER)]]


async def test_a_registry_with_no_intent_keeps_the_empty_delegate_tool_as_before():
    from src.infrastructure.agent_coordinator import AgentCoordinator

    assert delegate_intents(await _offered(AgentCoordinator())) == []


# --- the projects specialist (alek-ops design project_conversational_management.md, slice S1) ----------------------

class _Places:
    """`ProjectManagementService.place` answering a fixed place, or raising."""

    def __init__(self, place) -> None:
        self.place_answer = place
        self.asked = []

    async def place(self, user_id, platform, channel_id, channel_type):
        self.asked.append((user_id, platform, channel_id, channel_type))
        if isinstance(self.place_answer, Exception):
            raise self.place_answer
        return self.place_answer


async def _offered_projects(places, **context) -> list:
    llm = ScriptedLLM([text("ok")])
    agent = smart_rig(llm, user_id="usr-1", coordinator=coordinator_denying({}), project_management=places)
    ctx = {"origin_platform": "slack", "origin_channel_id": "C1", "metadata": {"channel_type": "channel"}}
    ctx.update(context)
    await agent.execute(smart_message("plan my herb bed", user_id="usr-1", account_id="acc-1",
                                      session_id="usr-1:C1", **ctx))
    return delegate_intents(delegate_tool(llm.requests[0].tools))


@pytest.mark.parametrize("kind", [ProjectPlaceKind.UNBOUND, ProjectPlaceKind.PRIMARY, ProjectPlaceKind.PROJECT])
async def test_the_projects_intent_is_offered_in_a_place_where_projects_are_managed(kind):
    places = _Places(ProjectPlace(kind, "slack", "C1", "channel", slug="herb-bed" if kind is ProjectPlaceKind.PROJECT
                                  else None))
    assert Intent.MANAGE_PROJECT in await _offered_projects(places)
    assert places.asked == [("usr-1", "slack", "C1", "channel")]


@pytest.mark.parametrize("place, context", [
    (None, {}),                                                                       # no place here
    (RuntimeError("down"), {}),                                                       # the place could not be read
    (ProjectPlace(ProjectPlaceKind.UNBOUND, "slack", "C1", "channel"), {"origin_platform": "telegram"}),
    (ProjectPlace(ProjectPlaceKind.UNBOUND, "slack", "C1", "channel"), {"interactive_delivery": False}),
    (ProjectPlace(ProjectPlaceKind.UNBOUND, "slack", "C1", "channel"),
     {"_call_chain": ["lelik_agent", "alek_agent"]}),                                 # reached through delegation
])
async def test_the_projects_intent_is_not_offered_elsewhere(place, context):
    offered = await _offered_projects(_Places(place), **context)
    assert Intent.MANAGE_PROJECT not in offered and Intent.SEARCH_MEMORY in offered


async def test_without_a_projects_service_the_intent_is_never_offered():
    llm = ScriptedLLM([text("ok")])
    agent = smart_rig(llm, user_id="usr-1", coordinator=coordinator_denying({}))
    await agent.execute(smart_message("plan my herb bed", user_id="usr-1", account_id="acc-1", session_id="usr-1:C1",
                                      origin_platform="slack", origin_channel_id="C1"))
    assert Intent.MANAGE_PROJECT not in delegate_intents(delegate_tool(llm.requests[0].tools))


async def _offered_on_a_project_turn(places, **context) -> list:
    from tests.support.tool_e2e import FixedProjectPrompts
    llm = ScriptedLLM([text("ok")])
    agent = smart_rig(llm, user_id="usr-1", coordinator=coordinator_denying({}), project_management=places,
                      project_prompts=FixedProjectPrompts(("usr-1", "herb-bed")))
    ctx = {"origin_platform": "slack", "origin_channel_id": "C1", "metadata": {"channel_type": "channel"},
           "history_session_id": "project:usr-1:herb-bed", "history_window": "full"}
    ctx.update(context)
    await agent.execute(smart_message("add a module for the herbs", user_id="usr-1", account_id="acc-1",
                                      session_id="usr-1:C1", **ctx))
    return delegate_intents(delegate_tool(llm.requests[0].tools))


async def test_the_owners_turn_in_his_project_channel_offers_the_projects_intent_without_reading_the_place():
    places = _Places(None)                       # the place is never read: the project turn is the place
    assert Intent.MANAGE_PROJECT in await _offered_on_a_project_turn(places)
    assert places.asked == []


async def _project_run_delegating_to_projects(context: dict):
    """A project turn whose Smart calls `manage_project`; the real projects specialist is registered in the real
    coordinator over its own scripted model and the place answer of an owner's project channel."""
    from src.agents.projects_agent import ProjectsAgent
    from src.domain.agent import AgentConfig
    from src.infrastructure.agent_manifest import PROJECTS
    from tests.support.scripted_llm import execution_context, tools
    from tests.support.tool_e2e import FixedProjectPrompts, StubPromptBuilder

    places = _Places(ProjectPlace(ProjectPlaceKind.PROJECT, "slack", "C1", "channel", slug="herb-bed"))
    coordinator = coordinator_denying({})
    specialist_llm = ScriptedLLM([])
    specialist = ProjectsAgent(
        config=AgentConfig(agent_id=f"{PROJECTS.agent_id}_usr-1", agent_type=PROJECTS.agent_type, timeout_ms=120_000),
        execution_context=execution_context(specialist_llm, PROJECTS.agent_type), service=places,
        prompt_builder=StubPromptBuilder("PROJECTS SPECIALIST PROMPT"))
    specialist.coordinator = coordinator
    coordinator.register_agent(specialist)
    llm = ScriptedLLM([tools(("delegate_to_specialist", {"intent": Intent.MANAGE_PROJECT,
                                                          "query": "Add a watering module to the herb bed."})),
                       text("ok")])
    agent = smart_rig(llm, user_id="usr-1", coordinator=coordinator, project_management=places,
                      project_prompts=FixedProjectPrompts(("usr-1", "herb-bed")))
    ctx = {"origin_platform": "slack", "origin_channel_id": "C1", "metadata": {"channel_type": "channel"},
           "history_session_id": "project:usr-1:herb-bed", "history_window": "full", **context}
    response = await agent.execute(smart_message("add a module for the herbs", user_id="usr-1", account_id="acc-1",
                                                 session_id="usr-1:C1", **ctx))
    return response, llm, specialist_llm, places


@pytest.mark.parametrize("context", [
    {"_call_chain": ["lelik_agent", "alek_agent"]},          # reached through delegation
    {"interactive_delivery": False},                         # a system run: not the owner's own chat turn
    {"origin_platform": "telegram"},                         # not Slack, where the proposal's button lives
])
async def test_a_project_run_that_is_not_the_owners_slack_turn_offers_the_projects_intent_and_its_call_is_refused(
        context):
    """One prefix per project generation (PROJECT_CHANNELS_RFC §5.3): the intent is offered on every run of the project,
    exactly as on the owner's own turn, and the specialist refuses every run the old offering gate excluded, before it
    reads the place or calls its model, so nothing is proposed, stored or delivered."""
    from src.domain.project_management_texts import ANSWER_UNAVAILABLE_TURN
    from tests.support.scripted_llm import tool_results

    owners_turn = await _offered_on_a_project_turn(_Places(None))
    response, llm, specialist_llm, places = await _project_run_delegating_to_projects(context)

    offered = delegate_intents(delegate_tool(llm.requests[0].tools))
    assert Intent.MANAGE_PROJECT in offered and offered == owners_turn
    [(name, result)] = tool_results(llm)
    assert name == "delegate_to_specialist" and ANSWER_UNAVAILABLE_TURN in str(result)
    assert specialist_llm.requests == [] and places.asked == []
    assert response.status == AgentStatus.SUCCESS and response.delivery_items == []
    assert llm.unanswered == 0 and llm.pending() == 0


@pytest.mark.parametrize("context", [
    # The owner's request relayed from a call reaches this Smart through exactly Lelik then the gateway.
    {"interactive_delivery": False, "run_origin": "voice:ask_alek", "_call_chain": ["lelik_agent", "alek_agent"],
     "origin_platform": "telegram"},
    # A run `notify` started: a reminder, the daily email review; on any platform.
    {"interactive_delivery": False, "run_origin": "background:execute_reminder"},
    {"interactive_delivery": False, "run_origin": "background:daily_email_review", "origin_platform": "telegram"},
])
async def test_a_call_and_a_background_run_offer_the_projects_intent_without_reading_the_place(context):
    """PROJECT_INBOX_RFC §4.4: voice and background are decided first, before the Slack check and the place."""
    places = _Places(None)
    assert Intent.MANAGE_PROJECT in await _offered_projects(places, **context)
    assert places.asked == []


@pytest.mark.parametrize("context", [
    {"interactive_delivery": False, "run_origin": "voice:ask_alek"},                    # a voice origin, no call
    {"interactive_delivery": False, "run_origin": "voice:ask_alek",
     "_call_chain": ["lelik_agent", "alek_agent", "notes_agent"]},                      # a deeper hop of a call
    {"interactive_delivery": False, "run_origin": "background:execute_reminder",
     "_call_chain": ["notes_agent"]},                                                    # a Smart reached by delegation
])
async def test_a_call_or_a_background_run_reached_another_way_does_not_offer_the_projects_intent(context):
    offered = await _offered_projects(_Places(None), **context)
    assert Intent.MANAGE_PROJECT not in offered and Intent.SEARCH_MEMORY in offered


async def test_the_owners_primary_chat_on_telegram_offers_the_projects_intent_and_no_other_telegram_place_does():
    """A3: any primary chat sends; the specialist serves it without proposals."""
    primary = _Places(ProjectPlace(ProjectPlaceKind.PRIMARY, "telegram", "T100", "private"))
    assert Intent.MANAGE_PROJECT in await _offered_projects(primary, origin_platform="telegram",
                                                            origin_channel_id="T100")
    assert primary.asked == [("usr-1", "telegram", "T100", "channel")]
    unbound = _Places(ProjectPlace(ProjectPlaceKind.UNBOUND, "telegram", "T200", "group"))
    assert Intent.MANAGE_PROJECT not in await _offered_projects(unbound, origin_platform="telegram",
                                                                origin_channel_id="T200")


async def test_a_project_turn_offers_the_user_guide_and_every_intent_of_an_ordinary_chat():
    """A help question asked in words in a project's channel reaches HelpAgent (the guide's projects section): the
    project turn filters no intent out; it only adds the projects specialist."""
    on_project_turn = await _offered_on_a_project_turn(_Places(None))
    in_ordinary_chat = await _offered_projects(_Places(None))
    assert Intent.USER_GUIDE in on_project_turn
    assert [i for i in on_project_turn if i != Intent.MANAGE_PROJECT] == in_ordinary_chat
