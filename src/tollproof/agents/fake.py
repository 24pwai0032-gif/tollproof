"""An agent that costs nothing. It does what a file of rules says, and makes up its numbers.

docs/trial-format.md section 8 describes that file.
"""

import json
import math
import random
import sys
from collections import Counter
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from tollproof.agents import Job, Outcome
from tollproof.logs.prices import MODELS
from tollproof.names import tool_name
from tollproof.trial.process import run
from tollproof.trial.records import (
    COUNT_FROM_1,
    NUMBER,
    OVER_ZERO,
    PLAIN,
    RUN,
    TASK_NAME,
    TOKENS,
    WARM_UP,
    YES_OR_NO,
    Refused,
    has,
    line_of_text,
    list_of,
    one_of,
    or_null,
    parse,
    refuse_if,
    rule,
    table_of,
)
from tollproof.trial.task import SOLUTION, files_in
from tollproof.trial.tool import read_toml

PROGRAM = Path(__file__).with_name("fake_process.py")
REPLIES = 5
ENDS = ("finished", "turn_limit", "spending_limit", "overspends", "time_limit", "crashed")
ENDS += ("rate_limit", "provider_error", "not_started")
TEXT = rule("a text", lambda value: isinstance(value, str))
KNOWN = {"yes": True, "no": False, "unknown": None}


@dataclass(frozen=True, slots=True, kw_only=True)
class Rule:
    # Which runs it is for. Without any of these it is for all of them.
    kind: str | None = has(one_of(RUN, WARM_UP, None), default=None)
    side: str | None = has(or_null(line_of_text(60)), default=None)
    pair: int | None = has(or_null(COUNT_FROM_1), default=None)
    task: str | None = has(or_null(TASK_NAME), default=None)
    attempt: int | None = has(or_null(COUNT_FROM_1), default=None)
    # What the agent does in them.
    solves: bool = has(YES_OR_NO, default=True)
    writes: dict[str, str] = has(table_of(TEXT, TEXT), default_factory=dict)
    deletes: list[str] = has(list_of(TEXT), default_factory=list)
    stays_behind: bool = has(YES_OR_NO, default=False)
    looks_for: list[str] = has(list_of(TEXT), default_factory=list)
    uses: list[str] = has(list_of(TEXT, 1), default_factory=lambda: ["Bash"])
    ends: str = has(one_of(*ENDS), default="finished")
    cost: float | None = has(or_null(OVER_ZERO), default=None)
    reports_cost: bool = has(YES_OR_NO, default=True)
    tool_on: str = has(one_of(*KNOWN), default="yes")
    tool_used: str = has(one_of(*KNOWN), default="yes")
    pause: float = has(NUMBER, default=0)

    def fits(self, job: Job) -> bool:
        this = {"kind": job.start.kind, "side": job.start.side, "pair": job.start.pair}
        this |= {"task": job.task, "attempt": job.attempt}
        return all(getattr(self, name) in (None, value) for name, value in this.items())


