"""The plan checker's prompt as shipped (COACHING_PLATFORM_RFC §5.3.6, P15): profile `coaching_plan_checker` and
blueprint `coaching_plan_checker_v1` render both tokens, the agent over the real builder and the snapshot files gets its
instruction from them, and what the texts name is what code writes and reads."""
import json
import re
from types import SimpleNamespace
from unittest.mock import Mock

from src.agents.coaching_plan_checker_agent import AGENT_TYPE, create_coaching_plan_checker_agent
from src.domain.coaching.checker_answer import RESPONSE_SCHEMA, read_checker_answer
from src.domain.coaching.checker_input import NONE_IN_FORCE, SECTION_TITLES
from src.domain.coaching.names import KERNEL_MILESTONES
from src.services.prompt_builder import PromptBuilder
from src.services.prompt_v3.context_formatter import ContextFormatter
from src.services.prompt_v3.prompt_assembly_service import PromptAssemblyService
from tests.support import prompt_render as pr
from tests.support import prompt_vocabulary as pv
from tests.support.scripted_llm import ScriptedLLM
from tests.unit.agents.test_project_fold_agent import Resolver

COGNITIVE, OUTPUT = "COGNITIVE_PROCESS_COACHING_PLAN_CHECKER", "OUTPUT_FORMAT_COACHING_PLAN_CHECKER"


def _token(token_id: str) -> str:
    return pv.token_path(token_id).read_text(encoding="utf-8")


def test_the_profile_and_blueprint_render_both_tokens_and_nothing_else():
    profile = pv.load_profile(AGENT_TYPE)
    assert profile["blueprint_id"] == "coaching_plan_checker_v1"
    assert list(profile["tokens"]) == [COGNITIVE, OUTPUT]
    assert all(t["non_overridable"] for t in profile["tokens"].values())
    static = pr.render_static(AGENT_TYPE)
    assert static.startswith("class CoachingPlanCheckerAgent extends Agent {")
    assert pr.rendered_token_ids(AGENT_TYPE) == [COGNITIVE, OUTPUT]
    assert not re.search(r"\{[A-Z][A-Z_]*\}", static)       # no placeholder left
    assert "//" not in static


async def test_the_agent_gets_its_instruction_from_the_real_builder():
    bio = Mock()
    bio.format.return_value = ""
    bio.format_directives.return_value = ""
    service = PromptAssemblyService(token_repo=pr._Tokens(), blueprint_repo=pr._Blueprints(),
                                    profile_repo=pr._Profiles(), security_port=pr._AllowAll(),
                                    formatter=ContextFormatter(), bio_formatter=bio)
    resolver = Resolver(ScriptedLLM([]))
    agent = create_coaching_plan_checker_agent(
        user_id="u1", execution_context=resolver.context_builder.resolve_for_task(
            "smart", None, SimpleNamespace(tier=None, provider_override=None)),
        prompt_builder=PromptBuilder(repo=Mock(), assembly_service=service), resolver=resolver,
        user_config=None, read_answer=read_checker_answer, response_schema=RESPONSE_SCHEMA)  # type: ignore[arg-type]
    instruction = await agent._instruction()
    assert "cognitive_process {" in instruction and "output_format {" in instruction


def test_the_cognitive_token_names_every_section_the_input_can_hold():
    text = _token(COGNITIVE)
    assert [t for t in SECTION_TITLES if f"'{t}'" not in text] == []
    assert f"'{NONE_IN_FORCE}'" in text


def test_the_output_token_names_the_shape_the_reader_takes():
    shape = re.search(r"^shape: '(.*)'$", _token(OUTPUT), re.M).group(1)
    answer = json.loads(shape.replace("string", '"toy words"'))
    assert len(read_checker_answer(answer)) == 1
    [item] = answer["findings"]
    assert list(item) == RESPONSE_SCHEMA["properties"]["findings"]["items"]["required"]


def test_the_cognitive_token_explains_every_moment_the_kernel_saves_a_check_at():
    text = _token(COGNITIVE)
    assert "'saved at'" in text
    assert [m for m in KERNEL_MILESTONES if f"'{m}'" not in text] == []


def test_the_cognitive_token_claims_no_check_of_the_cited_ids():
    text = _token(COGNITIVE)
    assert "ids it cites exist" not in text and "you cannot verify" in text
