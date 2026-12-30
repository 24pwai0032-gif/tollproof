"""The report, `--json` and `--show`: the right numbers in the right places, and nothing else."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tollproof.logs.prices import MODELS
from tollproof.report.terminal import as_json, leak_details, leak_rows, report
from tollproof.scan import LeakEvent, Scan
from tollproof.scan.leaks import Cost

NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)


def leak(
    cost: float, tokens: float = 1_000, reason: str = "", tool: str = "", no_price: bool = False
) -> LeakEvent:
    return LeakEvent({"id": tokens}, NOON, cost, [tool] if tool else [], reason, no_price)


@pytest.fixture
def found() -> Scan:
    """The numbers of the example in docs/PLAN.md section 2, before they are rounded."""
    noon = datetime(2026, 11, 30, 12).astimezone()  # here, wherever that is
    result = Scan(days=30, since=noon, sessions=42, replies=900)
    result.spend |= {"tool_calls": 14.69, "thinking": 9.18, "replies": 1.22, "start": 15.91}
    result.spend |= {"command_output": 8.57, "file_reads": 6.73, "other_tools": 3.06}
    result.spend |= {"notes": 1.22, "messages": 0.62}
    result.leaks["cold_restart"] = [leak(5.10 / 9, 200_000, "after a break") for _ in range(9)]
    result.leaks["repeat_read"] = [leak(0.40 / 12, tool="Read") for _ in range(12)]
    result.leaks["error_streak"] = [leak(0.14, tool="Bash"), leak(0.16, tool="PowerShell")]
    result.leaks["rerun"] = [leak(0.10 / 3, tool="Bash") for _ in range(3)]
    return result


def test_the_report_looks_like_the_example_in_the_plan(found: Scan) -> None:
    """The whole text, so that every change to it is a decision."""
    plan = (Path(__file__).parents[1] / "docs" / "PLAN.md").read_text(encoding="utf-8")
    example = plan.split("$ uvx tollproof scan\n\n")[1].split("```")[0]
    assert report(found) + "\n" == example


def test_nothing_is_wider_than_a_small_terminal(found: Scan) -> None:
    found.days, found.sessions, found.ceiling_can_be_too_low = 3650, 1_000_000, True
    found.replies_without_price = found.web_searches = found.skipped_lines = 1_000_000
    found.replies_with_more_attempts = found.unreadable_files = 1_000_000
    found.files_behind_links = 1_000_000
    found.models_without_price = set(MODELS)
    found.spend["start"] = 1_000_000.0
    found.leaks["rerun"] = [leak(99_999, 10_000_000, tool="ReadMcpResourceDirTool")] * 25
    for text in (report(found), leak_details(found, 1)):
        assert max(len(line) for line in text.splitlines()) < 80


def test_what_is_missing_from_the_numbers_is_said(found: Scan) -> None:
    clean = report(found)
    for word in ("Not in the dollars", "Skipped", "Haiku"):
        assert word not in clean
    found.replies_without_price, found.models_without_price = 3, {"claude-opus-5-6", "acme-secret"}
    found.web_searches = 1
    found.replies_with_more_attempts = 1
    found.skipped_lines = 1_200
    found.unreadable_files = 1
    found.files_behind_links = 2
    found.ceiling_can_be_too_low = True
    text = report(found)
    assert "5 times as much" in " ".join(text.split())
    assert text.endswith("""\
