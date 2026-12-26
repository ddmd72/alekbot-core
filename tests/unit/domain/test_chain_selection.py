"""The chain selection and the merge of several ranking calls' chains (`domain/chain_selection.py`)."""
import pytest

from src.domain.chain_selection import ChainSelection, Cutoff, RankedChain, chain_identity, merge_ranked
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
    again = RankedChain(SHED_STEP, 1.5, "web search result", 1.0)
    got = merge_ranked([[RankedChain(SHED_STEP, 1.0, "owner message", 1.0)], [again]], Cutoff(2, 0.5, 5))
    assert got.chains == (SHED_STEP,) and got.kinds == ("web search result",)


def test_a_tie_keeps_the_earlier_group_and_the_order_is_by_score_descending_then_stable():
    got = merge_ranked([[RankedChain(SHED_STEP, 1.0, "first", 1.0), RankedChain(CAR_STEP, 2.0, "x", 1.0)],
                        [RankedChain(SHED_STEP, 1.0, "second", 1.0), RankedChain(SHED_ITEM, 1.0, "y", 1.0)]],
                       Cutoff(2, 0.5, 5))
    assert got.chains == (CAR_STEP, SHED_STEP, SHED_ITEM) and got.kinds == ("x", "first", "y")


def test_the_cap_keeps_the_first_moment_files_with_all_their_chains_and_nothing_gives_an_empty_selection():
    # SHED_STEP and CAR_STEP are one moment file on two contours; SHED_ITEM is a second file, ranked between them.
    got = merge_ranked([[RankedChain(SHED_STEP, 1.0, "a", 1.0), RankedChain(CAR_STEP, 2.0, "b", 1.0),
                         RankedChain(SHED_ITEM, 1.5, "c", 1.0)]], Cutoff(2, 0.5, 1))
    assert got.chains == (CAR_STEP, SHED_STEP) and got.kinds == ("b", "a")
    assert merge_ranked([], Cutoff(2, 0.5, 3)) == ChainSelection()


# The owner's rank cut (2026-12-08): the distinct moment files by their best chain's mass; the 1st at 0.70 or more, the
# 2nd at most 0.10 below the 1st, the 3rd at most 0.05 below the 2nd, never more than 3.
RANK_CUT = Cutoff(outcome=2, min_mass=0.5, max_moments=3, top_min=0.70, gaps=(0.10, 0.05))
RANK_TAGS = ["step-reported", "item-entered", "plan-changed", "check-in", "new-work"]
RANK_CHAINS = {(c.contour.path[-1], c.moment.tag): c for c in cut(
    load_moment_playbook({f"moments/{tag}.md": f"When: {tag}\n\nText." for tag in RANK_TAGS}), "moments", (SHED, CAR),
    None)}


def _files(masses):
    """One shed chain per moment file, in RANK_TAGS order, at the given masses."""
    return [RankedChain(RANK_CHAINS[("Garden shed", tag)], 2.0, "k", mass) for tag, mass in zip(RANK_TAGS, masses)]


@pytest.mark.parametrize("masses, kept", [
    ((0.95, 0.79, 0.77), 1),
    ((0.89, 0.81, 0.60), 2),
    ((0.92, 0.87, 0.75), 2),
    ((0.77, 0.73, 0.69), 3),
    ((0.84, 0.69, 0.68, 0.60), 1),
    ((0.65, 0.64), 0),
    ((0.70,), 1),                          # the top bar met exactly
    ((0.80, 0.70, 0.65), 3),               # both gaps met exactly (0.80 - 0.70 is 0.10000000000000009 in floats)
    ((0.80, 0.76, 0.76), 3),               # the 3rd ties the 2nd
    ((0.80, 0.78, 0.76, 0.76), 3),         # the 3rd ties the 4th: the earlier one is kept, never a 4th
    ((0.90, 0.89, 0.88, 0.87, 0.86), 3),   # never more than 3
])
def test_the_owner_rank_cut_keeps_files_by_the_top_bar_and_the_gaps(masses, kept):
    got = merge_ranked([_files(masses)], RANK_CUT)
    assert got.paths == tuple(f"playbook/moments/{tag}.md" for tag in RANK_TAGS[:kept])


def test_a_kept_file_keeps_every_passing_contour_and_a_file_is_read_at_its_best_chain():
    shed_step, car_step = RANK_CHAINS[("Garden shed", "step-reported")], RANK_CHAINS[("Car", "step-reported")]
    car_item = RANK_CHAINS[("Car", "item-entered")]
    got = merge_ranked([[RankedChain(car_step, 1.6, "k", 0.55), RankedChain(car_item, 2.0, "k", 0.75),
                         RankedChain(shed_step, 2.8, "k", 0.90)]], RANK_CUT)
    # step-reported is read at 0.90 (its shed chain) and keeps its car chain at 0.55; item-entered is 0.15 below.
    assert got.chains == (shed_step, car_step)


def test_the_rank_cut_orders_files_by_mass_not_by_expected_grade():
    step, item = RANK_CHAINS[("Garden shed", "step-reported")], RANK_CHAINS[("Garden shed", "item-entered")]
    # item: (0.3, 0, 0, 0.7) has mass 0.70 and expected 2.1; step: (0, 0, 1, 0) has mass 1.0 and expected 2.0.
    got = merge_ranked([[RankedChain(item, 2.1, "k", 0.70), RankedChain(step, 2.0, "k", 1.0)]], RANK_CUT)
    assert got.chains == (step,)


