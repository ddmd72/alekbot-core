import asyncio
import logging

from src.domain.chain_selection import Cutoff
from src.domain.moment_cut import Contour
from src.domain.moment_playbook import load_moment_playbook
from src.domain.moment_vocabulary import ContourType
from src.domain.ranking import ConversationTurn, Judgement, RankingResult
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
