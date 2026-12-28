"""A Learning project from the owner's request to the day run (COACHING_PLATFORM_RFC §5, §8.2; P18), over the graph
`main()` builds: the real chat handler, Smart, the projects specialist, the project commands, the coaching kernel with
Learning's half, and the `/worker` tasks, on the in-memory store. Only the model's answers are scripted, at the LLM
adapters' call.

The harness is the reason for the file: whether a new project is a course is decided by composition, the create hook,
Smart's tools and the day tick together, and no part's own test sees the others. What must stay as it was (a project of
any other type, the ordinary chat, a call) is walked twice, with the coaching types registered and with none, and the
two walks must send the models the same."""
import json
import re
from collections import deque
from datetime import datetime, time, timedelta, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple
from unittest.mock import AsyncMock

import pytest

from src.adapters.claude_adapter import ClaudeAdapter
from src.composition import coaching_setup, project_setup
from src.composition.coaching_setup import LEARNING_EXECUTION, LEARNING_MODEL
from src.composition.project_setup import PROJECT_DEFAULT_EXECUTION
from src.config.settings import load_settings
from src.domain.llm import LLMRequest, LLMResponse
from src.domain.messaging import MessageContext
from src.domain.project import Project, ProjectArchive
from src.domain.project_mode import modes_of
from src.domain.project_template import ProjectType
from src.domain.voice_mode import VoiceMode
from src.services.coaching import day_task, day_tick_task
from src.services.voice_call_setup_service import VoiceCallSetupService
from tests.support.clock_instants import pin_datetime
from tests.support.cloud_tasks_fake import FakeCloudTasksClient
from tests.support.prod_graph import ACCOUNT_ID, USER_ID, ProdGraph, build
from tests.support.prompt_seed import seed_agent_prompt
from tests.support.scripted_llm import text, tools
from tests.support.seam_world import ChatChannel
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore
from tests.unit.web.test_voice_web_call_app import MemoryStore

pytestmark = pytest.mark.slow       # builds and starts the production graph

SLUG, ROOM, CHAT = "spanish", "C0SPANISH", "C0CHAT"
# The other types that are built: each has modes (`work` and `case` are named and have no package yet).
OTHER_TYPES = [t for t in ProjectType if t is not ProjectType.LEARNING and modes_of(t.value)]
PROMPTS = ("smart", "smart_course", "smart_project", "smart_project_pilot", "router", "projects", "lelik", "lelik_xai",
           "lelik_xai_interpreter", "lelik_xai_tutor", "tutor")
PROPOSAL = {"slug": SLUG, "title": "Spanish", "description": "Everyday Spanish", "project_type": "learning",
            "mode": "learning-words", "modules": [], "brief": "Language: Spanish\nWhy: a toy wish",
            "type_reason": "A language course", "mode_reason": "A toy reason", "modules_reason": "None needed",
            "provider": "claude", "tier": "performance", "thinking_effort": "high",
            "model_reason": "What its type starts on"}
# The earliest start a client day has: any hour of the test's clock is past it.
WINDOW = {"step": "start", "records": [{"op": "set", "attribute": "availability", "key": "window", "value": "04:00",
                                        "why": "The client named the hour"}]}


def _reply(words: str) -> LLMResponse:
    return tools(("deliver_response", {"response": json.dumps(
        {"full_response": words, "response_summary": "Said.", "rich_content": None, "link_list": []})}))


def _names(request: LLMRequest) -> List[str]:
    return [t["name"] for t in request.tools or ()]


def _said(request: LLMRequest) -> str:
    """The text of the request's last message: what this turn adds."""
    return "\n".join(p.text or "" for p in request.messages[-1].parts)


class _Channel(ChatChannel):
    """The chat channel with what a proposal's notice needs: a file and a literal line, and a
    background run's answer."""

    async def send_file(self, content: Any, filename: str, title: Optional[str] = None,
                        thread_id: Optional[str] = None) -> None:
        self.texts.append(content if isinstance(content, str) else content.decode())

    async def send_literal(self, text: str, thread_id: Optional[str] = None) -> None:
        self.texts.append(text)

    async def send_long_text(self, text: str, link_list: Optional[list] = None) -> None:
        self.texts.append(text)


