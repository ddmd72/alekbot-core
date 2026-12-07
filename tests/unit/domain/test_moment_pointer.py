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
