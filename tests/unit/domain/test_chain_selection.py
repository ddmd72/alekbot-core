"""The chain selection and the merge of several ranking calls' chains (`domain/chain_selection.py`)."""
from src.domain.chain_selection import ChainSelection, RankedChain, chain_identity, merge_ranked
from src.domain.moment_cut import Contour, cut
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_vocabulary import ContourType

SHED = Contour(("Household", "Garden shed"), ContourType.GOAL)
CAR = Contour(("Car",), ContourType.AREA)
PLAYBOOK = load_moment_playbook({
    "moments/step-reported.md": "When: a step was reported\n\nMark it.",
    "moments/item-entered.md": "When: an item was entered\n\nFile it.",
})
CHAINS = {(c.contour.path[-1], c.moment.tag): c for c in cut(PLAYBOOK, "moments", (SHED, CAR), None)}
SHED_STEP, SHED_ITEM, CAR_STEP = (CHAINS[("Garden shed", "step-reported")], CHAINS[("Garden shed", "item-entered")],
                                  CHAINS[("Car", "step-reported")])


def test_kind_of_defaults_to_the_owner_message_and_reads_kinds_when_set():
    assert ChainSelection(chains=(SHED_STEP,)).kind_of(0) == "owner message"
    assert ChainSelection(chains=(SHED_STEP,), kinds=("reminder fallen due",)).kind_of(0) == "reminder fallen due"


def test_chain_identity_is_the_contour_path_and_the_moment_path():
    assert chain_identity(SHED_STEP) == (("Household", "Garden shed"), SHED_STEP.moment.path)


def test_the_same_chain_from_two_groups_keeps_the_higher_score_and_that_groups_kind():
    again = RankedChain(SHED_STEP, 1.5, "web search result")
    got = merge_ranked([[RankedChain(SHED_STEP, 1.0, "owner message")], [again]], 5)
    assert got.chains == (SHED_STEP,) and got.kinds == ("web search result",)


def test_a_tie_keeps_the_earlier_group_and_the_order_is_by_score_descending_then_stable():
    got = merge_ranked([[RankedChain(SHED_STEP, 1.0, "first"), RankedChain(CAR_STEP, 2.0, "x")],
                        [RankedChain(SHED_STEP, 1.0, "second"), RankedChain(SHED_ITEM, 1.0, "y")]], 5)
    assert got.chains == (CAR_STEP, SHED_STEP, SHED_ITEM) and got.kinds == ("x", "first", "y")


def test_the_cap_keeps_the_first_moment_files_with_all_their_chains_and_nothing_gives_an_empty_selection():
    # SHED_STEP and CAR_STEP are one moment file on two contours; SHED_ITEM is a second file, ranked between them.
    got = merge_ranked([[RankedChain(SHED_STEP, 1.0, "a"), RankedChain(CAR_STEP, 2.0, "b"),
                         RankedChain(SHED_ITEM, 1.5, "c")]], 1)
    assert got.chains == (CAR_STEP, SHED_STEP) and got.kinds == ("b", "a")
    assert merge_ranked([], 3) == ChainSelection()


# -- a card keeps every contour it passed for (SP6; owner, 2026-12-07) ---------------------------------------------------

def test_a_moment_kept_on_the_parent_and_on_a_subproject_keeps_both_chains_and_the_cap_counts_one_file():
    parent = Contour(("Home at 12 Oak Street",), ContourType.AREA)
    chains = {(c.contour.path, c.moment.tag): c for c in cut(PLAYBOOK, "moments", (parent, SHED), None)}
    on_parent = chains[(parent.path, "step-reported")]
    on_child = chains[(SHED.path, "step-reported")]
    other = chains[(SHED.path, "item-entered")]
    got = merge_ranked([[RankedChain(on_parent, 0.6, "owner message"), RankedChain(on_child, 0.8, "owner message"),
                         RankedChain(other, 0.5, "owner message")]], 2)
    assert got.chains == (on_child, on_parent, other)   # the cap of two files: both chains of the first file, and one more
    capped = merge_ranked([[RankedChain(on_parent, 0.6, "owner message"), RankedChain(on_child, 0.8, "owner message"),
                            RankedChain(other, 0.5, "owner message")]], 1)
    assert capped.chains == (on_child, on_parent)
