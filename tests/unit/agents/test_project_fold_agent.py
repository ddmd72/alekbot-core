"""ProjectFoldAgent (PROJECT_CHANNELS_RFC §5.4, §5.5): the fold request is the last owner turn's request up to its final
message, keyed with the frame's generation key; one retry on an invalid answer; the output scrubbed of that key; no
inline prompt; refusals the fold task branches on.

The world is real below the model: `FirestoreProjectStore` on the evaluating Firestore fake, `ProjectSessionService`,
`ProjectPromptService` and the history reader Smart reads through. The owner turn is a real Smart over a scripted
model; the fold is a real `ProjectFoldAgent` over another. Both resolve their provider through one fake context
builder that hands out the scripted model as the project's pinned execution."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.agents.agent_runtime import AgentRuntime
from src.agents.project_fold_agent import create_project_fold_agent, fold_message
from src.composition.project_history_reader import ProjectHistoryReader
from src.domain.agent import AgentStatus
from src.domain.llm import PROMPT_CACHE_BOUNDARY, USER_TURN_SYSTEM_ANCHOR, CacheLifetime, LLMRequest, UsageMetadata
from src.domain.project import (
    HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, PendingFold, ProjectExecutionSetting, SessionCut,
    project_session_id,
)
from src.domain.project_thread_note import render_thread_note
from src.domain.project_fold_request import (
    FOLD_BAD_INPUT, FOLD_INVALID_OUTPUT, FOLD_NO_FRAME, FOLD_NO_PROJECT, FOLD_PROMPT_UNAVAILABLE, FOLD_STALE_FRAME,
    FOLD_TURNS_MISSING, FoldCallResult,
)
from src.domain.project_spend import ProjectSpendKind
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY, REQUEST_FRAME_METADATA_KEY
from src.domain.system_fingerprint import scrub, wrap_system
from src.domain.user import PerformanceTier
from src.infrastructure.agent_config import PROJECT_FOLD
from src.ports.llm_port import AgentExecutionContext, ProviderCapabilities
from src.services.project_prompt_service import ProjectPromptService
from src.services.project_session_service import ProjectSessionService
from tests.support.firestore_eval import EvalDb
from tests.support.prod_graph import prod_graph  # noqa: F401 — fixture
from tests.support.scripted_llm import ScriptedLLM, text, tools
from tests.support.tool_e2e import EmptySessions, StubPromptBuilder, smart_message, smart_rig
from tests.unit.agents.core.turn_key_world import KEY, KEY2, ProjectPromptBuilder
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SLUG = "demo-project"
TZ = "Europe/Berlin"
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
SNAPSHOT = "## Next step\nTopic alpha"
TOKEN_TEXT = "output_format {\n    purpose: \"Fold the session.\"\n}"
FOLD = {"sections": {"Next step": "Topic beta\nthen topic gamma"}, "items": [], "log": [], "keep": [], "off_topic": []}


class FoldPromptBuilder(StubPromptBuilder):
    """The assembly of the fold's blueprint: the token's section before the cache boundary; `token=False` assembles
    without it (the token missing from Firestore), `fail` raises. Records invalidations."""

    def __init__(self, token: bool = True, fail: bool = False) -> None:
        super().__init__()
        self.token, self.fail = token, fail
        self.invalidated: List[str] = []

    async def build_for_agent(self, **kwargs: Any) -> str:  # type: ignore[override]
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("store down")
        return ("SYSTEM\n" + (TOKEN_TEXT if self.token else "") + "\n" + PROMPT_CACHE_BOUNDARY + "\nDYNAMIC")

    def invalidate_agent_prompt(self, agent_type, account_id=None, user_id=None) -> None:
        self.invalidated.append(agent_type)


class Resolver:
    """Smart's resolver as the project path uses it: `context_builder.resolve_for_task` hands out `llm` under the
    given provider and model, with the lifetime asked for; the complexity resolver is never consulted."""

    def __init__(self, llm, provider: str = "claude", model: str = "model-perf",
                 capabilities: Optional[ProviderCapabilities] = None) -> None:
        self.seen: List[Dict[str, Any]] = []

        def resolve_for_task(agent_type, config, settings, cache_lifetime=CacheLifetime.STANDARD, apply_model_pin=True):
            self.seen.append({"agent_type": agent_type, "settings": settings, "cache_lifetime": cache_lifetime})
            return AgentExecutionContext(
                agent_type=agent_type, provider=llm, model_name=model, tier=PerformanceTier.PERFORMANCE,
                capabilities=capabilities or ProviderCapabilities(), resilience_port=InMemoryProviderResilience(),
                provider_name=provider, cache_lifetime=cache_lifetime)

        self.context_builder = SimpleNamespace(resolve_for_task=resolve_for_task)

    def resolve(self, *a, **kw):
        return None

    def next_provider_override(self, *a, **kw):
        return None


def envelope(fold: Any, summary: str = "Session folded.") -> Any:
    """The fold answer in Smart's response format, Claude-with-tools shape (`deliver_response` with one string)."""
    inner = fold if isinstance(fold, str) else json.dumps(fold, ensure_ascii=False)
    return tools(("deliver_response", {"response": json.dumps(
        {"full_response": inner, "response_summary": summary, "rich_content": None, "link_list": []})}))


