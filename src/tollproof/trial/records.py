"""The files of a trial, field by field. docs/trial-format.md has the same list.

A file with any other field is refused, and so is a wrong value. These files can come from
strangers, so an error only names our own fields and never repeats what is in them.
"""

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from typing import Any, TypeVar

from tollproof.names import ANOTHER_TOOL, MCP_TOOL, SHOWN_TOOLS
from tollproof.scan.split import PARTS

FORMAT = 1
PLAIN = "plain"  # the side without a tool
RUN, WARM_UP = "run", "warm-up"
LOST = "lost"
RESULTS = ("finished", "turn_limit", "time_limit", "spending_limit", "crashed")
RUN_AGAIN = ("rate_limit", "provider_error", "not_started", LOST)
TOKENS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
TOO_SMALL, TOO_LARGE = 1e-9, 1e15  # outside of this a number is a mistake, unless it is 0

Check = Callable[[Any], Any]
Record = TypeVar("Record")


class Refused(Exception):
    """A file that does not follow the format."""


# --- What a value has to be


def rule(wanted: str, fits: Callable[[Any], bool]) -> Check:
    def check(value: Any) -> Any:
        if not fits(value):
            raise Refused(f"has to be {wanted}")
        return value

    return check


def one_of(*allowed: Any) -> Check:
    names = ", ".join("null" if value is None else str(value) for value in allowed)
    kinds = {type(value) for value in allowed}  # because true is also 1 for Python
    return rule(f"one of these: {names}", lambda value: type(value) in kinds and value in allowed)


def text(wanted: str, pattern: str) -> Check:
    return rule(wanted, lambda value: isinstance(value, str) and re.fullmatch(pattern, value))


def line_of_text(most: int) -> Check:
    return rule(
        f"1 to {most} characters that can be printed, without a space at the ends",
        lambda value: (
            isinstance(value, str)
            and 0 < len(value) <= most
            and value.isprintable()
            and value == value.strip()
        ),
    )


def _is_number(value: Any) -> bool:
    return type(value) in (int, float) and (value == 0 or TOO_SMALL <= value < TOO_LARGE)


def _is_count(value: Any) -> bool:
    return type(value) is int and _is_number(value)


def or_null(check: Check) -> Check:
    return lambda value: None if value is None else check(value)


def list_of(check: Check, least: int = 0, most: int = 100_000) -> Check:
    def check_all(value: Any) -> list[Any]:
        if not isinstance(value, list) or not least <= len(value) <= most:
            raise Refused(f"has to be a list with {least} to {most} entries")
        return [check(each) for each in value]

    return check_all


def table_of(name: Check, check: Check, names: tuple[str, ...] = ()) -> Check:
    """Named values. If `names` is given, it has to have exactly those."""
    wanted = " with " + ", ".join(names) if names else ""

    def check_all(value: Any) -> dict[str, Any]:
        if not isinstance(value, dict) or (names and set(value) != set(names)):
            raise Refused(f"has to be a table{wanted}")
        return {name(key): check(each) for key, each in value.items()}

    return check_all


