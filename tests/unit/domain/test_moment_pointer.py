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


# -- the card form (SP6): a placed card names every part it was ranked for -------------------------------------------

from src.domain.moment_pointer import RANKED_PICKS_FOR_EACH, names_phrase, part_name, render_chain_pointers  # noqa: E402

OAK = Contour(path=("Home at 12 Oak Street",), type=ContourType.AREA, mode="area-standard")
GARDEN_SHED = Contour(path=("Home at 12 Oak Street", "Garden shed"), type=ContourType.GOAL, mode="goal-dispatcher")
KITCHEN_GARDEN = Contour(path=("Home at 12 Oak Street", "Kitchen garden"), type=ContourType.GOAL, mode="goal-shaping")
NAMES = {
    OAK.path: part_name(OAK, None),
    GARDEN_SHED.path: part_name(GARDEN_SHED, "S1"),
    KITCHEN_GARDEN.path: part_name(KITCHEN_GARDEN, "S2"),
}
OAK_NAME = "the project Home at 12 Oak Street (area, standard)"
S1_NAME = "the subproject Garden shed [S1] (goal, dispatcher)"
S2_NAME = "the subproject Kitchen garden [S2] (goal, shaping)"
_P = _anchor("item-entered", "playbook/moments/item-entered.md")
_FIXED_FILES = (_FIXED,)
OWNER = "owner's message"


def _item_chain(contour: Contour):
    (chain,) = [c for c in cut(PLAYBOOK, "moments", (contour,), "owner-message") if c.moment.tag == "item-entered"]
    return chain


def _step_chain(contour: Contour):
    (chain,) = [c for c in cut(PLAYBOOK, "moments", (contour,), "owner-message")
                if c.moment.tag.startswith("step-reported")]
    return chain


def test_part_names_use_plain_titles_and_a_childs_id_follows_its_title():
    assert NAMES[OAK.path] == OAK_NAME
    assert NAMES[GARDEN_SHED.path] == S1_NAME
    assert part_name(GARDEN_SHED, None) == "the project Garden shed (goal, dispatcher)"


def test_names_phrase_joins_one_two_and_more():
    assert names_phrase(["A"]) == "A"
    assert names_phrase(["A", "B"]) == "A and B"
    assert names_phrase(["A", "B", "C"]) == "A, B and C"


def test_without_part_names_the_output_is_todays():
    chains = [_item_chain(OAK), _item_chain(GARDEN_SHED)]
    assert render_chain_pointers(chains, [OWNER] * 2, part_names=None) == render_chain_pointers(chains, [OWNER] * 2)
    assert render_chain_pointers(chains, [OWNER] * 2).split("\n")[0] == RANKED_PICKS_HEADER


def test_with_part_names_and_every_chain_on_the_parent_the_output_is_todays():
    chains = [_item_chain(OAK)]
    assert render_chain_pointers(chains, [OWNER], part_names=NAMES) == render_chain_pointers(chains, [OWNER])
    assert render_chain_pointers(chains, [OWNER], _FIXED_FILES, part_names=NAMES) == render_chain_pointers(
        chains, [OWNER], _FIXED_FILES)
    assert render_chain_pointers(chains, [OWNER], part_names=NAMES).split("\n")[1] == (
        f"`Home at 12 Oak Street` (area, standard) · owner's message · item entered — {_P}")


def test_one_card_for_one_subproject():
    got = render_chain_pointers([_item_chain(GARDEN_SHED)], [OWNER], part_names=NAMES)
    assert got == "\n".join([
        f"{RANKED_PICKS_HEADER} {RANKED_PICKS_FOR_EACH}",
        f"For {S1_NAME}: item entered, on owner's message — {_P}",
        POINTER_NOTE, POINTER_PUSH,
    ])


def test_a_card_for_the_parent_and_a_subproject_is_one_line_naming_both():
    chains = [_item_chain(GARDEN_SHED), _item_chain(OAK)]   # chain order: the subproject first
    got = render_chain_pointers(chains, [OWNER] * 2, part_names=NAMES)
    assert got.split("\n")[1:-2] == [f"For {OAK_NAME} and {S1_NAME}: item entered, on owner's message — {_P}"]


def test_three_parts_on_one_card_in_record_order_whatever_the_chain_order():
    chains = [_item_chain(KITCHEN_GARDEN), _item_chain(OAK), _item_chain(GARDEN_SHED)]
    got = render_chain_pointers(chains, [OWNER] * 3, part_names=NAMES)
    assert got.split("\n")[1:-2] == [
        f"For {OAK_NAME}, {S1_NAME} and {S2_NAME}: item entered, on owner's message — {_P}"]


def test_cards_keep_the_order_of_their_first_chain():
    chains = [_item_chain(OAK), _step_chain(GARDEN_SHED), _item_chain(GARDEN_SHED)]
    lines = render_chain_pointers(chains, [OWNER] * 3, part_names=NAMES).split("\n")[1:-2]
    assert len(lines) == 2
    assert lines[0].startswith(f"For {OAK_NAME} and {S1_NAME}: item entered")
    assert lines[1].startswith(f"For {S1_NAME}: step reported")


def test_a_parent_only_card_beside_a_subproject_card_is_headed_too():
    chains = [_item_chain(OAK), _step_chain(GARDEN_SHED)]
    lines = render_chain_pointers(chains, [OWNER] * 2, part_names=NAMES).split("\n")[1:-2]
    assert lines[0].startswith(f"For {OAK_NAME}: item entered")
    assert lines[1].startswith(f"For {S1_NAME}: step reported")


def test_two_kinds_on_one_card_read_each_once_joined_with_and():
    chains = [_item_chain(OAK), _item_chain(GARDEN_SHED)]
    got = render_chain_pointers(chains, [OWNER, "web search result"], part_names=NAMES)
    assert f"For {OAK_NAME} and {S1_NAME}: item entered, on owner's message and web search result — " in got
    same = render_chain_pointers(chains, [OWNER] * 2, part_names=NAMES)
    assert "on owner's message — " in same and "and owner's message" not in same


def test_the_fixed_event_lines_come_first_in_the_card_form():
    got = render_chain_pointers([_item_chain(GARDEN_SHED)], [OWNER], _FIXED_FILES, part_names=NAMES)
    lines = got.split("\n")
    assert lines[0] == render_chain_pointers([], [], _FIXED_FILES).split("\n")[0]
    assert lines[1].startswith(RANKED_PICKS_HEADER)


def test_no_card_line_shows_an_id_without_its_title():
    chains = [_item_chain(KITCHEN_GARDEN), _item_chain(GARDEN_SHED)]
    for line in render_chain_pointers(chains, [OWNER] * 2, part_names=NAMES).split("\n"):
        if line.startswith("For "):
            assert "Garden shed [S1]" in line and "Kitchen garden [S2]" in line
            assert "[S1]" not in line.replace("Garden shed [S1]", "")
            assert "[S2]" not in line.replace("Kitchen garden [S2]", "")
