"""The model a project type runs on in its tier's place (`AgentContextBuilder.type_model`, `project_execution_override`)
and what a run does when the provider no longer knows it (`BaseAgent._call_llm`): the project's record names a provider,
a tier and an effort, never a model, so a deploy or the environment knob moves every project of the type at once, and a
model that is gone costs a line in the log, not the project.

The agents are the real ones that share the resolution: the plan checker, the fold and the cache keep-alive. Smart's own
turn is walked over the production graph (`tests/unit/composition/test_application_graph_learning_creation.py`)."""
import logging
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

from src.agents.coaching_plan_checker_agent import check_message
from src.agents.core.smart_response_agent import SmartResponseAgent
from src.composition.coaching_setup import LEARNING_EXECUTION, LEARNING_MODEL, type_model
from src.domain.agent import AgentStatus
from src.domain.billing import ledger_scope
from src.domain.exceptions import (LLMAccountError, LLMClientError, LLMRefusalError, LLMServerError,
                                   names_unknown_model)
from src.domain.llm import LLMRequest, LLMResponse, UsageMetadata
from src.domain.project import ProjectExecutionSetting
from src.domain.project_turn_keys import PROJECT_TYPE_KEY
from src.domain.user import PerformanceTier
from src.infrastructure.task_execution_resolver import project_execution_override
from src.services.agent_context_builder import AgentContextBuilder
from tests.unit.agents import test_project_fold_agent as fold_tests
from tests.unit.agents import test_project_keepalive_agent as keepalive_tests
from tests.unit.agents.test_coaching_plan_checker_agent import CLAUDE, SLUG, CheckerRig, answer

TYPE, MODEL, TIERS = "learning", "demo-large-b", "claude-performance"
UNKNOWN = LLMClientError(f"model: {MODEL}", http_status=404)


def _on_the_type(project_type: str, setting: ProjectExecutionSetting) -> Optional[str]:
    return MODEL if project_type == TYPE and setting.provider == "claude" else None


class TypedRig(CheckerRig):
    """The checker's rig with a type that has a model of its own; `check` is a check of a project of `project_type`."""

    def __init__(self) -> None:
        super().__init__()
        self.context_builder = AgentContextBuilder(
            self.context_builder.registry, resilience_port=self.context_builder._resilience_port,
            type_model=_on_the_type)

    async def check_of(self, project_type: str) -> Any:
        return await self.agent().process(check_message("u1", "a1", SLUG, CLAUDE, "toy plan text", project_type))

    def models(self) -> List[str]:
        return [r.model_name for r in self.llms["claude"].requests]


# ------------------------------------------------------------------------------------------------- the resolution


def test_the_types_model_stands_in_the_tiers_place_with_the_tiers_behind_it():
    rig = TypedRig()
    plain = project_execution_override(rig.context_builder, rig.config, CLAUDE).execution_context
    typed = project_execution_override(rig.context_builder, rig.config, CLAUDE, TYPE).execution_context
    assert (plain.model_name, plain.tier_model_name) == (TIERS, None)
    assert typed == plain.model_copy(update={"model_name": MODEL, "tier_model_name": TIERS})
    assert project_execution_override(rig.context_builder, rig.config, CLAUDE, "goal").execution_context == plain


def _setting(**changed: Any) -> ProjectExecutionSetting:
    return LEARNING_EXECUTION.model_copy(update=changed)


@pytest.mark.parametrize("project_type, setting, model", [
    (TYPE, LEARNING_EXECUTION, LEARNING_MODEL),
    (TYPE, _setting(thinking_effort="low"), LEARNING_MODEL),              # the effort alone is another one
    (TYPE, _setting(tier=PerformanceTier.BALANCED), None),                # the owner chose another tier
    (TYPE, _setting(provider="openai"), None),
    ("goal", LEARNING_EXECUTION, None),
])
def test_a_course_runs_on_its_types_model_while_it_is_on_the_types_provider_and_tier(
        monkeypatch, project_type, setting, model):
    monkeypatch.delenv("LEARNING_PROJECT_MODEL", raising=False)
    assert type_model(project_type, setting) == model


def test_the_knob_moves_every_course_at_the_next_run_and_an_empty_one_is_no_model(monkeypatch):
    monkeypatch.setenv("LEARNING_PROJECT_MODEL", "demo-large-c")
    assert type_model(TYPE, LEARNING_EXECUTION) == "demo-large-c"
    monkeypatch.setenv("LEARNING_PROJECT_MODEL", " ")
    assert type_model(TYPE, LEARNING_EXECUTION) == LEARNING_MODEL


def test_a_record_that_still_names_a_model_reads_as_the_setting_alone():
    """A record written while the model was stored: it is read, and it decides nothing."""
    stored: Dict[str, Any] = {**LEARNING_EXECUTION.model_dump(mode="json"), "model": "demo-large-a"}
    assert ProjectExecutionSetting.model_validate(stored) == LEARNING_EXECUTION
    assert set(LEARNING_EXECUTION.model_dump()) == {"provider", "tier", "thinking_effort"}


# --------------------------------------------------------------------------------- a model the provider does not know


@pytest.mark.parametrize("error, unknown", [
    (LLMClientError("not found", http_status=404), False),
    (LLMClientError("File not found: file_toy", http_status=404), False),
    (LLMClientError(f"max_tokens: 90000 > 64000, the maximum allowed for {MODEL}", http_status=400), False),
    (LLMClientError(f"{MODEL} does not support assistant message prefill", http_status=400), False),
    (LLMClientError(f"'{MODEL}' is not a valid model id", http_status=400), True),
    (LLMClientError("messages: at least one message is required", http_status=400), False),
    (LLMClientError(f"{MODEL}: no permission", http_status=403), False),
    (LLMAccountError(f"credit balance too low for {MODEL}", http_status=400), False),
    (LLMRefusalError(f"{MODEL} declined the request"), False),
])
def test_only_a_refusal_of_the_model_itself_counts(error, unknown):
    assert names_unknown_model(error, MODEL) is unknown


