"""A whole scan over a folder of logs, compared with numbers that were worked out by hand."""

import json
import math
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from logs import MadeUpLog, call, text

from tollgate_ai.report.terminal import as_json, leak_details, leak_rows, report
from tollgate_ai.scan import LEAKS, Scan, scan

ROOT = Path(__file__).parents[1]
CASES = sorted(ROOT.glob("tests/fixtures/*/expected.json"))
SAME = 0.000001  # dollars


def numbers(found: Scan) -> dict[str, Any]:
    """The result in the shape of expected.json: docs/log-format.md section 8."""
    where: dict[str, Any] = {}
    for leak in LEAKS:
        events = found.leaks[leak]
        if leak == "cold_restart":
            where[leak] = {event.ids[0]: event.reason for event in events}
        elif leak == "error_streak":
            where[leak] = [event.ids for event in events]
        else:
            where[leak] = [event.ids[0] for event in events]
    return {
        "sessions": found.sessions,
        "replies": found.replies,
        "replies_without_price": found.replies_without_price,
        "tokens": found.tokens,
        "skipped_lines": found.skipped_lines,
        "cuts": found.cuts,
        "spend": found.spend,
        "ceilings": found.ceilings,
        "ceiling_can_be_too_low": found.ceiling_can_be_too_low,
        "leaks": {
            leak: {"cost": sum(event.cost for event in found.leaks[leak]), "where": where[leak]}
            for leak in LEAKS
        },
        "all_repeats_cost": found.all_repeats_cost,
    }


def flat(value: Any, name: str = "") -> Iterator[tuple[str, Any]]:
    """Every single value with its full name, such as `leaks.rerun.cost`."""
    if isinstance(value, dict) and not name.endswith(".where"):
        for key, inner in value.items():
            yield from flat(inner, f"{name}.{key}" if name else key)
    else:
        yield name, value


def differences(expected: dict[str, Any], found: Scan) -> list[str]:
    notes = ("why", "days", "now")
    ours = dict(flat(numbers(found)))
    theirs = dict(flat({key: value for key, value in expected.items() if key not in notes}))
    assert set(theirs) == set(ours), "expected.json has other fields than docs/log-format.md"
    return [
        f"{name}: expected {theirs[name]}, found {ours[name]}"
        for name in ours
        if ours[name] != theirs[name]
        and not (isinstance(ours[name], float) and abs(ours[name] - theirs[name]) < SAME)
    ]


@pytest.mark.parametrize("path", CASES, ids=[path.parent.name for path in CASES])
def test_made_up_logs_give_the_numbers_worked_out_by_hand(path: Path) -> None:
    expected = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.fromisoformat(expected["now"]) if "now" in expected else None
    found = scan(path.parent, expected.get("days"), now)
    assert differences(expected, found) == []


def test_the_case_in_the_document(tmp_path: Path) -> None:
    """The worked example of docs/METHOD.md, with the expected.json of docs/log-format.md."""
    document = (ROOT / "docs" / "log-format.md").read_text(encoding="utf-8")
    expected = json.loads(re.search(r"```json\n(.*?)```", document, re.DOTALL)[1])
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, call(1, command="ls"), write=10_000, output=200)
    log.result(1, "app.py")
    log.reply(2, call(2, "Read", file_path="app.py"), read=10_000, write=2_000, output=100)
    log.result(2, "total = 0")
    log.reply(3, text("Done."), read=12_000, write=3_000, output=300)
    assert differences(expected, scan(log.path.parents[1])) == []

    # The comparison itself must notice a wrong number, a wrong ID and a missing field.
    expected["spend"]["start"] += 0.00001
    expected["leaks"]["cold_restart"]["where"] = {"msg_3": "after a break"}
    assert len(differences(expected, scan(log.path.parents[1]))) == 2
    del expected["cuts"]
    with pytest.raises(AssertionError):
        differences(expected, scan(log.path.parents[1]))


# --- Sessions and files


