"""The user guide's content per language (`src/locales/user_guide/`): every registered language has English's
structure, so the three renderings (chat file, help answer, web page) show the same guide in each language."""
import re
from dataclasses import fields, is_dataclass
from typing import Any, Iterator

import pytest

from src.domain.user_guide import (
    SECTION_IDS, CaseDiagram, CommandList, PlaceCards, SignalCards, Table, UserGuide, render_markdown,
)
from src.locales.user_guide import GUIDES, available_languages, guide_for

_LANGUAGES = available_languages()
_EN = GUIDES["en"]


def _texts(value: Any) -> Iterator[str]:
    """Every string inside a guide object (dataclass fields and tuples), the block kind excluded."""
    if isinstance(value, str):
        yield value
    elif is_dataclass(value) and not isinstance(value, type):
        for f in fields(value):
            yield from _texts(getattr(value, f.name))
    elif isinstance(value, tuple):
        for item in value:
            yield from _texts(item)


def _shape(guide: UserGuide) -> list[Any]:
    """Section ids and emoji, block kinds in order, item/row/card counts, command strings, phrase presence."""
    shape: list[Any] = []
    for s in guide.sections:
        blocks: list[Any] = []
        for b in s.blocks:
            if isinstance(b, (PlaceCards, SignalCards)):
                extra: Any = len(b.cards)
            elif isinstance(b, Table):
                extra = (len(b.headers), len(b.rows))
            elif isinstance(b, CommandList):
                extra = tuple(c.command for c in b.commands)
            elif isinstance(b, CaseDiagram):
                extra = (len(b.center_lines), len(b.chat_lines), len(b.reminder_lines))
            else:
                extra = len(getattr(b, "items", ()))
            if isinstance(b, SignalCards):
                extra = (extra, tuple(c.phrase is None for c in b.cards))
            if isinstance(b, PlaceCards):
                extra = (extra, tuple(c.emoji for c in b.cards))
            blocks.append((b.kind, extra))
        shape.append((s.id, s.emoji, blocks))
    return shape


def test_section_ids_are_the_fixed_anchors_in_order():
    assert SECTION_IDS == ("why", "memory", "chats", "projects", "skills", "workspace", "cases", "workers", "search",
                           "improve", "commands")


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_language_has_the_fixed_sections_and_its_own_code(lang):
    guide = GUIDES[lang]
    assert tuple(s.id for s in guide.sections) == SECTION_IDS
    assert guide.language == lang
    assert all(t.strip() for t in _texts(guide)), f"{lang} has an empty text"


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_language_matches_the_english_structure(lang):
    assert _shape(GUIDES[lang]) == _shape(_EN)


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_texts_use_only_bold_and_code_marks(lang):
    for text in _texts(GUIDES[lang]):
        for char in "#[<|":
            assert char not in text, f"{lang}: {char!r} in {text!r}"
        assert text.count("`") % 2 == 0, f"{lang}: unbalanced backtick in {text!r}"
        assert text.count("**") % 2 == 0, f"{lang}: unbalanced bold in {text!r}"
        assert "*" not in re.sub(r"\*\*", "", text), f"{lang}: a lone * in {text!r}"


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_file_link_line_takes_the_page_url(lang):
    line = GUIDES[lang].chrome.file_link_line
    assert "{url}" in line
    md = render_markdown(GUIDES[lang], page_url="https://example.com/guide")
    assert md.rstrip("\n").endswith(line.format(url="https://example.com/guide"))


def test_english_command_list_carries_the_guide_command_after_help():
    commands = next(b for b in _EN.sections[-1].blocks if isinstance(b, CommandList)).commands
    names = [c.command for c in commands]
    assert names[names.index("$help") + 1] == "$guide"


@pytest.mark.parametrize("code, expected", [("en", "en"), ("EN", "en"), (" en ", "en"), ("zz", "en"), ("", "en")])
def test_guide_for_picks_the_language_case_insensitively_with_english_fallback(code, expected):
    assert guide_for(code) is GUIDES[expected]


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_guide_for_returns_each_registered_language(lang):
    assert guide_for(lang.upper()) is GUIDES[lang]
