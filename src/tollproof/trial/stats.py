"""The numbers behind a verdict, with the standard library only.

docs/METHOD.md sections 9 and 12 have the rules. A change is a fraction here: -0.3 is 30% less.
"""

import math
from collections.abc import Sequence
from functools import cache

Range = tuple[float, float]

# Changes that differ by less than 0.0001 percentage points count as equal. This is a hair less, so
# that rounding does not decide about a difference of exactly that much.
SAME = 1e-6 - 1e-12


@cache
def t_point(p: float, df: int) -> float:
    """The point that a t distribution stays below with chance `p`, for `p` above one half."""

    def chance_within(t: float) -> float:
        # The textbook series for a whole number of degrees of freedom.
        angle = math.atan(t / math.sqrt(df))
        odd = df % 2
        term, total = math.cos(angle) if odd else 1.0, 0.0
        for j in range(2 + odd, df + 1, 2):
            total += term
            term *= math.cos(angle) ** 2 * (j - 1) / j
        total *= math.sin(angle)
        return (angle + total) * 2 / math.pi if odd else total

    low, high = 0.0, 1000.0
    for _ in range(100):
        middle = (low + high) / 2
        if chance_within(middle) < 2 * p - 1:
            low = middle
        else:
            high = middle
    return low


def likely_range(plain: Sequence[float], tool: Sequence[float], tools: int = 1) -> Range | None:
    """The likely range of the change in total spend, from one cost per task and side.

    `tools` is how many tools the trial compares with the same plain runs.
    """
    n = len(plain)
    if n < 2 or not any(plain):
        return None
    mean, ratio = sum(plain) / n, sum(tool) / sum(plain)
    spread = [cost - mean for cost in plain]
    # What is left of each task after the same change on all of them. The formula in docs/METHOD.md
    # gives the same range, but it subtracts large numbers that are almost equal. Computers round,
    # so there a range of one point gets a little width.
    rest = [b - ratio * a for a, b in zip(plain, tool, strict=True)]
    # Dividing by n - 1 makes these variances. Dividing by n is part of the t test.
    k = t_point(1 - 0.025 / tools, n - 1) ** 2 / n / (n - 1)
    a = mean * mean - k * _sum_of_products(spread, spread)
    if a <= 0:
        return None
    b = k * _sum_of_products(spread, rest)
    root = math.sqrt(b * b + a * k * _sum_of_products(rest, rest))
    return max(-1.0, ratio - 1 - (b + root) / a), ratio - 1 + (root - b) / a


def _sum_of_products(xs: Sequence[float], ys: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(xs, ys, strict=True))


def luck(better: int, worse: int) -> float | None:
    """The chance that luck alone splits the tasks at least this unevenly: the exact sign test."""
    n = better + worse
    if n == 0:
        return None
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(better, worse) + 1)) / 2**n)


def pairs_needed(
    saving: float, change: float, found: Range, tasks: int, pairs: int, tools: int = 1
) -> int:
    """About how many pairs like these would confirm this saving 80% of the time, in a trial with
    this tool alone.

    `change`, `found`, `tasks`, `pairs` and `tools` are what this trial saw.
    """
    # The noise of a tool grows and shrinks with its cost, so first scale it to that saving.
    half = (found[1] - found[0]) / 2 * (1 - saving) / (1 + change)
    # The same point as in `likely_range`. Then only the noise is left of the range.
    needed = pairs * (3 * half / (t_point(1 - 0.025 / tools, tasks - 1) * saving)) ** 2
    # Computers round, so an exact 90 can come out a little higher. That is not 95.
    return max(10, 5 * math.ceil(round(needed / 5, 6)))
