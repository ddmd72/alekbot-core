from src.domain import ranking_texts
from src.domain.chain_ranking_texts import ROLE_TEXT, project_tree
from src.domain.moment_cut import Contour, contour_kind
from src.domain.moment_vocabulary import ContourType

SHED = Contour(path=("Garden shed",), type=ContourType.GOAL)
CAR = Contour(path=("Car",), type=ContourType.AREA)
SHED_PURPOSE = "A dry garden shed, standing and locking by June."


def test_project_tree_lines():
    assert project_tree((SHED, CAR), {SHED.path: SHED_PURPOSE}) == (
        f"- `Garden shed` (goal) — {SHED_PURPOSE}\n- `Car` (area)"
    )
    nested = Contour(path=("Household", "Garden shed"), type=ContourType.GOAL)
    assert project_tree((nested,), {}) == "- `Household → Garden shed` (goal)"


def test_role_text_names_the_headings_of_ranking_texts():
    for heading in (ranking_texts.ITEMS_HEADING, ranking_texts.HISTORY_HEADING, ranking_texts.LAST_REPLY_HEADING,
                    ranking_texts.INPUT_HEADING):
        assert heading in ROLE_TEXT


def test_project_tree_prints_the_contour_kind_a_chain_phrase_prints():
    contour = Contour(("Garden shed",), ContourType.GOAL, "goal-dispatcher")
    assert project_tree((contour,), {}) == "- `Garden shed` (goal, dispatcher)"
    assert contour_kind(contour) == "goal, dispatcher"


# -- the subproject clause of ROLE (SP6) ---------------------------------------------------------------------------------

import pytest  # noqa: E402

from src.domain.chain_ranking_texts import _CHILDREN_CLAUSE, role_text  # noqa: E402
from src.domain.chain_selection import Cutoff  # noqa: E402
from src.domain.moment_playbook import load_moment_playbook  # noqa: E402
from src.domain.run_inputs import InputShape, owner_text_input  # noqa: E402
from src.services.chain_ranking_service import ChainRankingService  # noqa: E402
from tests.support.fake_ranker import FakeRanker  # noqa: E402

_FILES = {"moments/new-work.md": "When: new work comes up\n\nNew work text."}
_PARENT = Contour(path=("Home at 12 Oak Street",), type=ContourType.AREA)
_CHILD = Contour(path=("Home at 12 Oak Street", "Garden shed"), type=ContourType.GOAL, mode="goal-dispatcher")


async def _role(contours):
    ranker = FakeRanker()
    service = ChainRankingService(ranker, load_moment_playbook(_FILES), Cutoff(2, 0.5, 5), None)
    await service.rank_run_start(user_id="user-12345678", account_id="acc", contours=contours, purposes={},
                                 history=(), pieces=[owner_text_input("The felt is ordered.")])
    return ranker.calls[0][2].context[0].text


async def test_role_holds_the_subproject_clause_only_with_a_two_part_path():
    assert _CHILDREN_CLAUSE not in await _role((_PARENT,))
    assert await _role((_PARENT,)) == role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False)
    with_child = await _role((_PARENT, _CHILD))
    assert _CHILDREN_CLAUSE in with_child
    assert with_child == role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False, with_mode=True,
                                   with_children=True)


@pytest.mark.parametrize("with_mode", [False, True])
def test_the_clause_follows_the_chains_explanation_and_changes_nothing_else(with_mode):
    plain = role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False, with_mode=with_mode)
    with_children = role_text(InputShape.OWNER_TEXT, open_turn=False, alongside=False, with_mode=with_mode,
                              with_children=True)
    assert with_children.replace(_CHILDREN_CLAUSE, "", 1) == plain
