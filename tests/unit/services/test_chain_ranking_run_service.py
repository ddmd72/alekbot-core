import asyncio
import logging

import pytest

from src.domain.chain_ranking_texts import MOMENT_GRADES, MOMENTS_JUDGEMENT, ROLE_TEXT, project_tree
from src.domain.chain_selection import TURN_START_INPUT, ChainSelection, Cutoff
from src.domain.moment_cut import Contour, chain_item, cut
from src.domain.moment_playbook import MOMENT_TABLES, load_moment_playbook
from src.domain.moment_vocabulary import ContourType
from src.domain.ranking import (
    ContextSection, ConversationTurn, Judgement, RankingInput, RankingRequest, RankingResult, RankingTable,
)
from src.domain.ranking_texts import render_ranking_input
from src.domain.run_inputs import InputShape, RunInput, checkpoint_input, owner_text_input, tool_result_input
from src.services.chain_ranking_service import ChainRankingService
from tests.support.fake_ranker import FakeRanker

SHED = Contour(path=("Garden shed",), type=ContourType.GOAL)
HISTORY = (ConversationTurn("Price the roofing felt for the shed roof.", "The roofing felt for 10 m² is priced."),)
CUTOFF = Cutoff(outcome=2, min_mass=0.5, max_chains=3)
HIGH = Judgement((0.0, 0.0, 0.0, 1.0))
MID = Judgement((0.0, 0.0, 1.0, 0.0))
STEP = ("moments", "c0:step-reported_by_owner-message")
OWNER_ONLY = {"moments/step-reported_by_owner-message.md": "When: the owner reports a step\n\nStep text."}
BOTH = {**OWNER_ONLY, "moments/check-in.md": "When: a check is due\n\nCheck text."}
OWNER = owner_text_input("The roofing felt is ordered, 10 m².")
RELAYED = RunInput(InputShape.RELAYED_WORDS, "owner-message", "owner message, relayed from the car chat",
                   "The roofing felt order is confirmed.")
CHECKPOINT = checkpoint_input("Felt check", "See whether the roofing felt arrived.")
FAIL = "the fake ranker is set to fail"


def _service(ranker, files=BOTH, cutoff=CUTOFF, in_run=None):
    return ChainRankingService(ranker, load_moment_playbook(files), cutoff, in_run)


async def _start(service, pieces):
    return await service.rank_run_start(
        user_id="user-12345678", account_id="acc", contours=(SHED,), purposes={}, history=HISTORY, pieces=pieces,
    )


async def test_each_piece_with_chains_gets_one_call_and_the_empty_cut_none(caplog):
    ranker = FakeRanker()
    caplog.set_level(logging.INFO)
    await _start(_service(ranker, OWNER_ONLY), [OWNER, RELAYED, CHECKPOINT])
    assert len(ranker.calls) == 2
    by_kind = {c[2].input.kind: c[2] for c in ranker.calls}
    owner_req = by_kind["owner message"]
    relayed_req = by_kind[RELAYED.kind]
    assert owner_req.open_turn == "" and [a.kind for a in owner_req.alongside] == [RELAYED.kind, CHECKPOINT.kind]
    assert relayed_req.open_turn == OWNER.text and [a.kind for a in relayed_req.alongside] == [CHECKPOINT.kind]
    assert "OTHER NEW INPUT OF THIS RUN" in owner_req.context[0].text
    assert "OWNER MESSAGE OF THIS TURN" in relayed_req.context[0].text
    assert "no chains user=user-123 input=checkpoint:-" in caplog.text
    assert "pieces=3 calls=2 kept=0" in caplog.text


async def test_the_calls_run_together():
    first_started = asyncio.Event()
    release = asyncio.Event()

    class Waiting(FakeRanker):
        async def rank(self, user_id, account_id, request):
            if not self.calls:
                self.calls.append((user_id, account_id, request))
                first_started.set()
                await release.wait()
                return RankingResult.of({t.key: {i.key: MID for i in t.items} for t in request.tables})
            assert first_started.is_set()
            release.set()
            return await super().rank(user_id, account_id, request)

    ranker = Waiting()
    await asyncio.wait_for(_start(_service(ranker), [OWNER, RELAYED]), timeout=5)
    assert len(ranker.calls) == 2


