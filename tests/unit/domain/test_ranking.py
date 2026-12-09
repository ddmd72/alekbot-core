"""The ranker port's request and result types (`domain/ranking.py`): construction invariants, the judgement's readings,
the read-only result and every refusal of `check_result`."""
import pytest

from src.domain.exceptions import RankingUnavailable
from src.domain.ranking import (
    PROBABILITY_TOLERANCE, ContextSection, ConversationTurn, Decision, Judgement, RankingInput, RankingItem,
    RankingRequest, RankingResult, RankingTable, check_result,
)

GRADES = ("unrelated", "touches it", "changes it", "decides it")


def _items(*keys: str) -> tuple[RankingItem, ...]:
    return tuple(RankingItem(key=k, name=f"Garden shed · {k}", fits_when=f"when {k} happens") for k in keys)


def _table(key: str = "moments", decision: Decision = Decision.GRADE_EACH, grades: tuple[str, ...] = GRADES,
           items: tuple[str, ...] = ("a", "b")) -> RankingTable:
    return RankingTable(key=key, judgement="how much the input bears on the item", decision=decision,
                        grades=grades, items=_items(*items))


def _request(*tables: RankingTable) -> RankingRequest:
    return RankingRequest(
        context=(ContextSection(title="Projects", text="Household → Garden shed"),),
        history=(ConversationTurn(user="the roof is fixed before the rain", reply="Noted."),),
        open_turn="",
        input=RankingInput(kind="the owner's message", text="roofing felt (10 m²) priced and ordered"),
        tables=tables,
    )


GRADE = _table("grade")
ONE = _table("one", Decision.ONE_OF, ())
YES = _table("yes", Decision.YES_NO, (), ("c",))
REQUEST = _request(GRADE, ONE, YES)


def _valid() -> dict[str, dict[str, Judgement]]:
    return {
        "grade": {"a": Judgement((0.25, 0.25, 0.5, 0.0)), "b": Judgement((1.0, 0.0, 0.0, 0.0))},
        "one": {"a": Judgement((0.5, 0.5)), "b": Judgement((0.5, 0.5))},
        "yes": {"c": Judgement((0.0, 1.0))},
    }


class TestConstruction:
    @pytest.mark.parametrize("build, message", [
        (lambda: _table(items=()), "has no items"),
        (lambda: _table(items=("a", "a")), "repeats an item key"),
        (lambda: _table(grades=("only one",)), "fewer than two grades"),
        (lambda: _table(decision=Decision.ONE_OF, grades=("no", "yes")), "takes no grades"),
        (lambda: _table(decision=Decision.YES_NO, grades=("no", "yes")), "takes no grades"),
        (lambda: _table(decision=Decision.ONE_OF, grades=(), items=("a",)), "fewer than two items"),
        (lambda: _request(), "has no tables"),
        (lambda: _request(_table("t"), _table("t")), "repeats a table key"),
    ])
    def test_an_invalid_table_or_request_is_refused(self, build, message):
        with pytest.raises(ValueError, match=message):
            build()

    @pytest.mark.parametrize("table, count", [(GRADE, 4), (ONE, 2), (YES, 2)])   # YES holds a single item
    def test_outcome_count(self, table, count):
        assert table.outcome_count == count


class TestJudgement:
    def test_expected_is_the_mean_outcome(self):
        assert Judgement((0.25, 0.25, 0.5, 0.0)).expected == pytest.approx(1.25)
        assert Judgement((0.5, 0.5)).expected == pytest.approx(0.5)

    @pytest.mark.parametrize("outcome, mass", [(0, 1.0), (1, 0.75), (2, 0.5), (3, 0.0)])
    def test_at_least_is_the_mass_at_and_above(self, outcome, mass):
        assert Judgement((0.25, 0.25, 0.5, 0.0)).at_least(outcome) == pytest.approx(mass)

    @pytest.mark.parametrize("outcome", [-1, 4])
    def test_at_least_refuses_an_outcome_outside_the_distribution(self, outcome):
        with pytest.raises(ValueError, match="outside 0..3"):
            Judgement((0.25, 0.25, 0.5, 0.0)).at_least(outcome)


class TestRankingResult:
    def test_of_builds_read_only_copies(self):
        source = _valid()
        result = RankingResult.of(source)
        source["grade"]["a"] = Judgement((0.0, 0.0, 0.0, 1.0))
        source["extra"] = {}
        assert result.judgements["grade"]["a"] == Judgement((0.25, 0.25, 0.5, 0.0))
        assert set(result.judgements) == {"grade", "one", "yes"}
        with pytest.raises(TypeError):
            result.judgements["grade"]["a"] = Judgement((1.0, 0.0, 0.0, 0.0))  # type: ignore[index]
        with pytest.raises(TypeError):
            result.judgements["new"] = {}  # type: ignore[index]


class TestCheckResult:
    def test_a_whole_well_formed_answer_passes(self):
        check_result(REQUEST, RankingResult.of(_valid()))

    def test_sums_within_the_tolerance_pass(self):
        judgements = _valid()
        off = PROBABILITY_TOLERANCE / 2
        judgements["grade"]["a"] = Judgement((0.25, 0.25, 0.5 - off, 0.0))
        judgements["one"] = {"a": Judgement((0.5, 0.5 - off)), "b": Judgement((0.5, 0.5))}
        check_result(REQUEST, RankingResult.of(judgements))

    @pytest.mark.parametrize("change, message", [
        (lambda j: j.pop("yes"), r"no judgement for table \['yes'\] of the request"),
        (lambda j: j.update(lens={"a": Judgement((0.0, 1.0))}), r"a judgement for table \['lens'\] not in the request"),
        (lambda j: j["grade"].pop("b"), r"no judgement for item \['b'\] of table 'grade'"),
        (lambda j: j["yes"].update(z=Judgement((1.0, 0.0))), r"a judgement for item \['z'\] not in table 'yes'"),
        (lambda j: j["grade"].update(a=Judgement((0.5, 0.5))), "item 'a' of table 'grade' has 2 outcomes, not 4"),
        (lambda j: j["yes"].update(c=Judgement((0.0, 0.5, 0.5))), "item 'c' of table 'yes' has 3 outcomes, not 2"),
        (lambda j: j["yes"].update(c=Judgement((-0.5, 1.5))), r"item 'c' of table 'yes' has a probability outside"),
        (lambda j: j["yes"].update(c=Judgement((float("nan"), 1.0))), "has a probability outside"),
        (lambda j: j["grade"].update(b=Judgement((0.5, 0.25, 0.0, 0.0))), "item 'b' of table 'grade' sums to 0.75"),
        (lambda j: j["one"].update(b=Judgement((1.0, 0.0))), "the shares of table 'one' sum to 0.5, not 1"),
        (lambda j: j.update(one={"a": Judgement((0.0, 1.0)), "b": Judgement((0.0, 1.0))}), "sum to 2.0, not 1"),
    ])
    def test_a_partial_or_malformed_answer_is_refused(self, change, message):
        judgements = _valid()
        change(judgements)
        with pytest.raises(RankingUnavailable, match=message):
            check_result(REQUEST, RankingResult.of(judgements))


def test_a_request_without_alongside_defaults_to_an_empty_tuple():
    assert _request(_table("t")).alongside == ()
