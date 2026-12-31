import pytest

from elevation import fill_gaps
from trail_chart import profile_points


def test_complete_trail():
    assert profile_points([4, 0, 9]) == [(0, 4), (1, 0), (2, 9)]
    assert fill_gaps([]) == []


def test_no_known_heights():
    assert profile_points([None, None]) == []


def test_leaves_long_and_unbounded_gaps():
    samples = [None, 5, None, None, None, 8, None]
    assert fill_gaps(samples, limit=2) == [None, 5, None, None, None, 8, None]


def test_zero_or_negative_limit():
    assert fill_gaps([2, None, 10], limit=0) == [2, None, 10]
    with pytest.raises(ValueError):
        fill_gaps([], limit=-1)
