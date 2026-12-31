"""What a trial says about each tool. docs/METHOD.md sections 6 to 12 have the rules.

Changes are in percent in a `Result`, as in docs/trial-format.md, and fractions everywhere else.
"""

import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from tollproof.logs.prices import MODELS, cost, prices_for
from tollproof.logs.reader import Usage
from tollproof.trial.records import PLAIN, TOKENS, Claim, Tool
from tollproof.trial.stats import SAME, Range, likely_range, luck, pairs_needed
from tollproof.trial.store import Run, Trial

NO_VERDICT = "NO VERDICT"
NOT_PROVEN = "NOT PROVEN"
COSTS_MORE = "COSTS MORE"
SAVES = "SAVES"
SOLVED_FEWER = "SAVES, BUT SOLVED FEWER"
YES, NOT_HERE, CANNOT_TELL = "YES, HERE", "NOT HERE", "CANNOT TELL"

NOT_FINISHED = "not finished"
TOO_FEW = "too few tasks or pairs"
NOT_ON = "the tool was not on"
TOO_HARD = "plain solved too few"
MISSING_COST = "a missing cost decides"
NO_PROVIDER = "the provider's numbers are missing"
PROVIDER_DIFFERS = "the provider's numbers do not match"
SPENDS_ELSEWHERE = "the tool spends money elsewhere"

Both = dict[str, Any]  # one number for `plain` and one for `tool`


@dataclass(frozen=True, slots=True, kw_only=True)
class Result:
    """docs/trial-format.md section 7 explains every field."""

    tool: str
    verdict: str
    reasons: list[str]
    pairs: int
    tasks: int
    missing_costs: int
    change: float | None
    range: list[float] | None
    change_at_best: float | None
    range_at_best: list[float] | None
    typical_change: float | None
    tasks_cheaper: int
    tasks_compared: int
    solved: Both
    tasks_better: int
    tasks_worse: int
    luck: float | None
    cost_per_solved_task: Both
    turns_per_run: Both
    tokens_per_run: Both
    runs_with_tool_on: int
    runs_with_tool_used: int
    repeats: Both
    first_prompt_from_cache: Both
    own_prices: Both
    provider: Both | None
    claim: dict[str, Any] | None
    pairs_for_10_percent: int | None


def results(trial: Trial) -> list[Result]:
    return [_result(trial, tool) for tool in trial.plan.tools]


@dataclass(slots=True)
class _Side:
    """The runs that count of one side, in pairs in which both sides are done."""

    tasks: list[list[Run]]  # for each task

    @property
    def runs(self) -> list[Run]:
        return [run for task in self.tasks for run in task]

    def per_task(self, number: Callable[[Run], float]) -> list[float]:
        return [statistics.fmean(number(run) for run in task) for task in self.tasks]

    @property
    def solved(self) -> list[Fraction]:
        """The share of the runs of each task that solved it."""
        return [Fraction(sum(run.solved for run in task), len(task)) for task in self.tasks]


