"""The simulation behind the tables in docs/METHOD.md section 12.

Run `uv run python tests/power.py` to print them again. It takes about a minute.
Astra must not read this file: its own numbers are the second opinion.
"""

import math
import random
from collections.abc import Callable, Iterator

from reference import total_range

# How much things vary: the standard deviation of the natural logarithm of each factor.
SMALL = {"task_size": 0.5, "run_noise": 0.20, "tool_effect": 0.20}
LARGER = {"task_size": 0.8, "run_noise": 0.34, "tool_effect": 0.20}

Range = tuple[float, float]
Answer = Callable[[Range], bool]


def trials(
    count: int, tasks: int, change: float, vary: dict[str, float]
) -> Iterator[tuple[list[float], list[float]]]:
    """Made-up trials with one pair per task. `change` is the true change, -0.3 for 30% less.

    Without the tool, a task costs size x noise. With it: size x noise x (1 + change) x effect.
    The effect differs per task and is 1 on average, so the true change in total spend is `change`.
    """
    rng = random.Random(1)
    spread = vary["tool_effect"]
    for _ in range(count):
        plain, tool = [], []
        for _ in range(tasks):
            size = math.exp(rng.gauss(0, vary["task_size"]))
            effect = math.exp(rng.gauss(-spread * spread / 2, spread))
            plain.append(size * math.exp(rng.gauss(0, vary["run_noise"])))
            noise = math.exp(rng.gauss(0, vary["run_noise"]))
            tool.append(size * noise * (1 + change) * effect)
        yield plain, tool


def share(
    answer: Answer, count: int, tasks: int, change: float, vary: dict[str, float], tools: int = 1
) -> float:
    """How often the likely range gives this answer. No range counts as no."""
    ranges = (total_range(*trial, tools) for trial in trials(count, tasks, change, vary))
    return sum(bool(found and answer(found)) for found in ranges) / count


def saves(found: Range) -> bool:
    return found[1] < 0


def costs_more(found: Range) -> bool:
    return found[0] > 0


def rules_out(claim: float) -> Answer:
    return lambda found: -found[0] < claim


def pairs_needed(saving: float, vary: dict[str, float]) -> int:
    low, high = 5, 600
    while low < high:
        middle = (low + high) // 2
        if share(saves, 2500 if middle < 150 else 900, middle, -saving, vary) >= 0.8:
            high = middle
        else:
            low = middle + 1
    return low


def main() -> None:
    for name, vary in (("Small tasks", SMALL), ("Larger repo tasks", LARGER)):

        def show(text: str, answer: Answer, change: float, tasks: int = 10, tools: int = 1) -> None:
            chance = share(answer, 10_000, tasks, change, vary, tools)  # noqa: B023
            print(f"  {chance:4.0%}  {text}")

        print(name)
        for saving in (0.4, 0.3, 0.2, 0.1):
            print(f"  {pairs_needed(saving, vary):4d}  pairs needed to confirm {saving:.0%}")
        for saving in (0.4, 0.3, 0.2, 0.1):
            show(f"10 pairs confirm a real saving of {saving:.0%}", saves, -saving)
        for claim in (0.6, 0.4, 0.2):
            show(f"10 pairs rule out {claim:.0%} if it saves 5%", rules_out(claim), -0.05)
        show("10 pairs wrongly rule out a true 60%", rules_out(0.6), -0.6)
        show("10 pairs notice dead weight that adds 100%", costs_more, 1.0)
        for saving in (0.3, 0.2):
            show(f"20 tasks and 3 tools confirm {saving:.0%}", saves, -saving, tasks=20, tools=3)
        show("10 pairs say SAVES for a tool that changes nothing", saves, 0)
        for swing in (0.35, 0.5, 1.0):
            chance = share(saves, 10_000, 10, 0, vary | {"tool_effect": swing})
            print(f"  {chance:4.0%}  the same, if the effect swings by {swing} from task to task")


if __name__ == "__main__":
    main()
