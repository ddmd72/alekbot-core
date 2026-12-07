"""The pointer text the main model receives (`domain/moment_pointer.py`, RFC D13): pinned here once, as a contract
with a model. The owner's anchor, note and push are referred to by name (`domain/playbook.py` pins their wording)."""
from src.domain.moment_cut import Contour, cut
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_pointer import RANKED_PICKS_HEADER, render_moment_pointers
from src.domain.moment_vocabulary import ContourType
from src.domain.playbook import POINTER_LINE, POINTER_NOTE, POINTER_PUSH, PlaybookFile

HOUSEHOLD = Contour(path=("Household",), type=ContourType.AREA, mode="area-standard")
SHED = Contour(path=("Household", "Garden shed"), type=ContourType.GOAL, mode="goal-dispatcher")
PLAYBOOK = load_moment_playbook({
    "moments/goal/step-reported_not-for_area.md": "When: a step of the goal was reported\n\nMark the step done.",
    "moments/item-entered.md": "When: an item was entered\n\nFile the item.",
})


def _anchor(tag: str, path: str) -> str:
    return POINTER_LINE.format(tag=tag, path=path)


def test_one_pointer_per_chain_then_the_note_and_the_push_once():
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "web-search")
    assert render_moment_pointers(chains, "web-search") == "\n".join([
        RANKED_PICKS_HEADER,
        "`Household` (area, standard) · web search result · item entered — "
        + _anchor("item-entered", "playbook/moments/item-entered.md"),
        "`Household → Garden shed` (goal, dispatcher) · web search result · step reported — "
        + _anchor("step-reported_not-for_area", "playbook/moments/goal/step-reported_not-for_area.md"),
        "`Household → Garden shed` (goal, dispatcher) · web search result · item entered — "
        + _anchor("item-entered", "playbook/moments/item-entered.md"),
        POINTER_NOTE,
        POINTER_PUSH,
    ])


def test_the_same_moment_on_two_contours_gives_two_pointers():
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "owner-message")
    lines = render_moment_pointers(chains, "owner-message").split("\n")
    item = _anchor("item-entered", "playbook/moments/item-entered.md")
    assert [line for line in lines if line.endswith(item)] == [
        f"`Household` (area, standard) · owner message · item entered — {item}",
        f"`Household → Garden shed` (goal, dispatcher) · owner message · item entered — {item}",
    ]


def test_no_chain_gives_no_text():
    assert render_moment_pointers((), "web-search") == ""


_ITEM_LINE = _anchor("item-entered", "playbook/moments/item-entered.md")
_FIXED = PlaybookFile("playbook/events/worker-result.md", "Read the result.", "ab" * 32)


def test_chain_pointers_read_each_chain_on_its_own_kind():
    from src.domain.moment_pointer import render_chain_pointers
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "owner-message")
    item_chains = [c for c in chains if c.moment.tag == "item-entered"]
    assert render_chain_pointers(item_chains, ["reminder fallen due", "emails brought for review"]) == "\n".join([
        RANKED_PICKS_HEADER,
        f"`Household` (area, standard) · reminder fallen due · item entered — {_ITEM_LINE}",
        f"`Household → Garden shed` (goal, dispatcher) · emails brought for review · item entered — {_ITEM_LINE}",
        POINTER_NOTE, POINTER_PUSH,
    ])


def test_chain_pointers_with_fixed_files_only_and_with_both_put_the_fixed_first_and_the_note_once():
    from src.domain.moment_pointer import render_chain_pointers
    fixed_line = POINTER_LINE.format(tag=_FIXED.tag, path=_FIXED.path)
    assert render_chain_pointers((), (), [_FIXED]) == "\n".join([fixed_line, POINTER_NOTE, POINTER_PUSH])
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD,), "owner-message")[:1]
    assert render_chain_pointers(chains, ["owner message"], [_FIXED]) == "\n".join([
        fixed_line, RANKED_PICKS_HEADER, f"`Household` (area, standard) · owner message · item entered — {_ITEM_LINE}",
        POINTER_NOTE, POINTER_PUSH,
    ])
    assert render_chain_pointers((), (), ()) == ""


def test_the_ranked_picks_header_text():
    assert RANKED_PICKS_HEADER == (
        "A separate ranking model picked the playbook entries pointed to below: it reads the new input against every "
        "moment of every part of the project and passes the few most likely to matter, but it does not see all you see "
        "and some picks are near misses. Each entry opens with a When line naming the situation it was written for. "
        "Before using an entry, hold its When line against this turn — the new input, the conversation and the "
        "project's state — and use only the entries whose When line fits, for each part of the project its pointer "
        "names; an entry that does not fit is left aside without mention in your reply.")


def test_chain_pointers_refuse_kinds_that_do_not_match_the_chains():
    import pytest
    from src.domain.moment_pointer import render_chain_pointers
    with pytest.raises(ValueError):
        render_chain_pointers(cut(PLAYBOOK, "moments", (HOUSEHOLD,), "owner-message"), [])


# -- relevance and the in-run pointers (owner, 2026-12-07: cards ranked inside a run are pointed, not placed) ----------

from src.domain.moment_pointer import (  # noqa: E402
    IN_RUN_PICKS_HEADER, IN_RUN_POINTED_SENTENCE, relevance_labels, render_chain_pointers, render_in_run_pointers,
)

