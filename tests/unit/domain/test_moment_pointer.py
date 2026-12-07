"""The pointer text the main model receives (`domain/moment_pointer.py`, RFC D13): pinned here once, as a contract
with a model. The owner's anchor, note and push are referred to by name (`domain/playbook.py` pins their wording)."""
from src.domain.moment_cut import Contour, cut
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_pointer import render_moment_pointers
from src.domain.moment_vocabulary import ContourType
from src.domain.playbook import POINTER_LINE, POINTER_NOTE, POINTER_PUSH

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
