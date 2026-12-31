"""What `tollproof trial` prints, and the JSON that can be shared.

Private names stay out of both: docs/trial-format.md section 7. Every rule is in docs/METHOD.md.
"""

import json
import textwrap
from collections.abc import Callable, Collection
from dataclasses import asdict
from fractions import Fraction
from typing import Any

from tollproof.names import model_name
from tollproof.report.text import WIDTH, count, money
from tollproof.trial import verdict
from tollproof.trial.records import LOST, RUN, TOKENS, Plan, Tool
from tollproof.trial.runner import FAILURES, NO_MONEY
from tollproof.trial.stats import SAME
from tollproof.trial.store import MOST_TRIES, Run, Trial
from tollproof.trial.verdict import Result, results

AGENTS = {"claude-code": "Claude Code", "fake": "the fake agent"}
MADE_UP = "MADE UP. This is the fake agent, so its numbers say nothing about any tool."
# The mode stands next to every verdict, so that nobody can take it for a real or a safe one.
NEXT_TO_THE_VERDICT = {"fake": " (made up)", "unprotected": " (unprotected)"}
# docs/METHOD.md section 12: the pairs that confirm a real saving of so many percent 80% of the
# time. The tasks that come with Tollproof are small, and those from a repo can be larger.
PAIRS_FOR = {
    "starter": {40: 10, 30: 12, 20: 27, 10: 115},
    "own": {40: 17, 30: 33, 20: 82, 10: 390},
}
ENDED = {
    "turn_limit": "turn limit",
    "time_limit": "time limit",
    "spending_limit": "spending limit",
    "crashed": "crashed",
    "rate_limit": "rate limit",
    "provider_error": "provider error",
    "not_started": "did not start",
}


# --- Before a trial, and while it runs


def before(plan: Plan) -> str:
    """What the user should know before anything is spent."""
    pairs, tasks = len(plan.pairs), len(plan.tasks)
    agent, runs = AGENTS[plan.agent], pairs * len(plan.sides)
    texts = [MADE_UP] if plan.agent == "fake" else []
    if pairs < 10 or tasks < 5:
        texts.append(
            f"{count(pairs, 'pair')} on {count(tasks, 'task')} is too little for a verdict. "
            "That needs at least 10 pairs and 5 different tasks."
        )
    else:
        too_small = [saving for saving, need in PAIRS_FOR[plan.tasks_from].items() if need > pairs]
        if too_small:
            texts.append(
                f"{pairs} pairs can check a big claim. They are usually too few to prove a saving "
                f"under {too_small[0]}%."
            )
    texts.append(
        f"This will run {agent} {count(runs, 'time')}, plus tiny warm-up runs. A run that fails "
        "for technical reasons is repeated at most twice.\n"
        f"Limit per run: {money(plan.limit_dollars)}. Budget cap: {money(plan.budget_dollars)}. "
        "The last reply can go a bit over it."
    )
    return "\n\n".join(map(_wrapped, texts))


def heading(plan: Plan) -> str:
    """Over the lines of `starting` and `ended`."""
    return f"{'':<{_width(plan) + 27}}{'cost':>8}{'so far':>9}"


def starting(trial: Trial) -> str:
    """The first half of a line about one run. `ended` is the second half."""
    start, plan = trial.runs[-1].start, trial.plan
    number = f"pair {start.pair} of {len(plan.pairs)}" if start.kind == RUN else "warm-up"
    return f"{f'{number:<15}{start.side}':<{_width(plan)}}"


def _width(plan: Plan) -> int:
    return 18 + max(map(len, plan.sides))


def ended(trial: Trial) -> str:
    run = trial.runs[-1]
    how = [ENDED[run.end.ended]] if run.end.ended in ENDED else []
    if run.start.kind == RUN and run.has_result:
        how.insert(0, "solved" if run.solved else "not solved")
    elif run.start.kind == RUN:
        again = (run.start.pair, run.start.side) not in trial.done
        how = [f"{how[0]}, runs again" if again else f"not solved in {MOST_TRIES} tries"]
    cost = "?" if run.end.cost is None else money(run.end.cost)
    # An unknown cost counts as the limit of the run, as it does for the cap.
    return f"{', '.join(how) or 'done':<27}{cost:>8}{money(float(trial.most)):>9}"


