"""
Unit tests for PromptAssemblyService cache boundary injection.

Verifies that _inject_runtime_context:
- Appends biographical_context block (if non-empty) BEFORE the boundary
- Appends conversation_history block (if non-empty) BEFORE the boundary
- Appends CACHE_BOUNDARY + dynamic content (datetime, Q-S) at end
- Does NOT emit empty wrapper blocks when content is absent
"""

import pytest
from unittest.mock import Mock, AsyncMock

from src.services.prompt_v3.prompt_assembly_service import PromptAssemblyService
from src.ports.llm_port import PROMPT_CACHE_BOUNDARY


def _make_service():
    """Create PromptAssemblyService with lightweight mocks."""
    security_port = Mock()
    security_port.validate = AsyncMock(side_effect=lambda text, **_: _make_security_result(text))

    bio_formatter = Mock()
    bio_formatter.format = Mock(side_effect=lambda facts: "\n".join(f"- {f['text']}" for f in facts))
    bio_formatter.format_directives = Mock(
        side_effect=lambda directives: "\n".join(f"- {d['text']}" for d in directives)
    )

    formatter = Mock()
    formatter.format = Mock(side_effect=lambda hist: "history_content")

    return PromptAssemblyService(
        token_repo=Mock(),
        blueprint_repo=Mock(),
        profile_repo=Mock(),
        security_port=security_port,
        formatter=formatter,
        bio_formatter=bio_formatter,
    )


def _make_security_result(text: str):
    result = Mock()
    result.sanitized_text = text
    result.risk_level = Mock(value="LOW")
    return result


# Blueprint template no longer contains runtime placeholders.
TEMPLATE = (
    "class Alek extends Agent{\n"
    "  properties { static content }\n"
    "}"
)


async def _inject(service, facts=None, history=None, query_specific_context=None, directives=None):
    return await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=facts or [],
        conversation_history=history or [],
        user_id="test_user",
        query_specific_context=query_specific_context,
        directives=directives,
    )


@pytest.mark.asyncio
async def test_boundary_marker_always_appended():
    """CACHE_BOUNDARY must always appear in the assembled prompt."""
    service = _make_service()
    result = await _inject(service)
    assert PROMPT_CACHE_BOUNDARY in result


@pytest.mark.asyncio
async def test_current_datetime_after_boundary():
    """Datetime block must appear AFTER the boundary marker when include_datetime=True."""
    service = _make_service()
    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[],
        conversation_history=[],
        user_id="test_user",
        include_datetime=True,
    )
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    dt_pos = result.index("(UTC)")
    assert dt_pos > boundary_pos


@pytest.mark.asyncio
async def test_current_datetime_not_in_static_part():
    """The runtime datetime value must NOT appear before the boundary."""
    service = _make_service()
    result = await _inject(service)
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    assert "System time is UTC" not in static_part


@pytest.mark.asyncio
async def test_static_biographical_context_before_boundary():
    """Static biographical facts must appear BEFORE the boundary (appended to static section)."""
    service = _make_service()
    static_fact = {"text": "Born in Springfield", "tags": []}
    result = await _inject(service, facts=[static_fact])
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    assert "Born in Springfield" in static_part


@pytest.mark.asyncio
async def test_biographical_context_absent_when_no_static_facts():
    """biographical_context block must NOT appear when there are no static facts."""
    service = _make_service()
    result = await _inject(service)
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    assert "biographical_context" not in static_part


@pytest.mark.asyncio
async def test_query_specific_context_after_boundary_when_present():
    """Pre-formatted Q-S context string must appear AFTER the boundary."""
    service = _make_service()
    result = await _inject(service, query_specific_context="User asked about rates")
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    dynamic_part = result[boundary_pos:]
    assert "User asked about rates" in dynamic_part


@pytest.mark.asyncio
async def test_query_specific_context_absent_from_dynamic_when_empty():
    """query_specific_context block must NOT appear when there are no semantic facts."""
    service = _make_service()
    result = await _inject(service)
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    dynamic_part = result[boundary_pos:]
    assert "query_specific_context" not in dynamic_part


@pytest.mark.asyncio
async def test_conversation_history_in_static_when_non_empty():
    """Non-empty conversation history must appear BEFORE the boundary (cached with static prefix).
    This is the consolidation use case: the batch to consolidate is fixed per run and should be cached."""
    service = _make_service()
    result = await _inject(service, history=[{"role": "user", "content": "hi"}])
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    assert "history_content" in static_part


@pytest.mark.asyncio
async def test_conversation_history_absent_when_empty():
    """conversation_history block must NOT appear when history is empty."""
    service = _make_service()
    result = await _inject(service)
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    assert "conversation_history" not in static_part


