"""What `tollproof scan` prints.

Logs are private, and they can be hostile too. So nothing here shows a text, path, command or ID
from a log. The only words that can come from one are the names of Claude Code's own tools, and of
the models in our price list.
"""

import json
import textwrap
from dataclasses import dataclass
from datetime import datetime
from importlib.metadata import version
from typing import Any

from tollproof.logs.prices import MODELS
from tollproof.scan import LeakEvent, Scan
from tollproof.scan.leaks import AFTER_A_BREAK, Cost

MOST_ROWS = 20
WIDTH = 78
# The tools that come with Claude Code: docs/log-format.md section 3. Others can have private names.
SHOWN_TOOLS = frozenset(
    "Agent Artifact AskUserQuestion Bash CodeHost CronCreate CronDelete CronList Edit "
    "EndConversation EnterPlanMode EnterWorktree ExitPlanMode ExitWorktree Glob Grep "
    "ListAgents ListConnectors ListMcpResourcesTool ListPlugins ListSkills LSP McpEvents "
    "Monitor NotebookEdit PowerShell propose_skills PushNotification Read "
    "ReadMcpResourceTool ReadNotifications RemoteTrigger REPL ReportFindings ScheduleWakeup "
    "SearchMcpRegistry SearchPlugins SearchSkills SendFeedback SendMessage SendUserFile "
    "ShareOnboardingGuide Skill SubagentHandback SuggestConnectors SuggestPluginInstall "
    "SuggestSkills TaskCreate TaskGet TaskList TaskOutput TaskStop TaskUpdate TodoWrite "
    "ToolSearch WaitForMcpServers WebFetch WebSearch Workflow Write".split()
)
WRITES = "What the agent writes"

BREAK_TIP = (
    "a session went on after the cache had expired, and paid for its old context again. "
    "Before a long break, type /compact, or start a new session afterwards."
)
OTHER_TIP = (
    "the cache was lost in the middle of a session. "
    "Switching the model does that, so pick it at the start."
)


@dataclass(slots=True)
class LeakRow:
    key: str
    label: str
    events: list[LeakEvent]
    tip: str = ""

    @property
    def cost(self) -> float:
        return sum(event.cost for event in self.events)

    @property
    def times_without_price(self) -> int:
        return sum(event.without_price for event in self.events)


def leak_rows(found: Scan) -> list[LeakRow]:
    """Every leak that happened, the most expensive one first. `--show 1` means the first one."""
    return [row for row in _all_leaks(found) if row.events]


def _all_leaks(found: Scan) -> list[LeakRow]:
    restarts, leaks = found.leaks["cold_restart"], found.leaks
    breaks = [event for event in restarts if event.reason == AFTER_A_BREAK]
    others = [event for event in restarts if event.reason != AFTER_A_BREAK]
    rows = [
        LeakRow("cold_restart_break", "Coming back after the cache expired", breaks, BREAK_TIP),
        LeakRow("cold_restart_other", "Cache lost for another reason", others, OTHER_TIP),
        LeakRow("repeat_read", "Same file read again, same result", leaks["repeat_read"]),
        LeakRow("error_streak", "Same error 3 or more times in a row", leaks["error_streak"]),
        LeakRow("rerun", "Same command again, same result", leaks["rerun"]),
    ]
    return sorted(rows, key=lambda row: -row.cost)


