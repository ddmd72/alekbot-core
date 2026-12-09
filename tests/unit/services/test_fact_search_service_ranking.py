"""FactSearchService, the ranking stage (MEMORY_SEARCH_RANKING_RFC §3.2, §3.4, §3.6): a search given a moment keeps 100
candidates, asks the ranker once, keeps what the depth admits in the ranker's order under today's caps, and returns
exactly today's result when the ranker fails, is late or answers malformed. Runs on `FactStore` (the real repository
over the evaluating Firestore fake) with `FakeRanker`; examples from the invented universe."""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

import pytest

from src.domain.fact_search_lists import CUT
from src.domain.memory_search_ranking import CANDIDATES, TABLE_KEY
from src.domain.place_names import PlaceNames
from src.domain.ranking import Judgement, RankingRequest, RankingResult
from src.domain.request_context import RequestContext
from src.domain.search_moment import Moment
from src.ports.ranker_port import RankerPort
from src.services import fact_search_service as service_module
from src.services.fact_search_service import FactSearchService
from tests.support.fact_kit import ACC, put_raw
from tests.support.fact_search_kit import query
from tests.support.fact_store import INDEXES_FILE, FactStore, HashEmbedder
from tests.support.fake_ranker import FakeRanker
from tests.support.person_card_fakes import HeldCards

T1 = datetime(2026, 11, 9, 8, 0, tzinfo=timezone.utc)
PROFILE = dict(label_words=["x"], time_role=None, primary_domain="vehicles", domain_keys=["vehicles"], kinds=[],
               sensitivity="ordinary", place_keys=[])
# More facts than today's cut: the ranker sees all of them, today's search only the first CUT.
MANY = CUT + 10
ASK = "When is the Skoda Fabia's next inspection due?"
MOMENT = Moment(owner_message=ASK)
NEED = Moment(need="The date the next inspection of Alex's 2015 Skoda Fabia is due")

ANSWER = Judgement((0.0, 0.1, 0.9))
SUBJECT = Judgement((0.05, 0.9, 0.05))
OFF = Judgement((1.0, 0.0, 0.0))


class World:
    def __init__(self, ranker: Optional[RankerPort] = None, facts: int = MANY):
        self.store = FactStore(indexes=INDEXES_FILE)
        for n in range(facts):
            put_raw(self.store, f"f{n:02d}", f"Skoda Fabia record {n:02d}", entity=PROFILE)
        self.ranker = ranker
        self.service = FactSearchService(self.store.repo, HashEmbedder(), lambda: PlaceNames([]), HeldCards(),
                                         ranker=ranker)

    async def baseline(self):
        await self.store.db.collection("eval_user_context").document(ACC).set({"refreshed_at": T1})

    async def ids(self, q=None, moment=None):
        return [f.id for f in await self.service.search(ACC, q or query(domains=["vehicles"]), moment=moment)]

    async def phrases(self, moment=None):
        found = await self.service.search_phrases(
            ACC, [query(domains=["vehicles"], subject="inspection"), query(domains=["vehicles"], subject="plate")],
            moment=moment)
        return [f.id for f in found.facts], found.phrase_matches


async def _world(ranker=None, facts=MANY):
    world = World(ranker, facts)
    await world.baseline()
    return world


async def _today(q=None):
    """The same search on a service without a ranker and without a moment: today's result."""
    return await (await _world()).ids(q)


def _ranked_ids(ranker: FakeRanker):
    return [item.key for item in ranker.calls[-1][2].tables[0].items]


def _rank_lines(caplog):
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.getMessage().startswith("[FactSearch] rank")]


# ------------------------------------------------------------------------------------------------ no moment, no ranker

async def test_without_a_ranker_a_moment_changes_nothing():
    world = await _world()
    assert await world.ids(moment=MOMENT) == await world.ids() == await _today()
    assert len(await world.ids()) == CUT


async def test_without_a_moment_the_ranker_is_never_asked():
    ranker = FakeRanker()
    world = await _world(ranker)
    assert await world.ids() == await _today()
    await world.phrases()
    assert ranker.calls == []


# ------------------------------------------------------------------------------------------------ ranked

async def test_the_ranker_sees_the_deeper_candidates_and_its_order_wins():
    deep = f"f{MANY - 1:02d}"                                   # past today's cut
    ranker = FakeRanker({(TABLE_KEY, deep): ANSWER, (TABLE_KEY, "f03"): SUBJECT, (TABLE_KEY, "f07"): SUBJECT})
    world = await _world(ranker)
    assert deep not in await _today()
    got = await world.ids(moment=MOMENT)
    assert sorted(_ranked_ids(ranker)) == sorted(f"f{n:02d}" for n in range(MANY))     # every candidate, not 30
    assert got[0] == deep and set(got[1:]) == {"f03", "f07"}


async def test_the_candidates_stop_at_one_hundred():
    ranker = FakeRanker()
    world = await _world(ranker, facts=CANDIDATES + 10)
    await world.ids(moment=MOMENT)
    assert len(_ranked_ids(ranker)) == CANDIDATES


