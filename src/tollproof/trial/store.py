"""A trial and its folder. One line is saved before each run and one after it.

So a run that cost money can never be missing, whenever Tollproof is stopped.
"""

import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import BinaryIO

from tollproof.trial.records import (
    LOST,
    PLAIN,
    RESULTS,
    RUN,
    TOKEN_COUNTS,
    Budget,
    End,
    Line,
    Plan,
    Refused,
    Start,
    from_json,
    line_of_text,
    parse,
    parse_line,
    refuse_if,
    table_of,
    to_json,
)

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

MOST_TRIES = 3  # runs for the same side of the same pair
PATIENCE = 3  # seconds to wait for another Tollproof that may just have ended


def exact(dollars: float) -> Fraction:
    """Dollars exactly as they are written, so that 0.10 + 0.20 is 0.30."""
    return Fraction(str(dollars))


@dataclass(slots=True)
class Run:
    start: Start
    end: End  # says `lost` until there is an end line
    limit: float

    @property
    def has_result(self) -> bool:
        return self.end.ended in RESULTS

    @property
    def solved(self) -> bool:
        return self.end.tests_expected is not None and self.end.tests_passed == (
            self.end.tests_expected
        )

    @property
    def least(self) -> float:
        return self.end.at_least if self.end.cost is None else self.end.cost

    @property
    def most(self) -> float:
        return max(self.limit, self.end.at_least) if self.end.cost is None else self.end.cost


class Trial:
    """The plan and everything that happened so far. `add` refuses what does not follow the plan."""

    def __init__(self, plan: Plan, provider: dict[str, dict] | None = None) -> None:
        self.plan = plan
        self.provider = provider  # the tokens that the provider counted, for each side and model
        self.budget = plan.budget_dollars
        self.runs: list[Run] = []
        self.is_running = False
        self.done: dict[tuple[int, str], Run] = {}  # the run that counts, for each pair and side
        self.repeats: list[Run] = []  # every second and third try
        self._sides = [(number, side) for number, pair in self.pairs for side in pair.order]
        self._tries = 0

    @property
    def pairs(self) -> enumerate:
        return enumerate(self.plan.pairs, 1)

    @property
    def next(self) -> tuple[int, str] | None:
        """The pair and the side that has to run now, or None if all of them are done."""
        return self._sides[len(self.done)] if len(self.done) < len(self._sides) else None

    @property
    def attempt(self) -> int:
        """Which try of the next one this is, from 1 to 3."""
        return self._tries + 1

    @property
    def least(self) -> Fraction:
        return sum((exact(run.least) for run in self.runs), Fraction())

    @property
    def most(self) -> Fraction:
        return sum((exact(run.most) for run in self.runs), Fraction())

    @property
    def another_run_fits(self) -> bool:
        """Everything that was or can be spent, and the limit of one more run, against the cap."""
        return self.most + exact(self.plan.limit_dollars) <= exact(self.budget)

    def add(self, line: Line) -> None:
        match line:
            case Start():
                self._start(line)
            case End():
                self._end(line)
            case Budget():
                refuse_if(exact(line.dollars) <= exact(self.budget), "does not raise the budget")
                self.budget = line.dollars

    def _start(self, start: Start) -> None:
        refuse_if(self.is_running, "starts a run before the last one ended")
        refuse_if(start.run != len(self.runs) + 1, "has a wrong `run`")
        refuse_if(start.side not in self.plan.sides, "has a `side` that is not in the plan")
        refuse_if(
            start.kind == RUN and (start.pair, start.side) != self.next, "does not follow the plan"
        )
        self.runs.append(Run(start, lost(start.run), self.plan.limit_dollars))
        self.is_running = True

    def _end(self, end: End) -> None:
        refuse_if(not self.is_running or end.run != len(self.runs), "ends a run that did not start")
        run = self.runs[-1]
        graded = run.start.kind == RUN and end.ended in RESULTS
        refuse_if(graded != (end.tests_expected is not None), "has a wrong `tests_expected`")
        refuse_if(
            run.start.side == PLAIN and (end.tool_on, end.tool_used) != (None, None),
            "has a tool on the side without one",
        )
        run.end = end
        self.is_running = False
        if run.start.kind == RUN:
            self._tries += 1
            if self._tries > 1:
                self.repeats.append(run)
            if run.has_result or self._tries == MOST_TRIES:
                self.done[run.start.pair, run.start.side] = run
                self._tries = 0