class _Chats:
    """The owner's channels over the graph: each message is answered by scripted model turns; every request of an agent
    with tools is kept in `requests`, and what the bot posts by itself in `posted`, by channel."""

    def __init__(self, graph: ProdGraph, monkeypatch: pytest.MonkeyPatch) -> None:
        self.app, self.db = graph.app, graph.offline.db
        self.handler = self.app.slack_adapter.conversation_handler
        self.commands = self.handler._project_commands
        self.projects = self.commands._store
        self.programmes = self.app.worker_handler._tasks["coaching_day_tick"]._store
        self.script: deque = deque()
        self.requests: List[LLMRequest] = []
        self.posted: Dict[str, _Channel] = {}
        self.sent = 0

        async def answer(adapter: Any, request: LLMRequest) -> LLMResponse:
            if "has had a voice call with a tutor" in str(request.system_instruction):     # the reader of a sent call
                return text(json.dumps({"answers": [
                    {"n": 1, "followed": "yes", "helped": "nothing", "said": "alone", "mistakes": []}]}))
            if not request.tools:            # the Router's triage: to Smart; the card ranker's: no answer it can read
                return text('{"metadata": {"task_complexity": "deep_reasoning"}}')
            self.requests.append(request.model_copy(deep=True))
            return self.script.popleft()
        for adapter in ("claude_adapter.ClaudeAdapter", "gemini_adapter.GeminiAdapter", "openai_adapter.OpenAIAdapter",
                        "grok_adapter.GrokAdapter"):
            monkeypatch.setattr(f"src.adapters.{adapter}.generate_content", answer)
        monkeypatch.setattr(self.handler, "_task_send_buttons", None)       # a proposal's command is posted as text
        monkeypatch.setattr(self.app.notification_service._channel_factory, "create", self._post_channel)

    def _post_channel(self, platform: str, channel_id: str) -> _Channel:
        return self.posted.setdefault(channel_id, _Channel(platform, channel_id))

    async def seed(self) -> None:
        for profile in PROMPTS:
            await seed_agent_prompt(self.db, load_settings()["ENVIRONMENT_CONFIG"], profile)
        await self.commands._notification_state.save_primary(USER_ID, "slack", "D0OWNER")

    async def send(self, message: str, room: str = ROOM) -> str:
        """A message or a `$` command of the owner, as the Slack adapter hands each on; what was posted back."""
        self.sent += 1
        self.requests.clear()
        channel, command = _Channel("slack", room), message.startswith("$")
        context = MessageContext(
            text=message, session_id=f"{USER_ID}:{room}", user_id=USER_ID, account_id=ACCOUNT_ID, language="en",
            metadata={"channel": room, "channel_type": "channel", "event_type": "command" if command else "message",
                      "platform": "slack", "turn_id": f"{room}:{self.sent}"})
        if command:
            await self.handler.handle_command(message[1:].lower(), context, channel)
        else:
            await self.handler.handle_message(context, channel)
        assert not self.script, f"{len(self.script)} scripted answers nobody asked for"
        return "\n".join(channel.texts)

    async def say(self, message: str, *rounds: LLMResponse, room: str = ROOM) -> List[LLMRequest]:
        """One message, answered by `rounds` and a reply; the requests the turn sent."""
        self.script.extend([*rounds, _reply("Understood.")])
        assert "Understood." in await self.send(message, room)
        return list(self.requests)

    async def propose_and_save(self, message: str, tool: str, args: Dict[str, Any]) -> str:
        """The owner asks, the projects specialist proposes with `tool`, the owner saves; the save's answer."""
        self.script.extend([tools(("delegate_to_specialist", {"intent": "manage_project", "query": message})),
                            tools((tool, args)), text("Proposed."), _reply("Here is my proposal.")])
        [command] = re.findall(r"\$project save \w+", await self.send(message))
        return await self.send(command)

    async def work(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        body, status = await self.app.worker_handler.handle(payload)
        assert status == 200, body
        return body

    async def call(self, mode: VoiceMode) -> Dict[str, Any]:
        """The session a web call of `mode` starts on, set up as `main()` sets it up."""
        store, digest = MemoryStore(), self.app.digest_key
        setup = VoiceCallSetupService(store, AsyncMock(), self.app.agent_factory.get_lelik, digest_key=digest,
                                      feed=self.app.call_feed, bound_project=self.app.call_bound_project)
        await setup.prepare("t1", USER_ID, ACCOUNT_ID, "web", mode)
        return next(record for record in store.data.values() if "instructions" in record)


@pytest.fixture
async def open_chats(monkeypatch) -> AsyncIterator[Any]:
    """Opens the chats over a production graph of their own; every graph is shut down at the end."""
    monkeypatch.setattr("src.composition.service_container.GcsWorkspaceAdapter", lambda bucket: InMemoryWorkspaceStore())
    graphs: List[ProdGraph] = []

    async def open_() -> _Chats:
        graphs.append(await build(monkeypatch))
        chats = _Chats(graphs[-1], monkeypatch)
        await chats.seed()
        return chats
    try:
        yield open_
    finally:
        for graph in graphs:
            await graph.app.shutdown()


async def _by_proposal(chats: _Chats) -> str:
    return await chats.propose_and_save("I want to learn Spanish here", "propose_new_project", PROPOSAL)


async def _by_command(chats: _Chats) -> str:
    return await chats.send(f"$project {SLUG} learning-words")


@pytest.mark.parametrize("ask", [_by_proposal, _by_command])
async def test_a_new_learning_project_is_a_course_from_its_first_message(open_chats, ask):
    chats = await open_chats()
    assert "is created, and this channel is its workroom" in await ask(chats)
    project = await chats.projects.get_project(USER_ID, SLUG)
    assert (project.template, project.bound_channel, project.execution) == ("learning", ROOM, LEARNING_EXECUTION)
    assert (await chats.programmes.read_root(USER_ID, SLUG)).package == "learning"

    [first] = await chats.say("Hello, shall we begin?")
    assert (first.model_name, first.thinking) == (LEARNING_MODEL, "high")
    assert {"coaching", "learner_record", "use_skill"} <= set(_names(first))
    assert "step at work: `start`" in _said(first) and "coach-intake" in _said(first)


async def test_the_day_run_finds_the_course_and_posts_in_its_channel_once(open_chats, monkeypatch):
    """The client names the hour in the chat, falls silent for a week, and gets that day's one message."""
    chats = await open_chats()
    await _by_command(chats)
    assert (await chats.work({"task_type": "coaching_day_tick"}))["no_window"] == 1       # nobody has said when yet
    *_, told = await chats.say("Mornings, please", tools(("coaching", WINDOW)))
    [result] = [p.tool_response["response"]["result"] for p in told.messages[-1].parts]
    assert "1 of 1 items written" in result

    start = (await chats.programmes.read_root(USER_ID, SLUG)).start_on
    for module in (day_tick_task, day_task):
        pin_datetime(monkeypatch, module, datetime.combine(start + timedelta(days=7), time(12), timezone.utc))
    first, second = [await chats.work({"task_type": "coaching_day_tick"}) for _ in range(2)]
    assert (first["enqueued"], second["enqueued"], second["claimed_before"]) == (1, 0, 1)
    [day] = [b for c in FakeCloudTasksClient.instances for b in c.created_bodies() if b["task_type"] == "coaching_day"]
    assert (day["user_id"], day["slug"]) == (USER_ID, SLUG)

    chats.requests.clear()
    chats.script.append(_reply("One small phrase for today."))
    assert await chats.work(day) == {"row": "comeback", "delivered": True}
    [request] = chats.requests
    assert request.model_name == LEARNING_MODEL and "row: comeback" in _said(request)
    assert "One small phrase for today." in "\n".join(chats.posted[ROOM].texts)


async def test_a_learning_project_from_before_the_programmes_is_not_reopened(open_chats):
    """RFC §8.2: a project from before the courses stays closed; the owner is told why, and nothing is written."""
    chats, closed = await open_chats(), datetime(2027, 1, 4, tzinfo=timezone.utc)
    old = Project(user_id=USER_ID, slug="old-spanish", template="learning", created_at=closed, provenance_key="toy-key",
                  execution=PROJECT_DEFAULT_EXECUTION, archived=ProjectArchive(outcome="closed", archived_at=closed))
    await chats.projects.create_project(old)
    answer = await chats.propose_and_save("Open the toy project here", "propose_bind",
                                          {"project": "old-spanish", "reason": "The owner asked"})
    assert "was not reopened" in answer and "create a new project" in answer
    assert await chats.projects.get_project(USER_ID, "old-spanish") == old
    assert await chats.programmes.read_root(USER_ID, "old-spanish") is None


def _no_coaching_type(monkeypatch: pytest.MonkeyPatch) -> None:
    """The next graph is built as with the registration taken back."""
    monkeypatch.setattr(coaching_setup, "COACHING_TYPES", ())
    monkeypatch.setattr(project_setup, "COACHING_TYPES", ())
    monkeypatch.setattr(project_setup, "REGISTERED_COACHING_TYPES", frozenset())


async def test_with_the_registration_taken_back_a_course_keeps_its_records_and_its_channel_answers(
        open_chats, monkeypatch):
    """RFC §8.2, the way back: older code over the records of the switch. No new course, no day run, nothing lost."""
    files = InMemoryWorkspaceStore()
    monkeypatch.setattr("src.composition.service_container.GcsWorkspaceAdapter", lambda bucket: files)
    chats = await open_chats()
    await _by_command(chats)
    await chats.say("Mornings, please", tools(("coaching", WINDOW)))
    _no_coaching_type(monkeypatch)
    back = await open_chats()
    for name, collection in chats.db.cols.items():
        back.db.collection(name).docs.update(collection.docs)

    [request] = await back.say("Are you still there?")
    # The model is the type's, asked at the run: with no type registered the stored setting means its tier's own.
    assert request.model_name == ClaudeAdapter.MODEL_TIERS[LEARNING_EXECUTION.tier] != LEARNING_MODEL
    assert (await back.projects.get_project(USER_ID, SLUG)).execution == LEARNING_EXECUTION
    assert "coaching" not in _names(request) and "step at work" not in _said(request)
    assert "is not registered" in await back.send("$project spanish-two learning-words", CHAT)
    assert await back.work({"task_type": "coaching_day_tick"}) == {"skipped": "no_coaching_type"}
    root = await chats.programmes.read_root(USER_ID, SLUG)
    assert root is not None and await back.programmes.read_root(USER_ID, SLUG) == root


def _records(chats: _Chats) -> Dict[Tuple[str, str], str]:
    """Every record the kernel stored, as stored, by its collection and id."""
    return {(name, key): repr(doc) for name, collection in chats.db.cols.items() if "coaching" in name
            for key, doc in collection.docs.items()}


async def test_a_lesson_open_when_the_registration_is_taken_back_goes_on_when_it_returns(open_chats, monkeypatch):
    """RFC §8.2, there and back: the lesson stays as it was while the channel works without it, and is closed later."""
    files = InMemoryWorkspaceStore()
    monkeypatch.setattr("src.composition.service_container.GcsWorkspaceAdapter", lambda bucket: files)
    sheet = {"call_gives": "Toy aim", "situation": "Toy scene", "settled": "Toy end",
             "look_for": [{"id": "G01", "moment": "Toy moment"}]}
    chats = await open_chats()
    await _by_command(chats)
    await chats.say(
        "Shall we start?",
        tools(("coaching", {"step": "learning:level_change", "records": [
            {"op": "set", "attribute": "bound_for", "value": "unit_plan", "why": "The next step"}]})),
        tools(("coaching", {"step": "unit_plan", "records": [
            {"op": "plan", "kind": "unit_plan", "for": "u1", "outline": [{"what": "Toy line"}],
             "in_force": True, "why": "correction: the plan of the unit"}]})),
        tools(("learner_record", {"records": [{"op": "lesson", "action": "open", "lesson_plan": {
            "why": "Toy reason", "parts": [{"name": "toy part", "text": "Toy sentence.", "turns": 5}]}, "call_sheet": sheet}]})))
    [lesson] = (await chats.programmes.open_sittings(USER_ID, SLUG)).records
    stored = _records(chats)

    with monkeypatch.context() as taken_back:
        _no_coaching_type(taken_back)
        back = await open_chats()
        for name, collection in chats.db.cols.items():
            back.db.collection(name).docs.update(collection.docs)
        await back.say("One more phrase", tools(("learner_record", {"records": [
            {"kind": "word", "op": "add", "word": "toy phrase", "meaning": "toy meaning", "use": "say"}]})))
        assert _records(back) == stored

    again = await open_chats()
    for name, collection in back.db.cols.items():
        again.db.collection(name).docs.update(collection.docs)
    first, closed = await again.say("Let us go on", tools(("learner_record", {"records": [
        {"op": "lesson", "action": "close", "line_ran": "yes", "why": "The line was run", "homework": "Ring for the toy scene",
         "call_sheet": sheet}]})))
    assert "coaching" in _names(first) and lesson.envelope.id in _said(first) and '"Toy sentence."' in _said(first)
    assert b"toy phrase" in (await files.read(USER_ID, f"projects/{SLUG}/words.md")).data
    [result] = [p.tool_response["response"]["result"] for p in closed.messages[-1].parts]
    assert "is closed" in result, result
    assert (await again.programmes.open_sittings(USER_ID, SLUG)).records == ()


def _still(words: str) -> str:
    """The text without what every run draws anew: the minute, the turn's key (three words) and a file's nonce."""
    for changing, instead in ((r"\[\d{4}-\d\d-\d\d \w{3} \d\d:\d\d [^\]]*\]", "[now]"),
                              (r"(?m)^( *)\d{4}-\d\d-\d\d \d\d:\d\d \w+ \(UTC\)$", r"\1now"), (r'nonce="\w+"', 'nonce="n"'),
                              (r'key="[a-z]+-[a-z]+-[a-z]+"', 'key="k"'), (r"(?m)^( *)[a-z]+-[a-z]+-[a-z]+$", r"\1k")):
        words = re.sub(changing, instead, words)
    return words


def _shape(request: LLMRequest) -> Tuple[Any, ...]:
    """Everything of a request the model reads or runs on."""
    return (request.model_name, request.thinking, request.tools, _still(str(request.system_instruction)),
            [(m.role, [(_still(p.text or ""), p.tool_call, p.tool_response) for p in m.parts])
             for m in request.messages])


async def _walk(chats: _Chats) -> Dict[str, Any]:
    """What the owner has beside a course: a project of each other type, created, spoken in, closed and reopened, the
    ordinary chat, and a call of each kind."""
    seen: Dict[str, Any] = {}
    for project_type in OTHER_TYPES:
        slug, room = f"toy-{project_type.value}", f"C0{project_type.value.upper()}"
        created = await chats.send(f"$project {slug} {modes_of(project_type.value)[0]}", room)
        assert "is created" in created, created
        project = await chats.projects.get_project(USER_ID, slug)
        requests = await chats.say("Where do we start?", room=room)
        assert (await chats.commands.close_project(USER_ID, slug, "closed", channel_id=room)).done
        reopened = await chats.commands.bind_here(USER_ID, "slack", room, "channel", slug, reopen=True)
        seen[project_type.value] = (created, project.execution, project.modules, [_shape(r) for r in requests],
                                    reopened, await chats.programmes.read_root(USER_ID, slug))
    seen["chat"] = [_shape(r) for r in await chats.say("What should I cook tonight?", room=CHAT)]
    for mode in VoiceMode:
        seen[f"call {mode.value}"] = {key: _still(value) if isinstance(value, str) else value
                                      for key, value in (await chats.call(mode)).items()}
    return seen


async def test_every_other_project_the_chat_and_the_calls_are_what_they_are_with_no_coaching_type(
        open_chats, monkeypatch):
    registered = await _walk(await open_chats())
    _no_coaching_type(monkeypatch)
    bare = await open_chats()
    assert await bare.work({"task_type": "coaching_day_tick"}) == {"skipped": "no_coaching_type"}      # none, indeed
    dark = await _walk(bare)
    for part, was in dark.items():
        assert registered[part] == was, part
    for project_type in OTHER_TYPES:
        _, execution, _, [request], _, root = registered[project_type.value]
        assert (execution, root) == (PROJECT_DEFAULT_EXECUTION, None)
        assert "coaching" not in [t["name"] for t in request[2]]