async def test_the_depth_cuts_by_the_subject_confidence_and_the_answers_stay():
    likely = Judgement((0.3, 0.6, 0.1))
    presets = {(TABLE_KEY, "f01"): ANSWER, (TABLE_KEY, "f02"): SUBJECT, (TABLE_KEY, "f03"): likely}
    kept = {}
    for depth in (50, 80, 100):
        world = await _world(FakeRanker(presets))
        kept[depth] = await world.ids(moment=Moment(owner_message=ASK, depth=depth))
    assert kept == {50: ["f01", "f02", "f03"], 80: ["f01", "f02"], 100: ["f01"]}


async def test_the_ranked_result_keeps_todays_cap_of_scored_facts_in_the_search_order_on_ties():
    ranker = FakeRanker({(TABLE_KEY, f"f{n:02d}"): SUBJECT for n in range(MANY)})
    world = await _world(ranker)
    assert await world.ids(moment=MOMENT) == _ranked_ids(ranker)[:CUT]


async def test_a_set_phrases_facts_are_all_kept_whatever_their_level_and_never_capped():
    everything = query(domains=["vehicles"], scope="all")
    world = await _world(FakeRanker())                          # every fact graded "not relevant"
    today = await _today(everything)
    assert len(today) == MANY
    assert sorted(await world.ids(everything, moment=MOMENT)) == sorted(today)


async def test_several_phrases_are_ranked_once_and_each_fact_keeps_the_phrases_whose_candidates_held_it():
    ranker = FakeRanker({(TABLE_KEY, "f05"): ANSWER, (TABLE_KEY, "f09"): SUBJECT})
    world = await _world(ranker)
    ids, matches = await world.phrases(moment=NEED)
    assert len(ranker.calls) == 1 and ids == ["f05", "f09"]
    assert matches == ((0, 1), (0, 1))        # every fact is among both phrases' candidates (their 100, not their 30)


async def test_the_ranker_is_asked_for_the_requests_user_and_the_account_with_the_querys_day():
    ranker = FakeRanker()
    world = await _world(ranker)
    with RequestContext(user_id="usr-alex", account_id=ACC):
        await world.ids(moment=MOMENT)
    user, account, request = ranker.calls[0]
    assert (user, account) == ("usr-alex", ACC)
    assert (request.input.text, request.context[1].text) == (ASK, "2026-11-09")


async def test_an_empty_search_asks_no_ranker():
    ranker = FakeRanker()
    world = await _world(ranker, facts=0)
    assert await world.ids(moment=MOMENT) == [] and ranker.calls == []


async def test_a_ranked_search_logs_one_info_line_with_counts_and_no_text(caplog):
    world = await _world(FakeRanker({(TABLE_KEY, "f01"): ANSWER}))
    with caplog.at_level(logging.INFO):
        await world.ids(moment=MOMENT)
    ((level, line),) = _rank_lines(caplog)
    assert level == "INFO"
    assert line.startswith(f"[FactSearch] rank path=test candidates={MANY} kept=1 depth=80 outcome=ranked ms=")
    assert ASK not in line and "Skoda" not in line


# ------------------------------------------------------------------------------------------------ the fallback

class _SlowRanker(RankerPort):
    async def rank(self, user_id: str, account_id: str, request: RankingRequest) -> RankingResult:
        await asyncio.sleep(1)
        raise AssertionError("never reached within the budget")


class _MalformedRanker(RankerPort):
    async def rank(self, user_id: str, account_id: str, request: RankingRequest) -> RankingResult:
        return RankingResult.of({TABLE_KEY: {request.tables[0].items[0].key: ANSWER}})     # the others unjudged


@pytest.fixture
def short_budget(monkeypatch):
    monkeypatch.setattr(service_module, "RANK_BUDGET_S", 0.01)


@pytest.mark.parametrize(("ranker", "outcome"), [
    (FakeRanker(fail=True), "unavailable"), (_SlowRanker(), "timeout"), (_MalformedRanker(), "unavailable"),
], ids=["unavailable", "timeout", "malformed"])
async def test_a_failed_ranking_returns_exactly_the_result_without_a_moment(short_budget, caplog, ranker, outcome):
    world = await _world(ranker)
    with caplog.at_level(logging.INFO):
        got = await world.ids(moment=MOMENT)
        got_phrases = await world.phrases(moment=NEED)
    assert got == await world.ids() and len(got) == CUT
    assert got_phrases == await world.phrases()                 # the same facts with the same phrase matches
    lines = _rank_lines(caplog)
    assert [level for level, _ in lines] == ["WARNING", "WARNING"]
    assert f"candidates={MANY} kept={CUT} depth=80 outcome={outcome} ms=" in lines[0][1]


async def test_a_failed_ranking_of_a_set_phrase_returns_its_whole_set_as_today(short_budget):
    everything = query(domains=["vehicles"], scope="all")
    world = await _world(FakeRanker(fail=True))
    assert await world.ids(everything, moment=MOMENT) == await _today(everything)
