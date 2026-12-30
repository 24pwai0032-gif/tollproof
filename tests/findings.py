"""Answers the three questions of docs/PLAN.md Phase 2 from the numbers that people send us.

Save what each person sent as one file in a folder that git ignores, then run

    uv run python tests/findings.py .tollproof/findings

It prints the tables for docs/findings.md: only percentages, in an order that does not say who is
who. The rule about the guard was written down before the first numbers came in.
"""

import hashlib
import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import median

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
TOO_LITTLE = 0.03


class BadFile(ValueError):
    """The message names the file, but never repeats what is in it."""


@dataclass
class Person:
    """Shares of what this person spent. Dollars stay behind in the file."""

    ceilings: dict[str, float]
    leaks: dict[str, float]
    repeats: float  # error streaks and re-runs together, without counting anything twice
    repeats_known: bool  # not if one of them happened in a reply without a known price


def read(folder: Path) -> list[Person]:
    """Everyone's numbers, sorted by a hash, so that file names say nothing about the order."""
    people: dict[str, tuple[str, Person]] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            sent = json.loads(path.read_bytes())  # also reads the UTF-16 that PowerShell writes
            person = _shares(sent)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise BadFile(
                f"{path.name}: not the output of tollproof scan --json, or nothing spent"
            ) from None
        mark = hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()
        if mark in people:
            raise BadFile(f"{path.name}: the same numbers as {people[mark][0]}")
        people[mark] = path.name, person
    if not people:
        raise BadFile("There are no .json files in that folder.")
    return [people[mark][1] for mark in sorted(people)]


def _shares(sent: dict) -> Person:
    """Refuse anything that Tollproof cannot have printed."""
    total = _dollars(sent["total_spend"])
    parts = sum(_dollars(part) for part in sent["spend"].values())
    ceilings = {kind: _dollars(sent["ceilings"][kind]) for kind in CEILINGS}
    leaks = {kind: _dollars(sent["leaks"][kind]["cost"]) for kind in LEAKS}
    repeats = _dollars(sent["reruns_and_error_streaks_cost"])
    unknown = sum(sent["leaks"][kind]["times_without_price"] for kind in ("rerun", "error_streak"))
    if sent["label"] != "estimated" or not total > 0:
        raise ValueError
    if not math.isclose(parts, total, abs_tol=1e-6) or max(ceilings.values()) > total + 1e-6:
        raise ValueError
    return Person(
        ceilings={kind: dollars / total for kind, dollars in ceilings.items()},
        leaks={kind: dollars / total for kind, dollars in leaks.items()},
        repeats=repeats / total,
        repeats_known=unknown == 0,
    )


def _dollars(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value < -1e-6:
        raise ValueError
    return max(value, 0.0)


def findings(people: list[Person]) -> str:
    biggest = [
        name
        for kind, name in LEAKS.items()
        for person in people
        if 0 < person.leaks[kind] == max(person.leaks.values())
    ]
    under = sum(person.repeats < TOO_LITTLE and person.repeats_known for person in people)
    lines = [
        f"{len(people)} people sent the output of `tollproof scan --json`. "
        "Every number is a share of what that person spent, estimated at list prices.",
        "",
        "## 1. How high are the ceilings?",
        "",
        *_table("Kind of tool", CEILINGS, people, lambda person: person.ceilings),
        "",
        "## 2. Which leak costs most?",
        "",
        *_table("Leak", LEAKS, people, lambda person: person.leaks),
        "",
        *(
            f"- {name}: the biggest leak for {biggest.count(name)} of {len(people)} people"
            for name in sorted(set(biggest), key=lambda name: (-biggest.count(name), name))
        ),
        "",
        "## 3. Does the guard have a reason to exist?",
        "",
        "Error streaks and re-runs together, with nothing counted twice, were under "
        f"{TOO_LITTLE:.0%} for {under} of {len(people)} people. "
        f"The middle was {_percent(median(person.repeats for person in people))}, the highest "
        f"{_percent(max(person.repeats for person in people))}.",
        "",
        "The rule from before we had any numbers: under 3% for more than half of the people means "
        "that there is no guard.",
        "",
        "**Drop the guard.**" if 2 * under > len(people) else "**Keep the guard in the plan.**",
    ]
    return "\n".join(lines)


def _table(
    title: str, names: dict[str, str], people: list[Person], of: Callable[[Person], dict]
) -> list[str]:
    numbers = " | ".join(str(number) for number in range(1, len(people) + 1))
    rows = [
        f"| {title} | Middle | Lowest | Highest | {numbers} |",
        "|---" * (4 + len(people)) + "|",
    ]
    for kind, name in names.items():
        each = [of(person)[kind] for person in people]
        shares = [median(each), min(each), max(each), *each]
        rows.append(f"| {name} | {' | '.join(_percent(share) for share in shares)} |")
    return rows


def _percent(share: float) -> str:
    return "<0.1%" if 0 < share < 0.0005 else f"{share:.1%}"


if __name__ == "__main__":
    try:
        print(findings(read(Path(sys.argv[1]))))
    except BadFile as problem:
        sys.exit(str(problem))
