"""Smart's awaiting-answers list in a project run: the `awaiting_answers` tool and the turn-local part "What you asked and are waiting on".

The part rides every project run (owner turn, reminder, delivery), also with nothing open; it is a turn-local part after
the owner's words, the turn note and the inbox, before the running jobs, and outside the generation's prefix (the system
prompt and the tool list do not change with the list). The main chat has neither the tool nor the part.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from src.domain.agent import AgentStatus
from src.domain.long_turn import LongTurnRecord
from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, project_session_id
from src.domain.project_awaiting_answers_texts import (
    AWAITING_ANSWERS_EXPLAINED, AWAITING_ANSWERS_NONE_OPEN, AWAITING_ANSWERS_TITLE, AWAITING_ANSWERS_UNREADABLE,
    RECORD_FIRST_SENTENCE,
)
from src.domain.project_inbox import PROJECT_INBOX_KEY, items_to_context
from src.domain.system_fingerprint import wrap_system
from src.domain.turn_clock import RUNNING_JOBS_HEADER
from src.services.project_awaiting_answers_service import ProjectAwaitingAnswersService
from src.services.project_prompt_service import ProjectPromptService
from tests.support.fake_project_awaiting_answers import FakeProjectAwaitingAnswers
from tests.support.project_inbox_items import inbox_item
from tests.support.scripted_llm import ScriptedLLM, tool_results, tools
from tests.support.tool_e2e import smart_message, smart_rig
from tests.unit.agents.core.test_smart_project_cache_prefix import (  # noqa: F401  (the `world` fixture)
    ACCOUNT, CHANNEL, FELT, KEY, OWN, PARTS, SLUG, USER, ZONE, ProjectPromptBuilder, _first_request, _owner_message,
    _system_message, _texts, world,
)
from tests.unit.services.test_project_awaiting_answers_service import ASK, FakeNotes

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
RAIN = {"asked": "async-call", "question": "the research worker's comparison of roofing felt types",
        "why": "pick the felt to order once it is back"}


async def _service(entries: int = 0):
    svc = ProjectAwaitingAnswersService(store=FakeProjectAwaitingAnswers(), notes=FakeNotes(), clock=lambda: NOW)  # type: ignore[arg-type]
    for args in (ASK, RAIN)[:entries]:
        await svc.record(USER, SLUG, args, ZONE)
    return svc


def _project_context() -> dict:
    return {HISTORY_SESSION_ID_KEY: project_session_id(USER, SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL}


async def _turn(world, svc, *, extra=None, llm=None, message=None, **rig):
    llm = llm or ScriptedLLM([tools(("deliver_response", {"response": "Roof first."}))])
    agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder(PARTS[0]), session_store=world.reader,
                      user_timezone=ZONE, **rig)
    agent._project_prompts, agent._project_awaiting_answers = world.prompts, svc
    message = message or smart_message(OWN[0], user_id=USER, account_id=ACCOUNT, session_id=CHANNEL,
                                       **_project_context(), **(extra or {}))
    response = await agent.execute(message)
    assert response.status == AgentStatus.SUCCESS and llm.pending() == 0
    return llm.requests[0], llm


def _part(request) -> str:
    (text,) = [t for t in _texts(request.messages[-1]) if AWAITING_ANSWERS_TITLE in t]
    return text


async def test_two_open_entries_ride_the_part_with_the_sentence_the_explanation_and_both_lines(world):
    request, _ = await _turn(world, await _service(2))
    last = request.messages[-1]
    text = _part(request)
    assert last.parts[_texts(last).index(text)].turn_local is True
    assert text.startswith(wrap_system(f"{AWAITING_ANSWERS_TITLE}\n{RECORD_FIRST_SENTENCE}\n{AWAITING_ANSWERS_EXPLAINED}", KEY) + "\n")
    assert "- A1 · asked owner · since 2026-12-07" in text and "- A2 · asked async-call · since 2026-12-07" in text
    assert KEY not in text.split("\n", 1)[1]                      # the lines stay outside the key


async def test_no_entry_still_gives_the_part_with_title_none_open_and_the_sentence_only(world):
    request, _ = await _turn(world, await _service(0))
    text = _part(request)
    assert text == wrap_system(f"{AWAITING_ANSWERS_TITLE}: {AWAITING_ANSWERS_NONE_OPEN}\n{RECORD_FIRST_SENTENCE}", KEY)


async def test_the_part_follows_the_turn_note_and_the_inbox_and_precedes_the_running_jobs(world):
    registry = AsyncMock()
    registry.list_running.return_value = [LongTurnRecord(
        turn_id="slack:Ev1", user_id=USER, session_id=CHANNEL, title="price the roofing felt",
        started_at=0.0, heartbeat_at=0.0)]
    extra = {PROJECT_INBOX_KEY: items_to_context([inbox_item(FELT)])}
    request, _ = await _turn(world, await _service(2), extra=extra, long_turn_registry=registry)
    texts = _texts(request.messages[-1])
    positions = {name: next(i for i, t in enumerate(texts) if marker in t) for name, marker in (
        ("note", "\n".join(PARTS[0])), ("inbox", FELT), ("asks", AWAITING_ANSWERS_TITLE), ("jobs", RUNNING_JOBS_HEADER))}
    assert positions["note"] < positions["inbox"] < positions["asks"] < positions["jobs"]


async def test_the_prefix_does_not_change_with_the_list(world):
    empty, _ = await _turn(world, await _service(0))
    full, _ = await _turn(world, await _service(2))
    assert empty.system_instruction == full.system_instruction and empty.tools == full.tools
    assert "awaiting_answers" in [t["name"] for t in full.tools]


async def test_a_reminder_run_with_no_owner_declares_the_tool_and_shows_the_part(world):
    llm = ScriptedLLM([tools(("deliver_response", {"response": "Roof first."}))])
    agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                      user_timezone=ZONE, project_prompts=world.prompts, turn_key_source=lambda: KEY)
    agent._project_awaiting_answers = await _service(1)
    response = await agent.execute(_system_message())
    assert response.status == AgentStatus.SUCCESS
    request = llm.requests[0]
    assert "awaiting_answers" in [t["name"] for t in request.tools]
    assert any(AWAITING_ANSWERS_TITLE in t for t in _texts(request.messages[-1]))


async def test_an_owner_run_and_a_background_run_declare_the_same_tool_list(world):
    svc = await _service(0)

    async def names(message):
        llm = ScriptedLLM([tools(("deliver_response", {"response": "Roof first."}))])
        agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                          user_timezone=ZONE, project_prompts=world.prompts, turn_key_source=lambda: KEY)
        agent._project_awaiting_answers = svc
        await agent.execute(message)
        return [t["name"] for t in llm.requests[0].tools]
    assert await names(_owner_message(OWN[1])) == await names(_system_message())


async def test_a_main_chat_turn_declares_no_awaiting_answers_and_no_part(world):
    llm = ScriptedLLM([tools(("deliver_response", {"response": "Roof first."}))])
    agent = smart_rig(llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]), session_store=world.reader,
                      user_timezone=ZONE)
    agent._project_awaiting_answers = await _service(1)
    await agent.execute(_owner_message(OWN[1], project=False))
    request = llm.requests[0]
    assert "awaiting_answers" not in [t["name"] for t in request.tools]
    assert not any(AWAITING_ANSWERS_TITLE in t for m in request.messages for t in _texts(m))


async def test_a_failing_read_says_the_list_could_not_be_read_and_does_not_invite_recording(world):
    svc = await _service(1)
    svc.list_open = AsyncMock(side_effect=RuntimeError("down"))  # type: ignore[method-assign]
    request, _ = await _turn(world, svc)
    assert _part(request) == wrap_system(f"{AWAITING_ANSWERS_TITLE}: {AWAITING_ANSWERS_UNREADABLE}", KEY)
    assert RECORD_FIRST_SENTENCE not in _part(request) and AWAITING_ANSWERS_NONE_OPEN not in _part(request)


async def _turn_on_a_prefix_without_the_tool(world, svc):
    """A generation whose stored prefix predates the tool: its first request (no service) stored the prefix, and the
    next one (an account read failed, so the stored prefix of the same base key is sent) keeps it."""
    from src.services.project_prefix_service import ProjectPrefixService

    class _Degraded(ProjectPrefixService):
        async def prefix_for(self, user_id, slug, candidate, *, degraded=False):
            return await super().prefix_for(user_id, slug, candidate, degraded=True)

    world.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=b"k" * 32,
                                         prefixes=ProjectPrefixService(world.store))
    old, _ = await _turn(world, None)
    assert "awaiting_answers" not in [t["name"] for t in old.tools]
    world.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=b"k" * 32,
                                         prefixes=_Degraded(world.store))
    return await _turn(world, svc)


async def test_a_prefix_without_the_tool_renders_the_list_without_the_instruction_to_record(world):
    request, _ = await _turn_on_a_prefix_without_the_tool(world, await _service(2))
    text = _part(request)
    assert "awaiting_answers" not in [t["name"] for t in request.tools]
    assert RECORD_FIRST_SENTENCE not in text and "recorded it with awaiting_answers" not in text
    assert "- A1 · asked owner" in text and "- A2 · asked async-call" in text


async def test_a_prefix_without_the_tool_and_an_empty_list_shows_only_title_and_none_open(world):
    request, _ = await _turn_on_a_prefix_without_the_tool(world, await _service(0))
    assert _part(request) == wrap_system(f"{AWAITING_ANSWERS_TITLE}: {AWAITING_ANSWERS_NONE_OPEN}", KEY)


async def test_a_prefix_with_the_tool_keeps_the_instruction(world):
    from src.services.project_prefix_service import ProjectPrefixService
    world.prompts = ProjectPromptService(world.store, world.workspace, nonce_key=b"k" * 32,
                                         prefixes=ProjectPrefixService(world.store))
    request, _ = await _turn(world, await _service(0))
    assert "awaiting_answers" in [t["name"] for t in request.tools] and RECORD_FIRST_SENTENCE in _part(request)


async def test_a_record_call_reaches_the_store_with_the_owners_zone_and_day(world):
    svc = await _service(0)
    llm = ScriptedLLM([tools(("awaiting_answers", {**ASK, "check_on": "2026-12-10"})),
                       tools(("deliver_response", {"response": "Which felt: bitumen or rubber?"}))])
    await _turn(world, svc, llm=llm)
    (entry,) = await svc.list_open(USER, SLUG)
    assert entry.entry_id == "A1" and entry.since.isoformat() == "2026-12-07" and entry.reminder_note_id
    assert dict(tool_results(llm))["awaiting_answers"].startswith("Tool note: recorded as A1")