def _time(value: Any) -> datetime:
    if isinstance(value, str) and re.fullmatch(r"\d{4}(-\d\d){2}T\d\d(:\d\d){2}(\.\d+)?Z", value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise Refused("has to be a time such as 2026-12-30T15:30:12.345Z")


NUMBER = rule("a number of 0 or more", _is_number)
OVER_ZERO = rule("a number over 0", lambda value: _is_number(value) and value > 0)
COUNT = rule("a whole number of 0 or more", lambda value: _is_count(value))
COUNT_FROM_1 = rule("a whole number over 0", lambda value: _is_count(value) and value > 0)
YES_OR_NO = rule("true or false", lambda value: isinstance(value, bool))
HASH = text("a SHA-256 hash", r"[0-9a-f]{64}")
TRIAL_ID = text("an ID such as 20261230-153012-4f2a", r"\d{8}-\d{6}-[0-9a-f]{4}")
TASK_NAME = text("1 to 40 of a-z, 0-9 and -, without a - at the start", r"[a-z0-9][a-z0-9-]{0,39}")
VERSION = text(
    "an exact version: letters, digits and . + - _, with at least one digit",
    r"(?=.*[0-9])[A-Za-z0-9.+_-]{1,60}",
)
TOOL_NAME = rule(
    "1 to 60 characters that can be printed, and not `plain`",
    lambda value: line_of_text(60)(value) != PLAIN,
)
MODEL = line_of_text(100)
TOKEN_COUNTS = table_of(MODEL, table_of(str, COUNT, TOKENS))  # for each model


# --- The records


def has(check: Check, **more: Any) -> Any:
    return field(metadata={"check": check}, **more)


def parse(kind: type[Record], data: Any) -> Record:
    """Turn what a file says into a record, or refuse it."""
    ours = fields(kind)
    if not isinstance(data, dict):
        raise Refused("has to be a table")
    for each in ours:
        if each.name not in data:
            raise Refused(f"has no `{each.name}`")
    if len(data) > len(ours):
        raise Refused("has a field that is not in the format")
    values = {}
    for each in ours:
        try:
            values[each.name] = each.metadata["check"](data[each.name])
        except Refused as problem:
            raise Refused(f"`{each.name}` {problem}") from None
    return kind(**values)


def record(kind: type[Any]) -> Check:
    return lambda value: parse(kind, value)


def refuse_if(wrong: bool, why: str) -> None:
    if wrong:
        raise Refused(why)


@dataclass(frozen=True, slots=True, kw_only=True)
class Claim:
    says: str | None = has(or_null(line_of_text(200)))
    source: str | None = has(or_null(line_of_text(500)))
    percent: float | None = has(
        or_null(rule("over 0 and up to 100", lambda value: _is_number(value) and 0 < value <= 100))
    )
    of: str | None = has(one_of("cost", "output_tokens", None))

    def __post_init__(self) -> None:
        refuse_if((self.percent is None) != (self.of is None), "needs both `percent` and `of`")


@dataclass(frozen=True, slots=True, kw_only=True)
class Tool:
    name: str = has(TOOL_NAME)
    version: str = has(VERSION)
    kind: str = has(one_of("plugin", "hook", "mcp", "proxy", "instructions", "setting"))
    touches: list[str] = has(list_of(one_of(*PARTS)))
    changes: list[str] = has(list_of(one_of("effort", "model", "tools")))
    spends_elsewhere: bool = has(YES_OR_NO)
    claim: Claim | None = has(or_null(record(Claim)))
    hash: str = has(HASH)


@dataclass(frozen=True, slots=True, kw_only=True)
class Pair:
    task: str = has(TASK_NAME)
    order: list[str] = has(list_of(line_of_text(60)))


@dataclass(frozen=True, slots=True, kw_only=True)
class Plan:
    format: int = has(one_of(FORMAT))
    trial: str = has(TRIAL_ID)
    created: datetime = has(_time)
    tollproof: str = has(VERSION)
    system: str = has(one_of("Windows", "macOS", "Linux"))
    mode: str = has(one_of("protected", "unprotected", "control", "fake"))
    agent: str = has(one_of("claude-code", "fake"))
    agent_version: str = has(VERSION)
    model: str = has(MODEL)
    effort: str | None = has(one_of("low", "medium", "high", "xhigh", "max", None))
    cache_minutes: int = has(one_of(5, 60))
    limit_dollars: float = has(OVER_ZERO)
    limit_minutes: float = has(OVER_ZERO)
    limit_turns: int = has(COUNT_FROM_1)
    budget_dollars: float = has(NUMBER)
    seed: int = has(COUNT)
    tasks_from: str = has(one_of("starter", "own"))
    tasks: dict[str, str] = has(table_of(TASK_NAME, HASH))
    tools: list[Tool] = has(list_of(record(Tool), 1, 9))
    pairs: list[Pair] = has(list_of(record(Pair), 1))

    def __post_init__(self) -> None:
        sides = sorted(self.sides)
        refuse_if(len(set(sides)) < len(sides), "has two tools with the same name")
        refuse_if((self.agent == "fake") != (self.mode == "fake"), "has a wrong `mode`")
        refuse_if(
            any(sorted(pair.order) != sides for pair in self.pairs),
            "has a pair without every side exactly once",
        )
        refuse_if(
            {pair.task for pair in self.pairs} != set(self.tasks),
            "has a pair without a task, or a task without a pair",
        )

    @property
    def sides(self) -> list[str]:
        return [PLAIN, *(tool.name for tool in self.tools)]


@dataclass(frozen=True, slots=True, kw_only=True)
class Start:
    line: str = has(one_of("start"), default="start")
    run: int = has(COUNT_FROM_1)
    kind: str = has(one_of(RUN, WARM_UP))
    pair: int | None = has(or_null(COUNT_FROM_1))
    side: str = has(line_of_text(60))
    at: datetime = has(_time)

    def __post_init__(self) -> None:
        refuse_if((self.pair is None) != (self.kind == WARM_UP), "has a wrong `pair`")


@dataclass(frozen=True, slots=True, kw_only=True)
class End:
    """How a run ended. A lost run has none of these numbers."""

    line: str = has(one_of("end"), default="end")
    run: int = has(COUNT_FROM_1)
    ended: str = has(one_of(*RESULTS, *RUN_AGAIN))
    at: datetime | None = has(or_null(_time), default=None)
    seconds: float | None = has(or_null(NUMBER), default=None)
    cost: float | None = has(or_null(OVER_ZERO), default=None)
    at_least: float = has(NUMBER, default=0)
    turns: int | None = has(or_null(COUNT), default=None)
    tokens: dict[str, dict[str, int]] | None = has(or_null(TOKEN_COUNTS), default=None)
    first_prompt: int | None = has(or_null(COUNT_FROM_1), default=None)
    first_prompt_from_cache: int | None = has(or_null(COUNT), default=None)
    largest_prompt: int | None = has(or_null(COUNT), default=None)
    tool_on: bool | None = has(or_null(YES_OR_NO), default=None)
    tool_used: bool | None = has(or_null(YES_OR_NO), default=None)
    tests_expected: int | None = has(or_null(COUNT_FROM_1), default=None)
    tests_passed: int | None = has(or_null(COUNT), default=None)
    calls: dict[str, int] = has(
        table_of(one_of(*sorted(SHOWN_TOOLS), MCP_TOOL, ANOTHER_TOOL), COUNT), default_factory=dict
    )

    def __post_init__(self) -> None:
        for part, whole in (
            ("first_prompt_from_cache", "first_prompt"),
            ("tests_passed", "tests_expected"),
        ):
            some, most = getattr(self, part), getattr(self, whole)
            refuse_if((some is None) != (most is None), f"needs both `{part}` and `{whole}`")
            refuse_if(some is not None and some > most, f"has more `{part}` than `{whole}`")
        graded = self.tests_expected is not None
        refuse_if(graded and self.ended in RUN_AGAIN, "has tests for a run without a result")
        if self.ended == LOST:
            nothing = {"at_least": 0, "calls": {}}
            numbers = [each.name for each in fields(self)[3:]]
            refuse_if(
                any(getattr(self, name) != nothing.get(name) for name in numbers),
                "has numbers for a lost run",
            )
        else:
            refuse_if(self.at is None or self.seconds is None, "has no time")


@dataclass(frozen=True, slots=True, kw_only=True)
class Budget:
    line: str = has(one_of("budget"), default="budget")
    at: datetime = has(_time)
    dollars: float = has(NUMBER)


Line = Start | End | Budget


def parse_line(data: Any) -> Line:
    kinds = {"start": Start, "end": End, "budget": Budget}
    name = data.get("line") if isinstance(data, dict) else None
    if not isinstance(name, str) or name not in kinds:
        raise Refused("is not a start, an end or a budget")
    return parse(kinds[name], data)


# --- JSON


def from_json(content: str) -> Any:
    """Read JSON that says everything once, and only holds numbers that are numbers."""

    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        refuse_if(len(dict(pairs)) < len(pairs), "has the same field twice")
        return dict(pairs)

    def never(_: str) -> None:
        raise Refused("has a number that is not one")

    try:
        return json.loads(content, object_pairs_hook=once, parse_constant=never)
    except (ValueError, RecursionError):
        raise Refused("is not valid JSON") from None


def to_json(what: Any) -> str:
    """One line of JSON. It has to pass the same checks as a file that we read."""
    content = json.dumps(asdict(what), default=stamp, allow_nan=False)
    parse(type(what), from_json(content))
    return content


def stamp(time: datetime) -> str:
    return time.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