ROOFING = load_moment_playbook({
    "moments/felt-ordered.md": "When: the roofing felt for the shed was ordered\n\nCheck the delivery date.",
    "moments/goal/step-reported_not-for_area.md": "When: a step of the goal was reported\n\nMark the step done.",
    "moments/item-entered.md": "When: an item was entered\n\nFile the item.",
})
_STEP = "playbook/moments/goal/step-reported_not-for_area.md"


def _shed_chains():
    return cut(ROOFING, "moments", (SHED,), "web-search")


def test_relevance_is_the_cards_rank_in_ranking_order_of_how_many_cards_the_call_kept():
    felt, step, item = _shed_chains()
    assert relevance_labels([step, felt, item]) == ["relevance: 1 of 3", "relevance: 2 of 3", "relevance: 3 of 3"]
    assert relevance_labels([item]) == ["relevance: 1 of 1"]                       # M is per call
    assert relevance_labels(()) == []


def test_chains_of_one_card_on_two_contours_share_its_relevance():
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "web-search")              # item, step, item
    assert relevance_labels(chains) == ["relevance: 1 of 2", "relevance: 2 of 2", "relevance: 1 of 2"]


def test_a_run_start_line_carries_its_relevance_before_the_anchor():
    felt, step, _ = _shed_chains()
    assert render_chain_pointers([step, felt], ["web search result"] * 2) == "\n".join([
        RANKED_PICKS_HEADER,
        "`Household → Garden shed` (goal, dispatcher) · web search result · step reported · relevance: 1 of 2 — "
        + _anchor("step-reported_not-for_area", _STEP),
        "`Household → Garden shed` (goal, dispatcher) · web search result · felt ordered · relevance: 2 of 2 — "
        + _anchor("felt-ordered", "playbook/moments/felt-ordered.md"),
        POINTER_NOTE, POINTER_PUSH,
    ])


def test_an_in_run_pick_is_pointed_by_its_when_line_and_path_with_the_pointed_sentence():
    felt, step, _ = _shed_chains()
    assert render_in_run_pointers([felt, step], ["specialist's answer"] * 2, placed=()) == "\n".join([
        IN_RUN_PICKS_HEADER, IN_RUN_POINTED_SENTENCE,
        "`Household → Garden shed` (goal, dispatcher) · specialist's answer · felt ordered · relevance: 1 of 2 — "
        "When: the roofing felt for the shed was ordered — playbook/moments/felt-ordered.md",
        "`Household → Garden shed` (goal, dispatcher) · specialist's answer · step reported · relevance: 2 of 2 — "
        f"When: a step of the goal was reported — {_STEP}",
        POINTER_NOTE, POINTER_PUSH,
    ])


def test_an_in_run_pick_the_run_placed_already_keeps_the_anchor_and_needs_no_pointed_sentence():
    _, step, _ = _shed_chains()
    text = render_in_run_pointers([step], ["specialist's answer"], placed={_STEP})
    assert text == "\n".join([
        IN_RUN_PICKS_HEADER,
        "`Household → Garden shed` (goal, dispatcher) · specialist's answer · step reported · relevance: 1 of 1 — "
        + _anchor("step-reported_not-for_area", _STEP),
        POINTER_NOTE, POINTER_PUSH,
    ])
    assert RANKED_PICKS_HEADER not in text


def test_a_mixed_in_run_call_points_each_card_in_its_own_form_under_one_header():
    felt, step, _ = _shed_chains()
    lines = render_in_run_pointers([step, felt], ["web search result"] * 2, placed={_STEP},
                                   fixed=[_FIXED]).split("\n")
    assert lines[:3] == [POINTER_LINE.format(tag=_FIXED.tag, path=_FIXED.path), IN_RUN_PICKS_HEADER,
                         IN_RUN_POINTED_SENTENCE]
    assert lines[3].endswith("relevance: 1 of 2 — " + _anchor("step-reported_not-for_area", _STEP))
    assert lines[4].endswith("relevance: 2 of 2 — When: the roofing felt for the shed was ordered — "
                             "playbook/moments/felt-ordered.md")
    assert lines[5:] == [POINTER_NOTE, POINTER_PUSH]


def test_in_run_without_a_chain_is_the_fixed_block_or_nothing():
    import pytest
    fixed_line = POINTER_LINE.format(tag=_FIXED.tag, path=_FIXED.path)
    assert render_in_run_pointers((), (), (), [_FIXED]) == "\n".join([fixed_line, POINTER_NOTE, POINTER_PUSH])
    assert render_in_run_pointers((), (), ()) == ""
    with pytest.raises(ValueError):
        render_in_run_pointers(_shed_chains(), [], ())


def test_the_in_run_texts():
    assert IN_RUN_PICKS_HEADER == (
        "A separate ranking model read this tool result against every moment of every part of the project and picked "
        "the playbook entries pointed to below as the few most likely to matter now, ordered by relevance, but it does "
        "not see all you see and some picks, more often the lower ones, are near misses. Each entry is written for the "
        "situation its When line names. Hold an entry's When line against this turn — this result, the conversation "
        "and the project's state — and use only the entries whose When line fits, for each part of the project its "
        "pointer names; an entry that does not fit is left aside without mention in your reply.")
    assert IN_RUN_POINTED_SENTENCE == (
        "So that a pick made inside the run does not crowd what you are working on, the text of an entry pointed to by "
        "its When line and its path is not placed in this run: when that When line fits, read the entry with the "
        "workspace tool's view of that path and apply it.")