def stopped(trial: Trial, why: str) -> str:
    """Why it did not go on, and what the user can do."""
    if why == NO_MONEY:
        text = (
            f"Stopped: the next run can cost {money(trial.plan.limit_dollars)}, and that does not "
            f"fit under the cap of {money(trial.budget)} any more. To go on, use `trial resume` "
            "with a higher --budget."
        )
    elif why == FAILURES:
        last = [ENDED[run.end.ended] for run in trial.runs[-2:]]
        text = (
            f"Stopped after two technical failures in a row: {' and '.join(dict.fromkeys(last))}. "
            "Look for the cause first, and then go on with `trial resume`."
        )
    else:
        text = "Stopped."
        if trial.runs and trial.runs[-1].end.ended == LOST:
            text += " The run that was on its way is lost, and counts as if it had cost its whole "
            text += "limit."
        text += " Go on with `trial resume`."
    return _wrapped(f"{text}\n{progress(trial)} `trial show` prints the numbers so far.")


def progress(trial: Trial) -> str:
    done = min(
        sum((number, side) in trial.done for number, _ in trial.pairs) for side in trial.plan.sides
    )
    return f"{done} of {count(len(trial.plan.pairs), 'pair')} done, {_spent(trial)} spent."


# --- The result


def report(trial: Trial) -> str:
    plan, found = trial.plan, results(trial)
    lines = [MADE_UP, ""] if plan.agent == "fake" else []
    for tool, result in zip(plan.tools, found, strict=True):
        lines += [*_one_tool(plan, tool, result), ""]
    if len(found) > 1:
        lines.append("ALL TOOLS")
        for tool, result in zip(plan.tools, found, strict=True):
            change = _change(result.change) if result.change is not None else ""
            lines.append(f"  {f'{tool.name} {tool.version}':<30}{result.verdict:<26}{change}")
        lines.append("")
    lines.append(f"Spent in total: {_spent(trial)}, with warm-ups and repeats.")
    return "\n".join(lines)


def _one_tool(plan: Plan, tool: Tool, result: Result) -> list[str]:
    model = model_name(plan.model) + (f", {plan.effort} effort" if plan.effort else "")
    lines = [
        f"{tool.name} {tool.version}   vs   plain {AGENTS[plan.agent].removeprefix('the ')}",
        f"{count(result.pairs, 'pair')}   {count(result.tasks, 'task')}   {model}   {plan.mode}",
        "",
    ]
    if result.pairs:
        lines += [*_costs(plan, result), *_tasks_solved(result), _tool_was_on(tool, result), ""]
        lines += [*_table(result), ""]
    else:
        lines += ["No pair is finished yet, so there are no numbers.", ""]

    lines += _label("VERDICT", _verdict(plan, tool, result))
    lines += _label("CLAIM", _claim(tool, result)) if tool.claim else []
    if notes := _notes(plan, tool, result):
        lines += ["", *(line for note in notes for line in _bullet(note))]
    return lines


def _costs(plan: Plan, result: Result) -> list[str]:
    label = "made up" if plan.agent == "fake" else "measured"

    def total(change: float | None, found: list[float] | None) -> str:
        if change is None:
            return "unknown"
        if found is None:
            return f"{_change(change)}    no likely range"
        return f"{_change(change)}    likely range: {_change(found[0])} to {_change(found[1])}"

    lines = [f"Total cost      {total(result.change, result.range)}    {label}"]
    if result.missing_costs:
        lines += [
            f"  at best       {total(result.change_at_best, result.range_at_best)}",
            f"                {count(result.missing_costs, 'run')} without a final cost. "
            "The first line counts against the tool.",
        ]
    if result.typical_change is not None:
        cheaper = f"{result.tasks_cheaper} of {count(result.tasks_compared, 'task')} got cheaper"
        lines.append(f"Typical task    {_change(result.typical_change)}    {cheaper}")
    return lines


