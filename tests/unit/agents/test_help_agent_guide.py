"""HelpAgent's answer is the capabilities catalog plus the English guide; section addresses only when a page is wired."""
from unittest.mock import MagicMock

from src.agents.help_agent import HelpAgent
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage
from src.domain.user_guide import SECTION_IDS
from src.locales.user_guide import guide_for
from src.utils.capabilities import CAPABILITIES_TEXT

_PAGE = "https://bot.example.test/cabinet/help/guide"


async def _result(page_url) -> str:
    agent = HelpAgent(AgentConfig(agent_id="help_agent_u1", agent_type="help"), guide_page_url=page_url)
    msg = MagicMock(spec=AgentMessage)
    msg.task_id = "t1"
    msg.intent = AgentIntent.QUERY
    return (await agent.execute(msg)).result


async def test_result_starts_with_the_catalog_and_holds_the_english_guide():
    text = await _result(_PAGE)
    assert text.startswith(CAPABILITIES_TEXT + "\n---\n\n")
    guide = guide_for("en")
    assert f"# {guide.title}" in text
    for section in guide.sections:
        assert section.title in text


async def test_every_section_has_an_address_when_the_page_is_wired():
    text = await _result(_PAGE)
    for section_id in SECTION_IDS:
        assert f"{_PAGE}#{section_id}" in text
    assert f"- {guide_for('en').title}: {_PAGE}\n" in text


async def _second_part(page_url) -> str:
    return (await _result(page_url))[len(CAPABILITIES_TEXT) + len("\n---\n\n"):]


async def test_no_addresses_without_a_page():
    text = await _result(None)
    assert "http" not in await _second_part(None)
    assert "/help/guide" not in text
    assert "#why" not in text


async def test_preface_differs_per_url_value_and_names_the_guide_command_in_both():
    with_page = (await _second_part(_PAGE)).split("\n\n# ", 1)[0]
    without = (await _second_part(None)).split("\n\n# ", 1)[0]
    assert "address" in with_page
    assert "address" not in without and "page" not in without
    assert "`$guide`" in with_page and "`$guide`" in without
