"""`$agent`'s two binding writes are conditional (PROJECT_CHANNELS_RFC §5.6): over the real binding adapter on the
evaluating Firestore fake, a project binding written between the lock check and the write survives and the command
answers that the channel is a project's workroom."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_channel_binding_adapter import FirestoreChannelBindingAdapter
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.language import LanguageCode
from src.domain.messaging import MessageContext
from src.domain.ui_messages import UIMessage
from src.handlers.conversation_handler import ConversationHandler
from src.infrastructure.agent_manifest import DOMAIN_RESEARCHER, WEB_SEARCH
from src.infrastructure.agent_registry import AgentRegistry
from src.services.channel_binding_service import ChannelBindingService
from src.services.localization_service import LocalizationService

_LOC = LocalizationService(FileLocalizationAdapter())
CHANNEL = "C0AGENT"
LOCKED = _LOC.get_ui_string(LanguageCode.EN, UIMessage.PROJECT_CHANNEL_BINDING_LOCKED)
PROJECT = ChannelBinding(channel_id=CHANNEL, agent_type=BINDING_KIND_PROJECT, intent=BINDING_KIND_PROJECT,
                         created_by="u1", kind=BINDING_KIND_PROJECT, project_slug="demo-project")


class Racing(FirestoreChannelBindingAdapter):
    """The real adapter; a project binding is written right before the conditional write when `race` is set."""
    race = False

    async def _project_now(self) -> None:
        if self.race:
            await self.save(PROJECT)

    async def bind_if_absent(self, binding, *, replaceable_kind=None):
        await self._project_now()
        return await super().bind_if_absent(binding, replaceable_kind=replaceable_kind)

    async def unbind_if(self, channel_id, *, kind, owner=None, slug=None):
        await self._project_now()
        return await super().unbind_if(channel_id, kind=kind, owner=owner, slug=slug)


@pytest.fixture
def world(kit_db):
    adapter = Racing(kit_db(), SimpleNamespace(firestore_collection_prefix="eval_"))
    registry = AgentRegistry()
    registry.register(WEB_SEARCH)
    registry.register(DOMAIN_RESEARCHER)
    coordinator = MagicMock()
    coordinator._registry = registry
    coordinator.is_intent_available = AsyncMock(return_value=True)
    handler = ConversationHandler(coordinator=coordinator, agent_factory=MagicMock(), localization=_LOC,
                                  channel_binding_service=ChannelBindingService(adapter))
    return SimpleNamespace(adapter=adapter, handler=handler)


async def _agent(world, arg: str) -> str:
    channel = MagicMock()
    channel.send_message = AsyncMock()
    context = MessageContext(text=f"$agent {arg}", session_id=f"u1:{CHANNEL}", user_id="u1", account_id="a1",
                             language="en", metadata={"channel": CHANNEL, "platform": "slack"})
    await world.handler._handle_agent_command(f"agent {arg}", context, channel)
    return channel.send_message.await_args_list[0].args[0]


async def test_agent_binds_a_free_channel_and_rebinds_an_agent_channel(world):
    assert (await _agent(world, "web_search")).startswith("Channel bound to `web_search`")
    assert (await world.adapter.get(CHANNEL)).agent_type == "web_search"
    assert (await _agent(world, "domain_researcher")).startswith("Channel bound to `domain_researcher`")
    assert (await world.adapter.get(CHANNEL)).agent_type == "domain_researcher"


async def test_a_project_binding_written_before_the_bind_survives(world):
    world.adapter.race = True
    assert await _agent(world, "web_search") == LOCKED
    assert await world.adapter.get(CHANNEL) == PROJECT


async def test_agent_off_unbinds_an_agent_channel_and_answers_as_before_on_a_free_one(world):
    await _agent(world, "web_search")
    assert await _agent(world, "off") == "Channel unbound. Normal routing restored."
    assert await world.adapter.get(CHANNEL) is None
    assert await _agent(world, "off") == "Channel unbound. Normal routing restored."


async def test_a_project_binding_written_before_the_unbind_survives(world):
    await _agent(world, "web_search")
    world.adapter.race = True
    assert await _agent(world, "off") == LOCKED
    assert await world.adapter.get(CHANNEL) == PROJECT
