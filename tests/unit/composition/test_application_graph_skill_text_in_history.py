"""How often a conversation's later requests hold the text of a skill the model loaded (AGENT_SKILLS_RFC §7,
PROJECT_CHANNELS_RFC §5.2) or a web specialist's report, over the graph `main()` builds: the real chat handler, Smart, stores, project commands and
fold task; only the model's answers are scripted, at the LLM adapters' call.

The harness is the reason for the file: what a later request holds is decided by Smart (the turn's tool activity), the
handler (the answer's text) and the history reader together, so no one of them can be asked alone."""
import json
from collections import deque
from typing import Any, AsyncIterator, List, Sequence

import pytest

from src.domain.llm import LLMRequest, LLMResponse
from src.domain.messaging import MessageContext
from src.domain.skill import skill_stub
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.prod_graph import ACCOUNT_ID, USER_ID, ProdGraph, build
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import text, tools
from tests.support.seam_world import ChatChannel
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SLUG, ROOM = "garden-shed", "C0SHED"
SKILL = "skill-creator"
ALREADY = "already in your context above"


class _Chat:
    """The owner's chats over the graph: each message is answered by scripted model turns; every request Smart sends
    is kept."""

    def __init__(self, graph: ProdGraph, monkeypatch: pytest.MonkeyPatch) -> None:
        self.app, self.db = graph.app, graph.offline.db
        self.script: deque = deque()
        self.requests: List[LLMRequest] = []
        self.sent = 0

        async def answer(adapter: Any, request: LLMRequest) -> LLMResponse:
            if not request.tools:            # the Router's triage: to Smart; the card ranker's: no answer it can read
                return text('{"metadata": {"task_complexity": "deep_reasoning"}}')
            self.requests.append(request.model_copy(deep=True))
            return self.script.popleft()
        for adapter in ("claude_adapter.ClaudeAdapter", "gemini_adapter.GeminiAdapter", "openai_adapter.OpenAIAdapter",
                        "grok_adapter.GrokAdapter"):
            monkeypatch.setattr(f"src.adapters.{adapter}.generate_content", answer)
        self.body = self.app.container.skill_service._system_skills[SKILL].body

    async def seed_prompts(self, *profiles: str) -> None:
        from src.config.settings import load_settings
        for profile in profiles:
            await seed_agent_prompt(self.db, load_settings()["ENVIRONMENT_CONFIG"], profile)

    async def open_project(self) -> None:
        from src.domain.project import ProjectExecutionSetting
        from src.domain.project_proposal import NewProject
        from src.domain.user import PerformanceTier
        await self.seed_prompts("smart", "smart_project", "smart_project_pilot", "project_fold")
        commands = self.app.slack_adapter.conversation_handler._project_commands
        await commands._notification_state.save_primary(USER_ID, "slack", "D0OWNER")
        made = await commands.create_here(USER_ID, "slack", ROOM, "channel", SLUG, NewProject(
            project_type="goal", modules=(), brief="A dry garden shed by June", title="Garden shed", description="",
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE,
                                              thinking_effort="high"), mode="goal-shaping"))
        assert made.done, made.reply

    async def say(self, message: str, *rounds: LLMResponse, beside: Sequence[Any] = ()) -> List[LLMRequest]:
        """One message of the owner, answered by `rounds` and a reply, sent in one round with the calls `beside` it;
        the requests the turn sent."""
        self.sent += 1
        self.requests.clear()
        reply = json.dumps({"full_response": f"Reply {self.sent}.", "response_summary": f"Reply {self.sent}.",
                            "rich_content": None, "link_list": []})
        self.script.extend([*rounds, tools(*beside, ("deliver_response", {"response": reply}))])
        channel = ChatChannel("slack", ROOM)
        await self.app.slack_adapter.conversation_handler.handle_message(MessageContext(
            text=message, session_id=f"{USER_ID}:{ROOM}", user_id=USER_ID, account_id=ACCOUNT_ID, language="en",
            metadata={"channel": ROOM, "event_type": "message", "platform": "slack",
                      "turn_id": f"{ROOM}:{self.sent}"}), channel)
        assert not self.script and channel.texts == [f"Reply {self.sent}."], (channel.texts, len(self.script))
        return list(self.requests)

    async def fold(self, keep: List[int]) -> LLMRequest:
        """The last queued fold, run on the worker; `keep` are the turns it keeps word for word. Its request."""
        bodies = [b for c in FakeCloudTasksClient.instances for b in c.created_bodies()
                  if b.get("task_type") == "project_fold"]
        self.script.append(tools(("deliver_response", {"response": json.dumps({
            "full_response": json.dumps({
                "sections": dict.fromkeys(("Focus", "Progress", "Next step", "Handoff"), "The roof is next."),
                "status": "active", "items": [], "log": [], "keep": keep, "off_topic": []}),
            "response_summary": "Folded.", "rich_content": None, "link_list": []})})))
        done, code = await self.app.worker_handler.handle(bodies[-1])
        assert code == 200 and not self.script and done["status"] != "failed", (code, done)
        return self.requests[-1]

    def copies(self, request: LLMRequest) -> int:
        """How often the request's message texts hold the skill's body (a tool result of the running turn is no text)."""
        return sum((p.text or "").count(self.body) for m in request.messages for p in m.parts)


