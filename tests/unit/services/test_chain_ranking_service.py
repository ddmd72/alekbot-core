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
