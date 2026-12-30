"""Trials in a folder, with an agent that needs no process. For the tests of the runner."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trials import make_task, tool, tool_text, write_files

from tollproof.agents import Job, Outcome
from tollproof.trial.records import PLAIN
from tollproof.trial.runner import go_on, make_plan
from tollproof.trial.store import create
from tollproof.trial.task import read_task
from tollproof.trial.tool import read_tool
from tollproof.trial.workspace import Folders, Workplace


class Clock:
    """Time only passes when a test says so."""

    now = datetime(2026, 12, 30, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class StandIn:
    """Plays the agent inside this process. `says` decides how each run ends."""

    name, version = "fake", "0.1.0"

    def __init__(self, clock: Clock, says: Callable[[Job], Outcome]) -> None:
        self.clock, self.says = clock, says
        self.jobs: list[Job] = []
        self.last_answer: datetime | None = None

    def run(self, job: Job) -> Outcome:
        self.jobs.append(job)
        said = self.says(job)
        self.last_answer = self.clock() if said.at_least else None
        return said


def solved(job: Job, **more: Any) -> Outcome:
    on = None if job.start.side == PLAIN else True
    numbers = {"cost": 0.05, "at_least": 0.049, "tool_on": on, "tool_used": on}
    return Outcome(**{"ended": "finished", "seconds": 1.0} | numbers | more)


def failed(ended: str = "rate_limit", **more: Any) -> Outcome:
    return Outcome(ended=ended, seconds=0.5, **more)


class NoFolders(Workplace):
    """For tests that are not about the work of the agent. New folders take most of the time."""

    def __enter__(self) -> "NoFolders":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def clear(self) -> None:
        pass

    def new(self) -> Folders:
        return Folders(self.folder)


FAKE: dict[str, Any] = {
    "mode": "fake",
    "agent": "fake",
    "agent_version": "0.1.0",
    "model": "claude-haiku-5-5",
    "effort": None,
    "cache_minutes": 5,
    "limit_dollars": 0.5,
    "limit_minutes": 10,
    "limit_turns": 50,
    "budget_dollars": 100,
    "tasks_from": "own",
}


class Setup:
    """A folder with tasks, and trials in it."""

    def __init__(self, folder: Path, tasks: int = 3, tools: int = 1) -> None:
        self.folder = folder
        self.tasks = [read_task(make_task(folder / "tasks", f"task-{n}")) for n in range(tasks)]
        names = ("saver", "other", "third")[:tools]
        write_files(folder, {f"{name}.toml": tool_text(tool(name)) for name in names})
        self.tools = [read_tool(folder / f"{name}.toml") for name in names]

    def plan(self, pairs: int = 3, seed: int = 7, **changes: Any) -> Path:
        plan = make_plan(self.tasks, self.tools, pairs, seed, **FAKE | changes)
        copies = {f"tools/{n}.toml": each.content for n, each in enumerate(self.tools, 1)}
        return create(self.folder / ".tollproof" / "trials", plan, copies)

    def go_on(self, trial: Path, agent: Any, **more: Any) -> str:
        return go_on(trial, self.folder / "tasks", agent, lambda trial: None, **more)
