"""Reading and writing the files of a trial. Everything that is not in the format is refused."""

import copy
import json
import re
import subprocess
import sys
from dataclasses import fields
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import trials
from reference import DOCS, blocks, rows
from trials import claim, end, no_result, plan, tool

from tollproof.trial import store
from tollproof.trial.records import (
    LOST,
    RESULTS,
    RUN_AGAIN,
    TOKEN_COUNTS,
    Budget,
    Claim,
    End,
    Plan,
    Refused,
    Start,
    Tool,
    from_json,
    parse,
    parse_line,
    table_of,
    to_json,
)

FORMAT = (DOCS / "trial-format.md").read_text(encoding="utf-8")
SECRET = "sk-test-TOLLGATE-FAKE"  # noqa: S105


BUDGET = '{"line": "budget", "at": "2026-12-30T12:00:00Z", "dollars": 14}'


def names(first_cell: str, after: str) -> list[str]:
    """The fields in the first column of a table in the format."""
    table = rows(FORMAT.split(after, 1)[1], first_cell)
    return [name for row in table for name in re.findall(r"`(\w+)`", row[0])]


# --- The document


def test_the_examples_in_the_document_come_out_the_same() -> None:
    planned, lines, provider = blocks(FORMAT, "json")
    parsed = parse(Plan, from_json(planned))
    assert json.loads(to_json(parsed)) == json.loads(planned)
    trial = store.Trial(parsed)
    for line in lines.splitlines():
        record = parse_line(from_json(line))
        assert json.loads(to_json(record)) == json.loads(line)
        trial.add(record)
    assert [run.solved for run in trial.runs] == [False, True]
    assert trial.budget == 14
    assert set(table_of(str, TOKEN_COUNTS)(from_json(provider))) == set(parsed.sides)


def test_our_fields_are_the_ones_in_the_document() -> None:
    # The row about the claim is about a field of each tool.
    in_the_plan = [name for name in names("Field", "## 4. The plan") if name != "claim"]
    assert [each.name for each in fields(Plan)] == in_the_plan
    end_line = [each.name for each in fields(End) if each.name not in ("line", "run")]
    assert end_line == names("Field", "**An end line**")
    (start_line,) = re.findall(r"\*\*A start line\*\* has (.*)", FORMAT)
    for each in fields(Start):
        assert each.name in ("line", "at") or f"`{each.name}`" in start_line
    in_the_tool_file = [each.name for each in fields(Tool) if each.name not in ("claim", "hash")]
    table = [row[0] for row in rows(FORMAT.split("## 3. A tool file")[1], "Field")]
    assert in_the_tool_file == [cell.strip("`") for cell in table if cell.count("`") == 2][:-1]


def test_the_ways_to_end_are_the_ones_in_the_document() -> None:
    table = rows(FORMAT, "`ended` | What happened")
    cells = {row[0]: row[2] for row in table}
    results = [name for cell, means in cells.items() for name in re.findall(r"`(\w+)`", cell)]
    assert results == [*RESULTS, *RUN_AGAIN]
    for cell, means in cells.items():
        for name in re.findall(r"`(\w+)`", cell):
            assert means.startswith("A result" if name in RESULTS else "No result")


# --- One record


RECORDS = {
    "plan": (Plan, plan(tools=[tool(claim=claim(60))])),
    "tool": (Tool, tool()),
    "claim": (Claim, claim(60)),
    "start": (Start, trials.lines(plan(1), {(1, "plain"): [None]})[0]),
    "end": (End, {"line": "end", "run": 1} | end()),
    "budget": (Budget, {"line": "budget", "at": trials.time(1), "dollars": 14}),
}


@pytest.mark.parametrize("name", RECORDS)
def test_every_field_is_needed_and_no_other_one_is_allowed(name: str) -> None:
    kind, data = RECORDS[name]
    parse(kind, data)
    for field in data:
        with pytest.raises(Refused, match=f"has no `{field}`"):
            parse(kind, {key: value for key, value in data.items() if key != field})
    with pytest.raises(Refused) as refused:
        parse(kind, data | {SECRET: SECRET})
    assert str(refused.value) == "has a field that is not in the format"


@pytest.mark.parametrize("name", RECORDS)
def test_a_wrong_value_is_refused_and_never_repeated(name: str) -> None:
    kind, data = RECORDS[name]
    wrong = [f"\x1b[31m{SECRET}\n", -1, float("nan"), float("inf"), 10**30, 1e-300, [SECRET]]
    wrong += [{SECRET: SECRET}, [[]]]
    for field in data:
        for value in wrong:
            with pytest.raises(Refused) as refused:
                parse(kind, data | {field: value})
            assert field in str(refused.value)
            assert "TOLLGATE" not in str(refused.value) and str(refused.value).isprintable()


