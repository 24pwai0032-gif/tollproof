import pytest

from elevation import fill_gaps
from trail_chart import profile_points


def test_fractional_rise_and_input_preserved():
    readings = [1, None, 2]
    assert fill_gaps(readings) == [1, 1.5, 2]
    assert readings == [1, None, 2]
    assert profile_points([None, 1, None, 2]) == [(1, 1), (2, 1.5), (3, 2)]


def test_descend_through_zero_at_limit():
    assert fill_gaps([6, None, None, None, -6], limit=3) == [6, 3, 0, -3, -6]


def test_gaps_have_independent_limits():
    readings = [None, 0, None, 4, None, None, 10, None, 6, None]
    expected = [None, 0, 2, 4, None, None, 10, 8, 6, None]
    assert fill_gaps(readings, limit=1) == expected
    assert readings == [None, 0, None, 4, None, None, 10, None, 6, None]


def test_fractional_steps_without_rounding():
    result = fill_gaps([0, None, None, 1], limit=2)
    assert result == pytest.approx([0, 1 / 3, 2 / 3, 1])