@dataclass(slots=True)
class FakeAgent:
    tasks: Path  # it knows the solutions, because it cannot find them by itself
    rules: list[Rule] = field(default_factory=list)
    bill: Path | None = None
    found: list[str] = field(default_factory=list)  # what it saw while it looked around
    last_answer: datetime | None = None
    name: str = "fake"
    version: str = field(default_factory=lambda: version("tollproof"))

    def run(self, job: Job) -> Outcome:
        rule = next((each for each in self.rules if each.fits(job)), Rule())
        self.last_answer = None
        spent, calls = 0.0, Counter()
        start: dict[str, Any] = {}
        result: dict[str, Any] = {}

        def on_line(line: bytes) -> bool:
            """The same steps as for every agent. True ends the run."""
            nonlocal spent
            said = json.loads(line)
            match said.pop("kind"):
                case "start":
                    start.update(said)
                case "found":
                    self.found += said["words"]
                case "reply":
                    # An agent has to stop by itself after the reply that crosses its limit.
                    if spent >= job.plan.limit_dollars:
                        result["ended"] = "spending_limit"
                    spent = round(spent + said["cost"], 9)
                    calls[tool_name(said["tool"])] += 1
                    self.last_answer = datetime.now(UTC)
                case "problem":
                    result["ended"] = said["problem"]
                case "result":
                    result.update(said)
            return bool(result)

        command = [sys.executable, "-I", "-B", str(PROGRAM)]
        if rule.ends == "not_started":
            command = [str(job.folders.temp / "there is no such agent")]
        done = run(
            command,
            cwd=job.folders.work,
            env=job.folders.env,
            stdin=json.dumps(self._instructions(job, rule)),
            seconds=60 * job.plan.limit_minutes,
            on_line=on_line,
        )
        if not start:
            result = {"ended": "not_started"}
        elif not result:
            result = {"ended": "time_limit" if done.time_was_up else "crashed"}
        return Outcome(
            **{"seconds": round(done.seconds, 3), "at_least": spent, "calls": dict(calls)}
            | start
            | result
        )

    def _instructions(self, job: Job, rule: Rule) -> dict[str, Any]:
        is_run, is_plain = job.start.kind == RUN, job.start.side == PLAIN
        cost = rule.cost or _made_up_cost(job)
        replies = REPLIES if is_run else 1
        writes = {}
        if rule.solves and is_run:
            solution = files_in(self.tasks / job.task / SOLUTION)
            writes = {name: path.read_text(encoding="utf-8") for name, path in solution.items()}
        return {
            "run": job.start.run,
            "bill": str(self.bill) if self.bill else None,
            "tool_on": None if is_plain else KNOWN[rule.tool_on],
            "tool_used": None if is_plain else KNOWN[rule.tool_used],
            "looks_for": rule.looks_for,
            "deletes": rule.deletes,
            "writes": writes | rule.writes,
            "stays_behind": rule.stays_behind,
            "uses": rule.uses,
            "replies": replies,
            # The live lines add up to a bit less than the final cost, as they do in Claude Code.
            "cost_of_a_reply": round(0.98 * cost / replies, 9),
            "pause": rule.pause,
            "ends": rule.ends,
            "result": {
                "cost": cost if rule.reports_cost else None,
                "turns": replies,
                "tokens": {job.plan.model: _tokens(job.plan.model, cost)},
                "first_prompt": 31_000,
                "first_prompt_from_cache": 30_000 if is_run else 15_000,
                "largest_prompt": 45_000,
            },
        }


def read_rules(path: Path) -> tuple[list[Rule], Path | None]:
    """The rules, and the file for the bill if there is one."""
    try:
        data, _ = read_toml(path)
        bill = data.pop("bill", None)
        tables = data.pop("rule", [])
        refuse_if(bool(data), "has a field that is not in the format")
        refuse_if(not isinstance(tables, list), "needs two brackets around each `rule`")
        given = {each.name: getattr(Rule(), each.name) for each in fields(Rule)}
        refuse_if(any(not isinstance(table, dict) for table in tables), "has a rule without fields")
        rules = [parse(Rule, given | table) for table in tables]
        # The agent works in another folder, so it needs the whole path.
        return rules, None if bill is None else Path(TEXT(bill)).absolute()
    except Refused as problem:
        raise Refused(f"{path.name}: {problem}") from None


def _made_up_cost(job: Job) -> float:
    """Costs that vary like those of small tasks: docs/METHOD.md section 12. No tool helps."""
    if job.start.kind == WARM_UP:
        return 0.002
    size = random.Random(f"{job.plan.seed} {job.task}").gauss(0, 0.5)  # noqa: S311 - no secret
    noise = random.Random(f"{job.plan.seed} {job.start.run}").gauss(0, 0.2)  # noqa: S311
    return round(0.05 * math.exp(size + noise), 6)


def _tokens(model: str, cost: float) -> dict[str, int]:
    """Tokens that cost this much at list prices."""
    counts = dict.fromkeys(TOKENS, 0)
    if prices := MODELS.get(model):
        for kind, share, price in (
            ("cache_write_5m", 0.5, 1.25 * prices["input"]),
            ("cache_read", 0.2, prices["cache_read"]),
            ("output", 0.3, prices["output"]),
        ):
            counts[kind] = round(share * cost / price * 1e6)
    return counts
