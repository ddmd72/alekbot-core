"""What the playbook's pointers do inside the carriers they ride: the stored tool activity drops a declared guidance
field (a pointer lives only in the turn that carries it), the turn note's header takes the pointers."""
from src.domain.llm import LLMResponse, Message, MessagePart, ToolCall, build_tool_turn
from src.domain.project_prompt import project_turn_note_header
from src.domain.project_tool_activity import TOOL_RESULT_PREFIX, render_tool_activity


def _turn(result: str, guidance=None):
    call = ToolCall(name="delegate_to_specialist", args={"intent": "search_web"}, thought_signature="toolu_1")
    return build_tool_turn(LLMResponse(text="", tool_calls=[call]), [(call, result, None, guidance)])


class TestToolActivityKeepsNoGuidance:
    def test_a_declared_guidance_field_is_not_stored_the_result_is(self):
        stored = render_tool_activity(_turn("the roofer quotes 240", "POINTER-TEXT"))
        assert "POINTER-TEXT" not in stored
        assert stored.endswith(f"{TOOL_RESULT_PREFIX}the roofer quotes 240")

    def test_a_turn_with_and_without_guidance_store_the_same_text(self):
        assert render_tool_activity(_turn("the roofer quotes 240", "POINTER")) == render_tool_activity(
            _turn("the roofer quotes 240"))

    def test_a_response_that_only_looks_like_guidance_is_kept_as_json(self):
        """A tool's own `guidance` key beside `result` that is not a string pair is data, never the declared field."""
        message = Message(role="user", parts=[MessagePart(tool_response={
            "name": "t", "response": {"result": "r", "guidance": {"nested": 1}}})])
        stored = render_tool_activity([message])
        assert "nested" in stored and "guidance" in stored


class TestTurnNoteHeader:
    def test_pointers_follow_the_heading_on_their_own_lines(self):
        plain = project_turn_note_header("garden-shed", has_skill=False)
        assert project_turn_note_header("garden-shed", has_skill=False, pointers="L1\nL2") == f"{plain}\nL1\nL2"

    def test_no_pointers_is_the_heading_alone(self):
        assert project_turn_note_header("garden-shed", has_skill=True, pointers="") == project_turn_note_header(
            "garden-shed", has_skill=True)
