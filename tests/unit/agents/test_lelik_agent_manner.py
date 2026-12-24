"""LelikAgent.session_config carries the manner's slots (decisions/lelik_manner.md) only on the plain companion call on
xAI of a user whose manner follows the talk."""
import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agents.lelik_agent import LelikAgent
from src.domain.lelik_context import LelikContext
from src.domain.voice_manner import MANNER_FIELD, persona_slots
from src.domain.voice_mode import VoiceMode
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from tests.support.prompt_render import render_static

PROMPT = render_static("lelik_xai")


async def _config(provider: str = "xai", mode: VoiceMode = VoiceMode.LELIK, prompt: str = PROMPT, **flag) -> dict:
    prompt_builder = AsyncMock()
    prompt_builder.build_for_agent.return_value = prompt
    persona = AsyncMock()
    persona.assemble.return_value = LelikContext(biographical_facts=[], conversation_history=[])
    agent = LelikAgent(
        config=MagicMock(agent_id="lelik_agent_user-1"), telephony=AsyncMock(), from_number="+1",
        status_callback_url="https://x/voice/status", prompt_builder=prompt_builder, persona=persona,
        voice_profile=VOICE_PROVIDER_PROFILES[provider], **flag)
    return await agent.session_config(user_id="user-1", account_id="account-1", mode=mode)


async def test_a_listed_users_companion_call_on_xai_carries_the_slots_of_its_own_prompt():
    config = await _config(manner_follows_talk=True)
    assert config[MANNER_FIELD] == persona_slots(PROMPT).to_dict()
    assert config["instructions"] == PROMPT


@pytest.mark.parametrize("kwargs", [
    {}, {"manner_follows_talk": False},
    {"manner_follows_talk": True, "provider": "openai"},
    {"manner_follows_talk": True, "mode": VoiceMode.INTERPRETER},
    {"manner_follows_talk": True, "mode": VoiceMode.TUTOR},
])
async def test_every_other_call_carries_none(kwargs):
    assert MANNER_FIELD not in await _config(**kwargs)


async def test_a_prompt_without_the_slots_keeps_one_manner_with_one_warning(caplog):
    with caplog.at_level(logging.WARNING):
        config = await _config(prompt="PROMPT", manner_follows_talk=True)
    assert MANNER_FIELD not in config
    assert len([r for r in caplog.records if "LelikManner" in r.getMessage()]) == 1