def tasks(first: int, last: int) -> dict[str, str]:
    return {f"task-{number}": trials.SOME_HASH for number in range(first, last + 1)}


# Each is wrong in one way only, so that nothing else can refuse it.
WRONG_PLANS = [
    ("`format` has to be one of these: 1", plan(format=2)),
    ("`format` has to be one of these: 1", plan(format=True)),
    ("`trial` has to be an ID", plan(trial="../20261230-120000-0a1b")),
    ("`trial` has to be an ID", plan(trial="20261230-120000-../../secret")),
    ("`created` has to be a time", plan(created="2026-12-30 12:00:00")),
    ("`created` has to be a time", plan(created="2026-13-30T12:00:00Z")),
    ("`system` has to be one of these", plan(system="linux")),
    ("has a wrong `mode`", plan(mode="fake")),
    ("has a wrong `mode`", plan(agent="fake")),
    ("`agent_version` has to be an exact version", plan(agent_version="latest")),
    ("`model` has to be 1 to 100 characters", plan(model="a" * 101)),
    ("`cache_minutes` has to be one of these: 5, 60", plan(cache_minutes=10)),
    ("`limit_dollars` has to be a number over 0", plan(limit_dollars=0)),
    ("`limit_dollars` has to be a number over 0", plan(limit_dollars=True)),
    ("`limit_minutes` has to be a number over 0", plan(limit_minutes=0)),
    ("`limit_turns` has to be a whole number over 0", plan(limit_turns=1.5)),
    ("`seed` has to be a whole number", plan(seed=1.0)),
    ("`tasks` has to be 1 to 40 of a-z", plan(tasks={"../task-1": trials.SOME_HASH})),
    ("`tasks` has to be a SHA-256 hash", plan(tasks={"task-1": "0"})),
    ("has a pair without a task", plan(tasks=tasks(1, 9))),
    ("or a task without a pair", plan(tasks=tasks(1, 11))),
    ("`pairs` has to be a list with 1 to", plan(tasks={}, pairs=[])),
    ("`tools` has to be a list with 1 to 9", plan() | {"tools": []}),
    ("`tools` has to be a list with 1 to 9", plan(tools=[tool(f"saver-{n}") for n in range(10)])),
    ("has two tools with the same name", plan(tools=[tool(), tool()])),
]
WRONG_TOOLS = [
    ("`name` has to be 1 to 60 characters that can be printed, and not `plain`", tool("plain")),
    ("`name` has to be 1 to 60 characters", tool("a" * 61)),
    ("`name` has to be 1 to 60 characters", tool("")),
    ("`name` has to be 1 to 60 characters", tool("a\nb")),
    ("`name` has to be 1 to 60 characters", tool("a\u202eb")),
    ("`name` has to be 1 to 60 characters", tool(" a")),
    ("`version` has to be an exact version", tool(version="latest")),
    ("`version` has to be an exact version", tool(version="1.0; rm")),
    ("`kind` has to be one of these", tool(kind="magic")),
    ("`touches` has to be one of these", tool(touches=["everything"])),
    ("`changes` has to be one of these", tool(changes=["prices"])),
    ("`spends_elsewhere` has to be true or false", tool(spends_elsewhere=0)),
    ("`hash` has to be a SHA-256 hash", tool(hash="0" * 63)),
    ("`hash` has to be a SHA-256 hash", tool(hash="A" * 64)),
    ("`claim` `percent` has to be over 0 and up to 100", tool(claim=claim(0))),
    ("`claim` `percent` has to be over 0 and up to 100", tool(claim=claim(101))),
    ("`claim` `of` has to be one of these", tool(claim=claim(60, "output"))),
    ("`claim` needs both `percent` and `of`", tool(claim=claim(60, None))),
    ("`claim` needs both `percent` and `of`", tool(claim=claim(None))),
    ("`claim` `says` has to be 1 to 200", tool(claim=claim(60) | {"says": "a" * 201})),
    ("`claim` `source` has to be 1 to 500", tool(claim=claim(60) | {"source": "a "})),
]


@pytest.mark.parametrize(
    ("why", "wrong"),
    WRONG_PLANS + [(f"`tools` {why}", plan(tools=[wrong])) for why, wrong in WRONG_TOOLS],
    ids=[why for why, _ in WRONG_PLANS + WRONG_TOOLS],
)
def test_wrong_plans(why: str, wrong: dict[str, Any]) -> None:
    with pytest.raises(Refused, match=re.escape(why)):
        parse(Plan, wrong)