def report(found: Scan) -> str:
    spend, total = found.spend, found.total
    whole = _money(total, found.replies_without_price > 0)
    lines = [
        f"Tollproof scan   {_period(found)}   {_count(found.sessions, 'session')}   "
        "nothing saved or sent",
        "All numbers are estimated, at list prices. Some model calls never reach the",
        "logs, so the real total is probably higher.",
        "",
        f"{f'Spend since {_when(found.since)[:10]}':<40}{whole:>10}",
        "",
        "WHERE IT GOES",
    ]
    written = [
        ("Code and commands", spend["tool_calls"]),
        ("Thinking", spend["thinking"]),
        ("Replies", spend["replies"]),
    ]
    places = [
        (WRITES, sum(dollars for _, dollars in written)),
        ("Start of each session, and summaries", spend["start"]),
        ("Command output", spend["command_output"]),
        ("File reads", spend["file_reads"]),
        ("Other tool results", spend["other_tools"]),
        ("Notes that Claude Code adds", spend["notes"]),
        ("Messages to the agent", spend["messages"]),
    ]
    for label, dollars in sorted(places, key=lambda place: -place[1]):
        lines.append(f"  {label:<42}{_share(dollars, total):>6}")
        if label == WRITES:
            for inner, part in sorted(written, key=lambda place: -place[1]):
                lines.append(f"    {inner:<40}{_share(part, total):>6}")

    lines += ["", "THE MOST A TOKEN SAVER COULD SAVE YOU, if the agent takes the same steps"]
    for label, kind in (
        ("Shrinking command output", "command_output"),
        ("Shrinking all tool output", "all_tool_output"),
        ("Shorter replies", "replies"),
        ("Lower effort, less thinking", "thinking"),
    ):
        most = found.ceilings[kind]
        dollars = _money(most, without_price=not total)
        lines.append(f"  {label:<33}at most  {_share(most, total):>6}{dollars:>12}")
    lines.append("  Real tools remove only part of this. A trial shows how much.")
    if found.ceiling_can_be_too_low:
        lines += [
            "  Some Haiku 5.5 prompts were over 100,000 tokens. There it costs 5 times as",
            "  much, so a tool that keeps them shorter can save more than this.",
        ]

    lines += ["", "LEAKS"]
    rows = leak_rows(found)
    for number, row in enumerate(rows, 1):
        times = _count(len(row.events), "time")
        lines.append(f"  {number}  {row.label:<35}{_cost(row.events):>10}{times:>12}")
    if not rows:
        lines.append("  None found.")
    else:
        lines += ["", "Leaks can overlap, so do not add them up."]
        if rows[0].tip:
            # A leak that misses a price can be bigger than it looks.
            which = "First" if any(row.times_without_price for row in rows[1:]) else "Biggest"
            tip = f"{which} leak: {_count(len(rows[0].events), 'time')} {rows[0].tip}"
            lines += ["", *textwrap.wrap(tip, WIDTH)]
        # Not a whole command to copy: after `uvx tollproof scan` there is no `tollproof` command.
        lines += ["", "Add --show 1 to the command for the times and costs of the first leak."]
    if missing := notes(found):
        lines += [""]
        for note in missing:
            lines += textwrap.wrap(note, WIDTH, break_on_hyphens=False)
    return "\n".join(lines)


def notes(found: Scan) -> list[str]:
    """What is not in the numbers, so that nobody has to find out alone."""
    missing = []
    if found.replies_without_price:
        models = ", ".join(sorted({_model_name(name) for name in found.models_without_price}))
        replies = _count(found.replies_without_price, "reply", "replies")
        missing.append(f"Not in the dollars: {replies} without a known price ({models}).")
    if found.web_searches:
        searches = _count(found.web_searches, "web search", "web searches")
        missing.append(f"Not in the dollars: {searches}, at $10 per 1,000.")
    if found.replies_with_more_attempts:
        replies = _count(found.replies_with_more_attempts, "reply", "replies")
        missing.append(f"Not in the dollars: earlier attempts of {replies}.")
    if found.skipped_lines:
        lines = _count(found.skipped_lines, "line")
        missing.append(f"Skipped: {lines}, broken or of a kind that Tollproof does not know.")
    if found.unreadable_files:
        files = _count(found.unreadable_files, "log file")
        missing.append(f"Skipped: {files} that would not open.")
    if found.files_behind_links:
        files = _count(found.files_behind_links, "log file")
        missing.append(f"Skipped: {files} behind a link that leads out of the log folder.")
    return missing


def leak_details(found: Scan, number: int) -> str:
    """The most expensive times that one leak happened. `--json` has all of them."""
    row = leak_rows(found)[number - 1]
    events = sorted(row.events, key=lambda event: -event.cost)
    lines = [
        f"{row.label}   {_period(found)}   {_count(len(events), 'time')}   {_cost(events)}",
        "Estimated, at list prices. Times are local.",
        "",
        f"  {'When':<18}{'Paid again for':>18}{'Cost':>12}{'Tool' if events[0].tools else '':>7}",
    ]
    for event in events[:MOST_ROWS]:
        size, tools = f"{event.tokens:,.0f} tokens", ", ".join(_tool_names(event))
        when, cost = _when(event.time), _cost([event])
        lines.append(f"  {when:<18}{size:>18}{cost:>12}   {tools}".rstrip())
    if rest := events[MOST_ROWS:]:
        lines += [
            "",
            f"  And {len(rest)} more, {_cost(rest)} together. Add --json to see them all.",
        ]
    if row.times_without_price:
        lines += ["", "Not in the dollars: what replies without a known price paid."]
    return "\n".join(lines)


