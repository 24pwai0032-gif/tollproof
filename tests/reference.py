"""What the tests read from the documents, and the rules of Part B in plain Python.

Prices, patterns and command lists are read from the documents, not repeated here. Part A of
docs/METHOD.md has real code now. When the code for Part B exists, test_examples.py calls that
instead, and its rules go away here too. Astra must not read this file: its own numbers are the
second opinion.
"""

import json
import math
import re
import tomllib
from collections.abc import Sequence
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Any

DOCS = Path(__file__).parents[1] / "docs"
METHOD = (DOCS / "METHOD.md").read_text(encoding="utf-8")
LOG_FORMAT = (DOCS / "log-format.md").read_text(encoding="utf-8")
EXAMPLES = tomllib.loads((DOCS / "examples.toml").read_text(encoding="utf-8"))


def blocks(document: str, language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", document, re.DOTALL)


def section(document: str, number: int) -> str:
    return re.split(r"^## ", document.split(f"\n## {number}. ", 1)[1], flags=re.M)[0]


def rows(document: str, first_cell: str) -> list[list[str]]:
    """The rows of the table whose heading starts with this cell."""
    table = document.split(f"| {first_cell} |", 1)[1].split("\n\n")[0]
    lines = [line for line in table.splitlines()[1:] if not line.startswith("|---")]
    return [[cell.strip() for cell in line.strip("| ").split(" | ")] for line in lines]


# The lists and patterns that METHOD.md section 5 gives as TOML.
SETTINGS: dict[str, Any] = {}
for block in blocks(METHOD, "toml"):
    SETTINGS |= tomllib.loads(block)

# Model ID to dollars per million tokens: input, output, cache read. From log-format.md section 4.
PRICES: dict[str, tuple[float, float, float]] = {}
for ids, *numbers in re.findall(
    r"^\| (`claude-.+?`) \| (\S+) \| (\S+) \| (\S+) \|$", LOG_FORMAT, re.M
):
    for model in re.findall(r"`(.+?)`", ids):
        PRICES[model] = (float(numbers[0]), float(numbers[1]), float(numbers[2]))


# --- Part B: trial


@cache
def t_point(p: float, df: int) -> float:
    """The point a t distribution stays below with chance `p`, for `p` above one half."""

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


def sumprod(xs: Sequence[float], ys: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(xs, ys, strict=True))


def total_range(
    plain: Sequence[float], tool: Sequence[float], tools: int = 1
) -> tuple[float, float] | None:
    """The likely range of the change in total spend, from one cost per task and side."""
    n = len(plain)
    mean_plain, mean_tool = sum(plain) / n, sum(tool) / n
    from_plain = [cost - mean_plain for cost in plain]
    from_tool = [cost - mean_tool for cost in tool]
    # Dividing by n - 1 makes these variances. Dividing by n is part of the t test.
    k = t_point(1 - 0.025 / tools, n - 1) ** 2 / n / (n - 1)
    a = mean_plain * mean_plain - k * sumprod(from_plain, from_plain)
    b = mean_plain * mean_tool - k * sumprod(from_plain, from_tool)
    c = mean_tool * mean_tool - k * sumprod(from_tool, from_tool)
    if a <= 0:
        return None
    root = math.sqrt(max(0.0, b * b - a * c))
    return max(-1.0, (b - root) / a - 1), (b + root) / a - 1


def cost_per_task(tasks: Sequence[Any], unknown: str) -> list[float]:
    """Average the runs of each task. `unknown` picks the end of a cost we only know roughly."""
    runs = [task if isinstance(task, list) else [task] for task in tasks]
    known = [[run[unknown] if isinstance(run, dict) else run for run in task] for task in runs]
    return [sum(task) / len(task) for task in known]


SAME = 1e-6  # two changes that differ by less than 0.0001 percentage points are equal


def verdict(trial: dict[str, Any]) -> tuple[str, list[str]]:
    """The verdict, and for NO VERDICT every reason."""
    tasks = len(trial["plain"])
    pairs = sum(len(task) if isinstance(task, list) else 1 for task in trial["plain"])
    solved_plain, solved_tool = trial.get("solved", [tasks, tasks])
    provider = trial.get("provider_is_higher_by")
    checks = {
        "not finished": pairs < trial.get("planned_pairs", pairs),
        "too few tasks or pairs": tasks < 5 or pairs < 10,
        "the tool was not on": trial.get("tool_on", pairs) * 10 < pairs * 9,
        "plain solved too few": solved_plain * 2 < tasks,
        "a missing cost decides": False,
        "the provider's numbers are missing": trial.get("kind") == "proxy" and provider is None,
        "the provider's numbers do not match": any(abs(gap) > 2 for gap in provider or []),
        "the tool spends money elsewhere": trial.get("spends_elsewhere", False),
    }

    def answer(plain_end: str, tool_end: str) -> str:
        found = total_range(
            cost_per_task(trial["plain"], plain_end), cost_per_task(trial["tool"], tool_end)
        )
        if found is None or found[0] < SAME and found[1] > -SAME:
            return "NOT PROVEN"
        if found[0] >= SAME:
            return "COSTS MORE"
        return "SAVES" if solved_tool >= solved_plain else "SAVES, BUT SOLVED FEWER"

    in_favour, against = answer("to", "from"), answer("from", "to")
    checks["a missing cost decides"] = in_favour != against
    reasons = [reason for reason, is_true in checks.items() if is_true]
    return ("NO VERDICT", reasons) if reasons else (against, [])


def claim_answer(found: tuple[float, float] | None, claim: float) -> str:
    """The range and the claim are both in percent."""
    if found is None:
        return "CANNOT TELL"
    smallest, largest = -found[1], -found[0]
    if smallest > claim - 100 * SAME:
        return "YES, HERE"
    return "NOT HERE" if largest <= claim - 100 * SAME else "CANNOT TELL"


def run_that_counts(ended: list[str]) -> int | str:
    """The number of the run that counts for one side of a pair, starting at 1."""
    again = {"rate_limit", "provider_error", "not_started", "lost"}
    return "run again" if ended[-1] in again and len(ended) < 3 else len(ended)


def provider_differs(ours: Sequence[float], provider: float) -> float:
    """In percent, from the nearer end of what our own numbers allow."""
    least, most = ours
    return 100 * (provider / min(max(provider, least), most) - 1)


def shares(tasks: list[list[bool]]) -> list[Fraction]:
    return [Fraction(sum(runs), len(runs)) for runs in tasks]


def is_test_file(path: str) -> bool:
    return bool({"test", "tests", "spec", "specs"} & set(re.split(r"[/._-]", path.lower())))


def luck(plain: list[Fraction], tool: list[Fraction]) -> float | str:
    """The exact two-sided sign test."""
    better = sum(b > a for a, b in zip(plain, tool, strict=True))
    worse = sum(b < a for a, b in zip(plain, tool, strict=True))
    if better + worse == 0:
        return "no difference seen"
    n = better + worse
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(better, worse) + 1)) / 2**n)


def pairs_for(
    saving: float, change: float, found: tuple[float, float], tasks: int, pairs: int
) -> int:
    """METHOD.md section 12, "After a trial"."""
    half = (found[1] - found[0]) / 2 * (1 - saving) / (1 + change)
    needed = pairs * (3 * half / (t_point(0.975, tasks - 1) * saving)) ** 2
    return max(10, math.ceil(needed / 5) * 5)


def log_shapes() -> list[dict[str, Any]]:
    lines = (DOCS / "log-shapes.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]
