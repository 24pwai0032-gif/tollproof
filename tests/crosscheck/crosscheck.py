"""Independent SciPy check of trial-format §7. Only the plan, run ledger and
optional provider totals are inputs. Dollar amounts stay rational until export.
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, sqrt
from pathlib import Path
from statistics import median

from scipy.stats import binomtest, t

KINDS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
RESULTS = {"finished", "turn_limit", "time_limit", "spending_limit", "crashed"}
RETRY = {"rate_limit", "provider_error", "not_started", "lost"}
EPSILON = Fraction(1, 10_000)  # percentage points, strictly less than this is a tie

PLAN = """format trial created tollproof system mode agent agent_version model effort
          cache_minutes limit_dollars limit_minutes limit_turns budget_dollars seed
          tasks_from tasks tools pairs"""
TOOL = "name version kind touches changes spends_elsewhere claim hash"
END = """line run ended at seconds cost at_least turns tokens first_prompt
         first_prompt_from_cache largest_prompt tool_on tool_used tests_expected
         tests_passed calls"""


def require(condition):
    if not condition:
        raise ValueError("Invalid trial record")


def fields(record, names):
    require(isinstance(record, dict) and record.keys() == set(names.split()))


def unique(items):
    record = dict(items)
    require(len(record) == len(items))
    return record


def read_json(text):
    return json.loads(text, parse_float=Fraction, object_pairs_hook=unique)


def check_tokens(tokens):
    for usage in tokens.values():
        fields(usage, " ".join(KINDS))


def check_plan(plan):
    fields(plan, PLAN)
    require(plan["format"] == 1 and 1 <= len(plan["tools"]) <= 9)
    sides = {"plain"}
    for tool in plan["tools"]:
        fields(tool, TOOL)
        require(tool["name"] not in sides)
        sides.add(tool["name"])
        if tool["claim"] is not None:
            fields(tool["claim"], "says source percent of")
    for pair in plan["pairs"]:
        fields(pair, "task order")
        require(set(pair["order"]) == sides and len(pair["order"]) == len(sides))
    require({pair["task"] for pair in plan["pairs"]} == plan["tasks"].keys())
    return sides


def read_runs(lines, plan, sides):
    """Keep every attempt for billing, including an unclosed start as a loss."""
    all_runs = {side: [] for side in sides}
    attempts = defaultdict(list)
    pending = None

    def finish(start, end):
        if end["tokens"] is not None:
            check_tokens(end["tokens"])
        side = start["side"]
        all_runs[side].append(end)
        if start["kind"] == "run":
            attempts[start["pair"], side].append(end)

    number = 0
    for line in lines:
        row = read_json(line)
        if row["line"] == "start":
            fields(row, "line run kind pair side at")
            number += 1
            require(pending is None and row["run"] == number and row["side"] in sides)
            if row["kind"] == "run":
                require(1 <= row["pair"] <= len(plan["pairs"]))
            else:
                require(row["kind"] == "warm-up" and row["pair"] is None)
            pending = row
        elif row["line"] == "budget":
            fields(row, "line at dollars")
        else:
            fields(row, END)
            require(row["line"] == "end" and row["ended"] in RESULTS | RETRY)
            require(pending is not None and row["run"] == pending["run"])
            finish(pending, row)
            pending = None
    if pending is not None:
        lost = dict.fromkeys(END.split())
        lost.update(ended="lost", at_least=0, calls={})
        finish(pending, lost)

    done = {side: {} for side in sides}
    repeats = dict.fromkeys(sides, 0)
    for (pair, side), runs in attempts.items():
        require(len(runs) <= 3 and all(r["ended"] in RETRY for r in runs[:-1]))
        repeats[side] += len(runs) - 1
        if len(runs) == 3 or runs[-1]["ended"] in RESULTS:
            done[side][pair] = runs[-1]
    return all_runs, done, repeats


def bounds(run, limit):
    if run["cost"]:
        return run["cost"], run["cost"]
    low = run["at_least"]
    return low, max(low, limit)


def average(values):
    values = list(values)
    return Fraction(sum(values), len(values)) if values else None


def percent(a, b):
    return 100 * (Fraction(b, a) - 1) if a else None


def compare(x, y):
    if abs(x - y) < EPSILON:
        return 0
    return 1 if x > y else -1


@dataclass(frozen=True)
class Estimate:
    change: Fraction | None
    interval: tuple | None = None
    pairs: int | None = None

    def verdict(self, fewer):
        if self.interval is not None:
            low, high = self.interval
            if compare(low, 0) > 0:
                return "COSTS MORE"
            if compare(high, 0) < 0:
                return "SAVES, BUT SOLVED FEWER" if fewer else "SAVES"
        return "NOT PROVEN"

    def answer(self, claim):
        if self.interval is not None:
            low, high = self.interval
            if compare(-high, claim) >= 0:
                return "YES, HERE"
            if compare(-low, claim) < 0:
                return "NOT HERE"
        return "CANNOT TELL"


def estimate(means, k, pairs):
    """Invert a paired t test around the observed ratio (METHOD §§7, 9, 12)."""
    n = len(means)
    if not n:
        return Estimate(None)
    plain, tool = zip(*means, strict=True)
    a, b = average(plain), average(tool)
    change = percent(a, b)
    if not a or n == 1:
        return Estimate(change)

    # For ratio b/a + d, test residual - d*plain against zero. Centering
    # here gives an exact double root for proportional samples, even at 0%.
    ratio = b / a
    residual = [y - ratio * x for x, y in means]
    t2 = Fraction(float(t.isf(0.025 / k, df=n - 1))) ** 2
    factor = t2 / (n * (n - 1))
    A = a**2 - factor * sum((x - a) ** 2 for x in plain)
    if A <= 0:
        return Estimate(change)

    # A*d² + 2*cov*d - var <= 0, where cov and var include the t factor.
    cov = factor * sum((x - a) * e for x, e in zip(plain, residual, strict=True))
    var = factor * sum(e**2 for e in residual)
    center = ratio - cov / A
    width2 = (cov / A) ** 2 + var / A
    width = Fraction(sqrt(width2))
    lower, upper = max(0, center - width), center + width
    interval = (100 * (lower - 1), 100 * (upper - 1))

    # Use the clipped range. Keep the square exact at multiples of five.
    needed = 10  # Also the minimum for a zero ratio with zero width.
    if ratio:
        if center < width:
            width2 = (upper / 2) ** 2
        raw = pairs * 27**2 * width2 / (t2 * ratio**2)
        needed = max(10, 5 * ceil(raw / 5))
    return Estimate(change, interval, needed)


def solved(run):
    return run["tests_expected"] is not None and run["tests_passed"] == run["tests_expected"]


def token_count(run, kind):
    return sum(usage[kind] for usage in run["tokens"].values())


def summaries(runs):
    """Descriptive statistics use individual counted runs, including failures."""
    successes = sum(map(solved, runs))
    costs = [r["cost"] for r in runs if r["cost"]]
    with_tokens = [r for r in runs if r["tokens"] is not None]
    return {
        "cost_per_solved_task": (
            Fraction(sum(costs), successes) if successes and len(costs) == len(runs) else None
        ),
        "turns_per_run": average(r["turns"] for r in runs if r["turns"] is not None),
        "tokens_per_run": (
            {kind: average(token_count(r, kind) for r in with_tokens) for kind in KINDS}
            if with_tokens
            else None
        ),
        "first_prompt_from_cache": average(
            Fraction(100 * r["first_prompt_from_cache"], r["first_prompt"])
            for r in runs
            if r["first_prompt"] and r["first_prompt_from_cache"] is not None
        ),
        "own_prices": own_prices(runs),
    }


# log-format §4: cents per million for input, output and cache reads.
# For provider comparisons even long Haiku prompts use these normal rates.
PRICES = {
    "claude-fable-5-2": (800, 4000, 20),
    "claude-fable-5-1": (1000, 5000, 25),
    "claude-fable-5": (1000, 5000, 100),
    "claude-opus-5-6": (400, 2000, 20),
    "claude-opus-5-5": (400, 2000, 20),
    "claude-opus-5": (500, 2500, 50),
    "claude-opus-4-8": (500, 2500, 50),
    "claude-opus-4-7": (500, 2500, 50),
    "claude-opus-4-6": (500, 2500, 50),
    "claude-opus-4-5": (500, 2500, 50),
    "claude-opus-4-5-20251101": (500, 2500, 50),
    "claude-sonnet-5-6": (200, 1000, 10),
    "claude-sonnet-5-5": (200, 1000, 10),
    "claude-sonnet-5": (200, 1000, 20),
    "claude-sonnet-4-6": (300, 1500, 30),
    "claude-haiku-5-5": (10, 50, 1),
    "claude-haiku-4-5": (100, 500, 10),
    "claude-haiku-4-5-20251001": (100, 500, 10),
}


def priced(tokens):
    total = 0
    for model, counts in tokens.items():
        if model not in PRICES:
            return None
        entry, output, read = PRICES[model]
        rates = (entry, output, read, Fraction(5 * entry, 4), 2 * entry)
        total += sum(counts[key] * rate for key, rate in zip(KINDS, rates, strict=True))
    return Fraction(total, 100_000_000)


def own_prices(runs):
    ours = reported = 0
    for run in runs:
        if not run["cost"] or run["tokens"] is None:
            continue
        if "claude-haiku-5-5" in run["tokens"]:
            if run["largest_prompt"] is None or run["largest_prompt"] > 100_000:
                return None
        price = priced(run["tokens"])
        if price is None:
            return None
        ours += price
        reported += run["cost"]
    return percent(reported, ours)


def provider_difference(runs, provider_tokens, limit):
    """Use normal prices even for long prompts. Include warm-ups and retries."""
    provider = priced(provider_tokens)
    if provider is None:
        return None
    low = high = 0
    for run in runs:
        if run["tokens"] is None:
            least, most = bounds(run, limit)
        else:
            least = most = priced(run["tokens"])
            if least is None:
                return None
        low += least
        high += most
    if not high:
        return None
    if low <= provider <= high:
        return 0
    return percent(low if provider < low else high, provider)


def claim_result(claim, groups, k, pairs, worst, best, reasons):
    if not claim or claim["of"] not in ("cost", "output_tokens"):
        return None
    if claim["of"] == "output_tokens":
        output = []
        for sides in groups.values():
            if any(run["tokens"] is None for runs in sides for run in runs):
                output = []
                break
            output.append(tuple(average(token_count(r, "output") for r in runs) for runs in sides))
        worst = best = estimate(output, k, pairs)
    target = claim["percent"]
    answer = worst.answer(target)
    if reasons:
        answer = None
    elif answer != best.answer(target):
        answer = "CANNOT TELL"
    return {
        "percent": target,
        "of": claim["of"],
        "answer": answer,
        "change": worst.change,
        "range": worst.interval,
    }


def result(plan, tool, done, repeats, differences):
    name = tool["name"]
    k = len(plan["tools"])
    limit = plan["limit_dollars"]
    groups = defaultdict(lambda: ([], []))
    plain, tested = [], []
    for i, pair in enumerate(plan["pairs"], 1):
        if i in done["plain"] and i in done[name]:
            left, right = groups[pair["task"]]
            left.append(done["plain"][i])
            right.append(done[name][i])
            plain.append(left[-1])
            tested.append(right[-1])

    pairs, tasks = len(plain), len(groups)
    on = sum(r["tool_on"] is True for r in tested)
    missing = sum(not r["cost"] for r in plain + tested)
    unfavorable, favorable, typical = [], [], []
    plain_shares, tool_shares = [], []
    better = worse = 0
    for left, right in groups.values():
        pl, ph = zip(*(bounds(r, limit) for r in left), strict=True)
        tl, th = zip(*(bounds(r, limit) for r in right), strict=True)
        unfavorable.append((average(pl), average(th)))
        favorable.append((average(ph), average(tl)))
        if all(r["cost"] for r in left + right):
            typical.append(percent(sum(pl), sum(tl)))

        p, q = average(map(solved, left)), average(map(solved, right))
        plain_shares.append(p)
        tool_shares.append(q)
        better += q > p
        worse += q < p

    p, q = average(plain_shares), average(tool_shares)
    fewer = tasks > 0 and q < p
    worst = estimate(unfavorable, k, pairs)
    best = estimate(favorable, k, pairs) if missing else worst
    verdict = worst.verdict(fewer)
    provider = None
    if differences["plain"] is not None and differences[name] is not None:
        provider = {"plain": differences["plain"], "tool": differences[name]}

    reasons = []
    if pairs < len(plan["pairs"]):
        reasons.append("not finished")
    if tasks < 5 or pairs < 10:
        reasons.append("too few tasks or pairs")
    if pairs and compare(Fraction(100 * on, pairs), 90) < 0:
        reasons.append("the tool was not on")
    if tasks and p < Fraction(1, 2):
        reasons.append("plain solved too few")
    if verdict != best.verdict(fewer):
        reasons.append("a missing cost decides")
    if provider is None and tool["kind"] == "proxy":
        reasons.append("the provider's numbers are missing")
    if provider and any(compare(abs(value), 2) > 0 for value in provider.values()):
        reasons.append("the provider's numbers do not match")
    if tool["spends_elsewhere"]:
        reasons.append("the tool spends money elsewhere")

    left_stats, right_stats = summaries(plain), summaries(tested)
    return {
        "tool": name,
        "verdict": "NO VERDICT" if reasons else verdict,
        "reasons": reasons,
        "pairs": pairs,
        "tasks": tasks,
        "missing_costs": missing,
        "change": worst.change,
        "range": worst.interval,
        "change_at_best": best.change,
        "range_at_best": best.interval,
        "typical_change": median(typical) if typical else None,
        "tasks_cheaper": sum(compare(c, 0) < 0 for c in typical),
        "tasks_compared": len(typical),
        "solved": {"plain": str(p) if tasks else None, "tool": str(q) if tasks else None},
        "tasks_better": better,
        "tasks_worse": worse,
        "luck": float(binomtest(better, better + worse).pvalue) if better + worse else None,
        **{key: {"plain": left_stats[key], "tool": right_stats[key]} for key in left_stats},
        "runs_with_tool_on": on,
        "runs_with_tool_used": sum(r["tool_used"] is True for r in tested),
        "repeats": {"plain": repeats["plain"], "tool": repeats[name]},
        "provider": provider,
        "claim": claim_result(tool["claim"], groups, k, pairs, worst, best, reasons),
        "pairs_for_10_percent": worst.pairs,
    }


def export(value):
    if isinstance(value, dict):
        return {key: export(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [export(item) for item in value]
    return float(value) if isinstance(value, Fraction) else value


def results(folder):
    """Return the section 7 results list in plan order for a trial directory."""
    root = Path(folder).resolve(strict=True)

    def trial_file(name):
        path = root / name
        require(path.resolve().parent == root and not path.is_symlink())
        return path

    plan = read_json(trial_file("plan.json").read_text(encoding="utf-8"))
    sides = check_plan(plan)
    with trial_file("runs.jsonl").open(encoding="utf-8") as stream:
        runs, done, repeats = read_runs(stream, plan, sides)
    differences = dict.fromkeys(sides)
    path = trial_file("provider.json")
    if path.exists():
        provider = read_json(path.read_text(encoding="utf-8"))
        require(provider.keys() == sides)
        for side, tokens in provider.items():
            check_tokens(tokens)
            differences[side] = provider_difference(runs[side], tokens, plan["limit_dollars"])

    return [export(result(plan, tool, done, repeats, differences)) for tool in plan["tools"]]