def _tasks_solved(result: Result) -> list[str]:
    shares = {side: Fraction(share) for side, share in result.solved.items()}
    if all((share * result.tasks).denominator == 1 for share in shares.values()):
        shown = {
            side: f"{share * result.tasks} of {result.tasks}" for side, share in shares.items()
        }
    else:  # some tasks ran more than once
        shown = {side: f"{100 * float(share):.0f}%" for side, share in shares.items()}
    lines = [f"Tasks solved    {shown['tool']} with it, {shown['plain']} without it"]
    if result.luck is None:
        return [*lines, "                No difference seen in any task"]
    better, worse = result.tasks_better, result.tasks_worse
    which = f"{count(better, 'task')} went better with it" if better else ""
    which += " and " if better and worse else ""
    which += f"{worse if better else count(worse, 'task')} went worse" if worse else ""
    often = f"{100 * result.luck:.0f}% of the time"
    return [*lines, f"                {which}. Luck alone does that {often}"]


def _tool_was_on(tool: Tool, result: Result) -> str:
    text = f"Tool was on     in {result.runs_with_tool_on} of {count(result.pairs, 'run')}"
    if tool.kind in ("instructions", "setting"):
        return f"{text}. Nothing shows if it was used"
    return f"{text}, used in {result.runs_with_tool_used}"


def _table(result: Result) -> list[str]:
    def row(label: str, numbers: dict[str, Any], show: Callable[[Any], str]) -> str:
        cells = ["unknown" if numbers[side] is None else show(numbers[side]) for side in SIDES]
        return f"{label:<30}{cells[0]:>14}{cells[1]:>14}"

    tokens = {side: result.tokens_per_run[side] or dict.fromkeys(TOKENS) for side in SIDES}
    written = {
        side: None if None in kinds.values() else kinds["cache_write_5m"] + kinds["cache_write_1h"]
        for side, kinds in tokens.items()
    }
    solved = {
        side: "none solved" if Fraction(result.solved[side]) == 0 else each and f"${each:,.3f}"
        for side, each in result.cost_per_solved_task.items()
    }
    return [
        f"{'':<30}{'with it':>14}{'without it':>14}",
        row("Cost per solved task", solved, str),
        row("Turns per run", result.turns_per_run, "{:,.1f}".format),
        row("Tokens per run: new input", _each(tokens, "input"), "{:,.0f}".format),
        row("  from the cache", _each(tokens, "cache_read"), "{:,.0f}".format),
        row("  written to the cache", written, "{:,.0f}".format),
        row("  output", _each(tokens, "output"), "{:,.0f}".format),
    ]


SIDES = ("tool", "plain")


def _each(tokens: dict[str, dict[str, Any]], kind: str) -> dict[str, Any]:
    return {side: kinds[kind] for side, kinds in tokens.items()}


def _verdict(plan: Plan, tool: Tool, result: Result) -> list[str]:
    name = result.verdict + NEXT_TO_THE_VERDICT.get(plan.mode, "")
    if result.verdict == verdict.NO_VERDICT:
        reasons = [f"- {_reason(plan, reason, result)}" for reason in result.reasons]
        return [f"{name}. This trial cannot answer the question:", *reasons]
    because = {
        verdict.NOT_PROVEN: "The difference could be luck."
        if result.range
        else "One or two tasks make up most of the spend, so there is no likely range.",
        verdict.COSTS_MORE: "The whole likely range is above the cost without it.",
        verdict.SAVES: "The whole likely range is below the cost without it, and it solved at "
        "least as many tasks.",
        verdict.SOLVED_FEWER: "The whole likely range is below the cost without it, but it "
        "solved fewer tasks.",
    }
    return [f"{name}. {because[result.verdict]}"]