class SmartSchema:
    @staticmethod
    def plain() -> Any:
        from src.agents.core.smart_response_agent import SmartResponseAgent
        return SmartResponseAgent._RESPONSE_SCHEMA


class World:
    def __init__(self) -> None:
        self.store = FirestoreProjectStore(EvalDb(), "eval_projects", draw_key=lambda: KEY2)
        self.sessions = ProjectSessionService(self.store, draw_key=lambda: KEY)
        self.workspace = InMemoryWorkspaceStore()
        self.prompts = ProjectPromptService(self.store, self.workspace, nonce_key=b"k" * 32)
        self.reader = ProjectHistoryReader(EmptySessions(), self.sessions)   # type: ignore[arg-type]
        self.turn_requests: List[LLMRequest] = []

    async def create(self) -> None:
        await self.sessions.create_project("u1", SLUG, "demo-template", SETTING, state_snapshot=SNAPSHOT)

    async def seed(self) -> None:
        """Earlier turns of the session: an owner turn, a member's message and a reminder's run."""
        started = await self.sessions.mark_owner_turn_start("u1", SLUG)
        await self.sessions.append_owner_turn("u1", SLUG, turn_id="t1", started_at=started, text="Topic alpha",
                                              tool_activity="", answer="Noted.", prompt_tokens=None)
        await self.sessions.append_member_turn("u1", SLUG, turn_id="t2", author_user_id="u2",
                                               author_display_name="Member", text="the venue changed",
                                               prompt_text="Member: the venue changed")
        await self.sessions.append_background_turn("u1", SLUG, turn_id="t3", text="Reminder run", tool_activity="",
                                                   answer="Checked topic alpha.", prompt_tokens=None)

    async def owner_turn(self, text_in: str = "Plan topic beta",
                         capabilities: Optional[ProviderCapabilities] = None) -> LLMRequest:
        """One owner turn through a real Smart, stored as the chat handler stores it: the turn, then its frame."""
        llm = ScriptedLLM([tools(("deliver_response", {"response": json.dumps(
            {"full_response": "Planned.", "response_summary": "Planned.", "rich_content": None, "link_list": []})}))])
        agent = smart_rig(llm, prompt_builder=ProjectPromptBuilder([]), session_store=self.reader,
                          resolver=Resolver(llm, capabilities=capabilities), user_timezone=TZ,
                          project_prompts=self.prompts)
        started = await self.sessions.mark_owner_turn_start("u1", SLUG)
        response = await agent.execute(smart_message(text_in, **{
            HISTORY_SESSION_ID_KEY: project_session_id("u1", SLUG), HISTORY_WINDOW_KEY: HISTORY_WINDOW_FULL,
            PROJECT_EXECUTION_KEY: SETTING.model_dump(mode="json")}))
        assert response.status == AgentStatus.SUCCESS
        turn = await self.sessions.append_owner_turn(
            "u1", SLUG, turn_id=f"owner-{len(self.turn_requests)}", started_at=started, text=text_in,
            tool_activity=response.metadata.get("tool_activity", ""), answer=response.result.text, prompt_tokens=None)
        frame = response.metadata[REQUEST_FRAME_METADATA_KEY]
        assert turn is not None
        assert await self.sessions.save_request_frame("u1", SLUG, frame.model_copy(update={"owner_seq": turn.seq}))
        self.turn_requests.append(llm.requests[0])
        return llm.requests[0]

    def fold_agent(self, llm, *, builder: Optional[FoldPromptBuilder] = None, resolver: Optional[Resolver] = None):
        builder = builder if builder is not None else FoldPromptBuilder()
        agent = create_project_fold_agent(
            user_id="u1", execution_context=Resolver(llm).context_builder.resolve_for_task(
                "smart", None, SimpleNamespace(tier=None, provider_override=None)),
            prompt_builder=builder, resolver=resolver if resolver is not None else Resolver(llm),  # type: ignore[arg-type]
            user_config=None, sessions=self.sessions, user_timezone=TZ)  # type: ignore[arg-type]
        return agent, builder

    async def seqs(self) -> List[int]:
        session = await self.sessions.load_session("u1", SLUG)
        assert session is not None
        return [t.seq for t in session.turns]