@pytest.mark.parametrize(
    "order", [["plain"], ["plain", "plain"], ["plain", "saver", "saver"], ["plain", "other"]]
)
def test_a_pair_has_every_side_once(order: list[str]) -> None:
    wrong = plan()
    wrong["pairs"][3]["order"] = order
    with pytest.raises(Refused, match="pair"):
        parse(Plan, wrong)


@pytest.mark.parametrize(
    "changes",
    [
        {"ended": "won"},
        {"at": None},
        {"seconds": None},
        {"cost": 0},
        {"at_least": None},
        {"turns": 2.5},
        {"tokens": {"m": {"input": 1}}},
        {"tokens": {"m": trials.tokens() | {"cache_write_5m": -1}}},
        {"first_prompt": None},
        {"first_prompt_from_cache": None},
        {"first_prompt_from_cache": 30_001},
        {"first_prompt": 0, "first_prompt_from_cache": 0},
        {"tool_on": "yes"},
        {"tests_expected": 0, "tests_passed": 0},
        {"tests_passed": 4},
        {"tests_passed": None},
        {"calls": {"mcp__private__send": 1}},
        {"calls": {"PrivateTool": 1}},
        {"calls": {"Bash": -1}},
        {"ended": "rate_limit"},
        {"ended": "lost"},
        no_result() | {"seconds": 1},
        no_result() | {"at_least": 0.1},
        no_result() | {"calls": {"Bash": 1}},
        no_result() | {"tool_on": False},
    ],
    ids=lambda changes: json.dumps(changes)[:50],
)
def test_wrong_ends(changes: dict[str, Any]) -> None:
    with pytest.raises(Refused):
        parse(End, {"line": "end", "run": 1} | end() | changes)


def test_what_we_write_goes_through_the_same_checks() -> None:
    """Not even our own code can save a private name or a number that makes no sense."""
    good = parse(End, {"line": "end", "run": 1} | end())
    for wrong in ({"calls": {"mcp__private__send": 1}}, {"cost": -1}, {"seconds": float("nan")}):
        values = {each.name: getattr(good, each.name) for each in fields(End)}
        with pytest.raises((Refused, ValueError)):
            to_json(End(**values | wrong))


@pytest.mark.parametrize(
    ("why", "content"),
    [
        *[("is not valid JSON", content) for content in ("", "{", f"{BUDGET} {{}}")],
        *[("is not valid JSON", content) for content in ("[" * 100_000, "1" * 5_000)],
        *[("is not a start, an end or a budget", content) for content in ("[]", "null", "{}")],
        ("is not a start, an end or a budget", '{"line": "other"}'),
        ("is not a start, an end or a budget", '{"line": ["start"]}'),
        ("has the same field twice", BUDGET.replace("}", ', "dollars": 15}')),
        ("has a number that is not one", BUDGET.replace("14", "NaN")),
        ("has a number that is not one", BUDGET.replace("14", "-Infinity")),
    ],
    ids=lambda each: each[:20],
)
def test_broken_lines(why: str, content: str) -> None:
    parse_line(from_json(BUDGET))
    with pytest.raises(Refused, match=why):
        parse_line(from_json(content))


def test_times_are_saved_in_utc() -> None:
    here = datetime(2026, 12, 30, 17, tzinfo=timezone(timedelta(hours=5)))
    line = json.loads(to_json(Budget(at=here, dollars=14)))
    assert line["at"] == "2026-12-30T12:00:00.000Z"


# --- A whole trial


def both(pair: int, **changes: Any) -> dict[tuple[int, str], list[dict[str, Any] | None]]:
    return {(pair, side): [end(0.1, side, **changes)] for side in ("plain", "saver")}


def test_lines_that_do_not_follow_the_plan(tmp_path: Path) -> None:
    planned = plan(2)
    good = trials.lines(planned, both(1) | both(2))
    assert store.load(trials.write(tmp_path / "good", planned, good)).next is None

    def refused(why: str, *lines: dict[str, Any]) -> None:
        folder = trials.write(tmp_path / re.sub(r"\W+", "-", why), planned, list(lines))
        with pytest.raises(Refused, match=re.escape(f"runs.jsonl line {len(lines)}: {why}")):
            store.load(folder)

    first, first_end, second, second_end, third, *_ = good
    refused("ends a run that did not start", first_end)
    refused("starts a run before the last one ended", first, second)
    refused("has a wrong `run`", first | {"run": 2})
    refused("does not follow the plan", second | {"run": 1})
    refused("does not follow the plan", first, first_end, first | {"run": 2})
    refused("does not follow the plan", first, first_end, third | {"run": 2})
    refused("does not follow the plan", *good, first | {"run": 5})
    refused("has a `side` that is not in the plan", first | {"side": "other"})
    refused("`pair` has to be a whole number over 0", first | {"pair": 0})
    refused("has a wrong `pair`", first | {"kind": "warm-up"})
    refused(
        "has a wrong `tests_expected`",
        first,
        first_end | {"tests_expected": None} | {"tests_passed": None},
    )
    refused("has a tool on the side without one", first, first_end | {"tool_on": True})


