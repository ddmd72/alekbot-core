"""
Unit tests for LLM domain models — verifies Pydantic validation, defaults, and re-export paths.

Covers:
- LLMRequest, LLMResponse, ProviderCapabilities, UsageMetadata field defaults
- AgentExecutionContext validates correctly in ports/ (requires LLMPort provider)
- Backward-compatible import from src.ports.llm_port still works
"""
import pytest

from src.domain.llm import (
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
    UsageMetadata,
    PromptCacheConfig,
    CacheMetadata,
    AutomaticFunctionCallingConfig,
    Message,
    MessagePart,
    ToolCall,
    PROMPT_CACHE_BOUNDARY,
    FinishReason,
    append_user_directive,
    build_tool_turn,
    describe_empty_output,
)


class TestLLMRequest:
    def _make_message(self):
        return Message(role="user", parts=[MessagePart(text="hi")])

    def test_required_fields(self):
        req = LLMRequest(model_name="test-model", messages=[self._make_message()])
        assert req.model_name == "test-model"
        assert not hasattr(req, "temperature")

    def test_defaults(self):
        req = LLMRequest(model_name="m", messages=[self._make_message()])
        assert req.tools is None
        assert req.system_instruction is None
        assert req.force_tool_use is False
        assert req.use_grounding is False
        assert req.thinking is None

    def test_missing_model_name_raises(self):
        with pytest.raises(Exception):
            LLMRequest(messages=[self._make_message()])

    def test_unknown_kwarg_rejected(self):
        """R14.3 guard: LLMRequest must reject unknown kwargs at construction.

        Without ConfigDict(extra='forbid'), Pydantic V2 silently dropped extras —
        a 2026-03-16 commit renamed max_tokens to max_output_tokens in
        DocGeneratorAgent and the regression went undetected for ~46 days.
        """
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            LLMRequest(
                model_name="m",
                messages=[self._make_message()],
                max_output_tokens=64_000,  # not a valid LLMRequest field
            )

    def test_max_tokens_accepted(self):
        """The canonical max_tokens field must remain accepted."""
        req = LLMRequest(
            model_name="m",
            messages=[self._make_message()],
            max_tokens=64_000,
        )
        assert req.max_tokens == 64_000

    def test_typo_unknown_kwarg_rejected(self):
        """Generic typo (max_token, not max_tokens) must also be rejected — proves
        the guard is broad, not a special-cased max_output_tokens block."""
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            LLMRequest(
                model_name="m",
                messages=[self._make_message()],
                max_token=64_000,
            )


class TestLLMResponse:
    def test_all_defaults_none(self):
        resp = LLMResponse()
        assert resp.text is None
        assert resp.tool_calls == []
        assert resp.usage_metadata is None
        assert resp.cache_metadata is None

    def test_with_text(self):
        resp = LLMResponse(text="hello")
        assert resp.text == "hello"


class TestProviderCapabilities:
    def test_conservative_defaults(self):
        caps = ProviderCapabilities()
        assert caps.native_tools is False
        assert caps.context_caching is False
        assert caps.native_grounding is False
        assert caps.supports_reasoning is False
        assert caps.max_context_window == 32000

    def test_the_response_schema_reaches_the_model_with_tools_by_default(self):
        assert ProviderCapabilities().schema_reaches_model_with_tools is True

    def test_custom_capabilities(self):
        caps = ProviderCapabilities(native_tools=True, context_caching=True, max_context_window=128000)
        assert caps.native_tools is True
        assert caps.max_context_window == 128000


