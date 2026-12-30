"""Builds made-up trials in the format of docs/trial-format.md, for the other tests."""

import copy
import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from tollproof.trial.records import End, Plan, Start, parse
from tollproof.trial.store import Trial

START = datetime(2026, 12, 30, 12, tzinfo=UTC)
MODEL = "claude-haiku-5-5"
SOME_HASH = "0123456789abcdef" * 4
NO_NUMBERS: dict[str, Any] = {
    "at": None,
    "seconds": None,
    "cost": None,
    "at_least": 0,
    "turns": None,
    "tokens": None,
    "first_prompt": None,
    "first_prompt_from_cache": None,
    "largest_prompt": None,
    "tool_on": None,
    "tool_used": None,
    "tests_expected": None,
    "tests_passed": None,
    "calls": {},
}


def time(seconds: float) -> str:
    text = (START + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")
    return text.replace("+00:00", "Z")


def tool(name: str = "saver", **changes: Any) -> dict[str, Any]:
    made: dict[str, Any] = {
        "name": name,
        "version": "1.4.0",
        "kind": "hook",
        "touches": ["command_output"],
        "changes": [],
        "spends_elsewhere": False,
        "claim": None,
        "hash": SOME_HASH,
    }
    return made | changes


def tool_text(about: dict[str, Any], install: Sequence[Sequence[str]] = ()) -> str:
    """The same tool as a file that a user writes. JSON and TOML write these values alike."""

    def lines(values: dict[str, Any]) -> list[str]:
        return [f"{key} = {json.dumps(value)}" for key, value in values.items()]

    given = {key: value for key, value in about.items() if key not in ("claim", "hash")}
    said = {key: value for key, value in (about["claim"] or {}).items() if value is not None}
    claimed = ["[claim]", *lines(said)] if said else []
    return "\n".join([*lines(given | {"install": install}), *claimed, ""])


def claim(percent: float | None, of: str | None = "cost") -> dict[str, Any]:
    return {"says": None, "source": None, "percent": percent, "of": of}


def plan(
    pairs: int | Sequence[int] = 10, tools: Sequence[dict[str, Any]] = (), **changes: Any
) -> dict[str, Any]:
    """`pairs` is the number of tasks with one pair each, or the number of pairs of every task."""
    counts = [1] * pairs if isinstance(pairs, int) else list(pairs)
    tools = list(tools) or [tool()]
    names = [f"task-{number}" for number in range(1, len(counts) + 1)]
    sides = ["plain", *(each["name"] for each in tools)]
    planned = [name for name, count in zip(names, counts, strict=True) for _ in range(count)]
    made: dict[str, Any] = {
        "format": 1,
        "trial": "20261230-120000-0a1b",
        "created": time(0),
        "tollproof": "0.1.0",
        "system": "Linux",
        "mode": "protected",
        "agent": "claude-code",
        "agent_version": "2.1.358",
        "model": MODEL,
        "effort": "medium",
        "cache_minutes": 5,
        "limit_dollars": 0.5,
        "limit_minutes": 10,
        "limit_turns": 50,
        "budget_dollars": 100.0,
        "seed": 7,
        "tasks_from": "starter",
        "tasks": dict.fromkeys(names, SOME_HASH),
        "tools": copy.deepcopy(tools),
        # The side that goes first changes, as it would by chance.
        "pairs": [
            {"task": task, "order": sides[::-1] if number % 2 else sides}
            for number, task in enumerate(planned)
        ],
    }
    return made | changes


def end(cost: float | None = 0.1, side: str = "plain", **changes: Any) -> dict[str, Any]:
    """The fields of an end line for a run that solved its task, without `line` and `run`."""
    made = NO_NUMBERS | {
        "ended": "finished",
        "at": time(30),
        "seconds": 20.5,
        "cost": cost,
        "at_least": 0 if cost is None else cost,
        "turns": 7,
        "tokens": {MODEL: tokens(output=1000)},
        "first_prompt": 30_000,
        "first_prompt_from_cache": 15_000,
        "largest_prompt": 40_000,
        "tool_on": None if side == "plain" else True,
        "tool_used": None if side == "plain" else True,
        "tests_expected": 3,
        "tests_passed": 3,
        "calls": {"Bash": 2, "Edit": 1},
    }
    return made | changes


def no_result(ended: str = "lost", **changes: Any) -> dict[str, Any]:
    at = None if ended == "lost" else time(30)
    return NO_NUMBERS | {"ended": ended, "at": at, "seconds": None if at is None else 1.0} | changes


def tokens(**counts: int) -> dict[str, int]:
    kinds = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
    assert set(counts) <= set(kinds)
    return dict.fromkeys(kinds, 0) | counts


def lines(plan: dict[str, Any], ends: dict[tuple[int, str], list[dict[str, Any] | None]]) -> list:
    """The lines of runs.jsonl in the order of the plan.

    `ends` says how the runs of each side of each pair ended. A missing one stops the trial there,
    and `None` is a run that has no end line.
    """
    made: list[dict[str, Any]] = []
    run = 0
    for number, pair in enumerate(plan["pairs"], 1):
        for side in pair["order"]:
            if (number, side) not in ends:
                return made
            for how in ends[number, side]:
                run += 1
                start = {"line": "start", "run": run, "kind": "run", "pair": number, "side": side}
                made.append(start | {"at": time(100 * run)})
                if how is None:
                    return made
                at = None if how["at"] is None else time(100 * run + 30)
                made.append({"line": "end", "run": run} | how | {"at": at})
    return made


def finished(plan: Plan) -> Trial:
    """A trial without files, for simulations. Every run solved its task, with the tool on."""
    trial = Trial(plan)
    for number, pair in trial.pairs:
        for side in pair.order:
            run = len(trial.runs) + 1
            trial.add(Start(run=run, kind="run", pair=number, side=side, at=START))
            trial.add(parse(End, {"line": "end", "run": run} | end(0.1, side)))
    return trial


def change_costs(trial: Trial, costs: dict[str, list[float]]) -> None:
    """Much faster than another trial."""
    for (pair, side), run in trial.done.items():
        object.__setattr__(run.end, "cost", costs[side][pair - 1])


def write(folder: Path, plan: dict[str, Any], runs: list[dict[str, Any]], **more: Any) -> Path:
    """The files of a trial. `more` can hold `provider`."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    text = "".join(json.dumps(line) + "\n" for line in runs)
    (folder / "runs.jsonl").write_text(text, encoding="utf-8", newline="\n")
    for name, content in more.items():
        (folder / f"{name}.json").write_text(json.dumps(content), encoding="utf-8")
    return folder


# --- A task


BASKET = {
    "task.toml": """
prompt = "`total([])` crashes. The total of an empty basket should be 0. Please fix it."
expected = [
    "tests/test_basket.py::test_two_items",
    "tests/test_empty.py::TestEmpty::test_total_is_zero",
    "tests/test_empty.py::test_more[one item]",
]
controlled = []
""",
    "start/basket.py": """
def total(prices):
    result = prices[0]
    for price in prices[1:]:
        result += price
    return result
""",
    "start/README.md": "# A basket\n",
    "start/tests/test_basket.py": """
from basket import total


def test_two_items():
    assert total([1, 2]) == 3
""",
    "grader/tests/test_empty.py": """
import pytest

from basket import total


class TestEmpty:
    def test_total_is_zero(self):
        assert total([]) == 0


@pytest.mark.parametrize("prices", [[5]], ids=["one item"])
def test_more(prices):
    assert total(prices) == 5


def test_that_nobody_expects():
    assert False
""",
    "solution/basket.py": """
def total(prices):
    return sum(prices)
""",
}
SOLUTION = {"basket.py": BASKET["solution/basket.py"]}


def write_files(folder: Path, files: dict[str, str | bytes]) -> Path:
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return folder


def make_task(folder: Path, name: str = "empty-basket", **changed: str) -> Path:
    """The task of docs/trial-format.md. `changed` replaces files, `None` leaves one out."""
    files = BASKET | {key.replace("__", "/"): value for key, value in changed.items()}
    return write_files(
        folder / name, {key: text for key, text in files.items() if text is not None}
    )
