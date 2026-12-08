"""A rejected fold answer is asked for again from the cache (decisions/project_fold_cached_retry.md): the agent judges
every answer with the parse and the fold task's `check`; when the FIRST call read at least 80% of its input from cache
(not re-served by the fallback, usage reported) and the agent's budget still holds one call, the same request is sent
again with the rejected fold text and a keyed correction appended, both request-local, up to two times. Otherwise the
call fails `fold_invalid_output` naming why. The world is `test_project_fold_agent`'s."""
import json
from types import SimpleNamespace
from typing import Any, List, Optional

from src.agents.project_fold_agent import create_project_fold_agent, fold_message
from src.domain.agent import AgentStatus
from src.domain.llm import LLMRequest, UsageMetadata
from src.domain.project_checks import FoldCheck, FoldViolation
from src.domain.project_fold_request import FOLD_INVALID_OUTPUT, FoldCallResult
from src.domain.system_fingerprint import wrap_system
from src.infrastructure.agent_config import PROJECT_FOLD
from tests.support.scripted_llm import ScriptedLLM, text, tools
from tests.unit.agents.core.turn_key_world import KEY
from tests.unit.agents.test_project_fold_agent import (  # noqa: F401 — `world` is a fixture
    FOLD, SLUG, TZ, FoldPromptBuilder, Resolver, World, envelope, world,
)

HIT = UsageMetadata(prompt_tokens=1000, cache_read_tokens=9000, completion_tokens=2000, total_tokens=12000)
MISS = UsageMetadata(prompt_tokens=3000, cache_read_tokens=7000, completion_tokens=2000, total_tokens=12000)
MISSING = FoldViolation(FoldCheck.HEADING_MISSING, "Next step: the heading is missing")
OPENING, CLOSING = wrap_system("BODY", KEY).split("BODY")


def answered(answer: Any, usage: Optional[UsageMetadata] = HIT, fallback: Optional[str] = None) -> Any:
    answer.usage_metadata = usage
    answer.served_by_fallback = fallback
    return answer


class Clock:
    """The agent's monotonic clock; the timed model advances it by `per_call` seconds on every request."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class TimedLLM(ScriptedLLM):
    def __init__(self, script, clock: Clock, per_call: float) -> None:
        super().__init__(script)
        self.clock, self.per_call = clock, per_call

    async def generate_content(self, request: LLMRequest):
        self.clock.now += self.per_call
        return await super().generate_content(request)


class Checks:
    """The fold task's check as the agent sees it: the violations of each answer in turn (then none)."""

    def __init__(self, *results: List[FoldViolation]) -> None:
        self.results = list(results)
        self.seen: List[Any] = []

    def __call__(self, fold) -> List[FoldViolation]:
        self.seen.append(fold)
        return self.results.pop(0) if self.results else []


async def run_fold(world: World, llm, *, check=None, clock=None):
    resolver = Resolver(llm)
    ctx = resolver.context_builder.resolve_for_task("smart", None, SimpleNamespace(tier=None, provider_override=None))
    kw = {} if clock is None else {"monotonic": clock}
    agent = create_project_fold_agent(user_id="u1", execution_context=ctx, prompt_builder=FoldPromptBuilder(),
                                      resolver=resolver, user_config=None, sessions=world.sessions,  # type: ignore[arg-type]
                                      user_timezone=TZ, check=check, **kw)
    return await agent.process(fold_message("u1", "a1", SLUG, await world.seqs()))


def said(message) -> str:
    return "".join(p.text or "" for p in message.parts)


SAME = ("model_name", "system_instruction", "tools", "response_schema", "thinking", "turn_key", "project_layout",
        "max_tokens", "timeout")