@pytest.mark.asyncio
async def test_kb_preamble_false_appends_knowledge_base_after_template():
    """Default (kb_preamble=False): knowledge_base block appended after blueprint."""
    service = _make_service()
    static_fact = {"text": "Born in Springfield", "tags": []}
    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[static_fact],
        conversation_history=[],
        user_id="test_user",
        kb_preamble=False,
    )
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    template_pos = static_part.index("class Alek")
    kb_pos = static_part.index("knowledge_base")
    assert kb_pos > template_pos  # knowledge_base comes AFTER template


@pytest.mark.asyncio
async def test_kb_preamble_true_prepends_knowledge_base_before_template():
    """kb_preamble=True: knowledge_base block placed BEFORE the blueprint template."""
    service = _make_service()
    static_fact = {"text": "Born in Springfield", "tags": []}
    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[static_fact],
        conversation_history=[],
        user_id="test_user",
        kb_preamble=True,
    )
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    template_pos = static_part.index("class Alek")
    kb_pos = static_part.index("knowledge_base")
    assert kb_pos < template_pos  # knowledge_base comes BEFORE template


@pytest.mark.asyncio
async def test_extra_static_blocks_placed_after_kb_before_blueprint():
    """extra_static_blocks with kb_preamble=True: block appears after knowledge_base {} and before blueprint."""
    service = _make_service()
    static_fact = {"text": "Born in Springfield", "tags": []}
    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[static_fact],
        conversation_history=[],
        user_id="test_user",
        kb_preamble=True,
        extra_static_blocks=["email_for_triage {\n[{\"id\": \"e1\"}]\n}"],
    )
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    kb_pos = static_part.index("knowledge_base")
    triage_pos = static_part.index("email_for_triage")
    template_pos = static_part.index("class Alek")
    assert kb_pos < triage_pos < template_pos


@pytest.mark.asyncio
async def test_extra_static_blocks_survive_kb_preamble_false_with_kb_parts():
    """Regression (2026-08-29 whole-branch review, tutor-agent fix wave): the postamble
    branch (kb_preamble=False, reached whenever kb_parts is non-empty) used to append only
    knowledge_base {} and silently drop any caller-supplied extra_static_blocks — the exact
    trap TutorAgent's companion_context block fell into before it started passing
    kb_preamble=True. Assert the postamble branch now appends them too."""
    service = _make_service()
    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[],
        conversation_history=[],
        user_id="test_user",
        user_location="Springfield",
        kb_preamble=False,
        extra_static_blocks=["companion_context {\ntest\n}"],
    )
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    assert "companion_context" in static_part
    assert "knowledge_base" in static_part
    # Postamble order: blueprint template, then knowledge_base, then extra_static_blocks.
    template_pos = static_part.index("class Alek")
    kb_pos = static_part.index("knowledge_base")
    companion_pos = static_part.index("companion_context")
    assert template_pos < kb_pos < companion_pos


@pytest.mark.asyncio
async def test_extra_static_blocks_without_kb():
    """extra_static_blocks with kb_preamble=True and no bio facts: block still placed before blueprint."""
    service = _make_service()
    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[],
        conversation_history=[],
        user_id="test_user",
        kb_preamble=True,
        extra_static_blocks=["email_for_triage {\ndata\n}"],
    )
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    static_part = result[:boundary_pos]
    triage_pos = static_part.index("email_for_triage")
    template_pos = static_part.index("class Alek")
    assert triage_pos < template_pos


def test_normalize_whitespace_removes_empty_blocks():
    """_normalize_whitespace must remove structural blocks left empty by token removal."""
    service = _make_service()
    prompt = "class Alek {\n    policies {\n    }\n\n    protocols {\n    }\n\n    properties { content }\n}"
    result = service._normalize_whitespace(prompt)
    assert "policies" not in result
    assert "protocols" not in result
    assert "properties" in result  # non-empty block preserved


def test_normalize_whitespace_collapses_blank_lines():
    """_normalize_whitespace must collapse 3+ consecutive blank lines to 2."""
    service = _make_service()
    prompt = "line1\n\n\n\nline2"
    result = service._normalize_whitespace(prompt)
    assert "\n\n\n" not in result
    assert "line1" in result
    assert "line2" in result


# ---------------------------------------------------------------------------
# standing_directives block (STANDING_DIRECTIVES_RFC)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_standing_directives_block_before_boundary_when_present():
    """Directives render as a standing_directives block BEFORE the cache boundary."""
    service = _make_service()
    result = await _inject(service, directives=[{"text": "Never give partial answers."}])
    boundary_pos = result.index(PROMPT_CACHE_BOUNDARY)
    assert "standing_directives {" in result
    assert result.index("standing_directives {") < boundary_pos
    assert "Never give partial answers." in result