async def test_the_plan_checker_runs_on_the_types_model_and_when_it_is_gone_on_the_tiers(caplog):
    rig = TypedRig()
    rig.llms["claude"].script = [answer(), UNKNOWN, answer()]
    assert (await rig.check_of(TYPE)).status is AgentStatus.SUCCESS and rig.models() == [MODEL]
    with caplog.at_level(logging.ERROR):
        assert (await rig.check_of(TYPE)).status is AgentStatus.SUCCESS
    assert rig.models() == [MODEL, MODEL, TIERS] and rig.calls() == ["claude"] * 3
    [line] = [r.getMessage() for r in caplog.records if "llm_model_unknown" in r.getMessage()]
    assert MODEL in line and TIERS in line


async def test_the_answer_of_the_tiers_model_says_so_and_is_billed_on_it():
    rig = TypedRig()
    served = answer().model_copy(update={"usage_metadata": UsageMetadata(prompt_tokens=70, completion_tokens=7)})
    rig.llms["claude"].script = [UNKNOWN, served, served]
    ctx = project_execution_override(rig.context_builder, rig.config, CLAUDE, TYPE).execution_context
    request = LLMRequest(model_name=ctx.model_name, messages=[])
    with ledger_scope("a1") as ledger:
        fell, asked = [await rig.agent()._call_llm(request, llm_override=ctx.provider, fallback_ctx_override=ctx)
                       for _ in range(2)]
    assert (fell.served_by_tier_model, asked.served_by_tier_model) == (TIERS, None)
    assert {model: leg.prompt_tokens for model, leg in ledger.by_model.items()} == {TIERS: 70, MODEL: 70}


@pytest.mark.parametrize("error", [LLMClientError("messages: empty", http_status=400),
                                   LLMAccountError(f"credit balance too low for {MODEL}", http_status=400),
                                   LLMServerError("overloaded", http_status=529)])
async def test_any_other_error_fails_as_it_did(error):
    rig = TypedRig()
    rig.llms["claude"].script = [error]
    assert (await rig.check_of(TYPE)).status is not AgentStatus.SUCCESS and rig.models() == [MODEL]


async def test_a_tiers_own_model_that_is_gone_has_nothing_behind_it():
    rig = TypedRig()
    rig.llms["claude"].script = [LLMClientError(f"model: {TIERS}", http_status=404)]
    assert (await rig.check_of("goal")).status is not AgentStatus.SUCCESS and rig.models() == [TIERS]


def _with_a_types_model(monkeypatch: pytest.MonkeyPatch, module: Any) -> None:
    """The project of the module's world is of a type with a model of its own: its turns carry the type, as the chat
    handler puts it there, and the resolution knows the model."""
    resolver, message = module.Resolver, module.smart_message

    def typed(*args: Any, **kwargs: Any) -> Any:
        made = resolver(*args, **kwargs)
        made.context_builder.type_model = lambda project_type, _setting: {"demo-template": MODEL}.get(project_type)
        return made
    monkeypatch.setattr(module, "Resolver", typed)
    monkeypatch.setattr(module, "smart_message",
                        lambda text, **context: message(text, **{PROJECT_TYPE_KEY: "demo-template", **context}))


async def test_the_fold_resends_the_turns_request_and_falls_to_the_tiers_model_as_the_turn_does(monkeypatch):
    _with_a_types_model(monkeypatch, fold_tests)
    world = fold_tests.World()
    await world.create()
    await world.seed()
    assert (await world.owner_turn()).model_name == MODEL
    llm = fold_tests.ScriptedLLM([UNKNOWN, fold_tests.envelope(fold_tests.FOLD)])
    folded, _ = await fold_tests.run_fold(world, llm)
    assert folded.status is AgentStatus.SUCCESS, folded.error
    assert [r.model_name for r in llm.requests] == [MODEL, "model-perf"]


async def test_the_keepalive_pings_the_cache_of_the_model_that_answers(monkeypatch):
    _with_a_types_model(monkeypatch, keepalive_tests)
    world = keepalive_tests.World(monkeypatch)
    await world.create()
    assert (await world.owner_turn(keepalive_tests.OWN[0], keepalive_tests.PARTS[0])).model_name == MODEL
    llm = keepalive_tests.ScriptedLLM([UNKNOWN, LLMResponse(text="", usage_metadata=keepalive_tests.HIT)])
    response = await world.agent(llm).process(keepalive_tests.keepalive_message(
        keepalive_tests.USER, keepalive_tests.ACCOUNT, keepalive_tests.SLUG, world.seq, 0))
    assert response.status is AgentStatus.SUCCESS, response.error
    assert [r.model_name for r in llm.requests] == [MODEL, world.model]


@pytest.mark.parametrize("last, named", [
    ({}, ("claude", MODEL)),
    ({"served_by_tier_model": TIERS}, ("claude", TIERS)),
    ({"served_by_fallback": "toy-other"}, ("toy-other", "toy-other-model")),
    (None, ("claude", MODEL)),
])
def test_a_turn_names_the_provider_and_the_model_that_answered_last(last, named):
    ctx = SimpleNamespace(provider_name="claude", model_name=MODEL, fallback_provider_name="toy-other",
                          fallback_model_name="toy-other-model")
    earlier = LLMResponse(text="toy call", served_by_fallback="toy-other")
    responses = [] if last is None else [earlier, LLMResponse(text="toy answer", **last)]
    assert SmartResponseAgent._answered_by(SimpleNamespace(ctx=ctx), responses) == named