def _reason(plan: Plan, reason: str, result: Result) -> str:
    pairs = result.pairs
    if reason == verdict.PROVIDER_DIFFERS:
        differs = " and ".join(
            f"{abs(result.provider[side]):.1f}% {where}"
            for side, where in (("tool", "with it"), ("plain", "without it"))
        )
        return f"The provider counted other numbers than the agent: off by {differs}."
    return {
        verdict.NOT_FINISHED: f"Only {pairs} of {count(len(plan.pairs), 'planned pair')} are done.",
        verdict.TOO_FEW: "It needs at least 10 pairs and 5 different tasks.",
        verdict.NOT_ON: f"The tool was on in only {result.runs_with_tool_on} of {pairs} runs.",
        verdict.TOO_HARD: "Without the tool, fewer than half of the tasks were solved. They were "
        "too hard to say anything.",
        verdict.MISSING_COST: f"{count(result.missing_costs, 'run')} without a final cost could "
        "change the answer.",
        verdict.NO_PROVIDER: "The requests go through this tool, so the provider's own numbers "
        "are needed, and they are missing.",
        verdict.SPENDS_ELSEWHERE: "The tool also spends money elsewhere, and a trial cannot see "
        "that. These numbers are the cost of the agent only.",
    }[reason]


def _claim(tool: Tool, result: Result) -> list[str]:
    if result.claim is None:
        return [f'"{tool.claim.says}" is not about the total cost, so it was not checked.']
    said, answer, found = result.claim["percent"], result.claim["answer"], result.claim["range"]
    tokens = result.claim["of"] == "output_tokens"
    question = f"Does it save {said:g}%{' of the output tokens' if tokens else ''}?"
    if answer is None:
        return [f"{question} There is no answer without a verdict."]
    ranges = (found,) if tokens else (result.range, result.range_at_best)
    if len({verdict.claim_answer(each, said) for each in ranges}) > 1:
        because = "Runs without a final cost could change the answer."
    elif found is None:
        missing = tokens and result.claim["change"] is None
        because = "Some runs did not say how many." if missing else "There is no likely range."
    elif answer == verdict.YES:
        because = f"Even the smallest saving in the range is {_change(found[1], said)}."
    elif answer == verdict.NOT_HERE:
        most = f"The range ends at {_change(found[0], said)}."
        because = most if found[0] < 0 else "It did not save anything here."
    else:
        because = f"The range goes from {_change(found[0], said)} to {_change(found[1], said)}."
    fewer = result.verdict == verdict.SOLVED_FEWER
    return [f"{question} {answer}. {because}{' It also solved fewer tasks.' if fewer else ''}"]


def _notes(plan: Plan, tool: Tool, result: Result) -> list[str]:
    """What else the user has to know. docs/METHOD.md section 7 asks for most of it."""
    notes = []
    needed = result.pairs_for_10_percent
    if needed and result.verdict in (verdict.NOT_PROVEN, verdict.NO_VERDICT):
        alone = ", in a trial with this tool alone" if len(plan.tools) > 1 else ""
        notes.append(f"Confirming a 10% saving would take about {needed} pairs like these{alone}.")
    if tool.changes:
        notes.append(f"This tool changes this on purpose: {', '.join(tool.changes)}.")
    with_it, without = (result.repeats[side] for side in SIDES)
    if with_it or without:
        notes.append(
            f"Runs that were repeated for technical reasons: {with_it} with it, {without} "
            "without it."
        )
    with_it, without = (result.first_prompt_from_cache[side] for side in SIDES)
    if None not in (with_it, without) and abs(with_it - without) >= 10 + 100 * SAME:
        notes.append(
            f"The sides did not start equally warm. {with_it:.0f}% of the first prompt came from "
            f"the cache with it, and {without:.0f}% without it. That alone can change the cost."
        )
    off = [
        f"{abs(each):.1f}% {'more' if each > 0 else 'less'} {where}"
        for side, where in (("tool", "with it"), ("plain", "without it"))
        if (each := result.own_prices[side]) is not None and abs(each) >= 1 + 100 * SAME
    ]
    if off:
        notes.append(
            f"At our prices, these tokens cost {' and '.join(off)} than the agent reported."
        )
    if result.pairs:
        notes.append("Solving as many tasks in a small trial does not prove equal quality.")
        if result.provider is None:
            notes.append("These numbers were not compared with those of the provider.")
        elif verdict.PROVIDER_DIFFERS not in result.reasons:
            notes.append("The provider's own numbers match, within 2%.")
    return notes


