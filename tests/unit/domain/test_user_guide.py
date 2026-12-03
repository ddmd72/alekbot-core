"""The user guide's Markdown renderer and JSON-dict serializer (`src/domain/user_guide.py`), over a synthetic guide."""
import json

import pytest

from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideSection, Paragraph, PlaceCard, PlaceCards,
    SignalCard, SignalCards, Steps, Table, UserGuide, guide_to_dict, render_markdown,
)

_DIAGRAM = CaseDiagram(
    title="Diagram title", center_title="Center", center_lines=("Center line one", "Center line two"),
    skill_title="Top box", skill_note="top note", skill_edge="top edge",
    chat_title="Left box", chat_lines=("left line",), chat_edge="left edge",
    reminder_title="Right box", reminder_lines=("right line",), reminder_edge="right edge",
)


def _guide() -> UserGuide:
    one = GuideSection(id="one", emoji="🅰", title="Section one", summary="Summary one", blocks=(
        Paragraph("Text with **bold** and `code`."),
        Bullets(("Item A", "Item B")),
        Steps(("Step A", "Step B", "Step C")),
        Table(headers=("H1", "H2"), rows=(("Cell A", "Cell B"), ("Cell C", "Cell D"))),
    ))
    two = GuideSection(id="two", emoji="🅱", title="Section two", summary="Summary two", blocks=(
        PlaceCards(headers=("P1", "P2", "P3", "P4"),
                   cards=(PlaceCard(name="Place A", holds="Holds A", lifetime="Life A", writer="Writer A",
                                    emoji="📦"),)),
        SignalCards(headers=("S1", "S2"), cards=(
            SignalCard(signal="Signal A", suggestion="Suggestion A", phrase="Phrase A"),
            SignalCard(signal="Signal B", suggestion="Suggestion B"),
        )),
        CommandList(headers=("C1", "C2"), commands=(Command("$alpha", "Does alpha"), Command("$beta X", "Does beta"))),
        _DIAGRAM,
    ))
    chrome = GuideChrome(back_to_cabinet="Back", contents="Contents", copy="Copy", copied="Copied",
                         file_link_line="Page: {url}", home="Home", search="Search", lead="Lead",
                         start_here="Start here", i_want="I want", all_sections="All sections", in_short="In short",
                         on_this_page="On this page", common_commands="Common commands", expand_all="Expand all",
                         collapse_all="Collapse all", previous="Previous", next="Next", found="Found: {n}",
                         quick_answer="quick answer", nothing_found="Nothing for {q}", ask_bot="Ask the bot",
                         copy_question="Copy the question", try_shorter="Try shorter")
    return UserGuide(language="xx", title="Guide title", sections=(one, two), chrome=chrome,
                     start=(), quick_answers=(), common_commands=())


def test_markdown_lays_out_title_sections_and_list_blocks():
    md = render_markdown(_guide())
    assert md.startswith("# Guide title\n\n## 🅰 Section one\n\nText with **bold** and `code`.\n\n")
    assert "- Item A\n- Item B" in md
    assert "1. Step A\n2. Step B\n3. Step C" in md
    assert md.index("## 🅰 Section one") < md.index("## 🅱 Section two")


def test_markdown_renders_every_table_kind_as_a_pipe_table_with_its_headers():
    md = render_markdown(_guide())
    assert "| H1 | H2 |\n| --- | --- |\n| Cell A | Cell B |\n| Cell C | Cell D |" in md
    assert "| P1 | P2 | P3 | P4 |\n| --- | --- | --- | --- |\n| 📦 Place A | Holds A | Life A | Writer A |" in md
    assert "| S1 | S2 |\n| --- | --- |\n| Signal A | Suggestion A |\n| Signal B | Suggestion B |" in md
    assert "| C1 | C2 |\n| --- | --- |\n| `$alpha` | Does alpha |\n| `$beta X` | Does beta |" in md


def test_signal_phrase_stays_out_of_the_markdown_but_reaches_the_dict():
    md = render_markdown(_guide())
    assert "Phrase A" not in md
    cards = guide_to_dict(_guide())["sections"][1]["blocks"][1]["cards"]
    assert [c["phrase"] for c in cards] == ["Phrase A", None]


def test_case_diagram_renders_as_a_short_text_form():
    md = render_markdown(_guide())
    assert ("**Diagram title**\n\n"
            "- Top box (top note) → Center: top edge\n"
            "- Left box (left line) → Center: left edge\n"
            "- Right box (right line) → Center: right edge\n\n"
            "**Center**\n- Center line one\n- Center line two") in md


def test_page_link_line_is_the_last_line_only_with_a_page_url():
    assert "Page:" not in render_markdown(_guide())
    md = render_markdown(_guide(), page_url="https://example.com/guide")
    assert md.rstrip("\n").splitlines()[-1] == "Page: https://example.com/guide"


def test_rendering_and_serializing_are_deterministic():
    assert render_markdown(_guide(), "https://example.com/g") == render_markdown(_guide(), "https://example.com/g")
    assert guide_to_dict(_guide()) == guide_to_dict(_guide())


def test_dict_is_json_ready_and_every_block_carries_its_kind():
    data = guide_to_dict(_guide())
    assert json.loads(json.dumps(data)) == data
    kinds = [b["kind"] for s in data["sections"] for b in s["blocks"]]
    assert kinds == ["paragraph", "bullets", "steps", "table", "place_cards", "signal_cards", "command_list",
                     "case_diagram"]
    assert data["chrome"]["file_link_line"] == "Page: {url}"
    assert [s["id"] for s in data["sections"]] == ["one", "two"]
    assert data["sections"][1]["blocks"][0]["cards"][0] == {
        "name": "Place A", "holds": "Holds A", "lifetime": "Life A", "writer": "Writer A", "emoji": "📦"}
    assert data["sections"][1]["blocks"][3]["center_lines"] == ["Center line one", "Center line two"]


@pytest.mark.parametrize("build", [
    lambda: Table(headers=("H1", "H2"), rows=(("only one",),)),
    lambda: PlaceCards(headers=("P1", "P2"), cards=()),
    lambda: SignalCards(headers=("S1",), cards=()),
    lambda: CommandList(headers=("C1", "C2", "C3"), commands=()),
])
def test_a_table_whose_shape_does_not_match_its_headers_is_refused(build):
    with pytest.raises(ValueError):
        build()
