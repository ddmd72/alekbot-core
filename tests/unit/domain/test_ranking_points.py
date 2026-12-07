"""The point rule: one number becomes a judgement over ordered outcomes."""
import math

import pytest

from src.domain.ranking import PROBABILITY_TOLERANCE
from src.domain.ranking_points import point_judgement


@pytest.mark.parametrize("value, count, probabilities, expected", [
    (0.0, 4, (1.0, 0.0, 0.0, 0.0), 0.0),
    (1.0, 4, (0.0, 1.0, 0.0, 0.0), 1.0),
    (1.5, 4, (0.0, 0.5, 0.5, 0.0), 1.5),
    (2.0, 4, (0.0, 0.0, 1.0, 0.0), 2.0),
    (2.25, 4, (0.0, 0.0, 0.75, 0.25), 2.25),
    (3.0, 4, (0.0, 0.0, 0.0, 1.0), 3.0),
    (-1, 4, (1.0, 0.0, 0.0, 0.0), 0.0),
    (4.2, 4, (0.0, 0.0, 0.0, 1.0), 3.0),
    (0.3, 2, (0.7, 0.3), 0.3),
])
def test_a_point_spreads_over_its_two_neighbouring_outcomes(value, count, probabilities, expected):
    judgement = point_judgement(value, count)
    assert judgement.probabilities == pytest.approx(probabilities)
    assert judgement.expected == pytest.approx(expected)
    assert abs(sum(judgement.probabilities) - 1.0) <= PROBABILITY_TOLERANCE


@pytest.mark.parametrize("value, mass", [(1.5, 0.5), (2.0, 1.0), (0.7, 0.0)])
def test_at_least_two_on_four_grades_is_the_point_minus_one_clamped(value, mass):
    assert point_judgement(value, 4).at_least(2) == pytest.approx(mass)


@pytest.mark.parametrize("value, count", [
    (math.nan, 4), (math.inf, 4), (-math.inf, 4), (1.0, 1), (1.0, 0),
])
def test_a_non_finite_value_or_fewer_than_two_outcomes_is_refused(value, count):
    with pytest.raises(ValueError):
        point_judgement(value, count)