# --- Pieces


def _wrapped(text: str) -> str:
    return "\n".join(textwrap.fill(line, WIDTH) for line in text.splitlines())


def _bullet(text: str) -> list[str]:
    return textwrap.wrap(f"- {text}", WIDTH, subsequent_indent="  ")


def _label(label: str, texts: list[str]) -> list[str]:
    """The label once, and everything else in a column next to it."""
    lines = []
    for text in texts:
        inside = " " * (12 if text.startswith("- ") else 10)
        first = " " * 10
        lines += textwrap.wrap(text, WIDTH, initial_indent=first, subsequent_indent=inside)
    return [f"{label:<10}{lines[0][10:]}", *lines[1:]]


def _change(percent: float, border: float = 0) -> str:
    """Such as `4% lower`. It gets more digits if rounding would move it onto or over a border: no
    change, or the size of the claim. So the text never disagrees with the verdict next to it.
    """
    size = abs(percent)
    if size < 100 * SAME:
        return "no change"
    digits = 0
    while digits < 4 and any(
        (round(size, digits) > each, round(size, digits) == each) != (size > each, size == each)
        for each in (0, border)
    ):
        digits += 1
    return f"{size:,.{digits}f}% {'lower' if percent < 0 else 'higher'}"


def _spent(trial: Trial) -> str:
    least, most = float(trial.least), float(trial.most)
    return money(most) if least == most else f"{money(least)} to {money(most)}"


# --- To share


def as_json(trial: Trial, our_tasks: Collection[str]) -> str:
    """Section 7 of the format. `our_tasks` are the names of the tasks that come with Tollproof."""
    plan = trial.plan
    tasks: dict[str, str] = {}
    for pair in plan.pairs:
        ours = plan.tasks_from == "starter" and pair.task in our_tasks
        tasks.setdefault(pair.task, pair.task if ours else f"task {len(tasks) + 1}")
    same = "tollproof system mode agent agent_version model effort cache_minutes limit_dollars"
    same += " limit_minutes limit_turns seed tasks_from"
    tools = [asdict(tool) for tool in plan.tools]
    for tool in tools:
        del tool["hash"]
    shared: dict[str, Any] = {"format": plan.format}
    shared |= {name: getattr(plan, name) for name in same.split()}
    shared |= {
        "model": model_name(plan.model),
        "label": "made up" if plan.agent == "fake" else "measured",
        "date": f"{plan.created:%Y-%m-%d}",
        "budget_dollars": trial.budget,
        "spent": {"at_least": float(trial.least), "at_most": float(trial.most)},
        "tasks": list(tasks.values()),
        "tools": tools,
        "pairs": [{"task": tasks[pair.task], "order": pair.order} for pair in plan.pairs],
        "runs": [_shared_run(trial, run) for run in trial.runs],
        "results": [asdict(result) for result in results(trial)],
    }
    return json.dumps(shared, indent=2, allow_nan=False)


def _shared_run(trial: Trial, run: Run) -> dict[str, Any]:
    start, end = run.start, asdict(run.end)
    for name in ("line", "run", "at"):
        del end[name]
    if end["tokens"] is not None:
        models: dict[str, dict[str, int]] = {}
        for model, counts in end["tokens"].items():
            seen = models.setdefault(model_name(model), dict.fromkeys(TOKENS, 0))
            for kind in TOKENS:
                seen[kind] += counts[kind]
        end["tokens"] = models
    started = (start.at - trial.runs[0].start.at).total_seconds()
    known = {"run": start.run, "kind": start.kind, "pair": start.pair, "side": start.side}
    return known | {"started": started} | end