def test_a_session_and_its_subagents_count_as_one(tmp_path: Path) -> None:
    for number, name in enumerate(
        ["s1.jsonl", "s1/subagents/agent-1.jsonl", "s1/subagents/agent-2.jsonl", "s2.jsonl"]
    ):
        log = MadeUpLog(tmp_path / "demo" / name)
        log.reply(number, text("Hello"), write=1_000)
        assert log.path.exists()
    found = scan(tmp_path)
    assert (found.sessions, found.replies) == (2, 4)


def test_other_files_are_not_logs(tmp_path: Path) -> None:
    for name in (
        "history.jsonl",
        "demo/notes.txt",
        "demo/s1/agent-1.jsonl",
        "demo/s1/tool-results/a.jsonl",
        "demo/s1/subagents/notes.jsonl",
        "demo/s1/subagents/deeper/agent-1.jsonl",
        "demo/s1/deeper/subagents/agent-1.jsonl",
    ):
        log = MadeUpLog(tmp_path / name)
        log.reply(1, text("Hello"), write=1_000)
        assert log.path.exists()
    assert scan(tmp_path) == Scan()


def test_a_folder_without_logs(tmp_path: Path) -> None:
    assert scan(tmp_path) == Scan()
    assert scan(tmp_path / "does-not-exist") == Scan()


def test_a_file_that_cannot_be_read_is_counted(tmp_path: Path) -> None:
    (tmp_path / "demo" / "broken.jsonl").mkdir(parents=True)  # a folder cannot be opened as a file
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, text("Hello"), write=1_000)
    found = scan(log.path.parents[1])
    assert (found.unreadable_files, found.replies) == (1, 1)


# --- Data that makes no sense

ODD = (None, True, -1, 1.5, 10**9 + 1, 10**400, "", "\ud800", "0001-01-01", [], {}, [None], [{}])


def with_one_odd_value(value: Any) -> Iterator[Any]:
    """Copies of a JSON value. In each one, something inside it is odd or missing."""
    yield from ODD
    if isinstance(value, dict):
        for name, inner in value.items():
            yield {other: value[other] for other in value if other != name}
            yield from (value | {name: odd} for odd in with_one_odd_value(inner))
    elif isinstance(value, list):
        for place, inner in enumerate(value):
            for odd in with_one_odd_value(inner):
                yield [*value[:place], odd, *value[place + 1 :]]


def test_no_odd_value_stops_the_scan(tmp_path: Path) -> None:
    """Every kind of line, again and again, with one value after the other replaced.

    Each line gets a reply ID of its own. Otherwise the last one would hide the numbers before it.
    """
    shapes = (ROOT / "docs" / "log-shapes.jsonl").read_text(encoding="utf-8").splitlines()
    lines = [json.loads(shape)["line"] for shape in shapes]
    for number, line in enumerate(lines):
        log = MadeUpLog(tmp_path / "demo" / f"s{number}.jsonl")
        for place, changed in enumerate((*lines, *with_one_odd_value(line), *lines)):
            log.raw(json.dumps(changed).replace("msg_", f"msg_{place}_"))
        assert log.path.exists()
    found = scan(tmp_path)
    assert found.skipped_lines > 1_000
    assert math.isfinite(found.total)
    assert report(found)
    for number in range(1, len(leak_rows(found)) + 1):
        assert leak_details(found, number)
        assert json.loads(as_json(found, number))["events"]


# --- The same reply in two files


def copied(tmp_path: Path, minutes: float) -> Scan:
    """Two sessions that share their first reply. The copy in `s1` is `minutes` younger."""
    logs = [MadeUpLog(tmp_path / "demo" / name) for name in ("s1.jsonl", "s2.jsonl")]
    logs[0].wait(minutes)
    for number, log in enumerate(logs, 2):
        log.reply(1, call(1, command="ls"), write=10_000, output=100)
        log.result(1, "app.py")
        log.reply(number, text("Done."), read=10_000, write=600, output=20 * number)
        folder = log.path.parents[1]
    return scan(folder)


