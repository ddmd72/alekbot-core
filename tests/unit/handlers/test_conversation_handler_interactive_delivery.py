"""Unit test for ConversationHandler setting agent_context["interactive_delivery"].

Smart only offers draft_skill when this flag is true (Task 5). A normal (unbound)
conversational turn must carry it so the preview/save-command flow is reachable.
"""
from unittest.mock import AsyncMock, MagicMock

from src.domain.agent import AgentResponse
from src.domain.messaging import FileAttachment, MessageContext, SmartResponse
from src.domain.project_inbox import OWNER_TEXT_KEY, InboxWhose
from src.domain.project_inbox_sending import inbox_sender, provenance
from src.domain.project_proposal import ProjectPlaceKind
from src.locales import uk
from src.domain.settings import ConsolidationSettings
from src.handlers.conversation_handler import ConversationHandler


def _handler(response):
    session_store = MagicMock()
    session_store.append_messages_batch = AsyncMock()
    session_store.load_session = AsyncMock(return_value=None)
    factory = MagicMock()
    factory.ensure_agents_for_user = AsyncMock()
    factory.get_session_store = MagicMock(return_value=session_store)
    factory.user_repo.get_user = AsyncMock(return_value=None)
    coordinator = MagicMock()
    coordinator.route_message = AsyncMock(return_value=response)
    handler = ConversationHandler(
        coordinator=coordinator, agent_factory=factory,
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
    )
    return handler, coordinator


def _channel():
    ch = MagicMock()
    ch.channel_id = "C-001"
    ch.platform = "slack"
    for name in ("send_status", "send_message", "send_chunked_message", "update_message",
                 "send_rich_content", "update_status_with_phrase_and_dots"):
        setattr(ch, name, AsyncMock())
    ch.send_status_with_phrase = AsyncMock(return_value=("m1", "thinking"))
    ch.get_status_phrase = AsyncMock(return_value="processing")
    ch.max_message_length = 4000
    ch.supports_message_editing = True
    return ch


def _ctx():
    return MessageContext(text="hello", session_id="s", user_id="u", account_id="a",
                          attachments=[], metadata={})


async def test_interactive_delivery_set_for_a_normal_message():
    response = AgentResponse.success(task_id="t", agent_id="smart", result=SmartResponse(text="Hi."))
    handler, coordinator = _handler(response)

    await handler.handle_message(_ctx(), _channel())

    routed_message = coordinator.route_message.await_args.args[0]
    assert routed_message.context["interactive_delivery"] is True


async def test_the_owners_own_words_ride_the_turn_apart_from_its_parts():
    """PROJECT_INBOX_RFC §4.3: a quote handed to a project's inbox is checked against the owner's own message alone,
    which the handler puts under its own key; the parts may carry code-written text beside it."""
    response = AgentResponse.success(task_id="t", agent_id="smart", result=SmartResponse(text="Noted."))
    handler, coordinator = _handler(response)
    ctx = MessageContext(text="The roofing felt arrived today.", session_id="s", user_id="u", account_id="a",
                         attachments=[], metadata={})

    await handler.handle_message(ctx, _channel())

    context = coordinator.route_message.await_args.args[0].context
    assert context[OWNER_TEXT_KEY] == "The roofing felt arrived today."


async def test_a_file_sent_without_words_carries_no_words_of_his_so_a_quote_of_its_prompt_is_judgement():
    """PROJECT_INBOX_RFC §4.3: the prompt code writes for a file sent with no text is not the owner's; a quote of it
    makes an inbox item the sender's judgement."""
    response = AgentResponse.success(task_id="t", agent_id="smart", result=SmartResponse(text="Got the file."))
    handler, coordinator = _handler(response)
    ctx = MessageContext(text="", session_id="s", user_id="u", account_id="a", metadata={}, attachments=[
        FileAttachment(url="https://files.example.com/felt.pdf", mime_type="application/pdf", filename="felt.pdf")])

    channel = _channel()
    channel.download_file = AsyncMock(return_value=None)     # the file's own path is not what this test reads

    await handler.handle_message(ctx, channel)

    context = coordinator.route_message.await_args.args[0].context
    prompt = uk.FILE_FALLBACK_PDF
    assert ctx.text == prompt and context[OWNER_TEXT_KEY] == ""
    marked = provenance(inbox_sender(ProjectPlaceKind.PRIMARY, context, "u", "f"), prompt)
    assert (marked.whose, marked.quote) == (InboxWhose.SENDER_JUDGEMENT, "")
