"""The user guide's Markdown renderer and JSON-dict serializer (`src/domain/user_guide.py`), over a synthetic guide."""
import json

import pytest

from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideGroup, GuideLink, GuideSection, GuideSubsection,
    Paragraph, PlaceCard, PlaceCards, QuickAnswer, SignalCard, SignalCards, Steps, Table, UserGuide, guide_to_dict,
    render_markdown,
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
    assert md.startswith("# Guide title\n\n## 🅰 Section one\n\n**In short:** Summary one\n\n"
                         "Text with **bold** and `code`.\n\n")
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


# --- Sections split into subsections and groups; the "Start here" path, quick answers and common commands. ---

def _sub(sub_id: str, title: str, *blocks) -> GuideSubsection:
    return GuideSubsection(id=sub_id, title=title, blocks=blocks or (Paragraph(f"Body of {title}"),))


def _split_section(parts=None) -> GuideSection:
    if parts is None:
        parts = (
            _sub("sub-a", "Sub A"),
            GuideGroup(title="Group G", subsections=(
                _sub("sub-b", "Sub B"),
                _sub("sub-c", "Sub C", CommandList(headers=("C1", "C2"), commands=(Command("$gamma", "Does gamma"),))),
            )),
        )
    return GuideSection(id="three", emoji="🅲", title="Section three: the details", summary="Summary three",
                        blocks=(Paragraph("Intro three"),), parts=parts)


def _split_guide(section=None, start=None, quick=None, common=None) -> UserGuide:
    base = _guide()
    return UserGuide(
        language="xx", title="Guide title", sections=base.sections + (section or _split_section(),),
        chrome=base.chrome,
        start=start if start is not None else (GuideLink(to="three", title="Step one", text="Text one"),
                                               GuideLink(to="three/sub-b", title="Step two", text="Text two")),
        quick_answers=quick if quick is not None else (QuickAnswer(to="one", question="Question one",
                                                                   answer="Answer one"),),
        common_commands=common if common is not None else ("$alpha", "$gamma"),
    )


def test_subsections_render_at_level_three_and_a_group_over_its_subsections_at_level_four():
    md = render_markdown(_split_guide())
    assert ("## 🅲 Section three: the details\n\n**In short:** Summary three\n\nIntro three\n\n"
            "### Sub A\n\nBody of Sub A\n\n"
            "### Group G\n\n#### Sub B\n\nBody of Sub B\n\n#### Sub C\n\n| C1 | C2 |\n| --- | --- |\n"
            "| `$gamma` | Does gamma |") in md


def test_the_in_short_line_follows_every_section_heading():
    guide = _split_guide()
    paragraphs = render_markdown(guide).split("\n\n")
    for section in guide.sections:
        heading = paragraphs.index(f"## {section.emoji} {section.title}")
        assert paragraphs[heading + 1] == f"**In short:** {section.summary}"


def test_start_and_quick_answers_render_with_their_target_names_before_the_sections():
    md = render_markdown(_split_guide())
    start = ("## Start here\n\n"
             "1. **Step one** — Text one (→ 🅲 Section three)\n"
             "2. **Step two** — Text two (→ 🅲 Section three › Sub B)")
    quick = "## I want\n\n- **Question one** — Answer one (→ 🅰 Section one)"
    assert start in md and quick in md
    assert md.index("# Guide title") < md.index(start) < md.index(quick) < md.index("## 🅰 Section one")


def test_a_guide_without_start_or_quick_answers_has_neither_heading():
    md = render_markdown(_split_guide(start=(), quick=()))
    assert "## Start here" not in md and "## I want" not in md


@pytest.mark.parametrize("build", [
    pytest.param(lambda: _split_guide(section=_split_section((_sub("sub-a", "Sub A"), GuideGroup(
        title="Group G", subsections=(_sub("sub-a", "Sub A again"),))))), id="duplicate-subsection-id"),
    pytest.param(lambda: _split_guide(section=_split_section((_sub("Sub_A", "Sub A"),))), id="bad-id-format"),
    pytest.param(lambda: _split_guide(section=_split_section((_sub("", "Sub A"),))), id="empty-id"),
    pytest.param(lambda: _split_guide(start=(GuideLink(to="three/nope", title="T", text="X"),)),
                 id="unresolved-subsection"),
    pytest.param(lambda: _split_guide(quick=(QuickAnswer(to="nope", question="Q", answer="A"),)),
                 id="unresolved-section"),
    pytest.param(lambda: _split_guide(quick=(QuickAnswer(to="one/sub-a", question="Q", answer="A"),)),
                 id="subsection-of-another-section"),
    pytest.param(lambda: GuideGroup(title="Group G", subsections=()), id="empty-group"),
    pytest.param(lambda: _split_guide(common=("$delta",)), id="common-command-in-no-list"),
    pytest.param(lambda: _split_guide(common=("$beta",)), id="common-command-is-not-the-literal-line"),
])
def test_a_guide_whose_structure_or_links_do_not_hold_is_refused(build):
    with pytest.raises(ValueError):
        build()


def test_dict_carries_summaries_parts_and_the_home_view():
    data = guide_to_dict(_split_guide())
    assert json.loads(json.dumps(data)) == data
    three = data["sections"][2]
    assert three["summary"] == "Summary three"
    assert [b["text"] for b in three["blocks"]] == ["Intro three"]
    assert [p["kind"] for p in three["parts"]] == ["subsection", "group"]
    assert three["parts"][0] == {"kind": "subsection", "id": "sub-a", "title": "Sub A",
                                 "blocks": [{"kind": "paragraph", "text": "Body of Sub A"}]}
    group = three["parts"][1]
    assert group["title"] == "Group G" and "id" not in group and "blocks" not in group
    assert [(s["kind"], s["id"]) for s in group["subsections"]] == [("subsection", "sub-b"), ("subsection", "sub-c")]
    assert group["subsections"][1]["blocks"][0]["kind"] == "command_list"
    assert data["sections"][0]["parts"] == []
    assert data["start"] == [{"to": "three", "title": "Step one", "text": "Text one"},
                             {"to": "three/sub-b", "title": "Step two", "text": "Text two"}]
    assert data["quick_answers"] == [{"to": "one", "question": "Question one", "answer": "Answer one"}]
    assert data["common_commands"] == ["$alpha", "$gamma"]
    assert data["chrome"]["found"] == "Found: {n}" and data["chrome"]["nothing_found"] == "Nothing for {q}"
