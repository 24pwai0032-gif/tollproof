"""Find spending that could have been avoided. docs/METHOD.md section 5 has the rules.

The lists and patterns are the ones in that document. A test compares them.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import pairwise

from tollgate_ai.logs.reader import (
    SHELL_TOOLS,
    Compaction,
    Event,
    Message,
    OutsideEdit,
    Reply,
    Result,
)
from tollgate_ai.scan.split import Bill


@dataclass(slots=True)
class Cost:
    """What a leak cost, as far as we know."""

    dollars: float = 0.0
    without_price: bool = False  # a reply without a known price paid for some of it


# --- Cold restarts

AFTER_A_BREAK, OTHER_REASON, UNKNOWN = "after a break", "other reason", "unknown"


@dataclass(slots=True)
class Restart:
    """A reply that paid again for a prompt that was in the cache before."""

    reply: Reply
    reason: str
    missed: int  # tokens
    cost: Cost


def find_restarts(bills: list[Bill]) -> list[Restart]:
    found = []
    lasts: timedelta | None = None  # how long the cache lasts, if we know
    for last, bill in pairwise(bills):
        if last.usage.written:
            both = last.usage.write_5m and last.usage.write_1h
            lasts = None if both else timedelta(minutes=60 if last.usage.write_1h else 5)
        old, cached = last.usage.prompt, bill.usage.cache_read
        missed = old - cached
        if not bill.counts or bill.starts_over or missed < 1_000 or missed * 5 < old:
            continue
        if bill.reply.model != last.reply.model:
            reason = OTHER_REASON  # each model has its own cache
        elif lasts is None:
            reason = UNKNOWN
        else:
            waited = bill.reply.time - last.reply.time
            reason = AFTER_A_BREAK if waited > lasts else OTHER_REASON
        from_cache = missed * bill.prices.cache_read if bill.prices else 0.0
        cost = Cost(bill.paid(cached, old) - from_cache, bill.prices is None)
        found.append(Restart(bill.reply, reason, missed, cost))
    return found


# --- Repeats

# Commands that only look at something. The list is short on purpose. The logs do not reliably say
# what a command changed, so anything else counts as a change.
READING = (
    "cat",
    "head",
    "tail",
    "ls",
    "dir",
    "wc",
    "grep",
    "rg",
    "find",
    "git status",
    "git log",
    "git diff",
    "git show",
    "Get-Content",
    "Get-ChildItem",
    "Select-String",
)
CHECKING = (
    "pytest",
    "ruff check",
    "ruff format --check",
    "mypy",
    "tsc --noEmit",
    "eslint",
    "jest",
    "npm test",
    "cargo test",
    "go test",
)
IGNORED = ("cd", "echo", "true")
RUNNERS = ("uv run", "python -m", "npx")
NEVER = (">", "&", "`", "$(", "<<", "--fix", "--output", "-delete", "-exec")
QUIET = ("Read", "Grep", "Glob", "WebFetch", "WebSearch", "ToolSearch")
EDITING = ("Edit", "Write", "NotebookEdit")

ERROR_LINE = re.compile("error|exception|failed|cannot|not found", re.IGNORECASE)
CLEAN = (
    (r"\x1b\[[0-9;]*[A-Za-z]", ""),
    (r"""(?:[A-Za-z]:|(?<![^\s'"()<>|:]))[^\s'"()<>|:]*[\\/]""", ""),
    (r"0x[0-9a-fA-F]+", "#"),
    (r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "#"),
    (r"\b(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,}\b", "#"),
    (r"\d+(?:[.,:]\d+)*", "#"),
    (r"\s+", " "),
)
DURATIONS = (r"(?<!\d)\d+(?:\.\d+)?\s?(?:ms|s|sec|secs|seconds)\b", "#s")

_ALLOWED = [entry.split() for entry in READING + CHECKING + IGNORED]
_RUNNERS = [entry.split() for entry in RUNNERS]


@dataclass(slots=True)
class Repeats:
    """The results in one log file that repeat something."""

    rerun: list[Result] = field(default_factory=list)
    error_streak: list[list[Result]] = field(default_factory=list)  # from the third failure on
    repeat_read: list[Result] = field(default_factory=list)


@dataclass(slots=True)
class _Streak:
    """Failed calls in a row with the same error."""

    error: str = ""
    failures: int = 0
    calls: set[tuple[str, str | int]] = field(default_factory=set)


def find_repeats(events: list[Event], cuts: set[str]) -> Repeats:
    """Go through one log file. `cuts` are the IDs of the replies where the context was cut."""
    found = Repeats()
    runs: dict[tuple[str, str | int, str], set[tuple[str, int]]] = {}
    reads: dict[str, set[tuple[str, int]]] = {}
    streak = _Streak()
    for event in events:
        if isinstance(event, Compaction) or (isinstance(event, Reply) and event.id in cuts):
            runs, reads, streak = {}, {}, _Streak()
        elif isinstance(event, Message):
            runs, streak = {}, _Streak()
        elif isinstance(event, OutsideEdit):
            runs = {}
            reads.pop(event.file, None)
        if not isinstance(event, Result):
            continue

        call = event.call
        if call.tool in SHELL_TOOLS and isinstance(call.what, str) and on_the_list(call.what):
            earlier = runs.setdefault((call.tool, call.what, call.folder), set())
            this = (without_times(event.text), event.other_blocks)
            if this in earlier:
                found.rerun.append(event)
            earlier.add(this)
        elif call.tool not in QUIET:
            runs = {}

        if call.tool == "Read" and call.file:
            earlier = reads.setdefault(call.file, set())
            this = (event.text, event.other_blocks)
            if this in earlier:
                found.repeat_read.append(event)
            earlier.add(this)
        elif call.tool in EDITING:
            reads.pop(call.file, None)

        if event.failed:
            error = cleaned_error(event.text)
            if not error or error != streak.error:
                streak = _Streak(error)
            streak.failures += 1
            streak.calls.add((call.tool, call.what))
            if streak.failures == 3:
                found.error_streak.append([event])
            elif streak.failures > 3:
                found.error_streak[-1].append(event)
        elif (call.tool, call.what) in streak.calls:
            streak = _Streak()
    return found


def on_the_list(command: str) -> bool:
    """Does this command only read or check something? It does not look at quotes."""
    command = re.sub(r"2>&1|2?>/dev/null", " ", command)
    parts = [part.split() for part in re.split(r"&&|\|\||[;|\n]", command) if part.strip()]
    for words in parts:
        if any(sign in " ".join(words) for sign in NEVER):
            return False
        while runner := next((r for r in _RUNNERS if words[: len(r)] == r), None):
            words = words[len(runner) :]
        if not any(words[: len(entry)] == entry for entry in _ALLOWED):
            return False
    return bool(parts)


def without_times(text: str) -> str:
    """Two results of a command are the same if only colours and durations differ."""
    colours, nothing = CLEAN[0]
    pattern, instead = DURATIONS
    return re.sub(pattern, instead, re.sub(colours, nothing, text))


def cleaned_error(text: str) -> str:
    """The lines that name the error, without what changes from run to run."""
    lines = [line for line in text.splitlines() if line.strip()]
    chosen = [line for line in lines if ERROR_LINE.search(line)] or lines[-1:]
    for pattern, instead in CLEAN:
        chosen = [re.sub(pattern, instead, line).strip() for line in chosen]
    return "\n".join(chosen)


def cost_of_repeats(bills: list[Bill], repeats: set[str]) -> dict[str, Cost]:
    """What each repeat cost, by the ID of its call. Leaves out repeats that nobody paid for.

    A reply that did nothing but repeats was avoidable as a whole. Its own cost is shared equally
    between its repeats.
    """
    costs: dict[str, Cost] = defaultdict(Cost)

    def charge(bill: Bill, calls: list[str], dollars: float) -> None:
        for call in calls:
            costs[call].dollars += dollars / len(calls)
            costs[call].without_price |= bill.prices is None

    marked: list[tuple[float, float, list[str]]] = []  # pieces of the prompt, and whose they are
    for bill in bills:
        if bill.starts_over:
            marked = []
        for result, piece in bill.results:
            if result.call.id in repeats:
                marked.append((piece.start, piece.end, [result.call.id]))
        calls = [call.id for call in bill.reply.calls]
        avoidable = bool(calls) and repeats.issuperset(calls) and not bill.reply.wrote_text
        if bill.counts:
            for start, end, owners in marked:
                if end > start:  # nobody pays for an empty result
                    charge(bill, owners, bill.paid(start, end))
            if avoidable:
                rest = bill.usage.prompt - sum(end - start for start, end, _ in marked)
                prices = bill.prices
                own = bill.usage.output * prices.output if prices else 0.0
                charge(bill, calls, own + (rest * prices.cache_read if prices else 0.0))
        if avoidable:
            written = bill.usage.prompt + bill.usage.output
            marked.append((bill.usage.prompt, written, calls))
    return costs