@pytest.mark.parametrize("minutes", [0, 5])
def test_a_copied_reply_counts_once_and_still_builds_the_context(
    tmp_path: Path, minutes: float
) -> None:
    found = copied(tmp_path, minutes)
    assert (found.sessions, found.replies) == (2, 3)
    assert found.tokens["cache_write_1h"] == 10_000 + 600 + 600
    # Both last replies know that 500 of their new tokens are command output.
    assert found.spend["command_output"] == pytest.approx(2 * 500 * 8e-6)
    assert found.spend["start"] == pytest.approx(10_000 * (8 + 0.2 + 0.2) / 1e6)


def test_a_repeat_that_two_files_paid_for_is_one_repeat(tmp_path: Path) -> None:
    """The second session copied the first one with its repeat, and both went on."""
    logs = [MadeUpLog(tmp_path / "demo" / name) for name in ("s1.jsonl", "s2.jsonl")]
    for number, log in enumerate(logs, 4):
        log.reply(1, call(1, "Read", file_path="a.py"), write=10_000, output=100)
        log.result(1, "total = 0")
        log.reply(2, call(2, "Read", file_path="a.py"), read=10_000, write=1_100, output=100)
        log.result(2, "total = 0")
        log.reply(3, text("Done."), read=11_100, write=1_100, output=100)
        log.reply(number, text("Done."), read=12_200, write=600, output=20)
        folder = log.path.parents[1]
    (event,) = scan(folder).leaks["repeat_read"]
    assert (event.ids, event.tokens, event.tools) == (["toolu_2"], 1_000, ["Read"])
    avoidable = 11_100 * 0.2 + 100 * 20
    carried = 1_100 * 8 + 2 * 1_100 * 0.2  # once by the third reply, then once in each session
    assert event.cost == pytest.approx((avoidable + carried) / 1e6)


@pytest.mark.parametrize("names", [("s1", "s2"), ("s2", "s1")])
@pytest.mark.parametrize("ended", [True, False])
def test_the_size_of_a_repeat_does_not_depend_on_the_file_names(
    tmp_path: Path, names: tuple[str, str], ended: bool
) -> None:
    """In one file the size is unknown, because it ends there, or it is shared with a message."""
    for number, name in enumerate(names, 3):
        log = MadeUpLog(tmp_path / "demo" / f"{name}.jsonl")
        log.reply(1, call(1, "Read", file_path="a.py"), write=10_000, output=100)
        log.result(1, "total = 0")
        log.reply(2, call(2, "Read", file_path="a.py"), read=10_000, write=500, output=100)
        log.result(2, "total = 0")
        if number == 3 and not ended:
            log.message("Go on now.")
        if number == 4 or not ended:
            log.reply(number, text("Done."), read=10_500, write=500, output=20)
        folder = log.path.parents[1]
    (event,) = scan(folder).leaks["repeat_read"]
    assert (event.ids, event.tokens) == (["toolu_2"], 400)
    if ended:
        assert event.cost == pytest.approx(0.0081)


def test_a_streak_that_went_on_in_the_second_file_is_one_streak(tmp_path: Path) -> None:
    logs = [MadeUpLog(tmp_path / "demo" / name) for name in ("s1.jsonl", "s2.jsonl")]
    for failures, log in zip((3, 4), logs, strict=True):
        prompt = 10_000
        for number in range(1, failures + 1):
            log.reply(number, call(number, command=f"try {number}"), write=prompt, output=100)
            log.result(number, "Error: no", failed=True)
            prompt += 1_100
        log.reply(10 + failures, text("Done."), write=prompt, output=100)
        folder = log.path.parents[1]
    (event,) = scan(folder).leaks["error_streak"]
    assert (event.ids, event.tokens) == (["toolu_3", "toolu_4"], 2_000)


