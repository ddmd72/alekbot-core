"""The board of open projects in Smart's prompt (PROJECT_INBOX_RFC §4.9, slice S4, A7).

A real Smart over a scripted model and a real `PromptBuilder` over the snapshot `smart` prompt seeded into a Firestore
fake, so what is asserted is the system prompt the model received: where the `open_projects` block sits against
`PROMPT_CACHE_BOUNDARY`, and in which runs it is there at all. The projects service is a fake answering a fixed place
and rendering its board with the real domain renderer (`render_open_projects`) over in-memory projects; the service's
own read of the store is tested in `tests/unit/services/test_project_management_service.py`.

The owner's rule: the main chat's cached static part is never touched, so the board sits after the boundary, next to
the reminders. It is present in the owner's primary chat (any platform) and on his request from a call; absent in a
workroom, a channel bound to nothing, another project's channel, a background run and a call reached any other way.
"""
from datetime import datetime, timezone
from typing import Any, List, Optional, Tuple

import pytest

from src.composition.prompt_assembly_setup import build_prompt_assembly_service
from src.config.environment import EnvironmentConfig
from src.domain.project import Project, ProjectExecutionSetting
from src.domain.project_management_texts import render_open_projects
from src.domain.project_proposal import ProjectPlace, ProjectPlaceKind
from src.domain.user import PerformanceTier
from src.domain.voice_errand import ASK_ALEK_RUN_ORIGIN
from src.infrastructure.agent_manifest import VOICE_CALL_CHAIN, Intent
from src.ports.llm_port import PROMPT_CACHE_BOUNDARY
from src.services.prompt_builder import PromptBuilder
from tests.support.denied_profile import coordinator_denying
from tests.support.firestore_eval import EvalDb
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import ScriptedLLM, text
from tests.support.tool_e2e import FixedProjectPrompts, smart_message, smart_rig
from tests.unit.agents.core.turn_key_world import KEY

USER, ACCOUNT = "usr-1", "acc-1"
T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
SETTING = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)
MAIN_CHAT = {"origin_platform": "slack", "origin_channel_id": "D1", "metadata": {"channel_type": "im"}}
CALL = {"interactive_delivery": False, "run_origin": ASK_ALEK_RUN_ORIGIN, "_call_chain": list(VOICE_CALL_CHAIN),
        "origin_platform": "telegram"}


def _project(slug: str, **names: Any) -> Project:
    return Project(user_id=USER, slug=slug, template="goal", created_at=T0, execution=SETTING,
                   provenance_key="pk", **names)


SHED = _project("garden-shed", title="Garden shed", description="A dry shed for the garden tools by spring.")
COMMUNITY = _project("community-garden")


class _Projects:
    """`ProjectManagementService` as Smart reads it: `place` answers a fixed place (or raises), `open_projects_board`
    renders the open projects it holds with the real renderer (or raises). Both record that they were read."""

    def __init__(self, place: Any, projects: Optional[List[Project]] = None, board_error: bool = False) -> None:
        self.place_answer = place
        self.projects = list(projects if projects is not None else [SHED, COMMUNITY])
        self.board_error = board_error
        self.places_read = 0
        self.boards_read = 0

    async def place(self, user_id, platform, channel_id, channel_type):
        self.places_read += 1
        if isinstance(self.place_answer, Exception):
            raise self.place_answer
        return self.place_answer

    async def open_projects_board(self, user_id):
        self.boards_read += 1
        if self.board_error:
            raise RuntimeError("store down")
        return render_open_projects(self.projects)


def _primary(platform: str = "slack") -> ProjectPlace:
    return ProjectPlace(ProjectPlaceKind.PRIMARY, platform, "D1", "im")


@pytest.fixture
async def builder() -> PromptBuilder:
    """The real prompt builder over the snapshot `smart` prompt; one per test, so the static template is cached across
    the test's runs as it is in production."""
    db, env = EvalDb(), EnvironmentConfig()
    await seed_agent_prompt(db, env, "smart")
    return PromptBuilder(None, assembly_service=build_prompt_assembly_service(db, env)[0])  # type: ignore[arg-type]


