import pytest

from src.domain import ranking_texts
from src.domain.chain_ranking_texts import MOMENT_GRADES, MOMENTS_JUDGEMENT, ROLE_TEXT, project_tree
from src.domain.chain_selection import ChainSelection, Cutoff
from src.domain.moment_cut import Contour
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_vocabulary import ContourType
from src.domain.ranking import ConversationTurn, Judgement
from src.services.chain_ranking_service import ChainRankingService
from tests.support.fake_ranker import FakeRanker

SHED = Contour(path=("Garden shed",), type=ContourType.GOAL)
CAR = Contour(path=("Car",), type=ContourType.AREA)
SHED_PURPOSE = "A dry garden shed, standing and locking by June."
FILES = {
    "moments/step-reported_for_goal.md": "When: a step of the goal is reported\n\nStep text.",
    "moments/check-reported_for_area.md": "When: a check of the area is reported\n\nCheck text.",
    "moments/new-work.md": "When: new work comes up\n\nNew work text.",
}
MESSAGE = "The roofing felt is ordered, 10 m²."
HISTORY = (ConversationTurn("Price the roofing felt for the shed roof.", "The roofing felt for 10 m² is priced."),)
CUTOFF = Cutoff(outcome=2, min_mass=0.5, max_chains=2)


def _service(ranker, cutoff=CUTOFF, files=FILES):
    return ChainRankingService(ranker, load_moment_playbook(files), cutoff)


async def _rank(service, contours=(SHED, CAR), purposes=None, history=HISTORY, message=MESSAGE):
    return await service.rank_turn_start(
        user_id="user-12345678", account_id="acc", contours=contours,
        purposes={SHED.path: SHED_PURPOSE} if purposes is None else purposes, history=history, owner_message=message,
    )


async def test_the_request_the_engine_reads():
    ranker = FakeRanker()
    await _rank(_service(ranker))
    user_id, account_id, request = ranker.calls[0]
    assert (user_id, account_id) == ("user-12345678", "acc")
    (table,) = request.tables
    assert table.key == "moments" and table.grades == MOMENT_GRADES and table.judgement == MOMENTS_JUDGEMENT
    assert [item.name for item in table.items] == [
        "`Garden shed` (goal) · owner message · new work",
        "`Garden shed` (goal) · owner message · step reported",
        "`Car` (area) · owner message · check reported",
        "`Car` (area) · owner message · new work",
    ]
    assert [item.fits_when for item in table.items][:2] == ["new work comes up", "a step of the goal is reported"]
    assert request.input.kind == "owner message" and request.input.text == MESSAGE
    assert request.open_turn == "" and request.history == HISTORY
    assert [s.title for s in request.context] == ["ROLE", "PROJECT TREE"]


def test_project_tree_lines():
    assert project_tree((SHED, CAR), {SHED.path: SHED_PURPOSE}) == (
        f"- `Garden shed` (goal) — {SHED_PURPOSE}\n- `Car` (area)"
    )
    nested = Contour(path=("Household", "Garden shed"), type=ContourType.GOAL)
    assert project_tree((nested,), {}) == "- `Household → Garden shed` (goal)"


async def test_the_tree_reaches_the_request():
    ranker = FakeRanker()
    await _rank(_service(ranker))
    assert ranker.calls[0][2].context[1].text == project_tree((SHED, CAR), {SHED.path: SHED_PURPOSE})


async def test_no_chain_after_the_cut_makes_no_rank_call():
    ranker = FakeRanker()
    service = _service(ranker, files={"moments/check-reported_for_area.md": "When: x\n\nT."})
    selection = await _rank(service, contours=(SHED,))
    assert selection == ChainSelection() and ranker.calls == []


@pytest.mark.parametrize("presets, cutoff, expected", [
    # below min_mass dropped (0.5 on grade 2+ is kept, 0.25 is not)
    ({"step-reported_for_goal": (0.5, 0.25, 0.25, 0.0), "new-work": (0.0, 0.0, 0.5, 0.5)}, CUTOFF, ["new-work"]),
    # ordered by expected, best first
    ({"step-reported_for_goal": (0.0, 0.0, 0.75, 0.25), "new-work": (0.0, 0.0, 0.25, 0.75)}, CUTOFF,
     ["new-work", "step-reported_for_goal"]),
    # max_chains cap
    ({"step-reported_for_goal": (0.0, 0.0, 0.75, 0.25), "new-work": (0.0, 0.0, 0.25, 0.75)},
     Cutoff(2, 0.5, 1), ["new-work"]),
    # ties keep cut order
    ({"step-reported_for_goal": (0.0, 0.0, 0.5, 0.5), "new-work": (0.0, 0.0, 0.5, 0.5)}, CUTOFF,
     ["new-work", "step-reported_for_goal"]),
])
async def test_the_cutoff(presets, cutoff, expected):
    ranker = FakeRanker({("moments", f"c0:{tag}"): Judgement(p) for tag, p in presets.items()})
    selection = await _rank(_service(ranker, cutoff), contours=(SHED,))
    assert [c.moment.tag for c in selection.chains] == expected
    assert selection.unavailable is None


@pytest.mark.parametrize("ranker", [
    FakeRanker(fail=True),
    FakeRanker({("moments", "c0:new-work"): Judgement((0.5, 0.0, 0.0, 0.0))}),  # sums to 0.5: check_result refuses
])
async def test_an_unavailable_engine_gives_an_empty_selection(ranker):
    selection = await _rank(_service(ranker), contours=(SHED,))
    assert selection.chains == () and selection.unavailable


async def test_another_error_propagates():
    class Boom(FakeRanker):
        async def rank(self, user_id, account_id, request):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        await _rank(_service(Boom()))


async def test_paths_list_a_moment_once_for_two_contours():
    other = Contour(path=("Garage",), type=ContourType.GOAL)
    ranker = FakeRanker({("moments", "c0:new-work"): Judgement((0.0, 0.0, 0.0, 1.0)),
                         ("moments", "c1:new-work"): Judgement((0.0, 0.0, 0.0, 1.0))})
    selection = await _rank(_service(ranker, Cutoff(2, 0.5, 5)), contours=(SHED, other))
    assert len(selection.chains) == 2
    assert selection.paths == ("playbook/moments/new-work.md",)


def test_role_text_names_the_headings_of_ranking_texts():
    for heading in (ranking_texts.ITEMS_HEADING, ranking_texts.HISTORY_HEADING, ranking_texts.LAST_REPLY_HEADING,
                    ranking_texts.INPUT_HEADING):
        assert heading in ROLE_TEXT
