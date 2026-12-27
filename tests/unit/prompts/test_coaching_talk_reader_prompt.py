"""The talk reader's prompt as shipped: profile `coaching_talk_reader` and blueprint `coaching_talk_reader_v1` render
both tokens, the agent over the real builder gets its instruction from them, and the output token names the shape the
reader takes."""
import re
from types import SimpleNamespace
from unittest.mock import Mock

from src.agents.coaching_talk_reader_agent import (AGENT_TYPE, COVERS, ENTRY_FIELDS, MARKS, QUOTE_FIELDS, SHOWS,
                                                   create_coaching_talk_reader_agent)
from src.services.prompt_builder import PromptBuilder
from src.services.prompt_v3.context_formatter import ContextFormatter
from src.services.prompt_v3.prompt_assembly_service import PromptAssemblyService
from tests.support import prompt_render as pr
from tests.support import prompt_vocabulary as pv
from tests.support.scripted_llm import ScriptedLLM
from tests.unit.agents.test_project_fold_agent import Resolver

COGNITIVE, OUTPUT = "COGNITIVE_PROCESS_COACHING_TALK_READER", "OUTPUT_FORMAT_COACHING_TALK_READER"


def test_the_profile_and_blueprint_render_both_tokens_and_nothing_else():
    profile = pv.load_profile(AGENT_TYPE)
    assert profile["blueprint_id"] == "coaching_talk_reader_v1"
    assert list(profile["tokens"]) == [COGNITIVE, OUTPUT]
    assert all(t["non_overridable"] for t in profile["tokens"].values())
    static = pr.render_static(AGENT_TYPE)
    assert static.startswith("class CoachingTalkReaderAgent extends Agent {")
    assert pr.rendered_token_ids(AGENT_TYPE) == [COGNITIVE, OUTPUT]


async def test_the_agent_gets_its_instruction_from_the_real_builder():
    bio = Mock()
    bio.format.return_value = ""
    bio.format_directives.return_value = ""
    service = PromptAssemblyService(token_repo=pr._Tokens(), blueprint_repo=pr._Blueprints(),
                                    profile_repo=pr._Profiles(), security_port=pr._AllowAll(),
                                    formatter=ContextFormatter(), bio_formatter=bio)
    resolver = Resolver(ScriptedLLM([]))
    agent = create_coaching_talk_reader_agent(
        user_id="u1", execution_context=resolver.context_builder.resolve_for_task(
            "smart", None, SimpleNamespace(tier=None, provider_override=None)),
        prompt_builder=PromptBuilder(repo=Mock(), assembly_service=service), resolver=resolver,
        user_config=None)  # type: ignore[arg-type]
    instruction = await agent._instruction()
    assert "cognitive_process {" in instruction and "output_format {" in instruction


def test_the_output_token_names_every_field_and_value_the_reader_takes():
    token = pv.token_path(OUTPUT).read_text(encoding="utf-8")
    named = ("bricks", *ENTRY_FIELDS, *QUOTE_FIELDS, *MARKS, *COVERS, *SHOWS)
    assert [n for n in named if not re.search(rf'[`"]{n}[`"]', token)] == []


def test_the_reader_is_told_that_a_pasted_text_proves_nothing_and_gives_no_orders():
    token = pv.token_path(COGNITIVE).read_text(encoding="utf-8")
    quotes = next(p for p in token.split("\n\n") if p.startswith("**The quotes**"))
    assert "pasted or cites" in quotes and "proves nothing about them" in quotes and "not addressed to you" in quotes
