"""The cap counts distinct moment files, not chains (`cap_moments`, `merge_ranked` in `domain/chain_selection.py`)."""
from src.domain.chain_selection import Cutoff, RankedChain, cap_moments, merge_ranked
from src.domain.moment_cut import Contour, cut
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_vocabulary import ContourType

SHED = Contour(("Household", "Garden shed"), ContourType.GOAL)
CAR = Contour(("Car",), ContourType.AREA)
TAGS = ["step-reported", "item-entered", "plan-changed", "check-in", "new-work", "question-asked"]
PLAYBOOK = load_moment_playbook({f"moments/{tag}.md": f"When: {tag}\n\nText." for tag in TAGS})
CHAINS = {(c.contour.path[-1], c.moment.tag): c for c in cut(PLAYBOOK, "moments", (SHED, CAR), None)}


def _ranked(score_by_tag):
    """Both contours' chains of each moment, the shed's one scored `score`, the car's one a hair less."""
    return [RankedChain(CHAINS[(name, tag)], score - (0.01 if name == "Car" else 0.0), "owner message", 1.0)
            for tag, score in score_by_tag.items() for name in ("Garden shed", "Car")]


def test_six_moments_on_two_contours_give_five_files_with_all_their_chains():
    scores = {tag: 3.0 - 0.1 * n for n, tag in enumerate(TAGS)}
    got = merge_ranked([_ranked(scores)], Cutoff(2, 0.5, 5))
    assert len(got.chains) == 10
    assert set(got.paths) == {f"playbook/moments/{tag}.md" for tag in TAGS[:5]}
    assert {(c.contour.path[-1], c.moment.tag) for c in got.chains} == {
        (name, tag) for tag in TAGS[:5] for name in ("Garden shed", "Car")}


def test_a_second_contour_of_an_admitted_moment_stays_after_the_cap_is_full():
    ranked = [RankedChain(CHAINS[("Garden shed", "step-reported")], 3.0, "k", 1.0),
              RankedChain(CHAINS[("Garden shed", "item-entered")], 2.5, "k", 1.0),
              RankedChain(CHAINS[("Garden shed", "plan-changed")], 2.0, "k", 1.0),
              RankedChain(CHAINS[("Car", "step-reported")], 1.0, "k", 1.0)]
    kept = cap_moments(sorted(ranked, key=lambda r: -r.expected), 2)
    assert [(r.chain.contour.path[-1], r.chain.moment.tag) for r in kept] == [
        ("Garden shed", "step-reported"), ("Garden shed", "item-entered"), ("Car", "step-reported")]


def test_ties_go_by_score_order_and_the_stable_position():
    ranked = [RankedChain(CHAINS[("Garden shed", tag)], 2.0, "k", 1.0) for tag in TAGS]
    got = merge_ranked([ranked], Cutoff(2, 0.5, 3))
    assert [c.moment.tag for c in got.chains] == TAGS[:3]


def test_fewer_moments_than_the_cap_keep_everything():
    ranked = _ranked({"step-reported": 2.0, "item-entered": 1.5})
    assert len(merge_ranked([ranked], Cutoff(2, 0.5, 5)).chains) == 4
