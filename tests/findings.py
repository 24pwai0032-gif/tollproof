"""Answers the three questions of docs/PLAN.md Phase 2 from the numbers that people send us.

Save what each person sent as one file in a folder that git ignores, then run

    uv run python tests/findings.py .tollproof/findings

Keep only one file for each person, the newest. It prints the tables for docs/findings.md: only
percentages, in an order that does not say who is who. The rule about the guard was written down
before the first numbers came in.
"""

import hashlib
import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any

from tollproof.report.terminal import as_json
from tollproof.scan import Scan
from tollproof.scan.ceiling import ceilings

CEILINGS = {
    "command_output": "Shrinks command output",
    "all_tool_output": "Shrinks all tool output",
    "replies": "Makes the agent talk less",
    "thinking": "Lowers the effort",
}
LEAKS = {
    "cold_restart_break": "Coming back after the cache expired",
    "cold_restart_other": "Cache lost for another reason",
    "repeat_read": "Same file read again, same result",
    "error_streak": "Same error 3 or more times in a row",
    "rerun": "Same command again, same result",
}
DAYS = 30
TOO_LITTLE = 0.03
SAME = 1e-9  # a share is off by less than this, also after adding up a million replies


class BadFile(Exception):
    """The message names the file, but never repeats what is in it."""


@dataclass
class Person:
    """Shares of what this person spent. Dollars stay behind in the file.

    None means that we cannot tell, because a price is missing.
    """

    ceilings: dict[str, float]
    too_low: bool  # those ceilings, because of long Haiku 5.5 prompts: docs/METHOD.md section 4
    leaks: dict[str, float | None]
    biggest: list[str] | None  # the leaks that cost most, because two can be equal
    repeats: float | None  # error streaks and re-runs together, without counting anything twice
    little: bool | None  # is that under 3%?
    without_price: float  # the share of the replies


def read(folder: Path) -> list[Person]:
    """Everyone's numbers, sorted by a hash, so that file names say nothing about the order."""
    people: dict[str, Person] = {}
    files: dict[str, str] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            sent = json.loads(path.read_bytes())  # also reads the UTF-16 that PowerShell writes
            if sent["days"] != DAYS or "events" in sent:
                raise BadFile(f"{path.name}: ask for it again, without --days and --show")
            _check(sent)
            person = _person(sent)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise BadFile(
                f"{path.name}: not the output of tollproof scan --json, or nothing spent"
            ) from None
        # No two people have their oldest reply in the same thousandth of a second.
        if sent["since"] in files:
            raise BadFile(
                f"{path.name}: the same person as {files[sent['since']]}. Keep the newest"
            )
        files[sent["since"]] = path.name
        people[hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()] = person
    if not people:
        raise BadFile("There are no .json files in that folder.")
    return [people[mark] for mark in sorted(people)]


def _check(sent: dict[str, Any]) -> None:
    """Refuse anything that `tollproof scan --json` cannot have printed."""
    ours = json.loads(as_json(Scan(DAYS, datetime.now(UTC))))
    leaks, total = sent["leaks"], sent["total_spend"]
    both, repeats = sent["reruns_and_error_streaks"], sent["all_repeats"]
    cost = {kind: leaks[kind]["cost"] for kind in LEAKS}
    missing = {kind for kind in LEAKS if leaks[kind]["times_without_price"]}
    counts = [(leak["times_without_price"], leak["times"]) for leak in leaks.values()]
    counts.append((sent["replies_without_price"], sent["replies"]))
    right = [
        _shape(sent) == _shape(ours),
        sent["label"] == ours["label"] and total > 0,
        math.isclose(sum(sent["spend"].values()), total, abs_tol=1e-6),
        all(
            math.isclose(sent["ceilings"][kind], most, abs_tol=1e-6)
            for kind, most in ceilings(sent["spend"]).items()
        ),
        all(type(part) is type(whole) is int and part <= whole for part, whole in counts),
        all(leak["times"] or not leak["cost"] for leak in leaks.values()),
        # Marked together, repeats cost at least as much as each kind alone, and at most everything.
        _in_order(max(cost["rerun"], cost["error_streak"]), both["cost"], repeats["cost"], total),
        _in_order(cost["repeat_read"], repeats["cost"]),
        _in_order(cost["cold_restart_break"] + cost["cold_restart_other"], total),
        # And together they miss every price that one of them misses.
        both["without_price"] or not missing & {"rerun", "error_streak"},
        repeats["without_price"] or not (both["without_price"] or "repeat_read" in missing),
        sent["replies_without_price"] or not (repeats["without_price"] or missing),
    ]
    if not all(right):
        raise ValueError


def _shape(value: Any) -> Any:
    """The names of all fields and the kinds of their values. No number is below zero."""
    if isinstance(value, dict):
        return {name: _shape(part) for name, part in value.items()}
    if type(value) not in (int, float):
        return type(value)
    if not -1e-6 < value < math.inf:
        raise ValueError
    return "number"


def _in_order(*dollars: float) -> bool:
    return all(low <= high + 1e-6 for low, high in pairwise(dollars))