def _result(trial: Trial, tool: Tool) -> Result:
    plan, done = trial.plan, trial.done
    pairs = [
        (pair.task, done[number, PLAIN], done[number, tool.name])
        for number, pair in trial.pairs
        if (number, PLAIN) in done and (number, tool.name) in done
    ]
    names = dict.fromkeys(task for task, _, _ in pairs)
    plain = _Side([[run for task, run, _ in pairs if task == name] for name in names])
    tested = _Side([[run for task, _, run in pairs if task == name] for name in names])

    def compare(plain_costs: list[float], tool_costs: list[float]) -> "_Change":
        return _Change(plain_costs, tool_costs, len(plan.tools))

    worst = compare(plain.per_task(lambda run: run.least), tested.per_task(lambda run: run.most))
    best = compare(plain.per_task(lambda run: run.most), tested.per_task(lambda run: run.least))
    solved = {"plain": _mean(plain.solved), "tool": _mean(tested.solved)}
    better = sum(b > a for a, b in zip(plain.solved, tested.solved, strict=True))
    worse = sum(b < a for a, b in zip(plain.solved, tested.solved, strict=True))
    solved_fewer = bool(pairs) and solved["tool"] < solved["plain"]
    verdicts = [_verdict(change.range, solved_fewer) for change in (worst, best)]

    turned_on = sum(run.end.tool_on is True for run in tested.runs)
    provider = _provider(trial, tool)
    reasons = {
        NOT_FINISHED: len(pairs) < len(plan.pairs),
        TOO_FEW: len(names) < 5 or len(pairs) < 10,
        NOT_ON: 10 * turned_on < 9 * len(pairs),
        TOO_HARD: bool(pairs) and solved["plain"] < Fraction(1, 2),
        MISSING_COST: verdicts[0] != verdicts[1],
        NO_PROVIDER: tool.kind == "proxy" and provider is None,
        PROVIDER_DIFFERS: any(
            abs(differs) >= 2 + 100 * SAME for differs in (provider or {}).values()
        ),
        SPENDS_ELSEWHERE: tool.spends_elsewhere,
    }
    reasons = [reason for reason, applies in reasons.items() if applies]

    compared = [
        b / a - 1
        for task_plain, task_tool in zip(plain.tasks, tested.tasks, strict=True)
        if all(run.end.cost is not None for run in task_plain + task_tool)
        for a, b in [(_average_cost(task_plain), _average_cost(task_tool))]
    ]
    sides = {"plain": plain.runs, "tool": tested.runs}

    def both(number: Callable[[list[Run]], Any]) -> Both:
        return {side: number(runs) for side, runs in sides.items()}

    return Result(
        tool=tool.name,
        verdict=NO_VERDICT if reasons else verdicts[0],
        reasons=reasons,
        pairs=len(pairs),
        tasks=len(names),
        missing_costs=sum(run.end.cost is None for runs in sides.values() for run in runs),
        change=_percent(worst.change),
        range=_percents(worst.range),
        change_at_best=_percent(best.change),
        range_at_best=_percents(best.range),
        typical_change=_percent(statistics.median(compared)) if compared else None,
        tasks_cheaper=sum(change <= -SAME for change in compared),
        tasks_compared=len(compared),
        solved={side: None if share is None else str(share) for side, share in solved.items()},
        tasks_better=better,
        tasks_worse=worse,
        luck=luck(better, worse),
        cost_per_solved_task=both(_cost_per_solved_task),
        turns_per_run=both(
            lambda runs: _mean([r.end.turns for r in runs if r.end.turns is not None])
        ),
        tokens_per_run=both(_tokens_per_run),
        runs_with_tool_on=turned_on,
        runs_with_tool_used=sum(run.end.tool_used is True for run in tested.runs),
        repeats={
            side: sum(run.start.side == name for run in trial.repeats)
            for side, name in (("plain", PLAIN), ("tool", tool.name))
        },
        first_prompt_from_cache=both(_first_prompt_from_cache),
        own_prices=both(_own_prices),
        provider=provider,
        claim=_check_claim(tool.claim, plain, tested, worst, best, len(plan.tools), bool(reasons)),
        pairs_for_10_percent=worst.range
        and pairs_needed(0.10, worst.change, worst.range, len(names), len(pairs), len(plan.tools)),
    )


class _Change:
    """How much the total differs between the sides, from one number per task and side."""

    def __init__(self, plain: Sequence[float], tool: Sequence[float], tools: int) -> None:
        self.change = sum(tool) / sum(plain) - 1 if sum(plain) else None
        self.range = likely_range(plain, tool, tools)


def _verdict(found: Range | None, solved_fewer: bool) -> str:
    """Without the reasons for no verdict."""
    if found is None or (found[0] < SAME and found[1] > -SAME):
        return NOT_PROVEN
    if found[0] >= SAME:
        return COSTS_MORE
    return SOLVED_FEWER if solved_fewer else SAVES


def claim_answer(found: Sequence[float] | None, claim: float) -> str:
    """Both are in percent."""
    if found is None:
        return CANNOT_TELL
    smallest, largest = -found[1], -found[0]
    if smallest > claim - 100 * SAME:
        return YES
    return NOT_HERE if largest <= claim - 100 * SAME else CANNOT_TELL


