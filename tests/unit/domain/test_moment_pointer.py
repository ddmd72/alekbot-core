"""The pointer text the main model receives (`domain/moment_pointer.py`, RFC D13): pinned here once, as a contract
with a model. The owner's anchor, note and push are referred to by name (`domain/playbook.py` pins their wording)."""
from src.domain.moment_cut import Contour, cut
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_pointer import RANKED_PICKS_HEADER
from src.domain.moment_vocabulary import ContourType
from src.domain.playbook import POINTER_LINE, POINTER_NOTE, POINTER_PUSH, PlaybookFile

HOUSEHOLD = Contour(path=("Household",), type=ContourType.AREA, mode="area-standard")
SHED = Contour(path=("Household", "Garden shed"), type=ContourType.GOAL, mode="goal-dispatcher")
PLAYBOOK = load_moment_playbook({
    "moments/goal/step-reported_not-for_area.md": "When: a step of the goal was reported\n\nMark the step done.",
    "moments/item-entered.md": "When: an item was entered\n\nFile the item.",
})


_FIXED = PlaybookFile("playbook/events/worker-result.md", "Read the result.", "ab" * 32)


def test_the_ranked_picks_header_text():
    assert RANKED_PICKS_HEADER == (
        "A separate ranking model picked the playbook entries pointed to below: it reads the new input against every "
        "moment of every part of the project and passes the few most likely to matter, but it does not see all you see "
        "and some picks are near misses. Each entry opens with a When line naming the situation it was written for. "
        "Before using an entry, hold its When line against this turn — the new input, the conversation and the "
        "project's state — and use only the entries whose When line fits, for each part of the project its pointer "
        "names; an entry that does not fit is left aside without mention in your reply.")


# -- relevance and the in-run pointers (owner, 2026-12-07: cards ranked inside a run are pointed, not placed) ----------

from src.domain.moment_pointer import (  # noqa: E402
    IN_RUN_PICKS_HEADER, relevance_labels, render_in_run_pointers,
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


def test_an_in_run_card_is_one_short_line_of_relevance_when_line_and_path_under_the_header():
    felt, step, _ = _shed_chains()
    assert render_in_run_pointers([felt, step]) == "\n".join([
        IN_RUN_PICKS_HEADER,
        "relevance: 1 of 2 — When: the roofing felt for the shed was ordered — playbook/moments/felt-ordered.md",
        f"relevance: 2 of 2 — When: a step of the goal was reported — {_STEP}",
        POINTER_NOTE, POINTER_PUSH,
    ])


def test_an_in_run_card_on_two_contours_is_one_line_after_the_fixed_entries():
    chains = cut(PLAYBOOK, "moments", (HOUSEHOLD, SHED), "web-search")              # item, step, item
    assert render_in_run_pointers(chains, [_FIXED]) == "\n".join([
        POINTER_LINE.format(tag=_FIXED.tag, path=_FIXED.path), IN_RUN_PICKS_HEADER,
        "relevance: 1 of 2 — When: an item was entered — playbook/moments/item-entered.md",
        "relevance: 2 of 2 — When: a step of the goal was reported — " + _STEP,
        POINTER_NOTE, POINTER_PUSH,
    ])


def test_an_in_run_line_reads_the_when_line_never_the_rank_line():
    ranked = load_moment_playbook({"moments/felt-arrived.md": "When: the felt arrived\nRank: the roofing felt for the "
                                   "garden shed was delivered, short or damaged\n\nCheck the felt.\n"})
    text = render_in_run_pointers(cut(ranked, "moments", (SHED,), "web-search"))
    assert "relevance: 1 of 1 — When: the felt arrived — playbook/moments/felt-arrived.md" in text.split("\n")
    assert "Rank" not in text and "damaged" not in text


def test_in_run_without_a_card_is_the_fixed_block_or_nothing():
    fixed_line = POINTER_LINE.format(tag=_FIXED.tag, path=_FIXED.path)
    assert render_in_run_pointers((), [_FIXED]) == "\n".join([fixed_line, POINTER_NOTE, POINTER_PUSH])
    assert render_in_run_pointers(()) == ""


def test_the_in_run_header_text():
    assert IN_RUN_PICKS_HEADER == (
        "Playbook entries matched to this result, by relevance (lower ones are more often misses). Read an entry with "
        "workspace view only if its When line fits; ignore the rest.")


# -- the run-start placement (owner, 2026-12-07: no pointer list; each placed card opens with its relevance) -----------

from src.domain.moment_pointer import render_ranked_placement, with_relevance  # noqa: E402

_VIEW = "<felt-ordered>\nWhen: the roofing felt for the shed was ordered\n\nCheck the delivery date.\n</felt-ordered>"


def test_a_placed_card_opens_with_its_relevance_inside_its_tag_then_its_when_line():
    assert with_relevance(_VIEW, "relevance: 2 of 3") == (
        "<felt-ordered>\nrelevance: 2 of 3\nWhen: the roofing felt for the shed was ordered\n\n"
        "Check the delivery date.\n</felt-ordered>")


def test_the_ranked_placement_is_the_header_then_each_card():
    one = with_relevance(_VIEW, "relevance: 1 of 2")
    two = with_relevance("<item-entered>\nWhen: an item was entered\n\nFile the item.\n</item-entered>",
                         "relevance: 2 of 2")
    assert render_ranked_placement([one, two]) == "\n\n".join([RANKED_PICKS_HEADER, one, two])
    assert render_ranked_placement([]) == ""
