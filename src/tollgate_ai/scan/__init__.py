"""Works out where the money went, from the user's own logs."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tollgate_ai.logs.prices import has_long_prompt
from tollgate_ai.logs.reader import Log, Reply, Result, log_files, read_log
from tollgate_ai.scan.ceiling import ceilings
from tollgate_ai.scan.leaks import cost_of_repeats, find_repeats, find_restarts
from tollgate_ai.scan.split import PARTS, Bill, split

LEAKS = ("cold_restart", "rerun", "error_streak", "repeat_read")


@dataclass(slots=True)
class LeakEvent:
    """One time that money leaked."""

    ids: list[str]  # of the tool calls, or of the reply after a cold restart
    time: datetime | None
    tokens: float  # paid for again
    cost: float
    tools: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass(slots=True)
class Scan:
    """Everything a scan finds. All dollars are `estimated`, at list prices."""

    days: int | None = None
    sessions: int = 0
    replies: int = 0
    replies_without_price: int = 0
    models_without_price: set[str] = field(default_factory=set)
    replies_with_more_attempts: int = 0
    web_searches: int = 0
    tokens: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(
            ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h"), 0
        )
    )
    skipped_lines: int = 0
    unreadable_files: int = 0
    cuts: int = 0
    spend: dict[str, float] = field(default_factory=lambda: dict.fromkeys(PARTS, 0.0))
    ceiling_can_be_too_low: bool = False
    leaks: dict[str, list[LeakEvent]] = field(default_factory=lambda: {leak: [] for leak in LEAKS})
    reruns_and_streaks_cost: float = 0.0
    all_repeats_cost: float = 0.0

    @property
    def total(self) -> float:
        return sum(self.spend.values())

    @property
    def ceilings(self) -> dict[str, float]:
        return ceilings(self.spend)


def scan(projects: Path, days: int | None = None, now: datetime | None = None) -> Scan:
    """Read every log below this folder and add it all up. Nothing is saved.

    With `days`, only the last days before `now` count.
    """
    found = Scan(days)
    logs: dict[str, Log] = {}
    for path in log_files(projects):
        try:
            log = read_log(path)
        except OSError:
            found.unreadable_files += 1
        else:
            logs[path.relative_to(projects).as_posix()] = log
            found.skipped_lines += log.skipped

    # A resumed session can copy old lines. Each reply counts in one file only.
    home: dict[str, tuple[datetime, str]] = {}
    for name, log in logs.items():
        for event in log.events:
            if isinstance(event, Reply):
                here = (event.time, name)
                home[event.id] = min(home.get(event.id, here), here)

    now = now or datetime.now(UTC)
    sessions = set()
    for name, log in logs.items():
        bills = split(log.events)
        for bill in bills:
            time = bill.reply.time
            in_time = days is None or now - timedelta(days=days) <= time <= now
            bill.counts = in_time and home[bill.reply.id] == (time, name)
        if any(bill.counts for bill in bills):
            sessions.add(tuple(name.removesuffix(".jsonl").split("/")[:2]))
            _add_spend(found, bills)
            _add_leaks(found, log, bills)
    found.sessions = len(sessions)
    return found


def _add_spend(found: Scan, bills: list[Bill]) -> None:
    for bill in bills:
        if not bill.counts:
            continue
        usage, model = bill.usage, bill.reply.model
        found.replies += 1
        found.replies_with_more_attempts += usage.more_attempts
        found.web_searches += usage.web_searches
        found.tokens["input"] += usage.fresh
        found.tokens["output"] += usage.output
        found.tokens["cache_read"] += usage.cache_read
        found.tokens["cache_write_5m"] += usage.write_5m
        found.tokens["cache_write_1h"] += usage.write_1h
        found.cuts += bill.cut
        found.ceiling_can_be_too_low |= has_long_prompt(model, usage)
        if bill.prices is None:
            found.replies_without_price += 1
            found.models_without_price.add(model)
        for part, dollars in bill.parts.items():
            found.spend[part] += dollars


def _add_leaks(found: Scan, log: Log, bills: list[Bill]) -> None:
    for restart in find_restarts(bills):
        reply = restart.reply
        found.leaks["cold_restart"].append(
            LeakEvent([reply.id], reply.time, restart.missed, restart.cost, reason=restart.reason)
        )

    repeats = find_repeats(log.events, {bill.reply.id for bill in bills if bill.cut})
    sizes = {result.call.id: piece.tokens for bill in bills for result, piece in bill.results}
    kinds: dict[str, list[list[Result]]] = {
        "rerun": [[result] for result in repeats.rerun],
        "error_streak": repeats.error_streak,
        "repeat_read": [[result] for result in repeats.repeat_read],
    }
    ids: dict[str, set[str]] = {}
    for leak, groups in kinds.items():
        ids[leak] = {result.call.id for group in groups for result in group}
        costs = cost_of_repeats(bills, ids[leak])
        for group in groups:
            paid = [result for result in group if result.call.id in costs]
            if paid:
                event = LeakEvent(
                    ids=[result.call.id for result in paid],
                    time=paid[0].time,
                    tokens=sum(sizes.get(result.call.id, 0.0) for result in paid),
                    cost=sum(costs[result.call.id] for result in paid),
                    tools=sorted({result.call.tool for result in paid}),
                )
                found.leaks[leak].append(event)
    reruns_and_streaks = ids["rerun"] | ids["error_streak"]
    found.reruns_and_streaks_cost += sum(cost_of_repeats(bills, reruns_and_streaks).values())
    everything = reruns_and_streaks | ids["repeat_read"]
    found.all_repeats_cost += sum(cost_of_repeats(bills, everything).values())