async def test_merge_keeps_the_best_score_once_and_its_kind():
    class Scored(FakeRanker):
        async def rank(self, user_id, account_id, request):
            self.presets = {STEP: HIGH if request.input.kind == RELAYED.kind else MID}
            return await super().rank(user_id, account_id, request)

    selection = await _start(_service(Scored(), OWNER_ONLY), [OWNER, RELAYED])
    assert [c.moment.path for c in selection.chains] == ["playbook/moments/step-reported_by_owner-message.md"]
    assert selection.kinds == (RELAYED.kind,)
    assert selection.unavailable is None


async def test_the_cap_holds_across_calls():
    ranker = FakeRanker({STEP: HIGH, ("moments", "c0:check-in"): MID})
    selection = await _start(_service(ranker, cutoff=Cutoff(2, 0.5, 1)), [OWNER, RELAYED])
    assert len(selection.chains) == 1


async def test_one_failed_call_keeps_the_others_chains():
    class Half(FakeRanker):
        async def rank(self, user_id, account_id, request):
            self.fail = request.input.kind == RELAYED.kind
            self.presets = {STEP: HIGH}
            return await super().rank(user_id, account_id, request)

    selection = await _start(_service(Half(), OWNER_ONLY), [OWNER, RELAYED])
    assert len(selection.chains) == 1
    assert selection.unavailable == FAIL


async def test_two_failed_calls_join_the_causes():
    selection = await _start(_service(FakeRanker(fail=True), OWNER_ONLY), [OWNER, RELAYED])
    assert selection.chains == () and selection.unavailable == f"{FAIL}; {FAIL}"


async def _in_run(service, exclude=frozenset(), open_turn="", alongside=()):
    return await service.rank_in_run(
        user_id="user-12345678", account_id="acc", contours=(SHED,), purposes={}, history=HISTORY,
        piece=tool_result_input("file-read", "The felt is 10 m²."), open_turn=open_turn, alongside=alongside,
        exclude=exclude,
    )


async def test_in_run_exclude_removes_a_chain_before_the_call():
    ranker = FakeRanker()
    service = _service(ranker, {"moments/check-in.md": "When: a check is due\n\nCheck text.",
                                "moments/other.md": "When: other\n\nOther."})
    await _in_run(service, exclude=frozenset({(SHED.path, "playbook/moments/check-in.md")}))
    request = ranker.calls[0][2]
    assert [i.name.rsplit(" · ", 1)[1] for i in request.tables[0].items] == ["other"]
    assert request.input.text == "The felt is 10 m²."


async def test_in_run_everything_excluded_makes_no_call():
    ranker = FakeRanker()
    selection = await _in_run(_service(ranker, {"moments/check-in.md": "When: x\n\nT."}),
                              exclude=frozenset({(SHED.path, "playbook/moments/check-in.md")}))
    assert ranker.calls == [] and selection.chains == ()


async def test_in_run_open_turn_and_alongside_reach_the_request():
    ranker = FakeRanker()
    await _in_run(_service(ranker), open_turn="Order the felt.", alongside=[CHECKPOINT])
    request = ranker.calls[0][2]
    assert request.open_turn == "Order the felt." and request.alongside[0].text == CHECKPOINT.text
    assert "OWNER MESSAGE OF THIS TURN" in request.context[0].text


async def test_in_run_uses_its_own_cutoff_and_reports_unavailable():
    ranker = FakeRanker({("moments", "c0:check-in"): MID})
    selection = await _in_run(_service(ranker, in_run=Cutoff(3, 0.5, 3)))
    assert selection.chains == ()
    failed = await _in_run(_service(FakeRanker(fail=True)))
    assert failed.unavailable == FAIL


# Covers what the retired rank_turn_start tests covered, through the owner-text piece of rank_run_start.
FILES = {
    "moments/step-reported_for_goal.md": "When: a step of the goal is reported\n\nStep text.",
    "moments/check-reported_for_area.md": "When: a check of the area is reported\n\nCheck text.",
    "moments/new-work.md": "When: new work comes up\n\nNew work text.",
}
CAR = Contour(path=("Car",), type=ContourType.AREA)
PURPOSE = "A dry garden shed, standing and locking by June."


async def _owner_only(service, contours=(SHED,), purposes=None):
    return await service.rank_run_start(
        user_id="user-12345678", account_id="acc", contours=contours, history=HISTORY,
        purposes={SHED.path: PURPOSE} if purposes is None else purposes, pieces=[OWNER],
    )