def _person(sent: dict[str, Any]) -> Person:
    total, both = sent["total_spend"], sent["reruns_and_error_streaks"]
    shares = {kind: max(sent["leaks"][kind]["cost"] / total, 0.0) for kind in LEAKS}
    unknown = {kind for kind in LEAKS if sent["leaks"][kind]["times_without_price"]}
    most = {kind: math.inf if kind in unknown else share for kind, share in shares.items()}
    biggest = [
        kind
        for kind in LEAKS
        if most[kind] > SAME
        and all(shares[kind] > most[other] - SAME for other in LEAKS if other != kind)
    ]
    repeats = max(both["cost"] / total, 0.0)
    little = repeats < TOO_LITTLE - SAME  # exactly 3% is not under 3%
    # More repeats can push the share over 3%. More of anything else can push it under.
    could_change = both["without_price"] or (not little and sent["replies_without_price"])
    return Person(
        ceilings={kind: max(sent["ceilings"][kind] / total, 0.0) for kind in CEILINGS},
        too_low=sent["ceiling_can_be_too_low"],
        leaks={kind: None if kind in unknown else share for kind, share in shares.items()},
        biggest=None if not biggest and max(most.values()) > SAME else biggest,
        repeats=None if both["without_price"] else repeats,
        little=None if could_change else little,
        without_price=sent["replies_without_price"] / sent["replies"],
    )


def findings(people: list[Person]) -> str:
    count = len(people)
    unpriced = [
        f"{_percent(person.without_price)} for person {number}"
        for number, person in enumerate(people, 1)
        if person.without_price
    ]
    too_low = [str(number) for number, person in enumerate(people, 1) if person.too_low]
    biggest = [LEAKS[kind] for person in people for kind in person.biggest or []]
    no_biggest = sum(person.biggest is None for person in people)
    repeats = [person.repeats for person in people]
    under = sum(person.little is True for person in people)
    unsure = sum(person.little is None for person in people)
    drop = 2 * under > count
    lines = [
        f"{count} people sent the output of `tollproof scan --json`. Every number is a share of "
        f"what that person spent in {DAYS} days, estimated at list prices.",
        "",
    ]
    if unpriced:
        lines += [
            f"A `*` means that some replies had no known price: {', '.join(unpriced)}. They are in "
            "none of the shares. A `?` is a leak that happened in one of them. The middle, lowest "
            "and highest leave it out.",
            "",
        ]
    lines += [
        "## 1. How high are the ceilings?",
        "",
        "This is the most that a tool of each kind could save if the agent takes the same steps, "
        "with the same model, prices and cache. Real tools remove only part of it.",
        "",
        *_table("Kind of tool", CEILINGS, people, lambda person: person.ceilings),
        "",
    ]
    if too_low:
        lines += [
            f"It can be too low for person {', '.join(too_low)}. Some Haiku 5.5 prompts were over "
            "100,000 tokens. There it costs 5 times as much, so a tool that keeps them shorter can "
            "save more than this.",
            "",
        ]
    lines += [
        "## 2. Which leak costs most?",
        "",
        *_table("Leak", LEAKS, people, lambda person: person.leaks),
        "",
        *(
            f"- {name}: the biggest leak for {biggest.count(name)} of {count} people"
            for name in sorted(set(biggest), key=lambda name: (-biggest.count(name), name))
        ),
        *([f"- {_cannot_tell(no_biggest, count)}"] if no_biggest else []),
        "",
        "## 3. Does the guard have a reason to exist?",
        "",
        "Error streaks and re-runs together, with nothing counted twice, were under "
        f"{TOO_LITTLE:.0%} for {under} of {count} people. "
        + (f"{_cannot_tell(unsure, count)} " if unsure else "")
        + f"The middle was {_of_known(median, repeats)}, the highest {_of_known(max, repeats)}.",
        "",
        "The rule from before we had any numbers: under 3% for more than half of the people means "
        "that there is no guard.",
        "",
        ("**Drop the guard.**" if drop else "**Keep the guard in the plan.**")
        + (
            " The missing prices could change that."
            if not drop and 2 * (under + unsure) > count
            else ""
        ),
    ]
    return "\n".join(lines)


def _cannot_tell(some: int, count: int) -> str:
    return f"For {some} of {count} people we cannot tell, because a price is missing."


def _table(
    title: str, names: dict[str, str], people: list[Person], of: Callable[[Person], dict]
) -> list[str]:
    heads = [
        f"{number}*" if person.without_price else str(number)
        for number, person in enumerate(people, 1)
    ]
    rows = [
        f"| {title} | Middle | Lowest | Highest | {' | '.join(heads)} |",
        "|---" * (4 + len(people)) + "|",
    ]
    for kind, name in names.items():
        each = [of(person)[kind] for person in people]
        cells = [_of_known(pick, each) for pick in (median, min, max)] + [*map(_percent, each)]
        rows.append(f"| {name} | {' | '.join(cells)} |")
    return rows


def _of_known(pick: Callable[[list[float]], float], shares: list[float | None]) -> str:
    known = [share for share in shares if share is not None]
    return _percent(pick(known) if known else None)


def _percent(share: float | None) -> str:
    if share is None:
        return "?"
    return "<0.1%" if 0 < share < 0.0005 else f"{share:.1%}"


if __name__ == "__main__":
    try:
        print(findings(read(Path(sys.argv[1]))))
    except BadFile as problem:
        sys.exit(str(problem))