async def _system(builder: Any, projects: _Projects, denied: Tuple[str, ...] = (), **context: Any) -> str:
    """The system prompt of the one request a real Smart sends for a turn with `context` (the main chat by default);
    `denied`: the intents turned off on the owner's profile."""
    llm = ScriptedLLM([text("ok")])
    agent = smart_rig(llm, user_id=USER, prompt_builder=builder, coordinator=coordinator_denying({USER: denied}),
                      project_management=projects, turn_key_source=lambda: KEY)
    ctx = {**MAIN_CHAT, **context}
    await agent.execute(smart_message("the shed roof leaks again", user_id=USER, account_id=ACCOUNT,
                                      session_id=f"{USER}:D1", **ctx))
    assert llm.unanswered == 0 and llm.pending() == 0
    assert len(llm.requests) == 1
    return llm.requests[0].system_instruction or ""


async def test_the_primary_chat_carries_the_board_after_the_boundary_next_to_the_reminders(builder):
    """The static part before the boundary is byte for byte the same with and without open projects; the block follows
    `active_reminders` and precedes the turn's key; removing it gives the prompt of a turn with no open project."""
    notes = {"agent_notes": [{"note_id": "1764547200000", "text": "check the shed roof"}]}
    with_board = await _system(builder, _Projects(_primary()), **notes)
    without = await _system(builder, _Projects(_primary(), projects=[]), **notes)
    board = render_open_projects([SHED, COMMUNITY])
    assert board is not None
    static_with, _, dynamic_with = with_board.partition(PROMPT_CACHE_BOUNDARY)
    static_without, _, _ = without.partition(PROMPT_CACHE_BOUNDARY)
    assert static_with == static_without and "open_projects" not in static_with
    assert dynamic_with.index("active_reminders {") < dynamic_with.index(board) < dynamic_with.index(KEY)
    assert with_board.replace(board + "\n\n", "", 1) == without
    assert "    - Garden shed (garden-shed): A dry shed for the garden tools by spring." in board
    assert "    - community-garden: no description yet" in board


async def test_the_same_board_gives_the_same_prompt_and_a_rename_changes_only_the_part_after_the_boundary(builder):
    projects = _Projects(_primary())
    first = await _system(builder, projects)
    assert await _system(builder, projects) == first
    projects.projects = [SHED.model_copy(update={"title": "Tool shed"}), COMMUNITY]
    renamed = await _system(builder, projects)
    assert renamed != first and "    - Tool shed (garden-shed): " in renamed
    assert renamed.partition(PROMPT_CACHE_BOUNDARY)[0] == first.partition(PROMPT_CACHE_BOUNDARY)[0]


async def test_a_closed_project_is_left_out_and_with_none_open_there_is_no_block(builder):
    closed = SHED.model_copy(update={"archived": {"outcome": "reached", "archived_at": T0}})
    assert "garden-shed" not in await _system(builder, _Projects(_primary(), projects=[closed, COMMUNITY]))
    assert "open_projects" not in await _system(builder, _Projects(_primary(), projects=[closed]))


async def test_the_primary_chat_on_telegram_carries_the_board(builder):
    """A3: any primary chat sends, so any primary chat sees the board."""
    projects = _Projects(_primary("telegram"))
    system = await _system(builder, projects, origin_platform="telegram")
    assert "open_projects {" in system.partition(PROMPT_CACHE_BOUNDARY)[2]
    assert projects.boards_read == 1


async def test_a_call_request_carries_the_board_after_the_boundary_without_reading_the_place(builder):
    """The owner routes things to projects from calls: the Smart a call reaches (exactly Lelik, then the gateway) reads
    the board like his primary chat; a call is decided without a place."""
    projects = _Projects(None)
    system = await _system(builder, projects, **CALL)
    static, _, dynamic = system.partition(PROMPT_CACHE_BOUNDARY)
    assert "open_projects" not in static and render_open_projects([SHED, COMMUNITY]) in dynamic
    assert projects.places_read == 0 and projects.boards_read == 1


