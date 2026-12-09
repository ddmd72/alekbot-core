"""HelpAgent's answer is the capabilities catalog plus the English guide; section addresses only when a page is wired."""
from unittest.mock import MagicMock

from src.agents.help_agent import HelpAgent
from src.domain.agent import AgentConfig, AgentIntent, AgentMessage
from src.domain.user_guide import SECTION_IDS, GuideGroup, Paragraph
from src.locales.user_guide import guide_for
from src.utils.capabilities import CAPABILITIES_TEXT

_PAGE = "https://bot.example.test/cabinet/help/guide"


async def _result(page_url) -> str:
    agent = HelpAgent(AgentConfig(agent_id="help_agent_u1", agent_type="help"), guide_page_url=page_url)
    msg = MagicMock(spec=AgentMessage)
    msg.task_id = "t1"
    msg.intent = AgentIntent.QUERY
    msg.context = {}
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


async def _result_in(language, page_url=_PAGE) -> str:
    agent = HelpAgent(AgentConfig(agent_id="help_agent_u1", agent_type="help"), guide_page_url=page_url)
    msg = MagicMock(spec=AgentMessage)
    msg.task_id = "t1"
    msg.intent = AgentIntent.QUERY
    msg.context = {} if language is None else {"ui_language": language}
    return (await agent.execute(msg)).result


async def test_every_address_carries_the_ui_language_before_the_anchor():
    text = await _result_in("fr")
    assert f"- {guide_for('en').title}: {_PAGE}?lang=fr\n" in text
    for section_id in SECTION_IDS:
        assert f"{_PAGE}?lang=fr#{section_id}" in text
    assert f"{_PAGE}#" not in text


async def test_an_unknown_or_missing_language_adds_no_lang_parameter():
    for language in (None, "xx", "", 7):
        text = await _result_in(language)
        assert "?lang=" not in text
        assert f"{_PAGE}#why" in text


async def test_a_lang_without_a_page_adds_nothing():
    assert "?lang=" not in await _result_in("uk", page_url=None)


def _expected_addresses(section) -> list[str]:
    """After the section's line: per part (a group with an id) its own line, then one line per subsection."""
    lines: list[str] = []
    for part in section.parts:
        if isinstance(part, GuideGroup) and part.id is not None:
            lines.append(f"- {section.title} › {part.title}: {_PAGE}?lang=fr#{section.id}/{part.id}")
        for sub in (part.subsections if isinstance(part, GuideGroup) else (part,)):
            lines.append(f"- {section.title} › {sub.title}: {_PAGE}?lang=fr#{section.id}/{sub.id}")
    return lines


async def test_every_subsection_and_every_part_has_its_own_address_after_its_section():
    text = await _result_in("fr")
    guide = guide_for("en")
    lines = text.splitlines()
    for section in guide.sections:
        section_line = lines.index(f"- {section.title}: {_PAGE}?lang=fr#{section.id}")
        expected = _expected_addresses(section)
        assert lines[section_line + 1:section_line + 1 + len(expected)] == expected
        for sub in section.subsections():
            assert f"- {section.title} › {sub.title}: {_PAGE}?lang=fr#{section.id}/{sub.id}" in lines
    projects = next(s for s in guide.sections if s.id == "projects")
    assert len(projects.subsections()) == 23 and len(projects.groups()) == 4


async def test_an_unlinked_group_label_has_no_address(monkeypatch):
    """A group without an id is a label only: its subsections follow the section's line directly."""
    import dataclasses

    import src.agents.help_agent as help_agent_module
    guide = guide_for("en")
    memory = next(s for s in guide.sections if s.id == "memory")
    subs = memory.subsections()
    labelled = dataclasses.replace(memory, parts=(GuideGroup(title="Label only", subsections=subs[:2]), *subs[2:]))
    patched = dataclasses.replace(guide, sections=tuple(labelled if s.id == "memory" else s for s in guide.sections))
    monkeypatch.setattr(help_agent_module, "guide_for", lambda _lang: patched)
    lines = (await _result_in("fr")).splitlines()
    section_line = lines.index(f"- {memory.title}: {_PAGE}?lang=fr#memory")
    expected = [f"- {memory.title} › {sub.title}: {_PAGE}?lang=fr#memory/{sub.id}" for sub in subs]
    assert lines[section_line + 1:section_line + 1 + len(expected)] == expected
    assert not any("› Label only:" in line for line in lines)


async def test_how_a_project_works_has_its_address_first_in_the_how_part():
    lines = (await _result_in("fr")).splitlines()
    projects = next(s for s in guide_for("en").sections if s.id == "projects")
    how = next(g for g in projects.groups() if g.id == "how")
    at = lines.index(f"- {projects.title} › {how.title}: {_PAGE}?lang=fr#projects/how")
    assert lines[at + 1] == f"- {projects.title} › {how.subsections[0].title}: {_PAGE}?lang=fr#projects/manager"


async def test_the_answer_carries_the_text_folded_under_more_of_a_section_and_of_a_subsection():
    text = await _result(_PAGE)
    guide = guide_for("en")
    folded = [b.text for s in guide.sections for b in s.more if isinstance(b, Paragraph)]
    folded += [b.text for s in guide.sections for sub in s.subsections() for b in sub.more if isinstance(b, Paragraph)]
    assert folded and all(paragraph in text for paragraph in folded)
    assert any(s.more for s in guide.sections)


async def test_every_part_has_its_own_address_right_before_its_subsections():
    text = await _result_in("fr")
    lines = text.splitlines()
    projects = next(s for s in guide_for("en").sections if s.id == "projects")
    expected = [f"- {projects.title}: {_PAGE}?lang=fr#projects"]
    for part in projects.groups():
        expected.append(f"- {projects.title} › {part.title}: {_PAGE}?lang=fr#projects/{part.id}")
        expected.extend(f"- {projects.title} › {sub.title}: {_PAGE}?lang=fr#projects/{sub.id}"
                        for sub in part.subsections)
    start = lines.index(expected[0])
    assert lines[start:start + len(expected)] == expected
    assert len(projects.groups()) == 4