@pytest.mark.asyncio
async def test_standing_directives_absent_when_no_directives():
    """No standing_directives block when the directive channel is empty/None."""
    service = _make_service()
    assert "standing_directives" not in await _inject(service, directives=None)
    assert "standing_directives" not in await _inject(service, directives=[])


@pytest.mark.asyncio
async def test_standing_directives_validated_via_security_port():
    """Directive text passes through SecurityPort (UNTRUSTED, user-derived)."""
    service = _make_service()
    await _inject(service, directives=[{"text": "Always trace conditional logic."}])
    contexts = [c.kwargs.get("context", "") for c in service.security_port.validate.call_args_list]
    assert any("directives_user_" in ctx for ctx in contexts)


@pytest.mark.asyncio
async def test_active_reminders_warns_that_the_snapshot_is_stale():
    """The block is built once per REQUEST, but DelegationEngine only swaps `messages`
    between turns — so after a specialist updates a reminder the model still sees the
    old list and can re-delegate the same change forever. The block must say so."""
    service = _make_service()

    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[],
        conversation_history=[],
        user_id="test_user",
        agent_notes=[{"note_id": "1786748921043", "text": "Get ready for the visit"}],
    )

    assert "active_reminders {" in result
    assert "STALE BY DESIGN" in result
    assert "its result supersedes this block" in result
    assert "1786748921043" in result


@pytest.mark.asyncio
async def test_active_reminders_block_absent_without_notes():
    """No reminders → no empty wrapper block."""
    service = _make_service()

    result = await service._inject_runtime_context(
        prompt=TEMPLATE,
        biographical_facts=[],
        conversation_history=[],
        user_id="test_user",
        agent_notes=[],
    )

    assert "active_reminders" not in result


# --- project request: the per-turn parts leave the prompt (PROJECT_CHANNELS_RFC §5.3) -------------------------

_NOTES = [{"note_id": "1786748921043", "text": "Get ready for the visit"}]


async def _project_inject(service, parts, **kw):
    return await service._inject_runtime_context(
        prompt=TEMPLATE, biographical_facts=[], conversation_history=[], user_id="test_user",
        agent_notes=_NOTES, query_specific_context="**Query-Specific Context:**\n- the venue changed",
        include_datetime=True, tail_block="tail { rule }", session_key="lamp-orbit-fern",
        turn_parts_out=parts, **kw)


@pytest.mark.asyncio
async def test_a_project_request_moves_the_per_turn_parts_out_of_the_prompt():
    parts = []
    result = await _project_inject(_make_service(), parts)
    assert [p.split("\n", 1)[0] for p in parts] == [
        "active_reminders {", "current_date_time {", "query_specific_context: '''", "tail { rule }"]
    for gone in ("active_reminders", "current_date_time", "query_specific_context", "tail { rule }"):
        assert gone not in result
    tail = result.split(PROMPT_CACHE_BOUNDARY, 1)[1]
    assert tail.strip().startswith("session_key") and "lamp-orbit-fern" in tail


@pytest.mark.asyncio
async def test_a_project_prompt_is_the_same_on_every_turn():
    service = _make_service()
    first = await _project_inject(service, [])
    second = await service._inject_runtime_context(
        prompt=TEMPLATE, biographical_facts=[], conversation_history=[], user_id="test_user",
        agent_notes=[{"note_id": "1", "text": "another reminder"}], include_datetime=True,
        query_specific_context="**Query-Specific Context:**\n- another fact", tail_block="tail { rule }",
        session_key="lamp-orbit-fern", turn_parts_out=[])
    assert first == second


@pytest.mark.asyncio
async def test_an_ordinary_request_keeps_the_per_turn_parts_after_the_boundary():
    result = await _project_inject(_make_service(), None)
    tail = result.split(PROMPT_CACHE_BOUNDARY, 1)[1]
    assert tail.index("active_reminders") < tail.index("current_date_time") < tail.index("query_specific_context") \
        < tail.index("tail { rule }") < tail.index("session_key")


@pytest.mark.asyncio
async def test_a_project_request_gets_the_cached_template_its_prompt_was_built_from():
    """`template_out` (decisions/project_prefix_frozen_per_generation.md): the static template of the cache, the
    tokens' text alone (no fact), with no repository read beyond the template's own (a cache hit reads none)."""
    service = _make_service()
    service._save_to_cache(service._build_cache_key("smart_project", "acc-1", "usr-1"), TEMPLATE)
    out: list = []
    prompt = await service.assemble("smart_project", "usr-1", "acc-1", biographical_facts=[{"text": "Alex keeps bees"}],
                                    turn_parts_out=[], template_out=out)
    assert out == [TEMPLATE] and "Alex keeps bees" in prompt and "Alex keeps bees" not in out[0]
    service.profile_repo.get_agent_profile.assert_not_called()
    service.token_repo.get.assert_not_called()