def test_a_rank_cut_needs_a_gap_for_every_file_after_the_first():
    with pytest.raises(ValueError, match="max_moments=3 needs 2 gaps"):
        Cutoff(outcome=2, min_mass=0.5, max_moments=3, top_min=0.70, gaps=(0.10,))


# -- the cards that name a list: the best of each list, on its own ------------------------------------------------------

from src.domain.chain_selection import ListCutoff  # noqa: E402

LISTS = ListCutoff(in_list=Cutoff(outcome=2, min_mass=0.5, max_moments=1, top_min=0.70), max_moments=3)
LESSONS = Contour(("Lessons",), ContourType.LEARNING, "learning-words")
_LISTED = {"news": "learner", "tired": "learner", "half-right": "answer", "wrong-word": "answer", "talks-much": "tutor",
           "plain": None, "plainer": None}
LISTED_CHAINS = {c.moment.name.moment: c for c in cut(load_moment_playbook({
    f"moments/{name}_for_learning.md": f"When: {name}\n" + (f"List: {card_list}\n" if card_list else "") + "\nText."
    for name, card_list in _LISTED.items()}), "moments", (LESSONS,), "owner-message")}


@pytest.mark.parametrize("masses, kept", [
    ({"news": 0.95, "tired": 0.94, "half-right": 0.72, "talks-much": 0.71}, ["news", "half-right", "talks-much"]),
    ({"news": 0.95, "half-right": 0.69, "wrong-word": 0.66}, ["news"]),              # below 0.70 a list gives nothing
    ({"half-right": 0.70}, ["half-right"]),                                          # the bar met exactly
    ({"news": 0.60, "half-right": 0.60, "talks-much": 0.60}, []),
    # A card without a list competes for the same three places, by its own judgement.
    ({"news": 0.90, "plain": 0.80, "half-right": 0.75, "talks-much": 0.71}, ["news", "plain", "half-right"]),
    ({"news": 0.90, "plain": 0.80, "plainer": 0.75}, ["news", "plain", "plainer"]),  # and keeps its rule among its own
    ({"news": 0.90, "plain": 0.80, "plainer": 0.65}, ["news", "plain"]),
])
def test_each_list_gives_its_best_card_and_never_more_than_three_in_all(masses, kept):
    ranked = [RankedChain(LISTED_CHAINS[name], 2.0, "k", mass) for name, mass in masses.items()]
    got = merge_ranked([ranked], RANK_CUT, LISTS)
    assert [c.moment.name.moment for c in got.chains] == kept


@pytest.mark.parametrize("masses", [(0.95, 0.79, 0.77), (0.77, 0.73, 0.69), (0.65, 0.64), (0.90, 0.89, 0.88, 0.87)])
def test_a_ranking_without_a_listed_card_is_the_ordinary_cut(masses):
    assert merge_ranked([_files(masses)], RANK_CUT, LISTS) == merge_ranked([_files(masses)], RANK_CUT)
    five = Cutoff(outcome=2, min_mass=0.5, max_moments=5)      # the lists' limit of three is not the ordinary rule's
    assert len(merge_ranked([_files((0.9, 0.8, 0.7, 0.6))], five, LISTS).paths) == 4


# -- a list placed beside the others ------------------------------------------------------------------------------------

_BESIDE = {**_LISTED, "seen-long-ago": "lesson", "keeps-failing": "lesson"}
BESIDE_CHAINS = {c.moment.name.moment: c for c in cut(load_moment_playbook({
    f"moments/{name}_for_learning.md": f"When: {name}\n" + (f"List: {card_list}\n" if card_list else "") + "\nText."
    for name, card_list in _BESIDE.items()}), "moments", (LESSONS,), "owner-message")}


@pytest.mark.parametrize("masses, kept", [
    # The three lists are full: the card of the lesson's state comes beside them, wherever it ranks, and takes nobody's place.
    ({"news": 0.95, "half-right": 0.80, "talks-much": 0.75, "seen-long-ago": 0.71},
     ["news", "half-right", "talks-much", "seen-long-ago"]),
    ({"seen-long-ago": 0.99, "news": 0.95, "half-right": 0.80, "talks-much": 0.75, "plain": 0.74},
     ["seen-long-ago", "news", "half-right", "talks-much"]),
    ({"seen-long-ago": 0.90, "keeps-failing": 0.89, "news": 0.80}, ["seen-long-ago", "news"]),      # its best alone
    ({"seen-long-ago": 0.69, "news": 0.80}, ["news"]),                                              # over the same bar
    ({"seen-long-ago": 0.80}, ["seen-long-ago"]),
])
def test_a_list_beside_the_others_takes_none_of_their_places(masses, kept):
    ranked = [RankedChain(BESIDE_CHAINS[name], 2.0, "k", mass) for name, mass in masses.items()]
    lists = ListCutoff(in_list=LISTS.in_list, max_moments=3, beside=frozenset({"lesson"}))
    assert [c.moment.name.moment for c in merge_ranked([ranked], RANK_CUT, lists).chains] == kept
