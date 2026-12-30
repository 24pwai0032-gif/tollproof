"""The numbers behind a verdict, with the standard library only.

docs/METHOD.md sections 9 and 12 have the rules. A change is a fraction here: -0.3 is 30% less.
"""

import math
from collections.abc import Sequence
from functools import cache

Range = tuple[float, float]

SAME = 1e-6  # changes that differ by less than 0.0001 percentage points count as equal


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
    if n < 2:
        return None
    mean_plain, mean_tool = sum(plain) / n, sum(tool) / n
    from_plain = [cost - mean_plain for cost in plain]
    from_tool = [cost - mean_tool for cost in tool]
    # Dividing by n - 1 makes these variances. Dividing by n is part of the t test.
    k = t_point(1 - 0.025 / tools, n - 1) ** 2 / n / (n - 1)
    a = mean_plain * mean_plain - k * _sum_of_products(from_plain, from_plain)
    b = mean_plain * mean_tool - k * _sum_of_products(from_plain, from_tool)
    c = mean_tool * mean_tool - k * _sum_of_products(from_tool, from_tool)
    if a <= 0:
        return None
    root = math.sqrt(max(0.0, b * b - a * c))
    return max(-1.0, (b - root) / a - 1), (b + root) / a - 1


def _sum_of_products(xs: Sequence[float], ys: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(xs, ys, strict=True))


def luck(better: int, worse: int) -> float | None:
    """The chance that luck alone splits the tasks at least this unevenly: the exact sign test."""
    n = better + worse
    if n == 0:
        return None
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(better, worse) + 1)) / 2**n)


def pairs_needed(saving: float, change: float, found: Range, tasks: int, pairs: int) -> int:
    """About how many pairs like these would confirm this saving 80% of the time.

    `change`, `found`, `tasks` and `pairs` are what this trial saw.
    """
    # The noise of a tool grows and shrinks with its cost, so first scale it to that saving.
    half = (found[1] - found[0]) / 2 * (1 - saving) / (1 + change)
    needed = pairs * (3 * half / (t_point(0.975, tasks - 1) * saving)) ** 2
    return max(10, 5 * math.ceil(needed / 5))