def _check_claim(
    claim: Claim | None,
    plain: _Side,
    tested: _Side,
    worst: _Change,
    best: _Change,
    tools: int,
    no_verdict: bool,
) -> dict[str, Any] | None:
    if claim is None or claim.percent is None:
        return None
    if claim.of == "output_tokens":
        if all(run.end.tokens is not None for run in plain.runs + tested.runs):
            worst = _Change(plain.per_task(_output), tested.per_task(_output), tools)
        else:
            worst = _Change([], [], tools)
        best = worst
    answers = {claim_answer(_percents(change.range), claim.percent) for change in (worst, best)}
    answer = answers.pop() if len(answers) == 1 else CANNOT_TELL
    return {
        "percent": claim.percent,
        "of": claim.of,
        "answer": None if no_verdict else answer,
        "change": _percent(worst.change),
        "range": _percents(worst.range),
    }


def _output(run: Run) -> float:
    return sum(counts["output"] for counts in run.end.tokens.values())


# --- Numbers about the runs of one side. None if there are no runs that can tell.


def _mean(numbers: Iterable[Any]) -> Any:
    numbers = list(numbers)
    return sum(numbers) / len(numbers) if numbers else None


def _average_cost(runs: list[Run]) -> float:
    return statistics.fmean(run.end.cost for run in runs)


def _cost_per_solved_task(runs: list[Run]) -> float | None:
    solved = sum(run.solved for run in runs)
    if not solved or any(run.end.cost is None for run in runs):
        return None
    return sum(run.end.cost for run in runs) / solved


def _tokens_per_run(runs: list[Run]) -> dict[str, float] | None:
    known = [run.end.tokens.values() for run in runs if run.end.tokens is not None]
    if not known:
        return None
    return {
        kind: sum(counts[kind] for models in known for counts in models) / len(known)
        for kind in TOKENS
    }


def _first_prompt_from_cache(runs: list[Run]) -> float | None:
    ends = [run.end for run in runs if run.end.first_prompt is not None]
    return _mean(100 * end.first_prompt_from_cache / end.first_prompt for end in ends)


def _own_prices(runs: list[Run]) -> float | None:
    """How far our prices are from the costs that the agent reported, in percent."""
    known = [run.end for run in runs if run.end.cost is not None and run.end.tokens is not None]
    ours = [None if _could_have_long_prompt(end) else price(end.tokens) for end in known]
    if not known or None in ours:
        return None
    return 100 * (sum(ours) / sum(end.cost for end in known) - 1)


def _could_have_long_prompt(end: Any) -> bool:
    limits = [MODELS.get(model, {}).get("long_prompt") for model in end.tokens]
    return any(
        limit is not None and (end.largest_prompt is None or end.largest_prompt > limit)
        for limit in limits
    )


def price(tokens: dict[str, dict[str, int]]) -> float | None:
    """The normal price of these tokens, or None if we do not know one of the models."""
    total = 0.0
    for model, counts in tokens.items():
        usage = Usage(
            fresh=counts["input"],
            cache_read=counts["cache_read"],
            write_5m=counts["cache_write_5m"],
            write_1h=counts["cache_write_1h"],
            output=counts["output"],
        )
        prices = prices_for(model, usage, many_replies=True)
        if prices is None:
            return None
        total += cost(usage, prices)
    return total


# --- The provider's own numbers


def _provider(trial: Trial, tool: Tool) -> Both | None:
    if trial.provider is None:
        return None
    found = {}
    for side, name in (("plain", PLAIN), ("tool", tool.name)):
        theirs, least, most = price(trial.provider[name]), 0.0, 0.0
        for run in trial.runs:
            if run.start.side == name:
                known = run.end.tokens is not None
                ours = price(run.end.tokens) if known else None
                if known and ours is None:
                    return None
                least += ours if known else run.least
                most += ours if known else run.most
        if theirs is None or not most:
            return None
        found[side] = provider_differs((least, most), theirs)
    return found


def provider_differs(ours: Range, theirs: float) -> float:
    """In percent, from the nearer end of what the runs can have cost by our own numbers."""
    least, most = ours
    if least <= theirs <= most:
        return 0.0
    return 100 * (theirs / (least if theirs < least else most) - 1)


def _percent(change: float | None) -> float | None:
    return None if change is None else 100 * change


def _percents(found: Range | None) -> list[float] | None:
    return None if found is None else [100 * end for end in found]
