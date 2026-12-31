"""The statistics of a trial, compared with scipy. Tollproof itself does not use it."""

import math
import random

import pytest
from scipy import stats as scipy_stats

from tollproof.trial.stats import likely_range, luck, pairs_needed, t_point


def test_t_points_are_the_ones_of_scipy() -> None:
    for df in [*range(1, 60), 99, 199, 389, 1000]:
        for tools in range(1, 10):
            p = 1 - 0.025 / tools
            assert t_point(p, df) == pytest.approx(scipy_stats.t.ppf(p, df), rel=1e-9)


def made_up_costs(rng: random.Random) -> tuple[list[float], list[float]]:
    tasks = rng.choice([2, 3, 5, 10, 20, 40])
    size, noise, change = rng.uniform(0.1, 1.2), rng.uniform(0.01, 0.6), rng.uniform(-0.8, 1.5)
    plain = [rng.lognormvariate(-2, size) for _ in range(tasks)]
    tool = [cost * (1 + change) * rng.lognormvariate(0, noise) for cost in plain]
    return plain, tool


def test_the_range_holds_exactly_the_changes_that_a_t_test_cannot_rule_out() -> None:
    """Section 9 says what the range means. This checks the formula against that meaning."""
    rng, without_a_range = random.Random(1), 0
    for _ in range(600):
        plain, tool = made_up_costs(rng)
        tools = rng.randint(1, 4)
        found = likely_range(plain, tool, tools)

        def chance(change: float) -> float:
            wanted = [(1 + change) * cost for cost in plain]  # noqa: B023
            return scipy_stats.ttest_rel(tool, wanted).pvalue  # noqa: B023

        if found is None:
            # One or two tasks are most of the spend: then no change is large enough to rule out.
            assert chance(1e6) > 0.05 / tools - 1e-6
            without_a_range += 1
            continue
        low, high = found
        step = (high - low) / 1000
        assert chance(high - step) > 0.05 / tools > chance(high + step)
        assert chance(low + step) > 0.05 / tools
        assert low == -1 or 0.05 / tools > chance(low - step)
    assert 20 < without_a_range < 300


def test_the_range_does_not_depend_on_which_side_is_which() -> None:
    rng = random.Random(2)
    for _ in range(200):
        plain, tool = made_up_costs(rng)
        found, swapped = likely_range(plain, tool), likely_range(tool, plain)
        if found and swapped and found[0] > -1 and swapped[0] > -1:
            assert (1 + found[0]) * (1 + swapped[1]) == pytest.approx(1)
            assert (1 + found[1]) * (1 + swapped[0]) == pytest.approx(1)


def test_no_range_without_enough_to_go_on() -> None:
    assert likely_range([], []) is None
    assert likely_range([1.0], [0.5]) is None
    assert likely_range([0.0] * 10, [0.1] * 10) is None


def test_nothing_can_save_more_than_everything() -> None:
    """One task has all the spend, so the formula alone goes far below 100% lower."""
    assert likely_range([1.0] * 5, [0.0, 0.0, 0.0, 0.0, 5.0])[0] == -1


def test_the_unit_does_not_matter() -> None:
    plain, tool = made_up_costs(random.Random(3))
    in_cents = likely_range([100 * cost for cost in plain], [100 * cost for cost in tool])
    assert in_cents == pytest.approx(likely_range(plain, tool))


@pytest.mark.parametrize("percent", [*range(-90, 200, 10), 400, 1900])
def test_rounding_cannot_be_seen(percent: int) -> None:
    """The same change on every task has a range of one point. Its ends come out of a square root
    of almost zero, and with the formula as docs/METHOD.md writes it they were 0.00001 points off.
    """
    rng = random.Random(percent)
    plain = [round(rng.uniform(0.01, 2), 4) for _ in range(12)]
    found = likely_range(plain, [cost * (100 + percent) / 100 for cost in plain])
    assert all(abs(end - percent / 100) < 1e-12 for end in found)


def test_luck_is_the_sign_test_of_scipy() -> None:
    assert luck(0, 0) is None
    for better in range(12):
        for worse in range(12):
            if better + worse:
                exact = scipy_stats.binomtest(better, better + worse).pvalue
                assert luck(better, worse) == pytest.approx(exact)


@pytest.mark.parametrize("seen", [-0.4, 0.0, 0.4])
def test_pairs_needed_would_confirm_the_saving(seen: float) -> None:
    """The chance has to be about 80%, whatever change the first trial happened to see."""
    rng, saving = random.Random(4), 0.1
    plain = [rng.lognormvariate(0, 0.4) for _ in range(40)]
    ratio = [rng.lognormvariate(0, 0.35) for _ in plain]
    level = sum(plain) / sum(cost * times for cost, times in zip(plain, ratio, strict=True))
    tool = [cost * times * level for cost, times in zip(plain, ratio, strict=True)]
    found = likely_range(plain, [(1 + seen) * cost for cost in tool])
    needed = pairs_needed(saving, seen, found, tasks=40, pairs=40)
    assert needed % 5 == 0 and 60 < needed < 200

    def confirms() -> bool:
        picks = [rng.randrange(40) for _ in range(needed)]
        costs = [(1 - saving) * tool[i] for i in picks]
        found = likely_range([plain[i] for i in picks], costs)
        return found is not None and found[1] < 0

    assert 0.74 < sum(confirms() for _ in range(800)) / 800 < 0.9


def test_pairs_needed_are_for_a_trial_with_this_tool_alone() -> None:
    """With more tools at once the range is wider, but the noise of this tool is still the same."""
    rng = random.Random(5)
    plain = [rng.uniform(1, 2) for _ in range(20)]
    tool = [cost * rng.uniform(0.5, 1.5) for cost in plain]
    change = sum(tool) / sum(plain) - 1
    alone, *others = (
        pairs_needed(0.1, change, likely_range(plain, tool, tools), 20, 20, tools)
        for tools in (1, 2, 3, 9)
    )
    assert 60 < alone < 120
    assert all(abs(needed - alone) <= 5 for needed in others)


def test_an_exact_number_of_pairs_is_not_rounded_up() -> None:
    """Half of the tasks cost 0.6 times as much and half 1.2 times. That is 90 pairs, in cents, in
    dollars and in any other unit."""
    rng = random.Random(6)
    for _ in range(300):
        plain = [round(rng.uniform(0.01, 2), 4)] * 10
        tool = [cost * times for cost, times in zip(plain, [0.6, 1.2] * 5, strict=True)]
        change = sum(tool) / sum(plain) - 1
        assert pairs_needed(0.1, change, likely_range(plain, tool), tasks=10, pairs=10) == 90


def test_pairs_needed_has_a_floor_and_grows_with_the_pairs_per_task() -> None:
    narrow, wide = (-0.101, -0.099), (-0.4, 0.4)
    assert pairs_needed(0.1, -0.1, narrow, tasks=10, pairs=10) == 10
    one, two = (pairs_needed(0.1, 0.0, wide, tasks=10, pairs=pairs) for pairs in (10, 20))
    assert one > 100 and math.isclose(two / one, 2, rel_tol=0.05)
