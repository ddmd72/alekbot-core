"""The user guide's Markdown renderer and JSON-dict serializer (`src/domain/user_guide.py`), over a synthetic guide."""
import json

import pytest

from src.domain.user_guide import (
    Bullets, CaseDiagram, Command, CommandList, GuideChrome, GuideGroup, GuideLink, GuideSection, GuideSubsection,
    ModeCell, ModeGrid, Paragraph, PlaceCard, PlaceCards, QuickAnswer, SignalCard, SignalCards, Steps, Table, UserGuide, guide_to_dict,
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


# --- A section made of parts (groups with an id and a summary); `more` blocks; signal-card targets; the modes picture.

_GRID = ModeGrid(title="Grid title", rows=("Row one", "Row two"), columns=("Column one", "Column two"),
                 cells=(ModeCell("mode-a", "Cell A", "Text A"), ModeCell("mode-b", "Cell B", "Text B"),
                        ModeCell("mode-c", "Cell C", "Text C"), ModeCell("mode-d", "Cell D", "Text D")),
                 note="Grid note")


def _parts_section(parts=None) -> GuideSection:
    if parts is None:
        parts = (
            GuideGroup(id="part-a", title="Part A", summary="Summary of part A", subsections=(
                GuideSubsection(id="sub-a", title="Sub A", blocks=(Paragraph("Lead of Sub A"),),
                                more=(Paragraph("Tail of Sub A"), _GRID)),
            )),
            GuideGroup(id="part-b", title="Part B", summary="Summary of part B", subsections=(
                _sub("sub-b", "Sub B", SignalCards(headers=("S1", "S2"), cards=(
                    SignalCard(signal="Signal C", suggestion="Suggestion C", to="four/sub-a"),
                    SignalCard(signal="Signal D", suggestion="Suggestion D"),
                ))),
            )),
        )
    return GuideSection(id="four", emoji="🅳", title="Section four: in parts", summary="Summary four",
                        blocks=(Paragraph("The rule of four"),), parts=parts)


def _parts_guide(section=None, quick=None) -> UserGuide:
    return _split_guide(section=_parts_section() if section is None else section, start=(),
                        quick=quick if quick is not None else (), common=())


def _group(group_id, title="Part", summary="Summary", subsections=None) -> GuideGroup:
    return GuideGroup(id=group_id, title=title, summary=summary,
                      subsections=subsections or (_sub("inner", "Inner"),))


def _card_in(to, in_more=False) -> GuideSection:
    cards = SignalCards(headers=("S1", "S2"), cards=(SignalCard(signal="S", suggestion="X", to=to),))
    sub = GuideSubsection(id="sub-a", title="Sub A", blocks=(Paragraph("x"),) if in_more else (cards,),
                          more=(cards,) if in_more else ())
    return _parts_section((_group("part-a", subsections=(sub,)),))


def test_a_section_of_groups_is_read_as_parts_and_a_mixed_one_is_not():
    assert _parts_section().tabbed
    assert not _split_section().tabbed
    assert not GuideSection(id="flat", emoji="🅵", title="Flat", summary="S", blocks=(Paragraph("x"),)).tabbed


def test_target_resolves_a_part_and_a_subsection_inside_a_part():
    guide = _parts_guide()
    section, place = guide.target("four/part-b")
    assert section.id == "four" and isinstance(place, GuideGroup) and place.id == "part-b"
    section, place = guide.target("four/sub-a")
    assert isinstance(place, GuideSubsection) and place.id == "sub-a"
    assert guide.target("four/part-c") is None
    assert guide.target("three/part-a") is None


def test_a_quick_answer_may_name_a_part_and_markdown_names_it_like_a_subsection():
    guide = _parts_guide(quick=(QuickAnswer(to="four/part-a", question="Question P", answer="Answer P"),))
    assert "- **Question P** — Answer P (→ 🅳 Section four › Part A)" in render_markdown(guide)


def test_a_signal_card_target_that_names_a_place_builds():
    assert _parts_guide(_card_in("four/part-a")).target("four/part-a") is not None
    assert _parts_guide(_card_in("one", in_more=True)).target("one") is not None


@pytest.mark.parametrize("build", [
    pytest.param(lambda: _parts_guide(_parts_section((_group("sub-x", subsections=(_sub("sub-x", "Same id"),)),))),
                 id="group-id-equals-a-subsection-id"),
    pytest.param(lambda: _parts_guide(_parts_section((_group("part-a"), _group("part-a", title="Other",
                                                                               subsections=(_sub("in-b", "B"),))))),
                 id="duplicate-group-id"),
    pytest.param(lambda: _parts_guide(_parts_section((_group("Part_A"),))), id="bad-group-id-format"),
    pytest.param(lambda: _parts_guide(_parts_section((_group(None),))), id="part-without-id"),
    pytest.param(lambda: _parts_guide(_parts_section((_group("part-a", summary=None),))), id="part-without-summary"),
    pytest.param(lambda: _parts_guide(_parts_section((_group("part-a", summary="  "),))), id="part-with-blank-summary"),
    pytest.param(lambda: _parts_guide(_card_in("four/nope")), id="signal-card-target-names-nothing"),
    pytest.param(lambda: _parts_guide(_card_in("nowhere", in_more=True)), id="signal-card-target-in-more-names-nothing"),
    pytest.param(lambda: ModeGrid(title="G", rows=("R1",), columns=("C1", "C2"), cells=_GRID.cells, note="N"),
                 id="mode-grid-one-row"),
    pytest.param(lambda: ModeGrid(title="G", rows=("R1", "R2"), columns=("C1", "C2"), cells=_GRID.cells[:3],
                                  note="N"), id="mode-grid-three-cells"),
])
def test_a_guide_whose_parts_or_new_targets_do_not_hold_is_refused(build):
    with pytest.raises(ValueError):
        build()


def test_markdown_prints_a_parts_summary_under_its_heading_and_more_right_after_the_blocks():
    md = render_markdown(_parts_guide())
    assert ("## 🅳 Section four: in parts\n\n**In short:** Summary four\n\nThe rule of four\n\n"
            "### Part A\n\nSummary of part A\n\n#### Sub A\n\nLead of Sub A\n\nTail of Sub A\n\n**Grid title**") in md
    assert "### Part B\n\nSummary of part B\n\n#### Sub B" in md


def test_markdown_renders_the_mode_grid_as_a_titled_two_by_two_table_and_its_note():
    md = render_markdown(_parts_guide())
    assert ("**Grid title**\n\n"
            "|  | Column one | Column two |\n| --- | --- | --- |\n"
            "| Row one | **Cell A** (`mode-a`): Text A | **Cell B** (`mode-b`): Text B |\n"
            "| Row two | **Cell C** (`mode-c`): Text C | **Cell D** (`mode-d`): Text D |\n\n"
            "Grid note") in md


def test_a_signal_cards_target_stays_out_of_the_markdown_but_reaches_the_dict():
    guide = _parts_guide()
    assert "four/sub-a" not in render_markdown(guide)
    cards = guide_to_dict(guide)["sections"][2]["parts"][1]["subsections"][0]["blocks"][0]["cards"]
    assert [c["to"] for c in cards] == ["four/sub-a", None]


def test_dict_carries_a_parts_id_and_summary_and_a_subsections_more():
    data = guide_to_dict(_parts_guide())
    assert json.loads(json.dumps(data)) == data
    four = data["sections"][2]
    assert [b["text"] for b in four["blocks"]] == ["The rule of four"]
    part_a = four["parts"][0]
    assert (part_a["kind"], part_a["id"], part_a["title"], part_a["summary"]) == (
        "group", "part-a", "Part A", "Summary of part A")
    sub_a = part_a["subsections"][0]
    assert sub_a["blocks"] == [{"kind": "paragraph", "text": "Lead of Sub A"}]
    assert sub_a["more"][0] == {"kind": "paragraph", "text": "Tail of Sub A"}
    assert sub_a["more"][1] == {
        "kind": "mode_grid", "title": "Grid title", "rows": ["Row one", "Row two"],
        "columns": ["Column one", "Column two"],
        "cells": [{"mode": f"mode-{x}", "title": f"Cell {x.upper()}", "text": f"Text {x.upper()}"} for x in "abcd"],
        "note": "Grid note"}
    assert "more" not in four["parts"][1]["subsections"][0]


# --- A section's own `more`: the tail of its intro (or of a flat section's body), folded on the page. ---

def _section_with_more(more_cards_to=None) -> GuideSection:
    more: tuple = (Paragraph("Tail of three"),
                   CommandList(headers=("C1", "C2"), commands=(Command("$delta", "Does delta"),)))
    if more_cards_to is not None:
        more += (SignalCards(headers=("S1", "S2"), cards=(SignalCard(signal="S", suggestion="X", to=more_cards_to),)),)
    return GuideSection(id="three", emoji="🅲", title="Section three: the details", summary="Summary three",
                        blocks=(Paragraph("Intro three"),), more=more, parts=(_sub("sub-a", "Sub A"),))


def test_markdown_prints_a_sections_more_right_after_its_blocks_and_before_its_subsections():
    md = render_markdown(_split_guide(section=_section_with_more(), start=(), common=("$alpha", "$delta")))
    assert ("## 🅲 Section three: the details\n\n**In short:** Summary three\n\nIntro three\n\nTail of three\n\n"
            "| C1 | C2 |\n| --- | --- |\n| `$delta` | Does delta |\n\n### Sub A\n\nBody of Sub A") in md


def test_dict_carries_a_sections_more_only_when_it_has_one():
    data = guide_to_dict(_split_guide(section=_section_with_more(), start=(), common=("$alpha", "$delta")))
    assert json.loads(json.dumps(data)) == data
    three = data["sections"][2]
    assert [b["text"] for b in three["blocks"]] == ["Intro three"]
    assert three["more"][0] == {"kind": "paragraph", "text": "Tail of three"}
    assert three["more"][1]["kind"] == "command_list"
    assert all("more" not in section for section in data["sections"][:2])


def test_a_sections_more_counts_for_common_commands_and_signal_card_targets():
    assert _split_guide(section=_section_with_more(more_cards_to="three/sub-a"),
                        start=(), common=("$alpha", "$delta")).target("three/sub-a") is not None
    with pytest.raises(ValueError):
        _split_guide(section=_section_with_more(more_cards_to="three/nope"), start=(), common=("$alpha", "$delta"))