Not in the dollars: 3 replies without a known price (another model,
claude-opus-5-6).
Not in the dollars: 1 web search, at $10 per 1,000.
Not in the dollars: earlier attempts of 1 reply.
Skipped: 1,200 lines, broken or of a kind that Tollproof does not know.
Skipped: 1 log file that would not open.
Skipped: 2 log files behind a link that leads out of the log folder.""")


def test_a_report_without_leaks_or_dollars() -> None:
    """The day a new model comes out, Tollproof knows no price at all. That is not free."""
    text = report(Scan(days=1, sessions=1, replies=1, replies_without_price=1))
    assert "last day   1 session " in text
    assert "$0" not in text and "0%" not in text
    assert "Spend since unknown                        unknown\n" in text
    assert "  Command output                                 ?\n" in text
    assert "  Shrinking command output         at most       ?     unknown\n" in text
    assert "LEAKS\n  None found." in text
    assert "add them up" not in text and "--show" not in text


def test_small_numbers_do_not_become_zero(found: Scan) -> None:
    found.spend |= {"messages": 0.1, "notes": 0.0}
    found.leaks["rerun"] = [leak(0.004)]
    text = report(found)
    assert "  Messages to the agent                        <1%\n" in text
    assert "  Notes that Claude Code adds                   0%\n" in text
    assert "Same command again, same result        <$0.01      1 time\n" in text


def test_a_leak_without_a_price_is_not_free(found: Scan) -> None:
    assert "unknown" not in report(found) + leak_details(found, 4)
    found.replies_without_price = 1
    found.leaks["rerun"] = [
        leak(0.0999, tool="Bash"),
        leak(0.0551, tool="Bash", no_price=True),
        leak(0.0049, tool="Bash", no_price=True),
        leak(0, tool="Bash", no_price=True),
    ]
    text = report(found)
    assert "Spend since 2026-11-30                     >$61.20\n" in text
    assert "     >$0.15     4 times\n" in text  # never more than what we know: that is $0.1599
    found.leaks["rerun"][:2] = []
    assert "     unknown     2 times\n" in report(found)

    found.leaks["rerun"][:0] = [leak(0.0999, tool="Bash"), leak(0.0551, tool="Bash", no_price=True)]
    lines = leak_details(found, 4).splitlines()
    assert lines[0].endswith("4 times   >$0.15")
    assert [line.split()[-2] for line in lines[4:8]] == ["$0.10", ">$0.05", "unknown", "unknown"]
    assert lines[8:] == ["", "Not in the dollars: what replies without a known price paid."]
    result = json.loads(as_json(found, 4))
    assert result["leaks"]["rerun"]["times_without_price"] == 3
    assert [event["without_price"] for event in result["events"]] == [False, True, True, True]


def test_there_are_two_kinds_of_cold_restarts(found: Scan) -> None:
    found.leaks["cold_restart"] += [leak(0.2, 9_000, "other reason"), leak(0.15, 90, "unknown")]
    assert "  1  Coming back after the cache expired     $5.10     9 times\n" in report(found)
    assert "  3  Cache lost for another reason           $0.35     2 times\n" in report(found)


def test_the_tip_belongs_to_the_biggest_leak(found: Scan) -> None:
    found.leaks["cold_restart"] = [leak(9.0, reason="other reason")]
    text = " ".join(report(found).split())
    assert "Biggest leak: 1 time the cache was lost in the middle of a session." in text
    assert "/compact" not in text
    found.leaks["cold_restart"] = []
    assert "Biggest leak" not in report(found)


def test_a_leak_without_a_price_could_be_the_biggest(found: Scan) -> None:
    """Then nobody knows which one is the biggest, and the report does not say it."""
    assert "\nBiggest leak: 9 times a session went on" in report(found)
    found.leaks["cold_restart"][0].without_price = True  # it cost even more than we know
    assert "\nBiggest leak: 9 times a session went on" in report(found)
    found.leaks["rerun"] = [leak(0, tool="Bash", no_price=True)]
    assert "Biggest" not in report(found)
    assert "\nFirst leak: 9 times a session went on" in report(found)


def test_the_last_line_works_for_people_without_the_command(found: Scan) -> None:
    """After `uvx tollproof scan` there is no `tollproof` command to copy from the report."""
    last = report(found).splitlines()[-1]
    assert last == "Add --show 1 to the command for the times and costs of the first leak."
    assert "tollproof scan" not in report(found)


def test_every_event_is_in_one_row(found: Scan) -> None:
    rows = leak_rows(found)
    assert sum(len(row.events) for row in rows) == sum(len(leak) for leak in found.leaks.values())
    assert [row.cost for row in rows] == sorted((row.cost for row in rows), reverse=True)


def test_show_lists_the_most_expensive_events_first(found: Scan) -> None:
    when = NOON.astimezone().strftime("%Y-%m-%d %H:%M")
    assert (
        leak_details(found, 3)
        == f"""\
