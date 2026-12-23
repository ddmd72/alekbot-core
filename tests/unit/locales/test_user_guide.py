"""The user guide's content per language (`src/locales/user_guide/`): every registered language has English's
structure, so the three renderings (chat file, help answer, web page) show the same guide in each language."""
import re
from dataclasses import fields, is_dataclass
from typing import Any, Iterator

import pytest

from src.domain.moment_vocabulary import MODES, ContourType
from src.domain.user_guide import (
    PROJECTS_SECTION_ID, SECTION_IDS, CaseDiagram, CommandList, GuideGroup, GuideSection, ModeGrid, Paragraph,
    PlaceCards, SignalCards, Table, UserGuide, render_markdown,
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
    assert SECTION_IDS == ("why", "connect", "memory", "chats", "iphone", "projects", "skills", "workspace", "cases",
                           "workers", "search", "improve", "commands")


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


# --- Subsections, the home view's texts and the Projects split. ---

def _structure(guide: UserGuide) -> list[Any]:
    """Per section its parts (subsection ids, groups with their subsection ids), then every link target and the
    common commands."""
    parts = [(s.id, [("group", tuple(sub.id for sub in p.subsections)) if isinstance(p, GuideGroup)
                     else ("subsection", p.id) for p in s.parts]) for s in guide.sections]
    return [parts, [link.to for link in guide.start], [qa.to for qa in guide.quick_answers], guide.common_commands]


def test_english_splits_projects_into_four_fixed_parts_and_the_main_rule_as_its_intro():
    projects = next(s for s in _EN.sections if s.id == PROJECTS_SECTION_ID)
    assert [(type(p).__name__, p.id, tuple(s.id for s in p.subsections)) for p in projects.parts] == [
        ("GuideGroup", "how", ("manager", "why", "storage", "types", "modes", "modules", "subprojects")),
        ("GuideGroup", "start", ("before", "by-talking", "by-command", "recipe-shed", "recipe-garden")),
        ("GuideGroup", "say", ("phrases", "lead", "from-other-chats", "brief", "model", "status", "people",
                               "recipe-return", "recipe-model")),
        ("GuideGroup", "reference", ("commands", "finish", "recipe-close")),
    ]
    assert [p.title for p in projects.parts if isinstance(p, GuideGroup)] == [
        "How it works", "Start", "What to tell the bot", "Reference"]
    # The main rule is no longer a subsection: it is the section's intro, shown atop each part.
    assert [type(b).__name__ for b in projects.blocks] == ["Paragraph"]
    assert projects.blocks[0].text.startswith(
        "**There is one way to change something in a project: say it in words in the project's channel.**")
    connect = next(s for s in _EN.sections if s.id == "connect")
    assert [(type(p).__name__, p.id) for p in connect.parts] == [
        ("GuideSubsection", sub_id)
        for sub_id in ("slack-dm", "slack-channels", "slash-commands", "primary", "telegram", "problems")]
    # Sections split as intro blocks + subsections: the intro stays, the parts are plain subsections in this order.
    split = {
        "memory": ("questions", "from-assistants", "your-data"),
        "chats": ("voice", "language", "geo", "calls"),
        "iphone": ("install", "calls", "notes", "action-button", "siri", "problems"),
        "workspace": ("reminders", "make"),
        "search": ("mail", "attachments", "drive", "file-notes"),
    }
    for section_id, sub_ids in split.items():
        section = next(s for s in _EN.sections if s.id == section_id)
        assert section.blocks, section_id
        assert [(type(p).__name__, p.id) for p in section.parts] == [("GuideSubsection", i) for i in sub_ids]
    assert all(not s.parts for s in _EN.sections if s.id not in (PROJECTS_SECTION_ID, "connect", *split))
    assert _EN.common_commands == ("$help", "$guide", "$consolidate", "$skill list", "$new", "$primary")


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_language_has_the_english_subsections_groups_targets_and_common_commands(lang):
    assert _structure(GUIDES[lang]) == _structure(_EN)


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_section_has_a_summary_and_the_home_view_its_texts(lang):
    guide = GUIDES[lang]
    assert len(guide.start) == 5 and len(guide.quick_answers) == len(_EN.quick_answers) > 0
    texts = ([s.summary for s in guide.sections] + [x for link in guide.start for x in (link.title, link.text)]
             + [x for qa in guide.quick_answers for x in (qa.question, qa.answer)])
    for text in texts:
        assert text.strip(), f"{lang}: an empty home or summary text"
        assert not re.search(r"[#\[<|]", text), f"{lang}: {text!r}"
        assert text.count("`") % 2 == 0 and text.count("**") % 2 == 0, f"{lang}: {text!r}"
        assert "*" not in text.replace("**", ""), f"{lang}: {text!r}"


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_search_labels_carry_their_placeholders(lang):
    chrome = GUIDES[lang].chrome
    assert "{n}" in chrome.found and chrome.found.format(n=3) != chrome.found
    assert "{q}" in chrome.nothing_found and "word" in chrome.nothing_found.format(q="word")


_HEADING = re.compile(r"^\*\*[^*]+\*\*$")


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_no_body_keeps_a_heading_shaped_paragraph(lang):
    """A bold-only paragraph is a heading, and a heading must be a subsection; a bold lead-in ending in a full stop
    ("**After that, every time.**") is a paragraph."""
    for section in GUIDES[lang].sections:
        bodies = [section.blocks] + [sub.blocks for sub in section.subsections()]
        for block in (b for body in bodies for b in body):
            if isinstance(block, Paragraph):
                assert not (_HEADING.match(block.text) and not block.text.endswith(".**")), (lang, block.text)


# --- The "Connecting the bot" section. ---

_CONNECT_SUBSECTIONS = ["slack-dm", "slack-channels", "slash-commands", "primary", "telegram", "problems"]


def _connect(guide: UserGuide) -> GuideSection:
    return next(s for s in guide.sections if s.id == "connect")


def _connect_shape(guide: UserGuide) -> list[Any]:
    """Per subsection of `connect`: its id, its block kinds and each block's item or row count."""
    return [(sub.id, [(b.kind, len(getattr(b, "rows", getattr(b, "items", ())))) for b in sub.blocks])
            for sub in _connect(guide).subsections()]


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_connect_sits_between_why_and_memory_with_its_fixed_subsections(lang):
    guide = GUIDES[lang]
    ids = [s.id for s in guide.sections]
    assert ids.index("connect") == ids.index("why") + 1 == ids.index("memory") - 1
    connect = _connect(guide)
    assert connect.summary.strip() and connect.parts
    assert all(not isinstance(p, GuideGroup) for p in connect.parts)
    assert [sub.id for sub in connect.subsections()] == _CONNECT_SUBSECTIONS
    assert all(sub.title.strip() and sub.blocks for sub in connect.subsections())


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_connect_has_the_english_structure_block_by_block(lang):
    assert _connect_shape(GUIDES[lang]) == _connect_shape(_EN)


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_the_quick_answer_on_adding_the_bot_to_a_channel_lands_on_its_subsection(lang):
    guide = GUIDES[lang]
    answers = [qa for qa in guide.quick_answers if qa.to == "connect/slack-channels"]
    assert len(answers) == 1 and "/invite" in answers[0].answer
    section, subsection = guide.target(answers[0].to)
    assert section.id == "connect" and subsection is not None and subsection.id == "slack-channels"


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_start_connects_the_bot_right_before_the_cabinet_step(lang):
    targets = [link.to for link in GUIDES[lang].start]
    assert targets.count("connect") == 1
    assert targets.index("connect") + 1 == targets.index("commands")
    assert render_markdown(GUIDES[lang]).count("🔌 ") >= 2   # the start step's target and the section heading


# --- Projects in four parts. ---

_PART_IDS = ("how", "start", "say", "reference")


def _projects(guide: UserGuide) -> GuideSection:
    return next(s for s in guide.sections if s.id == PROJECTS_SECTION_ID)


def _parts_of(guide: UserGuide) -> list[tuple[Any, tuple[str, ...]]]:
    return [(g.id, tuple(sub.id for sub in g.subsections)) for g in _projects(guide).groups()]


def _splits(guide: UserGuide) -> list[tuple[str, int, int]]:
    """Per Projects subsection: its id, how many blocks show and how many fold under "More"."""
    return [(sub.id, len(sub.blocks), len(sub.more)) for sub in _projects(guide).subsections()]


def _card_targets(guide: UserGuide) -> list[Any]:
    return [card.to for sub in _projects(guide).subsections() for block in sub.blocks + sub.more
            if isinstance(block, SignalCards) for card in block.cards]


def test_english_projects_is_made_of_four_parts_holding_every_subsection_once():
    projects = _projects(_EN)
    assert projects.tabbed and projects.blocks
    assert tuple(part_id for part_id, _ in _parts_of(_EN)) == _PART_IDS
    held = [sub_id for _, sub_ids in _parts_of(_EN) for sub_id in sub_ids]
    assert len(held) == len(set(held)) == 24
    assert set(held).isdisjoint(_PART_IDS)
    assert all(g.title.strip() and (g.summary or "").strip() for g in projects.groups())


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_language_has_the_english_parts_with_the_same_subsections_in_each(lang):
    assert _parts_of(GUIDES[lang]) == _parts_of(_EN)
    assert _projects(GUIDES[lang]).tabbed


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_language_folds_the_same_blocks_under_more_and_links_the_same_signal_cards(lang):
    assert _splits(GUIDES[lang]) == _splits(_EN)
    assert _card_targets(GUIDES[lang]) == _card_targets(_EN)


def test_projects_signal_cards_link_places_of_projects_and_some_have_more_to_read():
    targets = _card_targets(_EN)
    assert any(targets)
    for to in filter(None, targets):
        section, place = _EN.target(to)
        assert section.id == PROJECTS_SECTION_ID and place is not None, to


def _all_splits(guide: UserGuide) -> list[tuple[str, int, int]]:
    """Per section and per subsection of the whole guide: its place, how many blocks show, how many fold under More."""
    splits: list[tuple[str, int, int]] = []
    for section in guide.sections:
        splits.append((section.id, len(section.blocks), len(section.more)))
        splits.extend((f"{section.id}/{sub.id}", len(sub.blocks), len(sub.more)) for sub in section.subsections())
    return splits


def _all_card_targets(guide: UserGuide) -> list[Any]:
    blocks = [b for s in guide.sections for b in s.blocks + s.more]
    blocks += [b for s in guide.sections for sub in s.subsections() for b in sub.blocks + sub.more]
    return [card.to for b in blocks if isinstance(b, SignalCards) for card in b.cards]


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_every_language_folds_the_same_blocks_under_more_in_every_section_and_links_the_same_cards(lang):
    assert _all_splits(GUIDES[lang]) == _all_splits(_EN)
    assert _all_card_targets(GUIDES[lang]) == _all_card_targets(_EN)


def test_every_section_and_subsection_keeps_a_visible_lead_and_the_other_sections_fold_some_text():
    for place, shown, _folded in _all_splits(_EN):
        assert shown > 0, place
    folded = {place for place, _shown, more in _all_splits(_EN) if more and not place.startswith("projects")}
    assert {"connect", "memory", "chats", "search", "workspace/reminders", "search/drive"} <= folded


def test_every_signal_card_of_improve_links_the_place_that_explains_it():
    improve = next(s for s in _EN.sections if s.id == "improve")
    cards = [card for b in improve.blocks + improve.more if isinstance(b, SignalCards) for card in b.cards]
    assert cards and all(card.to for card in cards)
    for card in cards:
        section, _place = _EN.target(card.to)
        assert section.id not in ("improve", PROJECTS_SECTION_ID), card.to


def _first_of_how(guide: UserGuide):
    return next(g for g in _projects(guide).groups() if g.id == "how").subsections[0]


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_how_a_project_works_opens_the_how_part_and_has_its_quick_answer(lang):
    manager = _first_of_how(GUIDES[lang])
    assert manager.id == "manager" and manager.title.strip() and manager.blocks and manager.more

    def shape(sub):
        return [(b.kind, len(getattr(b, "items", ()))) for b in sub.blocks + sub.more]

    assert shape(manager) == shape(_first_of_how(_EN))
    answers = [qa for qa in GUIDES[lang].quick_answers if qa.to == "projects/manager"]
    assert len(answers) == 1 and answers[0].question.strip() and answers[0].answer.strip()


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_projects_open_with_how_it_works_then_start_say_and_reference(lang):
    """How it works is the first part, so `#projects` lands on it; the chat file and the help answer read the same
    order."""
    projects = _projects(GUIDES[lang])
    assert [g.id for g in projects.groups()] == ["how", "start", "say", "reference"]
    assert projects.groups()[0].subsections[0].id == "manager"
    md = render_markdown(GUIDES[lang])
    titles = [f"### {g.title}\n" for g in projects.groups()]
    assert [md.index(t) for t in titles] == sorted(md.index(t) for t in titles)


@pytest.mark.parametrize("lang", _LANGUAGES)
def test_the_mode_grid_places_each_goal_mode_by_what_the_mode_vocabulary_says_it_means(lang):
    grids = [b for sub in _projects(GUIDES[lang]).subsections() for b in sub.blocks + sub.more
             if isinstance(b, ModeGrid)]
    assert len(grids) == 1
    goal_modes = {value for value, mode in MODES.items() if mode.type is ContourType.GOAL}
    assert {cell.mode for cell in grids[0].cells} == goal_modes
    for index, cell in enumerate(grids[0].cells):
        meaning = MODES[cell.mode].meaning
        result_clear = meaning.startswith("the goal is clear")
        way_clear = not meaning.startswith("neither") and meaning.endswith(("the method is clear", "the method is"))
        assert (index // 2, index % 2) == (0 if result_clear else 1, 0 if way_clear else 1), (lang, cell.mode)
