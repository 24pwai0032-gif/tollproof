"""Works out where the money went, from the user's own logs."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tollproof.logs.prices import has_long_prompt
from tollproof.logs.reader import Log, Reply, Result, log_files, read_log
from tollproof.scan.ceiling import ceilings
from tollproof.scan.leaks import Cost, cost_of_repeats, find_repeats, find_restarts
from tollproof.scan.split import PARTS, Bill, split

LEAKS = ("cold_restart", "rerun", "error_streak", "repeat_read")


@dataclass(slots=True)
class LeakEvent:
    """One time that money leaked."""

    # The tokens that were paid for again, by the ID of the tool call, or of the reply after a
    # cold restart.
    sizes: dict[str, float]
    time: datetime | None
    cost: float
    tools: list[str] = field(default_factory=list)
    reason: str = ""
    without_price: bool = False  # some of it had no known price, so it is not in the cost

    @property
    def ids(self) -> list[str]:
        return list(self.sizes)

    @property
    def tokens(self) -> float:
        return sum(self.sizes.values())


@dataclass(slots=True)
class Scan:
    """Everything a scan finds. All dollars are `estimated`, at list prices."""

    days: int | None = None
    since: datetime | None = None  # the oldest reply that counts, because old logs get deleted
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
    files_behind_links: int = 0
    cuts: int = 0
    spend: dict[str, float] = field(default_factory=lambda: dict.fromkeys(PARTS, 0.0))
    ceiling_can_be_too_low: bool = False
    leaks: dict[str, list[LeakEvent]] = field(default_factory=lambda: {leak: [] for leak in LEAKS})
    # Kinds of repeats marked together, because the same dollars can be in two of them.
    reruns_and_streaks: Cost = field(default_factory=Cost)
    all_repeats: Cost = field(default_factory=Cost)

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
    now = now or datetime.now(UTC)  # before reading, because that takes a while
    logs: dict[str, Log] = {}
    paths, found.files_behind_links = log_files(projects)
    for path in paths:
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

    sessions = set()
    repeats: dict[tuple[str, str], LeakEvent] = {}
    for name, log in logs.items():
        bills = split(log.events)
        for bill in bills:
            time = bill.reply.time
            in_time = days is None or now - timedelta(days=days) <= time <= now
            bill.counts = in_time and home[bill.reply.id] == (time, name)
        if any(bill.counts for bill in bills):
            sessions.add(tuple(name.removesuffix(".jsonl").split("/")[:2]))
            _add_spend(found, bills)
            _add_leaks(found, log, bills, repeats)
    found.sessions = len(sessions)
    return found


def _add_spend(found: Scan, bills: list[Bill]) -> None:
    for bill in bills:
        if not bill.counts:
            continue
        usage, model, time = bill.usage, bill.reply.model, bill.reply.time
        found.since = min(found.since or time, time)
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


def _add_leaks(
    found: Scan, log: Log, bills: list[Bill], seen: dict[tuple[str, str], LeakEvent]
) -> None:
    """Add the leaks of one file. `seen` holds the repeats of the files before it."""
    for restart in find_restarts(bills):
        reply, cost = restart.reply, restart.cost
        found.leaks["cold_restart"].append(
            LeakEvent(
                {reply.id: restart.missed},
                reply.time,
                cost.dollars,
                reason=restart.reason,
                without_price=cost.without_price,
            )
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
            if not paid:
                continue
            # A resumed session can copy a repeat, and pay for it again. It stays one repeat.
            key = (leak, group[0].call.id)
            if key not in seen:
                seen[key] = LeakEvent({}, paid[0].time, 0.0)
                found.leaks[leak].append(seen[key])
            event = seen[key]
            for result in paid:
                call, cost = result.call, costs[result.call.id]
                event.cost += cost.dollars
                event.without_price |= cost.without_price
                # A file that ends right after a result does not show how large it was.
                size = max(sizes.get(call.id, 0.0), event.sizes.get(call.id, 0.0))
                event.sizes[call.id] = size
                event.tools = sorted({*event.tools, call.tool})
    reruns_and_streaks = ids["rerun"] | ids["error_streak"]
    for together, marked in (
        (found.reruns_and_streaks, reruns_and_streaks),
        (found.all_repeats, reruns_and_streaks | ids["repeat_read"]),
    ):
        for cost in cost_of_repeats(bills, marked).values():
            together.dollars += cost.dollars
            together.without_price |= cost.without_price