Same error 3 or more times in a row   last 30 days   2 times   $0.30
Estimated, at list prices. Times are local.

  When                  Paid again for        Cost   Tool
  {when}        1,000 tokens       $0.16   PowerShell
  {when}        1,000 tokens       $0.14   Bash"""
    )


def test_show_without_tools_and_with_many_events(found: Scan) -> None:
    found.leaks["cold_restart"] = [leak(1 / n, reason="after a break") for n in range(1, 31)]
    lines = leak_details(found, 1).splitlines()
    assert len(lines) == 4 + 20 + 2
    assert "Tool" not in lines[3]
    rest = sum(1 / n for n in range(21, 31))
    assert lines[-1] == f"  And 10 more, ${rest:.2f} together. Add --json to see them all."
    assert len(json.loads(as_json(found, 1))["events"]) == 30


def test_a_date_that_cannot_be_shown(found: Scan) -> None:
    for time in (None, datetime.min.replace(tzinfo=UTC), datetime.max.replace(tzinfo=UTC)):
        found.leaks["rerun"] = [LeakEvent({"id": 1}, time, 99.0, ["Bash"])]
        assert "$99.00" in leak_details(found, 1)


def test_json_has_the_same_numbers(found: Scan) -> None:
    result = json.loads(as_json(found))
    assert (result["label"], result["days"], result["sessions"]) == ("estimated", 30, 42)
    assert result["total_spend"] == pytest.approx(61.20)
    assert result["spend"] == found.spend
    assert result["ceilings"]["all_tool_output"] == pytest.approx(18.36)
    assert datetime.fromisoformat(result["since"]) == found.since
    cost, none = pytest.approx(5.10), {"cost": 0, "times": 0, "times_without_price": 0}
    assert result["leaks"]["cold_restart_break"] == none | {"cost": cost, "times": 9}
    assert result["leaks"]["cold_restart_other"] == none
    assert "events" not in result
    found.reruns_and_streaks, found.all_repeats = Cost(0.35), Cost(0.75, without_price=True)
    result = json.loads(as_json(found))
    assert result["reruns_and_error_streaks"] == {"cost": 0.35, "without_price": False}
    assert result["all_repeats"] == {"cost": 0.75, "without_price": True}
    found.leaks["rerun"] = []
    assert json.loads(as_json(found))["leaks"]["rerun"] == none

    shown = json.loads(as_json(found, 3))
    assert shown["shown_leak"] == "error_streak"
    assert [event["tools"] for event in shown["events"]] == [["PowerShell"], ["Bash"]]
    assert shown["events"][0] == {
        "time": "2026-01-01T12:00:00+00:00",
        "tools": ["PowerShell"],
        "reason": "",
        "tokens": 1_000,
        "cost": 0.16,
        "without_price": False,
    }
    assert json.loads(as_json(found, 1))["events"][0]["reason"] == "after a break"


@pytest.mark.parametrize(
    ("tool", "shown"),
    [
        ("Read", "Read"),
        ("PowerShell", "PowerShell"),
        ("propose_skills", "propose_skills"),
        ("mcp__acme_payroll__salaries", "MCP tool"),
        ("PrivatePayrollRepo", "another tool"),  # looks like a tool of Claude Code
        ("read", "another tool"),
        ("sk-test-TOLLGATE-FAKE", "another tool"),
        ("Bash\x1b[2J", "another tool"),
        ("[red]Bash[/red]", "another tool"),
        ("Bash\nVERDICT", "another tool"),
        ("", "another tool"),
    ],
)
def test_only_known_tool_names_are_shown(found: Scan, tool: str, shown: str) -> None:
    found.leaks["rerun"] = [LeakEvent({"id": 1}, NOON, 99.0, [tool])]
    assert leak_details(found, 1).splitlines()[-1].endswith(f"$99.00   {shown}")
    assert json.loads(as_json(found, 1))["events"][0]["tools"] == [shown]


@pytest.mark.parametrize(
    ("model", "shown"),
    [
        ("claude-opus-5-6", "claude-opus-5-6"),  # we have no price for its fast mode
        ("claude-haiku-4-5-20251001", "claude-haiku-4-5-20251001"),
        ("claude-opus-9", "another model"),  # a new one, or a private name that looks like one
        ("claude-84726195", "another model"),
        ("claude-opus-5-6-84726195", "another model"),
        ("claude-opus-\u0665-\u0666", "another model"),  # 5 and 6 in Arabic
        ("claude-acme-payroll", "another model"),
        ("arn:aws:bedrock:us-east-1:123456789012:model/x", "another model"),
        ("sk-test-TOLLGATE-FAKE", "another model"),
        ("claude-opus-5-6\x1b[2J", "another model"),
    ],
)
def test_only_models_from_our_price_list_are_named(found: Scan, model: str, shown: str) -> None:
    found.replies_without_price, found.models_without_price = 1, {model}
    assert f"({shown})" in report(found)
    assert json.loads(as_json(found))["models_without_price"] == [shown]