@pytest.mark.parametrize(("minutes", "sessions"), [(0, 1), (5, 1), (-5, 1)])
def test_a_session_that_only_holds_copies_does_not_count(
    tmp_path: Path, minutes: float, sessions: int
) -> None:
    logs = [MadeUpLog(tmp_path / "demo" / name) for name in ("s1.jsonl", "s2.jsonl")]
    logs[0].wait(minutes)
    for log in logs:
        log.reply(1, text("Hello"), write=10_000)
        folder = log.path.parents[1]
    assert scan(folder).sessions == sessions


def test_the_older_copy_counts_or_else_the_first_path(tmp_path: Path) -> None:
    """With `--days` you can see which of the two copies counts."""
    main = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    helper = MadeUpLog(tmp_path / "demo" / "s1" / "subagents" / "agent-1.jsonl")
    main.reply(1, text("Hello"), write=10_000)
    helper.wait(-10)
    helper.reply(1, text("Hello"), write=10_000)
    folder = main.path.parents[1]
    assert helper.path.exists()
    border = datetime.fromisoformat("2026-01-02T10:00:00+00:00")  # one day after the main file
    assert scan(folder, 1, border).replies == 0  # the older copy counts, and it is too old


# --- --days


def test_older_lines_build_the_context_and_the_history(tmp_path: Path) -> None:
    """Only the last two of four replies are inside. The first `git status` is outside."""
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, call(1, command="git status"), write=10_000, output=100)
    log.result(1, "clean")
    log.reply(2, call(2, command="git status"), read=10_000, write=1_100, output=100)
    log.result(2, "clean")
    log.wait(30)
    log.reply(3, call(3, command="git status"), read=11_100, write=1_100, output=100)
    log.result(3, "clean")
    log.reply(4, text("Done."), read=12_200, write=1_100, output=100)
    folder = log.path.parents[1]
    everything = scan(folder)
    assert [event.ids for event in everything.leaks["rerun"]] == [["toolu_2"], ["toolu_3"]]

    # One day after a moment between the second and the third reply.
    recent = scan(folder, 1, datetime.fromisoformat("2026-01-02T10:15:00+00:00"))
    assert (recent.sessions, recent.replies, recent.days) == (1, 2, 1)
    assert everything.since == datetime.fromisoformat("2026-01-01T10:00:01+00:00")
    assert recent.since == datetime.fromisoformat("2026-01-01T10:30:05+00:00")
    assert recent.spend["start"] == pytest.approx(2 * 10_000 * 0.2e-6)
    assert recent.spend["command_output"] == pytest.approx(
        (1_000 * 0.2 + 1_000 * 8) / 1e6 + (2_000 * 0.2 + 1_000 * 8) / 1e6
    )
    # Both repeats are still carried by replies that count, but the second reply is not charged.
    assert [event.ids for event in recent.leaks["rerun"]] == [["toolu_2"], ["toolu_3"]]
    first, second = recent.leaks["rerun"]
    assert first.cost == pytest.approx((1_000 * 8 + 1_000 * 0.2) / 1e6 + (100 * 8 + 20) / 1e6)
    assert second.cost > 0


def test_both_ends_of_the_period_count(tmp_path: Path) -> None:
    """Four replies: a second too old, just inside at both ends, and written during the scan."""
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, output=1)
    log.reply(2, output=10)
    log.wait(24 * 60 - 1 / 60)
    log.reply(3, output=100)
    now = log.time
    log.reply(4, output=1_000)
    found = scan(log.path.parents[1], 1, now)
    assert (found.replies, found.tokens["output"]) == (2, 110)