@pytest.fixture
async def world():
    w = World()
    await w.create()
    await w.seed()
    return w


def final_text(request: LLMRequest) -> str:
    return "".join(p.text or "" for p in request.messages[-1].parts)


async def run_fold(world: World, llm, **kw):
    agent, builder = world.fold_agent(llm, builder=kw.pop("builder", None), resolver=kw.pop("resolver", None))
    seqs = kw.pop("seqs", None) or await world.seqs()
    response = await agent.process(fold_message("u1", "a1", SLUG, seqs, **kw))
    return response, builder


class TestTheRequestIsTheOwnerTurnsPrefix:
    async def test_the_fold_request_equals_the_last_owner_turns_request_up_to_its_final_message(self, world):
        owner = await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        [fold] = llm.requests
        same = ("model_name", "system_instruction", "tools", "response_schema", "thinking", "turn_key")
        assert {f: getattr(fold, f) for f in same} == {f: getattr(owner, f) for f in same}
        assert owner.thinking == "high" and owner.turn_key == KEY and owner.tools
        prefix = len(owner.messages) - 1
        assert prefix >= 3                                       # the seeded turns, merged as Smart merges them
        assert fold.messages[:prefix] == owner.messages[:prefix]
        assert fold.max_tokens == PROJECT_FOLD.max_tokens != owner.max_tokens
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_with_the_tool_result_selection_on_the_fold_still_matches_the_turn_it_follows(self, world, monkeypatch):
        """The selection adds a field to the response schema and, where the schema does not reach the model, a keyed
        note to the turn's last user message: the frame is the request as sent, so the prefix still matches."""
        monkeypatch.setenv("PROJECT_TOOL_RESULT_SELECTION", "on")
        hidden = ProviderCapabilities(schema_reaches_model_with_tools=False)
        await world.owner_turn("Plan topic beta", capabilities=hidden)
        owner = await world.owner_turn("Plan topic gamma", capabilities=hidden)
        assert owner.response_schema != SmartSchema.plain() and "tool_result" in json.dumps(owner.response_schema)
        # no reminders and no skill: the only keyed note on the turn's message is the selection's
        assert any(f'key="{KEY}"' in (p.text or "") for p in owner.messages[-1].parts)
        llm = ScriptedLLM([envelope(FOLD)])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        fold = llm.requests[0]
        assert (fold.system_instruction, fold.tools, fold.response_schema) == (
            owner.system_instruction, owner.tools, owner.response_schema)
        prefix = len(owner.messages) - 1
        assert fold.messages[:prefix] == owner.messages[:prefix]
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_a_second_owner_turn_moves_the_frame_and_the_fold_still_matches_it(self, world):
        await world.owner_turn("Plan topic beta")
        second = await world.owner_turn("Plan topic gamma")
        llm = ScriptedLLM([envelope(FOLD)])
        await run_fold(world, llm)
        prefix = len(second.messages) - 1
        assert llm.requests[0].messages[:prefix] == second.messages[:prefix]
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_a_generations_note_opens_the_fold_request_as_it_opens_the_turn_and_is_no_numbered_turn(self, world):
        """The note on where the conversation stopped opens every request of its generation, the fold's included (the
        cached prefix); it is no turn, so the turns block numbers the three seeded turns and the owner's alone."""
        thread = "The owner planned topic alpha; the bot noted it. Topic beta is next."
        record = world.store._db.collection("eval_projects").docs[f"u1:{SLUG}"]
        record["session"] = {**record["session"], "thread": thread}
        owner = await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        [fold] = llm.requests
        prefix = len(owner.messages) - 1
        assert fold.messages[:prefix] == owner.messages[:prefix]
        assert fold.messages[0].parts[0].text == owner.messages[0].parts[0].text == render_thread_note(thread)
        turns_block = final_text(fold).split("turns {\n", 1)[1].split("\n}", 1)[0]
        assert [line.strip().split(" · ")[0] for line in turns_block.split("\n")] == ["1", "2", "3", "4"]
        assert thread not in turns_block
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_the_turns_block_numbers_the_turns_in_the_order_the_history_shows_them(self, world):
        """A background turn stored while an owner turn ran has the lower seq, but the owner turn (its history mark
        below that seq) comes first in the history; the turns block follows the history, so `keep` and `off_topic`
        name the turn the model read at that place."""
        await world.owner_turn("Plan topic beta")
        started = await world.sessions.mark_owner_turn_start("u1", SLUG)
        await world.sessions.append_background_turn("u1", SLUG, turn_id="t5", text="Reminder run two",
                                                    tool_activity="", answer="Checked.", prompt_tokens=None)
        late = await world.sessions.append_owner_turn(
            "u1", SLUG, turn_id="t6", started_at=started, text="Plan topic gamma", tool_activity="",
            answer="Planned.", prompt_tokens=None, history_mark=5)
        assert late is not None and late.seq == 6 and await world.seqs() == [1, 2, 3, 4, 5, 6]
        llm = ScriptedLLM([envelope(FOLD)])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        [fold] = llm.requests
        turns_block = final_text(fold).split("turns {\n", 1)[1].split("\n}", 1)[0]
        assert [line.strip().split(" · ")[0] for line in turns_block.split("\n")] == ["1", "2", "3", "4", "6", "5"]
        said = ["".join(p.text or "" for p in m.parts) for m in fold.messages[:-1]]
        gamma = next(i for i, t in enumerate(said) if "Plan topic gamma" in t)
        two = next(i for i, t in enumerate(said) if "Reminder run two" in t)
        assert gamma < two
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_the_provider_is_resolved_like_smarts_project_turn(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        resolver = Resolver(llm)
        await run_fold(world, llm, resolver=resolver)
        [seen] = resolver.seen
        assert seen["agent_type"] == "smart" and seen["cache_lifetime"] == CacheLifetime.LONG
        assert (seen["settings"].tier, seen["settings"].provider_override) == (PerformanceTier.PERFORMANCE, "claude")

    async def test_the_final_message_is_the_anchor_then_the_keyed_token_and_the_turns_block(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        await run_fold(world, llm, blocks={"session": "trigger: idle"})
        body = final_text(llm.requests[0])
        assert body.startswith(USER_TURN_SYSTEM_ANCHOR + "\n\n")
        keyed = body[len(USER_TURN_SYSTEM_ANCHOR) + 2:]
        opening, closing = wrap_system("BODY", KEY).split("BODY")
        assert keyed.startswith(opening) and keyed.endswith(closing) and keyed.count(opening) == 1
        assert keyed.index(TOKEN_TEXT) < keyed.index("session {")      # the token first, then the blocks
        assert "session {\n    trigger: idle\n}" in keyed and "turns {\n    1 · " in keyed
        assert keyed.index("session {") < keyed.index("turns {")
        assert "state {" not in keyed                   # live state not read

    async def test_the_token_is_assembled_without_user_data(self, world):
        await world.owner_turn()
        _, builder = await run_fold(world, ScriptedLLM([envelope(FOLD)]))
        [call] = builder.calls
        assert call["agent_type"] == "project_fold" and call["user_id"] is None
        assert not (call["include_biographical"] or call["include_directives"] or call["include_location"])


class TestTheFramesKey:
    async def test_the_final_message_is_keyed_with_the_frames_key_after_a_rotation(self, world):
        await world.owner_turn()
        seqs = await world.seqs()
        stored = await world.store.save_pending_fold("u1", SLUG, PendingFold(
            fold_id="f1", generation=0, active_from_seq=seqs[-1] + 1, kept_seqs=seqs, output={},
            stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
        assert stored is not None
        assert await world.store.commit_cut("u1", SLUG, SessionCut(
            fold_id="f1", expected_generation=0, active_from_seq=seqs[-1] + 1, kept_seqs=seqs,
            state_snapshot="## Next step\nTopic beta"))
        project = await world.sessions.get_project("u1", SLUG)
        assert project is not None and project.current_key == KEY2      # the cut rotated the key
        llm = ScriptedLLM([envelope(FOLD)])
        response, _ = await run_fold(world, llm, seqs=seqs)
        assert response.status == AgentStatus.SUCCESS
        request = llm.requests[0]
        assert request.turn_key == KEY
        assert f'key="{KEY}"' in final_text(request) and KEY2 not in final_text(request)

    async def test_after_a_rotation_the_output_is_scrubbed_of_both_keys(self, world):
        await world.owner_turn()
        seqs = await world.seqs()
        await world.store.save_pending_fold("u1", SLUG, PendingFold(
            fold_id="f1", generation=0, active_from_seq=seqs[-1] + 1, kept_seqs=seqs, output={},
            stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
        assert await world.store.commit_cut("u1", SLUG, SessionCut(
            fold_id="f1", expected_generation=0, active_from_seq=seqs[-1] + 1, kept_seqs=seqs, state_snapshot="x"))
        leaky = {**FOLD, "sections": {"Next step": "Topic beta cedar-kayak-tulip and lamp-orbit-fern"},
                 "log": ["2026-11-02 Cedar Kayak Tulip"]}
        response, _ = await run_fold(world, ScriptedLLM([envelope(leaky)]), seqs=seqs)
        result = response.result
        assert response.status == AgentStatus.SUCCESS
        for key in (KEY, KEY2):
            assert scrub(json.dumps(result.output), key)[1] == 0 and scrub(repr(result.fold), key)[1] == 0

    async def test_a_frame_without_its_key_is_stale(self, world):
        await world.owner_turn()
        frame = await world.sessions.get_request_frame("u1", SLUG)
        assert frame is not None
        await world.store.save_request_frame("u1", SLUG, frame.model_copy(
            update={"owner_seq": frame.owner_seq + 1, "generation_key": "", "generation": None}))
        llm = ScriptedLLM([])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and FOLD_STALE_FRAME in response.error
        assert llm.requests == []


class TestTheStateBlock:
    async def test_a_live_state_equal_to_the_snapshot_adds_no_block(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        await run_fold(world, llm, live_state=SNAPSHOT)
        assert "state {" not in final_text(llm.requests[0])

    async def test_a_live_state_that_differs_rides_the_final_message_as_data(self, world):
        owner = await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        await run_fold(world, llm, live_state="## Next step\nTopic delta")
        body = final_text(llm.requests[0])
        assert "state {" in body and "Topic delta" in body and "workspace:projects/demo-project/state.md" in body
        assert llm.requests[0].system_instruction == owner.system_instruction   # the prefix is unchanged


class TestTheAnswer:
    async def test_the_fold_object_is_parsed_with_its_line_breaks(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([envelope(FOLD)])
        response, _ = await run_fold(world, llm)
        result = response.result
        assert isinstance(result, FoldCallResult)
        assert result.fold.sections == {"Next step": "Topic beta\nthen topic gamma"}
        assert result.output == FOLD and result.calls == 1 and result.frame_generation == 0
        assert result.frame_owner_seq == (await world.seqs())[-1]

    async def test_a_tool_call_then_an_answer_is_one_retry_with_the_same_request(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([tools(("workspace", {"op": "view", "path": "projects/demo-project/state.md"})),
                           envelope(FOLD)])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS and response.result.calls == 2
        first, second = llm.requests
        assert first.model_dump() == second.model_dump()
        assert llm.unanswered == 0 and llm.pending() == 0

    async def test_bad_json_twice_fails_and_writes_nothing(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([envelope("{not json"), envelope({"sections": {}})])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}:")
        assert len(llm.requests) == 2 and llm.pending() == 0
        assert await world.store.get_pending_fold("u1", SLUG) is None

    async def test_a_plain_json_text_answer_is_accepted(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([text(json.dumps({"full_response": json.dumps(FOLD), "response_summary": "Folded.",
                                            "rich_content": None, "link_list": []}))])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS and response.result.fold.sections == FOLD["sections"]

    async def test_an_empty_answer_is_invalid(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([text(""), text("")])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and FOLD_INVALID_OUTPUT in response.error

    async def test_a_json_array_is_not_a_fold_object(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([envelope("[1, 2]"), envelope("[3]")])
        response, _ = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and FOLD_INVALID_OUTPUT in response.error

    async def test_the_output_is_scrubbed_of_the_frames_key(self, world):
        await world.owner_turn()
        leaky = {**FOLD, "sections": {"Next step": "Topic beta lamp-orbit-fern"}, "log": ["2026-11-02 Lamp Orbit Fern"]}
        llm = ScriptedLLM([envelope(leaky)])
        response, _ = await run_fold(world, llm)
        result = response.result
        assert scrub(json.dumps(result.output), KEY)[1] == 0
        assert scrub(repr(result.fold), KEY)[1] == 0
        assert result.fold.sections["Next step"].startswith("Topic beta")

    async def test_the_usage_of_both_calls_is_summed(self, world):
        await world.owner_turn()
        bad = envelope("{")
        bad.usage_metadata = UsageMetadata(prompt_tokens=10, completion_tokens=2, total_tokens=12, cache_read_tokens=90)
        good = envelope(FOLD)
        good.usage_metadata = UsageMetadata(prompt_tokens=11, completion_tokens=30, total_tokens=41,
                                            cache_read_tokens=90)
        response, _ = await run_fold(world, ScriptedLLM([bad, good]))
        usage = response.result.usage
        assert (usage.prompt_tokens, usage.completion_tokens, usage.total_tokens, usage.cache_read_tokens) == (
            21, 32, 53, 180)
        assert response.metadata == {"tokens": 53, "calls": 2}

    async def test_the_fold_is_recorded_as_its_projects_fold_spend(self, world):
        await world.owner_turn()
        answer = envelope(FOLD)
        answer.usage_metadata = UsageMetadata(prompt_tokens=10, completion_tokens=30, total_tokens=40)
        agent, _ = world.fold_agent(ScriptedLLM([answer]))
        agent.bind_runtime(AgentRuntime(project_spend=world.store))
        response = await agent.process(fold_message("u1", "a1", SLUG, await world.seqs()))
        assert response.status == AgentStatus.SUCCESS
        [spend] = (await world.store.get_spend("u1", SLUG)).values()
        assert set(spend.by_kind) == {ProjectSpendKind.FOLD}   # the scripted model has no price row: the amount is 0.0


class TestRefusals:
    async def test_a_missing_token_fails_with_no_call_and_no_inline_text(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([])
        response, builder = await run_fold(world, llm, builder=FoldPromptBuilder(token=False))
        assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_PROMPT_UNAVAILABLE}:")
        assert llm.requests == [] and builder.invalidated == ["project_fold"]

    async def test_a_failed_assembly_fails_with_no_call(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([])
        response, _ = await run_fold(world, llm, builder=FoldPromptBuilder(fail=True))
        assert response.status == AgentStatus.FAILED and FOLD_PROMPT_UNAVAILABLE in response.error
        assert llm.requests == []

    async def test_a_missing_frame_fails_with_no_call(self, world):
        llm = ScriptedLLM([])
        response, builder = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_NO_FRAME}:")
        assert llm.requests == [] and builder.calls == []

    async def test_a_frame_the_project_setting_no_longer_resolves_to_is_stale(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([])
        response, _ = await run_fold(world, llm, resolver=Resolver(llm, model="model-other"))
        assert response.status == AgentStatus.FAILED and FOLD_STALE_FRAME in response.error
        assert llm.requests == []

    async def test_a_folded_turn_gone_from_the_session_fails(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([])
        response, _ = await run_fold(world, llm, seqs=[1, 99])
        assert response.status == AgentStatus.FAILED and FOLD_TURNS_MISSING in response.error
        assert llm.requests == []

    @pytest.mark.parametrize("payload", [
        {"seqs": []}, {"seqs": ["1"]}, {"blocks": {"turns": "x"}}, {"blocks": {"state": "x"}},
        {"blocks": ["x"]}, {"blocks": {"session": 3}}, {"live_state": 5},
    ])
    async def test_malformed_input_fails_before_any_read(self, world, payload):
        await world.owner_turn()
        llm = ScriptedLLM([])
        agent, _ = world.fold_agent(llm)
        message = fold_message("u1", "a1", SLUG, [1])
        message.payload.update(payload)
        response = await agent.process(message)
        assert response.status == AgentStatus.FAILED and FOLD_BAD_INPUT in response.error

    async def test_an_unknown_block_name_fails(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([])
        response, _ = await run_fold(world, llm, blocks={"surprise": "x"})
        assert response.status == AgentStatus.FAILED and llm.requests == []

    async def test_a_frame_without_its_project_fails(self, world):
        await world.owner_turn()
        frame = await world.sessions.get_request_frame("u1", SLUG)

        class Gone(ProjectSessionService):
            async def load_session(self, user_id, slug):
                return None

        world.sessions = Gone(world.store, draw_key=lambda: KEY)   # the frame stays, the record reads as gone
        assert frame is not None
        response, _ = await run_fold(world, ScriptedLLM([]), seqs=[1])
        assert response.status == AgentStatus.FAILED and FOLD_NO_PROJECT in response.error

    async def test_it_is_never_routed(self, world):
        agent, _ = world.fold_agent(ScriptedLLM([]))
        assert await agent.can_handle(fold_message("u1", "a1", SLUG, [1]))
        message = fold_message("u1", "a1", SLUG, [1])
        message.payload["slug"] = ""
        assert not await agent.can_handle(message)


class TestProductionWiring:
    """`UserAgentFactory.build_project_fold_agent`, the way the project_fold task gets the agent, in the production
    graph (`prod_graph`)."""

    pytestmark = pytest.mark.slow

    async def test_the_factory_builds_a_bound_unrouted_agent_over_the_project_sessions(self, prod_graph):
        from tests.support.prod_graph import USER_ID

        app = prod_graph.app
        agent = await app.agent_factory.build_project_fold_agent(USER_ID, app.projects.sessions)
        assert agent.agent_id == f"project_fold_agent_{USER_ID}" and agent.agent_type == "project_fold"
        assert agent._sessions is app.projects.sessions
        assert agent._quota_service is not None and agent.coordinator is app.coordinator
        assert app.coordinator.get_agent(agent.agent_id) is None             # never routed
        assert agent.config.timeout_ms == PROJECT_FOLD.timeout_ms
        assert agent is not await app.agent_factory.build_project_fold_agent(USER_ID, app.projects.sessions)

    async def test_an_unknown_user_gets_no_agent(self, prod_graph):
        with pytest.raises(ValueError):
            await prod_graph.app.agent_factory.build_project_fold_agent("nobody", prod_graph.app.projects.sessions)
