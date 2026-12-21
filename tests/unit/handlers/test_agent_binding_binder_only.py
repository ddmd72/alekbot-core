"""`$agent off` and a rebind belong to the user who bound the agent; a binding with no binder recorded belongs to the
account's owner. Alex (owner, binder), Robin and Kim are whitelisted members of one account."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_channel_binding_adapter import FirestoreChannelBindingAdapter
from src.domain.channel_binding import ChannelBinding
from src.domain.language import LanguageCode
from src.domain.messaging import MessageContext
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.infrastructure.agent_manifest import DOMAIN_RESEARCHER, WEB_SEARCH
from src.infrastructure.agent_registry import AgentRegistry
from src.services.channel_binding_service import ChannelBindingService
from src.services.localization_service import LocalizationService

_LOC = LocalizationService(FileLocalizationAdapter())
CHANNEL = "C0SHARED"
ALEX, ROBIN, KIM = "u-alex", "u-robin", "u-kim"


def _text(message: UIMessage, **fmt) -> str:
    return _LOC.get_ui_string(LanguageCode.EN, message).format(**fmt)


@pytest.fixture
def world(kit_db):
    adapter = FirestoreChannelBindingAdapter(kit_db(), SimpleNamespace(firestore_collection_prefix="eval_"))
    registry = AgentRegistry()
    registry.register(WEB_SEARCH)
    registry.register(DOMAIN_RESEARCHER)
    coordinator = MagicMock()
    coordinator._registry = registry
    coordinator.is_intent_available = AsyncMock(return_value=True)
    people = {ALEX: SimpleNamespace(display_name="Alex Doe"), ROBIN: SimpleNamespace(display_name="Robin")}
    factory = MagicMock()
    factory.user_repo.get_user = AsyncMock(side_effect=lambda uid: people.get(uid))
    accounts = MagicMock()
    accounts.get_account = AsyncMock(return_value=SimpleNamespace(owner_user_ids=lambda: [ALEX]))
    handler = ConversationHandler(coordinator=coordinator, agent_factory=factory, localization=_LOC,
                                  channel_binding_service=ChannelBindingService(adapter),
                                  commands=CommandServices(accounts=accounts))
    return SimpleNamespace(adapter=adapter, handler=handler)


async def _say(world, user: str, arg: str) -> str:
    channel = MagicMock()
    channel.send_message = AsyncMock()
    context = MessageContext(text=f"$agent {arg}", session_id=f"{user}:{CHANNEL}", user_id=user, account_id="a1",
                             language="en", metadata={"channel": CHANNEL, "platform": "slack"})
    await world.handler._handle_agent_command(f"agent {arg}", context, channel)
    return channel.send_message.await_args_list[0].args[0]


async def test_the_binder_unbinds_and_rebinds(world):
    assert (await _say(world, ALEX, "web_search")).startswith("Channel bound to `web_search`")
    assert (await _say(world, ALEX, "domain_researcher")).startswith("Channel bound to `domain_researcher`")
    assert (await world.adapter.get(CHANNEL)).created_by == ALEX
    assert await _say(world, ALEX, "off") == "Channel unbound. Normal routing restored."
    assert await world.adapter.get(CHANNEL) is None


async def test_another_member_can_neither_unbind_nor_rebind(world):
    await _say(world, ALEX, "web_search")
    refusal = _text(UIMessage.AGENT_BINDING_BINDER_ONLY, name="Alex Doe")
    assert await _say(world, ROBIN, "off") == refusal
    assert await _say(world, ROBIN, "domain_researcher") == refusal
    stored = await world.adapter.get(CHANNEL)
    assert (stored.agent_type, stored.created_by) == ("web_search", ALEX)


async def test_the_refusal_without_a_known_binder_name_stays_polite(world):
    await world.adapter.save(ChannelBinding(CHANNEL, "web_search", "web_search", created_by=KIM))
    assert await _say(world, ROBIN, "off") == _text(UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED)
    assert (await world.adapter.get(CHANNEL)).created_by == KIM


async def test_status_and_list_stay_open_to_every_member(world):
    await _say(world, ALEX, "web_search")
    assert "bound to `web_search`" in await _say(world, ROBIN, "")
    assert "Available agents" in await _say(world, ROBIN, "list")


async def test_a_binding_with_no_binder_is_changed_by_the_account_owner_only(world):
    await world.adapter.save(ChannelBinding(CHANNEL, "web_search", "web_search", created_by=""))
    assert await _say(world, ROBIN, "off") == _text(UIMessage.AGENT_BINDING_OWNER_ONLY)
    assert await _say(world, ALEX, "domain_researcher") == (
        "Channel bound to `domain_researcher` (intent: `domain_research`). "
        "All messages will go directly to this agent.\nUse `$agent off` to unbind.")
    assert (await world.adapter.get(CHANNEL)).created_by == ALEX   # the next bind records the binder
    assert await _say(world, ROBIN, "off") == _text(UIMessage.AGENT_BINDING_BINDER_ONLY, name="Alex Doe")


async def test_a_stored_document_with_no_created_by_field_reads_as_no_binder(world, kit_db):
    db = kit_db()
    adapter = FirestoreChannelBindingAdapter(db, SimpleNamespace(firestore_collection_prefix="eval_"))
    await adapter._collection.document("C0OLD").set(
        {"channel_id": "C0OLD", "agent_type": "web_search", "intent": "web_search"})
    assert (await adapter.get("C0OLD")).created_by == ""


async def test_a_failed_binder_lookup_refuses_and_leaves_the_binding_as_it_is(world):
    await world.adapter.save(ChannelBinding(CHANNEL, "web_search", "web_search", created_by=KIM))
    world.handler.agent_factory.user_repo.get_user.side_effect = RuntimeError("store unavailable")
    assert await _say(world, ROBIN, "off") == _text(UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED)
    assert await _say(world, ROBIN, "domain_researcher") == _text(UIMessage.AGENT_BINDING_BINDER_ONLY_UNNAMED)
    stored = await world.adapter.get(CHANNEL)
    assert (stored.agent_type, stored.created_by) == ("web_search", KIM)
