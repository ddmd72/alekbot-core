"""The in-memory ranker (`tests/support/fake_ranker.py`): presets, the defaults per decision kind, its answers passing
`check_result`, the failure mode and the recorded calls."""
import pytest

from src.domain.exceptions import RankingUnavailable
from src.domain.ranking import (
    Decision, Judgement, RankingInput, RankingItem, RankingRequest, RankingTable, check_result,
)
from tests.support.fake_ranker import FakeRanker


def _table(key: str, decision: Decision, grades: tuple[str, ...] = ()) -> RankingTable:
    items = tuple(RankingItem(key=k, name=f"Garden shed · {k}", fits_when=f"when {k}") for k in ("a", "b", "c"))
    return RankingTable(key=key, judgement="how much the input bears on the item", decision=decision, grades=grades,
                        items=items)


REQUEST = RankingRequest(
    context=(), history=(), open_turn="",
    input=RankingInput(kind="the owner's message", text="the roof is fixed before the rain"),
    tables=(_table("grade", Decision.GRADE_EACH, ("no", "some", "much")), _table("one", Decision.ONE_OF),
            _table("yes", Decision.YES_NO)),
)


def _probabilities(result) -> dict[str, dict[str, tuple[float, ...]]]:
    return {t: {i: j.probabilities for i, j in items.items()} for t, items in result.judgements.items()}


async def test_defaults_put_all_mass_on_outcome_zero_or_the_first_item_and_pass_the_check():
    result = await FakeRanker().rank("u1", "acc1", REQUEST)
    check_result(REQUEST, result)
    assert _probabilities(result) == {
        "grade": {"a": (1.0, 0.0, 0.0), "b": (1.0, 0.0, 0.0), "c": (1.0, 0.0, 0.0)},
        "one": {"a": (0.0, 1.0), "b": (1.0, 0.0), "c": (1.0, 0.0)},
        "yes": {"a": (1.0, 0.0), "b": (1.0, 0.0), "c": (1.0, 0.0)},
    }


async def test_presets_answer_their_items_and_the_rest_keep_the_defaults():
    ranker = FakeRanker({
        ("grade", "b"): Judgement((0.0, 0.5, 0.5)),
        ("one", "a"): Judgement((1.0, 0.0)), ("one", "b"): Judgement((0.5, 0.5)), ("one", "c"): Judgement((0.5, 0.5)),
        ("yes", "c"): Judgement((0.25, 0.75)),
        ("lens", "a"): Judgement((0.0, 1.0)),           # a preset for a table this request lacks is unused
    })
    result = await ranker.rank("u1", "acc1", REQUEST)
    check_result(REQUEST, result)
    assert result.judgements["grade"]["b"].expected == pytest.approx(1.5)
    assert result.judgements["grade"]["a"].probabilities == (1.0, 0.0, 0.0)
    assert [result.judgements["one"][k].expected for k in "abc"] == [0.0, 0.5, 0.5]
    assert result.judgements["yes"]["c"].at_least(1) == 0.75


async def test_a_preset_that_breaks_the_check_is_refused_like_an_engine_answer():
    ranker = FakeRanker({("one", "b"): Judgement((0.0, 1.0))})      # the first item keeps its default share too
    with pytest.raises(RankingUnavailable, match="the shares of table 'one' sum to 2.0"):
        await ranker.rank("u1", "acc1", REQUEST)


async def test_fail_mode_raises_and_every_call_is_recorded():
    ranker = FakeRanker()
    await ranker.rank("u1", "acc1", REQUEST)
    ranker.fail = True
    with pytest.raises(RankingUnavailable, match="set to fail"):
        await ranker.rank("u2", "acc2", REQUEST)
    assert ranker.calls == [("u1", "acc1", REQUEST), ("u2", "acc2", REQUEST)]