@pytest.fixture
async def chat(monkeypatch) -> AsyncIterator[_Chat]:
    monkeypatch.setattr("src.composition.service_container.GcsWorkspaceAdapter", lambda bucket: InMemoryWorkspaceStore())
    graph = await build(monkeypatch)
    try:
        yield _Chat(graph, monkeypatch)
    finally:
        await graph.app.shutdown()


def _load() -> LLMResponse:
    return tools(("use_skill", {"name": SKILL}))


def _told(request: LLMRequest) -> str:
    """The tool results the request ends with."""
    return " ".join(p.tool_response["response"]["result"] for p in request.messages[-1].parts if p.tool_response)


@pytest.mark.slow
async def test_a_project_conversation_holds_a_loaded_skill_once_through_later_turns_and_folds(chat: _Chat):
    await chat.open_project()
    first, loaded = await chat.say("Write down how we check the shed after a storm", _load())
    assert chat.copies(first) == 0 and chat.body in _told(loaded)

    [second] = await chat.say("And who checks the roof?")
    _, again = await chat.say("Go on with it", _load())
    assert (chat.copies(second), chat.copies(again)) == (1, 1) and ALREADY in _told(again)

    folding = await chat.fold(keep=[1])                     # the turn that loaded it goes on into the new generation
    _, kept = await chat.say("Good morning", _load())
    assert (chat.copies(folding), chat.copies(kept)) == (1, 1) and ALREADY in _told(kept)

    await chat.fold(keep=[])                                # it leaves the session: the text is loaded again
    before, reloaded = await chat.say("Back to the storm check", _load())
    [later] = await chat.say("And the door?")
    assert chat.copies(before) == 0 and chat.body in _told(reloaded) and chat.copies(later) == 1


@pytest.mark.slow
async def test_an_ordinary_chat_holds_it_once_in_the_answers_full_text_until_the_turn_ages_out(chat: _Chat):
    await chat.seed_prompts("smart", "router")
    await chat.say("Write down how we check the shed after a storm", _load())

    seen = [(await chat.say("And who checks the roof?"))[0] for _ in range(4)]      # three exchanges are sent in full
    _, reloaded = await chat.say("Go on with it", _load())

    assert [chat.copies(r) for r in seen] == [1, 1, 1, 0]
    assert any(skill_stub(SKILL) in (p.text or "") for m in seen[-1].messages for p in m.parts)
    assert chat.body in _told(reloaded)


REPORT = "Felt laid in two layers keeps a shed roof dry."


SEARCH = ("delegate_to_specialist", {"intent": "search_web", "query": 'shed roof "felt" layers'})


def _search() -> LLMResponse:
    return tools(SEARCH)


def _web_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    """The web specialist's grounded call finds `REPORT`; every other call goes on to the script. The maps specialist,
    which runs beside each web search, has no tools here (its adapter would open a connection)."""
    from src.adapters.claude_adapter import ClaudeAdapter
    from src.adapters.gemini_adapter import GeminiAdapter
    from src.adapters.grok_adapter import GrokAdapter
    from src.adapters.openai_adapter import OpenAIAdapter
    for adapter in (ClaudeAdapter, GeminiAdapter, OpenAIAdapter, GrokAdapter):
        async def answer(self: Any, request: LLMRequest, scripted: Any = adapter.generate_content) -> LLMResponse:
            return text(REPORT) if request.use_grounding else await scripted(self, request)
        monkeypatch.setattr(adapter, "generate_content", answer)

    async def no_tools(self: Any) -> List[Any]:
        return []
    monkeypatch.setattr("src.adapters.mcp.mcp_maps_adapter.MCPMapsAdapter.get_tool_declarations", no_tools)


def _reports(request: LLMRequest) -> int:
    return sum((p.text or "").count(REPORT) for m in request.messages for p in m.parts)


@pytest.mark.slow
async def test_a_project_conversation_holds_a_web_report_once_through_later_turns_and_a_fold(chat: _Chat, monkeypatch):
    _web_answers(monkeypatch)
    await chat.seed_prompts("websearch")
    await chat.open_project()
    _, answered = await chat.say("How is a shed roof kept dry?", _search())
    assert REPORT in _told(answered)

    [second] = await chat.say("And who checks the roof?")
    folding = await chat.fold(keep=[1])
    [kept] = await chat.say("Good morning")

    assert [_reports(r) for r in (second, folding, kept)] == [1, 1, 1]


@pytest.mark.slow
async def test_a_web_report_found_beside_the_reply_reaches_the_next_request_once(chat: _Chat, monkeypatch):
    """The turn ends with that round, so no request of its own ever showed the report: the stored turn is its only home."""
    _web_answers(monkeypatch)
    await chat.seed_prompts("websearch")
    await chat.open_project()
    [only] = await chat.say("How is a shed roof kept dry?", beside=[SEARCH])

    [second] = await chat.say("And who checks the roof?")

    assert (_reports(only), _reports(second)) == (0, 1)


@pytest.mark.slow
async def test_an_ordinary_chat_holds_a_web_report_once_in_the_answers_full_text(chat: _Chat, monkeypatch):
    _web_answers(monkeypatch)
    await chat.seed_prompts("smart", "router", "websearch")
    await chat.say("How is a shed roof kept dry?", _search())

    seen = [(await chat.say("And who checks the roof?"))[0] for _ in range(4)]      # three exchanges are sent in full

    assert [_reports(r) for r in seen] == [1, 1, 1, 0]