def lost(run: int) -> End:
    return End(run=run, ended=LOST)


# --- The folder


class Store:
    """The only one that writes to the folder of a trial. Get one from `opened`."""

    def __init__(self, trial: Trial, file: BinaryIO) -> None:
        self.trial = trial
        self._file = file

    def save(self, line: Line) -> None:
        """When this returns, the line is on the disk."""
        content = to_json(line).encode() + b"\n"
        self.trial.add(line)
        self._file.write(content)
        self._file.flush()
        os.fsync(self._file.fileno())


def create(trials: Path, plan: Plan, copies: dict[str, bytes]) -> Path:
    """A new folder for a trial, with copies of the files that it needs."""
    trials.mkdir(parents=True, exist_ok=True)
    (trials.parent / ".gitignore").write_text("*\n", encoding="utf-8")
    folder = trials / plan.trial
    folder.mkdir()
    for name, content in copies.items():
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_bytes(content)
    # The plan comes last and in one step. So a folder with a plan is always complete.
    draft = folder / "plan.draft"
    draft.write_text(to_json(plan) + "\n", encoding="utf-8")
    draft.replace(folder / "plan.json")
    return folder


def newest(trials: Path) -> Path | None:
    """The names start with the date and the time."""
    return max((path.parent for path in trials.glob("*/plan.json")), default=None)


def load(folder: Path) -> Trial:
    """Read a trial without changing it. A run without an end line counts as lost."""
    trial, _ = _read(folder, _runs(folder))
    if trial.is_running:
        trial.add(lost(len(trial.runs)))
    return trial


@contextmanager
def opened(folder: Path) -> Iterator[Store]:
    """Go on with a trial. Only one Tollproof at a time can do that."""
    with (folder / "lock").open("ab") as lock:
        _take(lock)
        content = _runs(folder)
        trial, torn = _read(folder, content)
        with (folder / "runs.jsonl").open("ab") as file:
            if torn:
                file.truncate(len(content) - torn)
            elif content and not content.endswith(b"\n"):
                file.write(b"\n")
            store = Store(trial, file)
            if trial.is_running:
                store.save(lost(len(trial.runs)))
            yield store


def _take(lock: BinaryIO) -> None:
    """The system gives the lock back when a process ends, however it ends. After a kill, Windows
    can need a moment for that.
    """
    deadline = time.monotonic() + PATIENCE
    while True:
        try:
            if sys.platform == "win32":
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            refuse_if(time.monotonic() > deadline, "This trial is already running")
            time.sleep(0.05)
        else:
            return


def _runs(folder: Path) -> bytes:
    path = folder / "runs.jsonl"
    return path.read_bytes() if path.exists() else b""


def _read(folder: Path, runs: bytes) -> tuple[Trial, int]:
    """The trial, and the length of a last line that was not saved completely."""
    plan = _read_file(folder / "plan.json", lambda data: parse(Plan, data))
    provider = None
    if (folder / "provider.json").exists():
        provider = _read_file(folder / "provider.json", table_of(line_of_text(60), TOKEN_COUNTS))
        refuse_if(set(provider) != set(plan.sides), "provider.json: does not have every side")
    trial = Trial(plan, provider)

    lines = runs.split(b"\n")
    torn = 0 if _is_json(lines[-1]) else len(lines.pop())
    for number, line in enumerate(lines, 1):
        try:
            trial.add(parse_line(from_json(_decoded(line))))
        except Refused as problem:
            raise Refused(f"runs.jsonl line {number}: {problem}") from None
    return trial, torn


def _read_file(path: Path, check: object) -> object:
    try:
        return check(from_json(_decoded(path.read_bytes())))
    except Refused as problem:
        raise Refused(f"{path.name}: {problem}") from None


def _is_json(content: bytes) -> bool:
    try:
        from_json(_decoded(content))
    except Refused:
        return False
    return True


def _decoded(content: bytes) -> str:
    try:
        return content.decode()
    except UnicodeDecodeError:
        raise Refused("is not UTF-8") from None