class TestACacheHitIsAskedAgain:
    async def test_an_invalid_first_answer_read_from_cache_is_corrected_by_a_retry(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([answered(envelope("{not json")), answered(envelope(FOLD))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        result = response.result
        assert isinstance(result, FoldCallResult) and result.calls == 2 and result.output == FOLD
        usage = result.usage
        assert (usage.prompt_tokens, usage.cache_read_tokens, usage.completion_tokens, usage.total_tokens) == (
            2000, 18000, 4000, 24000)
        assert response.metadata == {"tokens": 24000, "calls": 2}
        assert len(llm.requests) == 2 and llm.unanswered == 0 and llm.pending() == 0

    async def test_the_retry_is_the_first_request_plus_the_rejected_answer_and_the_keyed_correction(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([answered(envelope("{not json")), answered(envelope(FOLD))])
        await run_fold(world, llm)
        first, retry = llm.requests
        assert {f: getattr(retry, f) for f in SAME} == {f: getattr(first, f) for f in SAME}
        assert retry.project_layout and retry.turn_key == KEY
        assert retry.messages[:len(first.messages)] == first.messages      # byte-identical, the same nonce
        answer, correction = retry.messages[len(first.messages):]
        assert (answer.role, said(answer), answer.request_local) == ("model", "{not json", True)
        assert correction.role == "user" and correction.request_local
        body = said(correction)
        assert body.startswith(OPENING) and body.endswith(CLOSING) and body.count(OPENING) == 1
        assert "not JSON" in body and "nothing was written" in body and "[System" not in body

    async def test_a_check_finding_is_asked_again_like_a_parse_error(self, world):
        await world.owner_turn()
        check = Checks([MISSING])
        llm = ScriptedLLM([answered(envelope(FOLD)), answered(envelope(FOLD))])
        response = await run_fold(world, llm, check=check)
        assert response.status == AgentStatus.SUCCESS and response.result.calls == 2
        assert len(check.seen) == 2
        first, retry = llm.requests
        answer, correction = retry.messages[len(first.messages):]
        assert json.loads(said(answer), strict=False) == FOLD and answer.request_local
        assert "heading_missing: Next step: the heading is missing" in said(correction)

    async def test_a_tool_call_leaves_no_model_message_and_the_correction_names_the_tool(self, world):
        await world.owner_turn()
        call = tools(("workspace", {"op": "view", "path": f"projects/{SLUG}/state.md"}))
        llm = ScriptedLLM([answered(call), answered(envelope(FOLD))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        first, retry = llm.requests
        [correction] = retry.messages[len(first.messages):]
        assert correction.role == "user" and correction.request_local
        assert "working tool" in said(correction) and "tools called: workspace" in said(correction)

    async def test_an_empty_answer_is_asked_again_with_no_model_message(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([answered(text("")), answered(envelope(FOLD))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.SUCCESS
        first, retry = llm.requests
        [correction] = retry.messages[len(first.messages):]
        body = said(correction)
        # No fold text in full_response: the correction says where code looked, with no data block.
        assert "Code found no fold text in your latest reply" in body and "full_response" in body
        assert "<external_content " not in body and "empty" not in body

    async def test_two_failed_retries_fail_with_three_requests_each_a_pair_longer(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([answered(envelope("{not json")), answered(envelope("[1]")),
                           answered(envelope('{"sections": {}}'))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}:")
        assert "retries exhausted (3 calls)" in response.error and "90%" in response.error
        assert "shape_error" in response.error
        first, second, third = llm.requests
        assert len(second.messages) == len(first.messages) + 2 and third.messages[:len(second.messages)] == (
            second.messages)
        assert [said(m) for m in third.messages[len(second.messages):]][0] == "[1]"
        assert all(m.request_local for m in third.messages[len(first.messages) - 1:])
        assert PROJECT_FOLD.max_parse_retries == 2 and llm.unanswered == 0


class TestNoRetry:
    async def test_a_cache_miss_is_not_asked_again(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([answered(envelope("{not json"), MISS), answered(envelope(FOLD))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}:")
        assert "no retry (cache_miss)" in response.error and "70%" in response.error
        assert "claude/model-perf" in response.error and "not_json" in response.error
        assert len(llm.requests) == 1

    async def test_an_answer_served_by_the_fallback_is_not_asked_again(self, world):
        await world.owner_turn()
        llm = ScriptedLLM([answered(envelope("{not json"), fallback="openai"), answered(envelope(FOLD))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and "no retry (rotation)" in response.error
        assert "fallback openai" in response.error and len(llm.requests) == 1

    async def test_a_call_with_no_usage_is_not_asked_again(self, world):
        await world.owner_turn()
        for usage in (None, UsageMetadata(completion_tokens=10, total_tokens=10)):
            llm = ScriptedLLM([answered(envelope("{not json"), usage), answered(envelope(FOLD))])
            response = await run_fold(world, llm)
            assert response.status == AgentStatus.FAILED and response.error.startswith(f"{FOLD_INVALID_OUTPUT}:")
            assert "no retry (no_usage)" in response.error
            assert "no measured share" in response.error and len(llm.requests) == 1
            assert await world.store.get_pending_fold("u1", SLUG) is None

    async def test_a_tool_call_with_no_usage_fails_after_one_request(self, world):
        await world.owner_turn()
        call = tools(("workspace", {"op": "view", "path": f"projects/{SLUG}/state.md"}))
        llm = ScriptedLLM([answered(call, None), answered(envelope(FOLD))])
        response = await run_fold(world, llm)
        assert response.status == AgentStatus.FAILED and FOLD_INVALID_OUTPUT in response.error
        assert "no retry (no_usage)" in response.error and len(llm.requests) == 1

    async def test_no_retry_once_the_budget_no_longer_holds_a_call(self, world):
        await world.owner_turn()
        budget = PROJECT_FOLD.timeout_ms / 1000
        clock = Clock()
        late = budget - PROJECT_FOLD.call_timeout_s + 1      # the first call ate the margin of one more call
        llm = TimedLLM([answered(envelope("{not json")), answered(envelope(FOLD))], clock, per_call=late)
        response = await run_fold(world, llm, clock=clock)
        assert response.status == AgentStatus.FAILED and "no retry (no_time)" in response.error
        assert len(llm.requests) == 1

    async def test_a_second_retry_needs_the_time_too(self, world):
        await world.owner_turn()
        clock = Clock()
        step = (PROJECT_FOLD.timeout_ms / 1000 - PROJECT_FOLD.call_timeout_s) / 2 + 1   # one retry fits, not two
        llm = TimedLLM([answered(envelope("{not json")), answered(envelope("[1]")), answered(envelope(FOLD))],
                       clock, per_call=step)
        response = await run_fold(world, llm, clock=clock)
        assert response.status == AgentStatus.FAILED and "no retry (no_time)" in response.error
        assert "not_an_object" in response.error and len(llm.requests) == 2

    async def test_with_time_left_the_same_timing_retries(self, world):
        await world.owner_turn()
        clock = Clock()
        llm = TimedLLM([answered(envelope("{not json")), answered(envelope(FOLD))], clock, per_call=60)
        response = await run_fold(world, llm, clock=clock)
        assert response.status == AgentStatus.SUCCESS and len(llm.requests) == 2