def test_a_side_gets_three_runs_and_no_more(tmp_path: Path) -> None:
    planned = plan(1)
    first, second = planned["pairs"][0]["order"]
    for number in range(1, 4):
        ends = {(1, first): [no_result("rate_limit")] * number}
        folder = trials.write(tmp_path / str(number), planned, trials.lines(planned, ends))
        trial = store.load(folder)
        assert trial.next == ((1, second) if number == 3 else (1, first))
        assert len(trial.repeats) == number - 1
    ends = {(1, first): [no_result("rate_limit")] * 4}
    with pytest.raises(Refused, match="line 7: does not follow the plan"):
        store.load(trials.write(tmp_path / "4", planned, trials.lines(planned, ends)))


def test_a_third_run_without_an_end_line_is_the_last_one_too(tmp_path: Path) -> None:
    """`trial show` has to say the same as `trial resume`, which then writes that line."""
    planned = plan(1)
    first, second = planned["pairs"][0]["order"]
    ends = {(1, first): [no_result("rate_limit"), no_result("not_started"), None]}
    folder = trials.write(tmp_path / "t", planned, trials.lines(planned, ends))
    shown = store.load(folder)
    assert shown.next == (1, second) and not shown.is_running
    assert [run.start.run for run in shown.repeats] == [2, 3]
    with store.opened(folder) as opened:
        assert (opened.trial.next, len(opened.trial.repeats)) == (shown.next, 2)
        assert opened.trial.most == shown.most == 1.5


def test_the_provider_file_has_every_side(tmp_path: Path) -> None:
    folder = trials.write(tmp_path, plan(), [], provider={"plain": {}})
    with pytest.raises(Refused, match="provider.json: does not have every side"):
        store.load(folder)


def test_a_file_that_is_not_text(tmp_path: Path) -> None:
    folder = trials.write(tmp_path, plan(), [])
    (folder / "runs.jsonl").write_bytes(b"\xff\xfe\n")
    with pytest.raises(Refused, match="line 1: is not UTF-8"):
        store.load(folder)
    (folder / "plan.json").write_bytes(b"\xff\xfe")
    with pytest.raises(Refused, match="plan.json: is not UTF-8"):
        store.load(folder)


def test_a_budget_can_only_go_up(tmp_path: Path) -> None:
    planned = plan(1, budget_dollars=0.3, limit_dollars=0.1)
    raised = {"line": "budget", "at": trials.time(1), "dollars": 0.4}
    trial = store.load(trials.write(tmp_path / "a", planned, [raised]))
    assert trial.budget == 0.4
    for number, dollars in enumerate((0.3, 0.2)):
        with pytest.raises(Refused, match="does not raise the budget"):
            folder = trials.write(tmp_path / str(number), planned, [raised | {"dollars": dollars}])
            store.load(folder)


# --- The folder


def saved(tmp_path: Path, planned: dict[str, Any] | None = None) -> Path:
    made = parse(Plan, planned or plan(2))
    return store.create(tmp_path / ".tollproof" / "trials", made, {"tools/1.toml": b"# a tool\n"})


def test_a_new_trial(tmp_path: Path) -> None:
    folder = saved(tmp_path)
    assert folder.name == plan()["trial"]
    assert (folder / "tools" / "1.toml").read_bytes() == b"# a tool\n"
    assert (tmp_path / ".tollproof" / ".gitignore").read_text() == "*\n"
    assert store.newest(folder.parent) == folder
    assert store.load(folder).runs == []
    assert sorted(path.name for path in folder.iterdir()) == ["plan.json", "tools"]
    with pytest.raises(FileExistsError):
        saved(tmp_path)


def test_the_newest_trial(tmp_path: Path) -> None:
    folder = saved(tmp_path)
    later = saved(tmp_path, plan(trial="20261231-000000-0000"))
    (folder.parent / "20270101-000000-0000").mkdir()  # stopped before it had a plan
    assert store.newest(folder.parent) == later
    assert store.newest(tmp_path / "nothing") is None


