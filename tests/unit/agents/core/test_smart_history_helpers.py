"""The history helpers of Smart that guard a turn's transcript: the one-line summary, the consistency check and the
orphan sanitizer, on the shapes the other tests do not reach. Real `SmartResponseAgent` over a scripted model."""
import pytest

from src.domain.llm import Message, MessagePart, ToolCall
from tests.support.scripted_llm import ScriptedLLM
from tests.support.tool_e2e import smart_rig


@pytest.fixture
def agent():
    return smart_rig(ScriptedLLM([]), user_id="usr-1")


def test_a_part_with_no_content_is_listed_without_a_kind(agent):
    history = [Message(role="user", parts=[MessagePart()])]
    assert agent._summarize_history(history) == "user()"


def test_a_single_message_history_is_valid(agent):
    agent._validate_history([Message(role="user", parts=[MessagePart(text="compare the irrigation kits")])])


def test_alternating_roles_are_valid(agent):
    agent._validate_history([
        Message(role="user", parts=[MessagePart(text="compare the irrigation kits")]),
        Message(role="model", parts=[MessagePart(text="on it")]),
    ])


def test_a_history_that_is_only_a_dangling_tool_call_sanitizes_to_nothing(agent):
    call = ToolCall(name="search_memory", args={})
    assert agent._sanitize_tool_history([Message(role="model", parts=[MessagePart(tool_call=call)])]) == []


# --- project mode: the history window and the history session (PROJECT_CHANNELS_RFC §5.3) -------------------------

from dataclasses import dataclass, field
from typing import List

from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY
from tests.support.scripted_llm import text
from tests.support.tool_e2e import FixedProjectPrompts, smart_message


@dataclass
class _Session:
    history: List[Message] = field(default_factory=list)


class _RecordingSessions:
    """Serves one history per session id and records which ids were read."""

    def __init__(self, histories) -> None:
        self.histories = histories
        self.read: List[str] = []

    async def load_session(self, session_id: str) -> _Session:
        self.read.append(session_id)
        return _Session(list(self.histories.get(session_id, [])))


def _turns(n: int) -> List[Message]:
    out: List[Message] = []
    for i in range(n):
        out.append(Message(role="user", parts=[MessagePart(text=f"Topic alpha question {i}")]))
        out.append(Message(role="model", parts=[MessagePart(text=f"short {i}", full_text=f"long answer {i}")]))
    return out


_NOW = [MessagePart(text="now")]


async def test_a_full_window_sends_the_whole_history_with_no_tier(agent, monkeypatch):
    tiered = []
    monkeypatch.setattr(agent, "_apply_history_tier", lambda h, n: tiered.append(h) or h)
    history = _turns(agent.CONTEXT_WINDOW)  # twice the window in messages
    store = _RecordingSessions({"s": history})

    sent = await agent._load_conversation_context(store, "s", _NOW, agent.CONTEXT_WINDOW,
                                                  history_window=HISTORY_WINDOW_FULL)

    assert len(sent) == len(history) + 1 and tiered == []


async def test_an_empty_full_window_is_just_the_current_message(agent):
    sent = await agent._load_conversation_context(_RecordingSessions({}), "s", _NOW, 10,
                                                  history_window=HISTORY_WINDOW_FULL)
    assert len(sent) == 1


async def test_without_a_window_the_history_is_cut_and_tiered_as_before(agent, monkeypatch):
    tiered = []
    monkeypatch.setattr(agent, "_apply_history_tier", lambda h, n: tiered.append(h) or h)
    store = _RecordingSessions({"s": _turns(agent.CONTEXT_WINDOW)})

    sent = await agent._load_conversation_context(store, "s", _NOW, agent.CONTEXT_WINDOW)

    assert len(sent) == agent.CONTEXT_WINDOW + 1 and len(tiered) == 1


async def test_a_turn_reads_the_history_session_when_the_context_names_one():
    store = _RecordingSessions({"project:u1:demo-project": _turns(2), "u1:C1": []})
    rig = smart_rig(ScriptedLLM([text("done")]), session_store=store, project_prompts=FixedProjectPrompts())

    await rig.execute(smart_message("go on", **{HISTORY_SESSION_ID_KEY: "project:u1:demo-project",
                                                HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL}))

    assert store.read == ["project:u1:demo-project"]


async def test_an_ordinary_turn_reads_its_own_session():
    store = _RecordingSessions({})
    rig = smart_rig(ScriptedLLM([text("done")]), session_store=store)

    await rig.execute(smart_message("go on"))

    assert store.read == ["u1:C1"]


class _BrokenSessions:
    def __init__(self) -> None:
        self.reads = 0

    async def load_session(self, session_id: str):
        self.reads += 1
        raise RuntimeError("history unreadable")


async def test_a_project_turn_fails_when_its_history_cannot_be_read():
    llm = ScriptedLLM([text("an answer on no history")])
    store = _BrokenSessions()
    response = await smart_rig(llm, session_store=store, project_prompts=FixedProjectPrompts()).execute(smart_message(
        "go on", **{HISTORY_SESSION_ID_KEY: "project:u1:demo-project", HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL}))

    assert response.status.value != "success" and "history unreadable" in (response.error or "")
    assert store.reads == 1 and llm.requests == [] and llm.pending() == 1  # no model call, so no answer to store