@pytest.mark.parametrize("place, context", [
    (ProjectPlace(ProjectPlaceKind.UNBOUND, "slack", "C9", "channel"), {}),               # others may read it
    (ProjectPlace(ProjectPlaceKind.PROJECT, "slack", "C9", "channel", slug="community-garden"), {}),
    (None, {}),                                                                            # no place here
    (RuntimeError("down"), {}),                                                            # the place not read
    (None, {"interactive_delivery": False, "run_origin": "background:execute_reminder"}),  # a `notify` run
    (None, {"interactive_delivery": False, "run_origin": "background:daily_email_review"}),
    (None, {**CALL, "_call_chain": [*VOICE_CALL_CHAIN, "notes_agent"]}),                   # a call reached deeper
    (_primary(), {"_call_chain": ["notes_agent"]}),                                        # Smart reached by delegation
])
async def test_the_board_is_absent_and_never_read_outside_the_primary_chat_and_a_call(builder, place, context):
    projects = _Projects(place)
    system = await _system(builder, projects, **context)
    assert "open_projects" not in system
    assert projects.boards_read == 0


async def test_a_workroom_turn_reads_no_board_and_passes_none_to_the_prompt():
    """A project turn's system prompt is its generation's cached prefix (PROJECT_CHANNELS_RFC §5.3): no board there."""
    from tests.support.tool_e2e import StubPromptBuilder
    llm = ScriptedLLM([text("ok")])
    stub = StubPromptBuilder()
    projects = _Projects(_primary())
    agent = smart_rig(llm, user_id=USER, prompt_builder=stub, coordinator=coordinator_denying({}),
                      project_management=projects, project_prompts=FixedProjectPrompts((USER, "garden-shed")))
    await agent.execute(smart_message("the shed roof leaks again", user_id=USER, account_id=ACCOUNT,
                                      session_id=f"{USER}:C1", origin_platform="slack", origin_channel_id="C1",
                                      metadata={"channel_type": "channel"},
                                      history_session_id=f"project:{USER}:garden-shed", history_window="full"))
    assert llm.unanswered == 0 and llm.pending() == 0
    assert projects.places_read == 0 and projects.boards_read == 0
    assert stub.calls and all("open_projects" not in call for call in stub.calls)


async def test_a_failed_board_read_leaves_the_block_out_and_the_turn_answers(builder):
    projects = _Projects(_primary(), board_error=True)
    system = await _system(builder, projects)
    assert "open_projects" not in system and projects.boards_read == 1


@pytest.mark.parametrize("context", [{}, CALL])
async def test_the_board_is_absent_and_never_read_when_the_projects_intent_is_turned_off(builder, context):
    """The board exists to be acted on through the projects specialist: with `manage_project` turned off on the owner's
    profile, neither the primary chat nor a call carries it, and the projects are not read."""
    projects = _Projects(_primary())
    system = await _system(builder, projects, denied=(Intent.MANAGE_PROJECT,), **context)
    assert "open_projects" not in system
    assert projects.boards_read == 0


@pytest.mark.parametrize("place, context", [
    (ProjectPlace(ProjectPlaceKind.UNBOUND, "slack", "C9", "channel"), {}),               # a channel others may read
    (None, {"interactive_delivery": False, "run_origin": "background:execute_reminder"}),  # a `notify` run
])
async def test_where_the_projects_specialist_is_offered_but_others_may_read_or_no_owner_is_there_no_board(
        builder, place, context):
    """Being offered the projects specialist is not enough: in a channel bound to nothing on Slack and in a run
    `notify` started, `manage_project` is in the delegate tool, yet the prompt carries no board and nothing is read."""
    from tests.support.denied_profile import delegate_intents, delegate_tool
    llm = ScriptedLLM([text("ok")])
    projects = _Projects(place)
    agent = smart_rig(llm, user_id=USER, prompt_builder=builder, coordinator=coordinator_denying({}),
                      project_management=projects, turn_key_source=lambda: KEY)
    await agent.execute(smart_message("the shed roof leaks again", user_id=USER, account_id=ACCOUNT,
                                      session_id=f"{USER}:C9", **{**MAIN_CHAT, **context}))
    assert llm.unanswered == 0 and llm.pending() == 0
    request = llm.requests[0]
    assert Intent.MANAGE_PROJECT in delegate_intents(delegate_tool(request.tools))
    assert "open_projects" not in (request.system_instruction or "")
    assert projects.boards_read == 0
