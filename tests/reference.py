"""The rules of docs/METHOD.md in plain Python, only to check the numbers in the documents.

Prices, patterns and command lists are read from the documents, not repeated here. When the real
code for a rule exists, test_examples.py calls that instead, and the rule goes away here.
Astra must not read this file: its own numbers are the second opinion.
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


# --- Part A: scan


def reply_cost(model: str, usage: dict[str, Any]) -> float | None:
    if model not in PRICES or usage.get("speed", "standard") != "standard":
        return None
    price_in, price_out, price_read = PRICES[model]
    fresh, read = usage.get("input", 0), usage["cache_read"]
    write_5m, write_1h = usage.get("write_5m", 0), usage["write_1h"]
    dollars = fresh * price_in + read * price_read + usage["output"] * price_out
    dollars += (write_5m * 1.25 + write_1h * 2) * price_in
    if model == "claude-haiku-5-5" and fresh + read + write_5m + write_1h > 100_000:
        dollars *= 5
    if usage.get("inference_geo") == "us":
        dollars *= 1.1
    return dollars / 1e6


def on_the_list(command: str) -> bool:
    command = re.sub(r"2>&1|2?>/dev/null", " ", command)
    parts = [part.split() for part in re.split(r"&&|\|\||[;|\n]", command) if part.strip()]
    allowed = [e.split() for key in ("reading", "checking", "ignored") for e in SETTINGS[key]]
    runners = [runner.split() for runner in SETTINGS["runners"]]
    for words in parts:
        if any(sign in " ".join(words) for sign in SETTINGS["never"]):
            return False
        while runner := next((r for r in runners if words[: len(r)] == r), None):
            words = words[len(runner) :]
        if not any(words[: len(entry)] == entry for entry in allowed):
            return False
    return bool(parts)


def cleaned_error(text: str) -> str:
    signs = re.compile("error|exception|failed|cannot|not found", re.IGNORECASE)
    lines = [line for line in text.splitlines() if line.strip()]
    chosen = [line for line in lines if signs.search(line)] or lines[-1:]
    for pattern, new in SETTINGS["clean"]:
        chosen = [re.sub(pattern, new, line).strip() for line in chosen]
    return "\n".join(chosen)


def same_result(first: str, second: str) -> bool:
    colours, _ = SETTINGS["clean"][0]
    pattern, new = SETTINGS["durations"]
    first, second = (re.sub(pattern, new, re.sub(colours, "", text)) for text in (first, second))
    return first == second


def full_path(path: str, cwd: str) -> str:
    path, cwd = path.replace("\\", "/"), cwd.replace("\\", "/")
    has_drive = re.compile("[A-Za-z]:")
    if not path.startswith("/") and not has_drive.match(path):
        path = f"{cwd}/{path}"
    return path.lower() if has_drive.match(path) else path


def characters(block: dict[str, Any]) -> int:
    if block["type"] == "text":
        return len(block["text"])
    if block["type"] in ("image", "document"):
        return 4000
    value = block["input"] if block["type"] == "tool_use" else block
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def shared(tokens: float, by_characters: dict[str, int]) -> dict[str, float]:
    total = sum(by_characters.values())
    if not total:
        return {"messages": tokens}
    return {part: tokens * count / total for part, count in by_characters.items()}


def repeats(events: list[dict[str, Any]]) -> dict[str, list[int]]:
    """The events that count as repeats in one log file."""
    found: dict[str, list[int]] = {"rerun": [], "error_streak": [], "repeat_read": []}
    ran: dict[Any, list[str]] = {}
    read: dict[str, list[str]] = {}
    streak, last_error, streak_calls = 0, "", set()
    for number, event in enumerate(events, 1):
        line, tool, call = event.get("line"), event.get("tool"), event.get("input", "")
        text = event.get("error", event.get("result", ""))
        cwd = event.get("cwd", "/home/demo")
        if line == "note":
            continue
        if line in ("compaction", "cut", "message"):
            ran, streak, last_error, streak_calls = {}, 0, "", set()
            if line != "message":
                read = {}
            continue
        if line == "edited_text_file" or tool in ("Edit", "Write", "NotebookEdit"):
            read.pop(full_path(event.get("file", call), cwd), None)

        if tool in ("Bash", "PowerShell") and on_the_list(call):
            earlier = ran.setdefault((tool, call, full_path(cwd, "")), [])
            if any(same_result(text, old) for old in earlier):
                found["rerun"].append(number)
            earlier.append(text)
        elif tool not in SETTINGS["quiet"]:
            ran = {}

        if tool == "Read":
            earlier = read.setdefault(full_path(call, cwd), [])
            if text in earlier:
                found["repeat_read"].append(number)
            earlier.append(text)

        if "error" in event:
            error = cleaned_error(text)
            if not error or error != last_error:
                streak, streak_calls = 0, set()
            streak, last_error = streak + 1, error
            streak_calls.add((tool, call))
            if streak >= 3:
                found["error_streak"].append(number)
        elif (tool, call) in streak_calls:
            streak, last_error, streak_calls = 0, "", set()
    return found


def cost_of_repeats(first_prompt: int, replies: list[dict[str, Any]]) -> float:
    """METHOD.md section 5, "What a repeat costs", for Opus 5.6 and a cache that works."""
    price_in, price_out, price_read = PRICES["claude-opus-5-6"]
    dollars, old, new = 0.0, [], [(first_prompt, False)]
    for reply in replies:
        avoidable = reply.get("avoidable", False)
        for pieces, price in ((old, price_read), (new, 2 * price_in)):
            for tokens, marked in pieces:
                dollars += tokens * (price if marked else price_read if avoidable else 0)
        dollars += reply["output"] * price_out if avoidable else 0
        old += new
        new = [(reply["output"], avoidable)]
        new += [(tokens, False) for tokens in reply.get("results", [])]
        new += [(tokens, True) for tokens in reply.get("repeats", [])]
    return dollars / 1e6


def cost_of_session(first_prompt: int, replies: list[dict[str, Any]]) -> float:
    dollars, old, new = 0.0, 0, first_prompt
    for reply in replies:
        usage = {"cache_read": old, "write_1h": new, "output": reply["output"]}
        dollars += reply_cost("claude-opus-5-6", usage) or 0
        old += new
        new = reply["output"] + sum(reply.get("results", [])) + sum(reply.get("repeats", []))
    return dollars


def restart_reason(last_write: str, minutes: float, same_model: bool) -> str:
    if not same_model:
        return "other reason"
    if last_write not in ("1h", "5m"):
        return "unknown"
    return "after a break" if minutes > {"1h": 60, "5m": 5}[last_write] else "other reason"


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
        "the tool spends money elsewhere": trial.get("spends_elsewhere", False),
        "the provider's numbers are missing": trial.get("kind") == "proxy" and provider is None,
        "the provider's numbers do not match": any(abs(gap) > 2 for gap in provider or []),
    }
    if reasons := [reason for reason, is_true in checks.items() if is_true]:
        return "NO VERDICT", reasons

    def answer(plain_end: str, tool_end: str) -> str:
        found = total_range(
            cost_per_task(trial["plain"], plain_end), cost_per_task(trial["tool"], tool_end)
        )
        if found is None or found[0] <= 0 <= found[1]:
            return "NOT PROVEN"
        if found[0] > 0:
            return "COSTS MORE"
        return "SAVES" if solved_tool >= solved_plain else "SAVES, BUT SOLVED FEWER"

    in_favour, against = answer("to", "from"), answer("from", "to")
    if in_favour != against:
        return "NO VERDICT", ["a missing cost decides"]
    return in_favour, []


def claim_answer(found: tuple[float, float] | None, claim: float) -> str:
    """The range and the claim are both in percent."""
    if found is None:
        return "CANNOT TELL"
    smallest, largest = -found[1], -found[0]
    return "YES, HERE" if smallest >= claim else "NOT HERE" if largest < claim else "CANNOT TELL"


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


def pairs_for(saving: float, found: tuple[float, float], n: int) -> int:
    """METHOD.md section 12, "After a trial"."""
    half = (found[1] - found[0]) / 2
    needed = n * (2.8 * half / (t_point(0.975, n - 1) * saving)) ** 2
    return math.ceil(needed / 5) * 5


def log_shapes() -> list[dict[str, Any]]:
    lines = (DOCS / "log-shapes.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]