def as_json(found: Scan, number: int | None = None) -> str:
    """The same numbers for programs, and for people who want to share them."""
    result: dict[str, Any] = {
        "tollproof": version("tollproof"),
        "label": "estimated",
        "days": found.days,
        "since": _utc(found.since),
        "sessions": found.sessions,
        "replies": found.replies,
        "replies_without_price": found.replies_without_price,
        "models_without_price": sorted({_model_name(name) for name in found.models_without_price}),
        "replies_with_more_attempts": found.replies_with_more_attempts,
        "web_searches": found.web_searches,
        "skipped_lines": found.skipped_lines,
        "unreadable_files": found.unreadable_files,
        "files_behind_links": found.files_behind_links,
        "cuts": found.cuts,
        "tokens": found.tokens,
        "total_spend": found.total,
        "spend": found.spend,
        "ceilings": found.ceilings,
        "ceiling_can_be_too_low": found.ceiling_can_be_too_low,
        "leaks": {
            row.key: {
                "cost": row.cost,
                "times": len(row.events),
                "times_without_price": row.times_without_price,
            }
            for row in _all_leaks(found)
        },
        "reruns_and_error_streaks": _together(found.reruns_and_streaks),
        "all_repeats": _together(found.all_repeats),
    }
    if number is not None:
        row = leak_rows(found)[number - 1]
        result["shown_leak"] = row.key
        result["events"] = [
            {
                "time": _utc(event.time),
                "tools": _tool_names(event),
                "reason": event.reason,
                "tokens": event.tokens,
                "cost": event.cost,
                "without_price": event.without_price,
            }
            for event in sorted(row.events, key=lambda event: -event.cost)
        ]
    return json.dumps(result, indent=2)


def _together(cost: Cost) -> dict[str, Any]:
    return {"cost": cost.dollars, "without_price": cost.without_price}


def _tool_names(event: LeakEvent) -> list[str]:
    return sorted({_tool_name(tool) for tool in event.tools})


def _tool_name(name: str) -> str:
    if name.startswith("mcp__"):
        return "MCP tool"
    return name if name in SHOWN_TOOLS else "another tool"


def _model_name(name: str) -> str:
    """A company can give a model a private name that looks like one from Anthropic."""
    return name if name in MODELS else "another model"


def _period(found: Scan) -> str:
    if found.days is None:
        return "all logs"
    return "last day" if found.days == 1 else f"last {found.days} days"


def _count(number: int, one: str, more: str = "") -> str:
    return f"{number:,} {one if number == 1 else more or one + 's'}"


def _money(dollars: float, without_price: bool = False) -> str:
    """An unknown price must never look like $0.00. `>$0.40` means that we only know a part."""
    if without_price:
        cents = int(100 * dollars)  # rounded down, because more than that was paid for sure
        return f">${cents / 100:,.2f}" if cents > 0 else "unknown"
    return "<$0.01" if 0 < dollars < 0.005 else f"${max(dollars, 0.0):,.2f}"


def _cost(events: list[LeakEvent]) -> str:
    dollars = sum(event.cost for event in events)
    return _money(dollars, any(event.without_price for event in events))


def _share(dollars: float, total: float) -> str:
    if not total:
        return "?"
    percent = 100 * dollars / total
    return "<1%" if 0 < percent < 0.5 else f"{percent:.0f}%"


def _utc(time: datetime | None) -> str | None:
    return time.isoformat() if time else None


def _when(time: datetime | None) -> str:
    try:
        return time.astimezone().strftime("%Y-%m-%d %H:%M") if time else "unknown"
    except (OSError, OverflowError, ValueError):  # a date that this computer cannot show
        return "unknown"