def test_the_period_ends_when_the_scan_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading takes seconds, and Claude Code can write another reply in that time."""
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")

    def write_a_reply_first(projects: Path) -> tuple[list[Path], int]:
        time.sleep(0.05)
        log.time = datetime.now(UTC) - timedelta(seconds=1)  # the next line comes a second later
        log.reply(1, text("Hello"), write=10_000)
        return [log.path], 0

    monkeypatch.setattr("tollgate_ai.scan.log_files", write_a_reply_first)
    assert scan(tmp_path, 1).replies == 0
    assert scan(tmp_path).replies == 1


def test_nothing_that_is_too_old_counts(tmp_path: Path) -> None:
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.raw("broken")
    for number in (1, 2):
        log.reply(number, text("Hello"), write=10_000 // number)  # the second one is a cut
    found = scan(log.path.parents[1], 1, datetime.fromisoformat("2026-02-01T00:00:00+00:00"))
    assert found == Scan(days=1, skipped_lines=1)


# --- What is counted, but not in dollars


def test_replies_without_a_price(tmp_path: Path) -> None:
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, text("Hello"), write=10_000, output=100)
    log.reply(2, text("Hello"), write=10_100, output=100, model="claude-opus-9")
    log.reply(3, text("Hello"), write=10_200, output=100, speed="fast")
    log.reply(4, text("Hello"), write=10_300, output=100, service_tier="priority")
    log.reply(5, text("Hello"), read=10_400, output=100, speed=None, service_tier=None)
    found = scan(log.path.parents[1])
    assert (found.replies, found.replies_without_price) == (5, 3)
    assert found.models_without_price == {"claude-opus-9", "claude-opus-5-6"}
    assert found.tokens["output"] == 500
    first, last = (10_000 * 8 + 100 * 20) / 1e6, (10_400 * 0.2 + 100 * 20) / 1e6
    assert found.total == pytest.approx(first + last)
    # They lost the cache too, but we do not know what that cost.
    assert [event.ids for event in found.leaks["cold_restart"]] == [["msg_2"], ["msg_3"], ["msg_4"]]
    assert sum(event.cost for event in found.leaks["cold_restart"]) == 0
    assert all(event.without_price for event in found.leaks["cold_restart"])


@pytest.mark.parametrize(
    ("models", "dollars", "without_price"),
    [
        (("claude-opus-5-6", "claude-opus-5-6"), 0.0081, False),
        (("claude-opus-9", "claude-opus-9"), 0, True),
        (("claude-opus-5-6", "claude-opus-9"), 0.0041, True),  # the last reply carried the result
        (("claude-opus-9", "claude-opus-5-6"), 0.0040, True),
    ],
)
def test_a_repeat_without_a_price_is_not_free(
    tmp_path: Path, models: tuple[str, str], dollars: float, without_price: bool
) -> None:
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, call(1, "Read", file_path="a.py"), write=10_000, output=100)
    log.result(1, "total = 0")
    again = call(2, "Read", file_path="a.py")
    log.reply(2, again, read=10_000, write=500, output=100, model=models[0])
    log.result(2, "total = 0")
    log.reply(3, text("Done."), read=10_500, write=500, output=20, model=models[1])
    (event,) = scan(log.path.parents[1]).leaks["repeat_read"]
    assert event.cost == pytest.approx(dollars)
    assert (event.tokens, event.without_price) == (400, without_price)


def test_web_searches_and_second_attempts(tmp_path: Path) -> None:
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, text("Hello"), write=10, server_tool_use={"web_search_requests": 3})
    log.reply(2, text("Hello"), write=10, iterations=[{}, {}])
    log.reply(3, text("Hello"), write=10, iterations=[{}])
    found = scan(log.path.parents[1])
    assert (found.web_searches, found.replies_with_more_attempts) == (3, 1)


@pytest.mark.parametrize(
    ("model", "prompt", "too_low"),
    [
        ("claude-haiku-5-5", 100_001, True),
        ("claude-haiku-5-5", 100_000, False),
        ("claude-opus-5-6", 200_000, False),
    ],
)
def test_the_ceiling_can_be_too_low(tmp_path: Path, model: str, prompt: int, too_low: bool) -> None:
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    log.reply(1, text("Hello"), write=prompt, model=model)
    assert scan(log.path.parents[1]).ceiling_can_be_too_low is too_low
