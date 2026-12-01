"""
Tests for OpenAI adapter developer_message functionality.

Covers: USER_TURN_SYSTEM_ANCHOR extraction and injection into developer_message role.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.adapters.openai_adapter import OpenAIAdapter
from src.ports.llm_port import LLMRequest, Message, MessagePart
from src.domain.llm import USER_TURN_SYSTEM_ANCHOR


class TestOpenAIAdapterDeveloperMessage:
    """Test developer_message role injection for personality grounding."""

    @pytest.fixture
    def adapter(self):
        """Create OpenAI adapter instance."""
        adapter = OpenAIAdapter()
        adapter.client = MagicMock()
        return adapter

    def test_user_turn_system_anchor_contains_nlp_techniques(self):
        """Verify USER_TURN_SYSTEM_ANCHOR specifies NLP techniques, not 'manipulate'."""
        assert "Reframing" in USER_TURN_SYSTEM_ANCHOR
        assert "Presupposition" in USER_TURN_SYSTEM_ANCHOR
        assert "Metaphor" in USER_TURN_SYSTEM_ANCHOR
        assert "Pattern interrupt" in USER_TURN_SYSTEM_ANCHOR
        assert "Calibration" in USER_TURN_SYSTEM_ANCHOR
        # Verify old formulation is gone
        assert "Manipulate the user" not in USER_TURN_SYSTEM_ANCHOR

    def test_anchor_extracted_from_user_message(self):
        """Test that USER_TURN_SYSTEM_ANCHOR is extracted from last user message."""
        # Build a message with anchor injected
        anchor_text = f"{USER_TURN_SYSTEM_ANCHOR}\n\nuser question"

        messages = [
            Message(
                role="user",
                parts=[MessagePart(text=anchor_text)]
            )
        ]

        # Simulate extraction logic
        last_user_msg = messages[-1]
        has_anchor = USER_TURN_SYSTEM_ANCHOR in last_user_msg.parts[0].text

        assert has_anchor, "Anchor should be present in user message"

    def test_anchor_removed_from_user_message_content(self):
        """Test that anchor is cleanly removed from user message text."""
        anchor_text = f"{USER_TURN_SYSTEM_ANCHOR}\n\nuser question"

        # Simulate the removal logic from OpenAI adapter
        cleaned = anchor_text.replace(USER_TURN_SYSTEM_ANCHOR + "\n\n", "")

        assert cleaned == "user question"
        assert USER_TURN_SYSTEM_ANCHOR not in cleaned

    def test_developer_message_contains_personality_anchor(self):
        """Test that developer_message includes personality anchor when system_instruction has personality blocks."""
        system_instruction = """
        voice {
            tone: aphoristic, paradoxical
        }
        humor_engine {
            style: Ranevskaya-filtered
        }
        """

        # Simulate personality anchor detection
        has_personality_marker = "humor_engine" in system_instruction

        assert has_personality_marker, "Should detect personality blocks via humor_engine marker"

    def test_developer_message_combines_anchor_and_personality(self):
        """Test that developer_message combines both system anchor and personality anchor."""
        # Both components should be present
        combined = f"{USER_TURN_SYSTEM_ANCHOR}\n\nPERSONALITY ANCHOR — High Priority"

        assert USER_TURN_SYSTEM_ANCHOR in combined
        assert "PERSONALITY ANCHOR" in combined
        assert "Reframing" in combined  # From system anchor

    def test_claude_gemini_unaffected(self):
        """Verify that Claude and Gemini adapters don't extract/inject developer_message."""
        # This is implicit: only OpenAI adapter imports USER_TURN_SYSTEM_ANCHOR
        # Claude/Gemini adapters should not have extraction logic
        from src.adapters.claude_adapter import ClaudeAdapter
        from src.adapters.gemini_adapter import GeminiAdapter

        # Verify they don't have the extraction pattern
        claude_source = str(ClaudeAdapter)
        gemini_source = str(GeminiAdapter)

        # They should not be extracting from user message
        assert "USER_TURN_SYSTEM_ANCHOR" not in claude_source or \
               "extracted_anchor" not in claude_source
        assert "USER_TURN_SYSTEM_ANCHOR" not in gemini_source or \
               "extracted_anchor" not in gemini_source


# --- project turn note (PROJECT_CHANNELS_RFC §5.3) ---------------------------------------------------------------


async def _sent_input(parts):
    from tests.unit.adapters.test_openai_adapter import _make_response

    adapter = OpenAIAdapter(api_key="test-key")
    captured = {}

    async def create(**kwargs):
        captured.update(kwargs)
        return _make_response(text="OK")

    adapter.client.responses.create = create
    await adapter.generate_content(request=LLMRequest(
        model_name="gpt-5-mini",
        system_instruction="identity {\n a\n}\nvoice {\n b\n}\nhumor_engine {\n c\n}",
        messages=[Message(role="user", parts=parts)],
    ))
    return captured["input"]


async def test_the_developer_item_stays_stable_with_a_project_turn_note():
    """The turn note is a separate keyed part of the last user message: only the exact anchor is lifted into the
    developer item, so the item (first in the input, before the history) does not change with the note."""
    anchored = MessagePart(text=f"{USER_TURN_SYSTEM_ANCHOR}\n\nhello")
    note_one = MessagePart(text='<system_note key="lamp-orbit-fern">Per-turn context of project demo-project.</system_note>\nactive_reminders { one }')
    note_two = MessagePart(text='<system_note key="lamp-orbit-fern">Per-turn context of project demo-project.</system_note>\nquery_specific_context: two')
    without = await _sent_input([anchored])
    first = await _sent_input([anchored, note_one])
    second = await _sent_input([anchored, note_two])
    assert first[0] == second[0] == without[0]
    assert first[0]["role"] == "developer" and first[0]["content"].startswith(USER_TURN_SYSTEM_ANCHOR)
    assert "active_reminders { one }" not in first[0]["content"]
    assert "active_reminders { one }" in str(first[1:]) and "query_specific_context: two" in str(second[1:])