async def test_the_owner_text_request_the_engine_reads():
    ranker = FakeRanker()
    await _owner_only(_service(ranker, FILES, Cutoff(2, 0.5, 2)), contours=(SHED, CAR))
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
    assert request.input.kind == "owner message" and request.input.text == OWNER.text
    assert request.open_turn == "" and request.history == HISTORY and request.alongside == ()
    assert [s.title for s in request.context] == ["ROLE", "PROJECT TREE"]
    assert request.context[0].text == ROLE_TEXT
    assert request.context[1].text == project_tree((SHED, CAR), {SHED.path: PURPOSE})


async def test_the_owner_text_request_is_the_s1_request_byte_for_byte():
    """The calibration rows of S1 stay comparable: an owner turn's one piece asks the engine exactly what S1's
    `rank_turn_start` asked, built here the way S1 built it (one moments table on the owner-message cut, the
    vocabulary's chain items, ROLE_TEXT, no other input)."""
    ranker = FakeRanker()
    await _owner_only(_service(ranker, FILES, Cutoff(2, 0.5, 2)), contours=(SHED, CAR))
    request = ranker.calls[0][2]
    chains = cut(load_moment_playbook(FILES), "moments", (SHED, CAR), TURN_START_INPUT)
    s1 = RankingRequest(
        context=(ContextSection("ROLE", ROLE_TEXT),
                 ContextSection("PROJECT TREE", project_tree((SHED, CAR), {SHED.path: PURPOSE}))),
        history=HISTORY, open_turn="", input=RankingInput(kind="owner message", text=OWNER.text),
        tables=(RankingTable(key="moments", judgement=MOMENTS_JUDGEMENT, decision=MOMENT_TABLES["moments"],
                             grades=MOMENT_GRADES, items=tuple(chain_item(c, TURN_START_INPUT) for c in chains)),),
    )
    assert request == s1
    assert render_ranking_input(request) == render_ranking_input(s1)


async def test_no_chain_after_the_cut_makes_no_rank_call():
    ranker = FakeRanker()
    selection = await _owner_only(_service(ranker, {"moments/check-reported_for_area.md": "When: x\n\nT."}))
    assert selection == ChainSelection() and ranker.calls == []


@pytest.mark.parametrize("presets, cutoff, expected", [
    ({"step-reported_for_goal": (0.5, 0.25, 0.25, 0.0), "new-work": (0.0, 0.0, 0.5, 0.5)}, Cutoff(2, 0.5, 2),
     ["new-work"]),
    ({"step-reported_for_goal": (0.0, 0.0, 0.75, 0.25), "new-work": (0.0, 0.0, 0.25, 0.75)}, Cutoff(2, 0.5, 2),
     ["new-work", "step-reported_for_goal"]),
    ({"step-reported_for_goal": (0.0, 0.0, 0.75, 0.25), "new-work": (0.0, 0.0, 0.25, 0.75)}, Cutoff(2, 0.5, 1),
     ["new-work"]),
    ({"step-reported_for_goal": (0.0, 0.0, 0.5, 0.5), "new-work": (0.0, 0.0, 0.5, 0.5)}, Cutoff(2, 0.5, 2),
     ["new-work", "step-reported_for_goal"]),
])
async def test_the_cutoff(presets, cutoff, expected):
    ranker = FakeRanker({("moments", f"c0:{tag}"): Judgement(p) for tag, p in presets.items()})
    selection = await _owner_only(_service(ranker, FILES, cutoff))
    assert [c.moment.tag for c in selection.chains] == expected
    assert selection.unavailable is None


@pytest.mark.parametrize("ranker", [
    FakeRanker(fail=True),
    FakeRanker({("moments", "c0:new-work"): Judgement((0.5, 0.0, 0.0, 0.0))}),  # sums to 0.5: check_result refuses
])
async def test_an_unavailable_engine_gives_an_empty_selection(ranker):
    selection = await _owner_only(_service(ranker, FILES))
    assert selection.chains == () and selection.unavailable


async def test_another_error_propagates():
    class Boom(FakeRanker):
        async def rank(self, user_id, account_id, request):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        await _owner_only(_service(Boom(), FILES))


async def test_paths_list_a_moment_once_for_two_contours():
    other = Contour(path=("Garage",), type=ContourType.GOAL)
    ranker = FakeRanker({("moments", "c0:new-work"): HIGH, ("moments", "c1:new-work"): HIGH})
    selection = await _owner_only(_service(ranker, FILES, Cutoff(2, 0.5, 5)), contours=(SHED, other))
    assert len(selection.chains) == 2
    assert selection.paths == ("playbook/moments/new-work.md",)