class TestUsageMetadata:
    def test_zero_defaults(self):
        u = UsageMetadata()
        assert u.prompt_tokens == 0
        assert u.completion_tokens == 0
        assert u.total_tokens == 0

    def test_custom_values(self):
        u = UsageMetadata(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        assert u.total_tokens == 150


class TestPromptCacheConfig:
    def test_disabled_by_default(self):
        cfg = PromptCacheConfig()
        assert cfg.enabled is False


class TestPromptCacheBoundary:
    def test_constant_value(self):
        assert PROMPT_CACHE_BOUNDARY == "<!-- CACHE_BOUNDARY -->"


class TestBuildToolTurn:
    """build_tool_turn must carry each tool_use id explicitly onto the matching
    tool_response, so adapters never re-derive it by a fragile name search."""

    def _response(self, tool_calls):
        return LLMResponse(text="", tool_calls=tool_calls, raw_content=None)

    def test_tool_response_carries_tool_use_id(self):
        tc = ToolCall(name="delegate_to_specialist", args={"intent": "search_web"},
                      thought_signature="toolu_ABC")
        resp = self._response([tc])

        msgs = build_tool_turn(resp, [(tc, "result text")])

        # [0] = model/assistant message (tool_call), [1] = user message (tool_response)
        assert len(msgs) == 2
        tool_part = msgs[1].parts[0]
        assert tool_part.tool_response["name"] == "delegate_to_specialist"
        assert tool_part.tool_response["tool_use_id"] == "toolu_ABC"
        assert tool_part.tool_response["response"] == {"result": "result text"}

    def test_parallel_same_name_calls_each_keep_own_id(self):
        tc1 = ToolCall(name="delegate_to_specialist", args={"q": 1}, thought_signature="toolu_1")
        tc2 = ToolCall(name="delegate_to_specialist", args={"q": 2}, thought_signature="toolu_2")
        resp = self._response([tc1, tc2])

        msgs = build_tool_turn(resp, [(tc1, "r1"), (tc2, "r2")])

        ids = [p.tool_response["tool_use_id"] for p in msgs[1].parts if p.tool_response]
        assert ids == ["toolu_1", "toolu_2"]

    def test_missing_signature_omits_tool_use_id(self):
        # No provider call id (e.g. legacy / non-Claude path) → key omitted, not None.
        tc = ToolCall(name="search_memory", args={}, thought_signature=None)
        resp = self._response([tc])

        msgs = build_tool_turn(resp, [(tc, "r")])

        assert "tool_use_id" not in msgs[1].parts[0].tool_response


class TestBackwardCompatImport:
    """Verify that importing from ports.llm_port still works (re-export path)."""

    def test_import_from_llm_port(self):
        from src.ports.llm_port import (
            LLMRequest as LLMRequestFromPort,
            LLMResponse as LLMResponseFromPort,
            ProviderCapabilities as CapFromPort,
            PROMPT_CACHE_BOUNDARY as BoundaryFromPort,
        )
        # Same objects — re-exported from domain
        assert LLMRequestFromPort is LLMRequest
        assert LLMResponseFromPort is LLMResponse
        assert CapFromPort is ProviderCapabilities
        assert BoundaryFromPort == PROMPT_CACHE_BOUNDARY


# ============================================================================
# Recitation handling — finish_reason, retry directive, empty-output wording
#
# Incident 2026-08-13: Gemini blocked a newspaper-page generation with
# finish_reason=RECITATION and zero parts. The adapter dropped the reason, so the
# agent reported "LLM returned empty HTML" — indistinguishable from a stall, and
# useless to the user, who could have simply rephrased the request.
# ============================================================================

class TestFinishReason:

    def test_defaults_to_none_when_provider_reports_nothing(self):
        assert LLMResponse(text="hi").finish_reason is None

    def test_carried_on_an_empty_response(self):
        resp = LLMResponse(text="", finish_reason=FinishReason.RECITATION)
        assert resp.finish_reason is FinishReason.RECITATION


class TestDescribeEmptyOutput:

    def test_recitation_tells_the_user_what_to_change(self):
        text = describe_empty_output(FinishReason.RECITATION)
        assert "reproducing source material" in text
        assert "original summary" in text

    def test_safety_is_distinct_from_recitation(self):
        assert describe_empty_output(FinishReason.SAFETY) != describe_empty_output(
            FinishReason.RECITATION
        )

    def test_max_tokens_mentions_the_length_limit(self):
        assert "length limit" in describe_empty_output(FinishReason.MAX_TOKENS)

    def test_unreported_reason_falls_back_to_generic_wording(self):
        assert describe_empty_output(None) == "the model returned nothing"

    def test_other_falls_back_to_generic_wording(self):
        assert describe_empty_output(FinishReason.OTHER) == "the model returned nothing"


class TestAppendUserDirective:

    def _request(self, messages):
        return LLMRequest(model_name="m", messages=messages)

    def test_directive_appended_to_last_user_text_part(self):
        req = self._request([Message(role="user", parts=[MessagePart(text="build it")])])

        out = append_user_directive(req, "PARAPHRASE")

        assert out.messages[0].parts[0].text == "build it\n\nPARAPHRASE"

    def test_no_second_user_message_is_created(self):
        # Two consecutive user messages are a malformed transcript on providers
        # that require alternating roles — the directive must fold into the turn.
        req = self._request([Message(role="user", parts=[MessagePart(text="build it")])])

        out = append_user_directive(req, "PARAPHRASE")

        assert len(out.messages) == 1

    def test_original_request_is_not_mutated(self):
        req = self._request([Message(role="user", parts=[MessagePart(text="build it")])])

        append_user_directive(req, "PARAPHRASE")

        assert req.messages[0].parts[0].text == "build it"

    def test_targets_the_last_user_message_not_the_first(self):
        req = self._request([
            Message(role="user", parts=[MessagePart(text="first")]),
            Message(role="model", parts=[MessagePart(text="reply")]),
            Message(role="user", parts=[MessagePart(text="second")]),
        ])

        out = append_user_directive(req, "PARAPHRASE")

        assert out.messages[0].parts[0].text == "first"
        assert out.messages[2].parts[0].text == "second\n\nPARAPHRASE"

    def test_user_message_without_text_parts_gets_a_new_part(self):
        req = self._request([
            Message(role="user", parts=[MessagePart(file_data={"path": "/tmp/x"})]),
        ])

        out = append_user_directive(req, "PARAPHRASE")

        assert out.messages[0].parts[-1].text == "PARAPHRASE"

    def test_request_without_user_message_gets_one(self):
        req = self._request([Message(role="model", parts=[MessagePart(text="hi")])])

        out = append_user_directive(req, "PARAPHRASE")

        assert out.messages[-1].role == "user"
        assert out.messages[-1].parts[0].text == "PARAPHRASE"



def test_an_llm_requests_repr_and_str_never_show_its_turn_key():
    from src.domain.llm import LLMRequest as _Request

    request = _Request(model_name="model-x", messages=[], turn_key="lamp-orbit-fern")
    assert "lamp-orbit-fern" not in repr(request) and "lamp-orbit-fern" not in str(request)
    assert request.turn_key == "lamp-orbit-fern"


class TestTurnLocalParts:
    """A turn-local part (PROJECT_CHANNELS_RFC §5.3) is in memory only and follows the user's own words."""

    def test_the_mark_never_reaches_a_dump_and_survives_a_copy(self):
        part = MessagePart(text="Turn note: open items of the garden shed.", turn_local=True)
        message = Message(role="user", parts=[MessagePart(text="Alex wants the shed roof fixed before the rain"), part])

        assert "turn_local" not in part.model_dump() and "turn_local" not in part.model_dump(mode="json")
        assert "turn_local" not in message.model_dump_json()
        assert message.model_copy(deep=True).parts[1].turn_local is True
        assert part.model_copy(update={"text": "keyed"}).turn_local is True
        assert MessagePart(text="Alex wants the shed roof fixed before the rain").turn_local is False

    @pytest.mark.parametrize("marks, expected", [
        ([False], None),                    # the main chat: no turn-local part
        ([False, True, True], 1),           # own words, then this turn's parts
        ([False, False, True], 2),          # own words in two parts
        ([True], None),                     # nothing before the first turn-local part
    ])
    def test_own_words_end_is_the_first_turn_local_part(self, marks, expected):
        from src.domain.llm import own_words_end

        message = Message(role="user", parts=[MessagePart(text=f"part {i}", turn_local=m) for i, m in enumerate(marks)])
        assert own_words_end(message) == expected

    def test_a_tool_results_message_has_no_own_words_whatever_its_notes(self):
        from src.domain.llm import own_words_end

        message = Message(role="user", parts=[MessagePart(tool_response={"name": "lookup", "response": {"result": "r"}}),
                                              MessagePart(text="Wrap up now.", turn_local=True)])
        assert own_words_end(message) is None

    def test_the_outside_mark_and_the_native_items_never_reach_a_dump(self):
        from src.domain.llm import NativeItems

        part = MessagePart(text="Inbox: a quote for the shed felt.", turn_local=True, third_party=True)
        native = NativeItems(provider="openai", model="gpt-6.2-sol", items=[{"type": "message"}])
        message = Message(role="model", parts=[MessagePart(text="Ordered.")], native=native)

        assert "third_party" not in part.model_dump() and "native" not in message.model_dump_json()
        assert message.model_copy().native == native and message.model_copy(deep=True).native == native