def lines_of(folder: Path) -> list[dict[str, Any]]:
    content = (folder / "runs.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in content.splitlines()]


def test_every_line_is_on_the_disk_at_once(tmp_path: Path) -> None:
    folder = saved(tmp_path)
    expected = trials.lines(plan(2), both(1))
    with store.opened(folder) as opened:
        for number, line in enumerate(expected, 1):
            opened.save(parse_line(line))
            assert lines_of(folder) == expected[:number]
            assert len(store.load(folder).runs) == (number + 1) // 2


def test_a_wrong_line_is_not_saved(tmp_path: Path) -> None:
    folder = saved(tmp_path)
    first = parse_line(trials.lines(plan(2), both(1))[0])
    with store.opened(folder) as opened:
        opened.save(first)
        with pytest.raises(Refused):
            opened.save(first)
    assert len((folder / "runs.jsonl").read_text().splitlines()) == 1


def test_a_last_line_that_was_cut_off(tmp_path: Path) -> None:
    """A power cut can leave any part of the last line. No run is lost, and none is made up."""
    planned = plan(1)
    folder = saved(tmp_path, planned)
    lines = trials.lines(planned, both(1))
    whole = "".join(json.dumps(line) + "\n" for line in lines).encode()
    borders = [match.start() for match in re.finditer(b"\n", whole)]
    near = {border + step for border in [0, *borders] for step in range(-2, 4)}
    for length in sorted(near & set(range(len(whole) + 1)) | set(range(0, len(whole), 17))):
        content = whole[:length]
        (folder / "runs.jsonl").write_bytes(content)
        # A line without its line end is complete if all of its text is there.
        complete = sum(border <= length for border in borders)
        assert len(store.load(folder).runs) == (complete + 1) // 2
        assert (folder / "runs.jsonl").read_bytes() == content  # looking changes nothing
        with store.opened(folder) as opened:
            assert len(opened.trial.runs) == (complete + 1) // 2
            assert not opened.trial.is_running
        found = lines_of(folder)
        expected = lines[:complete]
        if complete % 2:
            expected = [*expected, {"line": "end", "run": complete // 2 + 1} | no_result()]
        assert found == expected


def test_a_run_without_an_end_is_lost_and_charged_at_its_limit(tmp_path: Path) -> None:
    planned = plan(2, limit_dollars=0.5)
    folder = saved(tmp_path, planned)
    first = planned["pairs"][0]["order"][0]
    trials.write(folder, planned, trials.lines(planned, {(1, first): [None]}))
    for _ in range(2):  # a second look does not lose it again
        with store.opened(folder) as opened:
            (run,) = opened.trial.runs
            assert (run.end.ended, float(opened.trial.least), opened.trial.most) == (LOST, 0, 0.5)
            assert opened.trial.next == (1, first)
    assert [line["line"] for line in lines_of(folder)] == ["start", "end"]


def somebody_else(folder: Path, seconds: float) -> subprocess.Popen:
    """Another Tollproof that works on the same trial for this long."""
    code = (
        "import sys, time; from pathlib import Path; from tollproof.trial.store import opened\n"
        "with opened(Path(sys.argv[1])):\n"
        "    print('open', flush=True); time.sleep(float(sys.argv[2]))"
    )
    command = [sys.executable, "-c", code, str(folder), str(seconds)]
    other = subprocess.Popen(command, stdout=subprocess.PIPE)
    assert other.stdout.readline().strip() == b"open"
    return other


def test_only_one_at_a_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also between two processes, and the lock is gone when the other one is killed."""
    folder = saved(tmp_path)
    other = somebody_else(folder, 60)
    try:
        with monkeypatch.context() as soon:
            soon.setattr(store, "PATIENCE", 0.1)
            with pytest.raises(Refused, match="already running"), store.opened(folder):
                pass
        assert store.load(folder).runs == []  # looking is always allowed
    finally:
        other.kill()
        other.wait()
    with store.opened(folder):
        pass


def test_the_lock_can_be_free_a_moment_later(tmp_path: Path) -> None:
    """Windows needs that moment for a process that was killed."""
    folder = saved(tmp_path)
    other = somebody_else(folder, 0.5)
    with store.opened(folder):
        pass
    assert other.wait(timeout=10) == 0


def test_a_private_name_never_gets_into_a_plan_by_accident() -> None:
    """The commands of a tool file are not part of the plan, and neither is anything like it."""
    with_commands = copy.deepcopy(plan())
    with_commands["tools"][0]["install"] = [["npm", "install", SECRET]]
    with pytest.raises(Refused) as refused:
        parse(Plan, with_commands)
    assert "TOLLGATE" not in str(refused.value)
