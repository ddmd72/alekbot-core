"""
Unit tests for ConversationHandler._resolve_session_mode.

Coverage:
  _resolve_session_mode
    - no binding                          → default SessionMode (full orchestrator flow)
    - a binding                           → stateless bound-channel mode
"""
from unittest.mock import MagicMock

from src.domain.channel_binding import ChannelBinding
from src.handlers.conversation_handler import ConversationHandler


def _make_handler() -> ConversationHandler:
    # _resolve_session_mode reads no instance state — every collaborator can be a
    # bare MagicMock(). Positional/required args mirror the minimal construction
    # pattern in test_conversation_handler_utils.py::_make_handler.
    return ConversationHandler(
        coordinator=MagicMock(),
        agent_factory=MagicMock(),
    )


class TestResolveSessionMode:

    def test_no_binding_returns_default_mode(self):
        handler = _make_handler()
        mode = handler._resolve_session_mode("C1", None, "slack")
        assert mode.is_bound is False
        assert mode.write_session is True

    def test_binding_without_companion_config_is_unchanged_stateless(self):
        handler = _make_handler()
        binding = ChannelBinding(
            channel_id="C1", agent_type="domain_researcher", intent="domain_research",
            created_by="user-1",
        )
        mode = handler._resolve_session_mode("C1", binding, "slack")
        assert mode.is_bound is True
        assert mode.route_intent == "domain_research"
        assert mode.write_session is False
        assert mode.history_source == "platform"
