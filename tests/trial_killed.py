"""Goes on with a trial and dies at one exact step. test_trial_kills.py starts it as a process.

A real kill cleans nothing up. So this ends the process on the spot, and not with an exception.
"""

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from trial_setup import Clock, StandIn, solved

from tollproof.agents import Job, Outcome
from tollproof.trial import runner, store
from tollproof.trial.runner import go_on
from tollproof.trial.workspace import Workplace

KILLED = 9


class Steps:
    """Counts the steps, and ends the process at one of them. 0 means never."""

    def __init__(self, dies_at: int) -> None:
        self.dies_at, self.count = dies_at, 0

    def __call__(self, before: Callable[[], None] = lambda: None) -> None:
        self.count += 1
        if self.count == self.dies_at:
            before()
            os._exit(KILLED)

    def ahead_of(self, do: Callable[..., Any]) -> Callable[..., Any]:
        """One step before it. The step after it is the one before whatever comes next."""

        def both(*args: Any, **more: Any) -> Any:
            self()
            return do(*args, **more)

        return both


def play(trial: Path, tasks: Path, dies_at: int) -> int:
    """Returns the number of steps, if it lived that long."""
    step = Steps(dies_at)
    bill = trial.parent / "bill"

    def note(job: Job, text: str) -> None:
        with bill.open("a") as file:
            file.write(f"{job.start.run} {text}\n")

    def says(job: Job) -> Outcome:
        step()
        note(job, "started")
        for _ in range(2):
            step()
            note(job, "paid 0.02")
        step()
        return solved(job, cost=0.04, at_least=0.04)

    def fsync(file: int, really: Callable[[int], None] = os.fsync) -> None:
        # The power can also go off in the middle of a line.
        step(before=lambda: os.ftruncate(file, os.fstat(file).st_size - 30))
        step()
        really(file)

    runner.start_history = step.ahead_of(lambda folders: None)
    runner.check_pytest = lambda folders: None
    runner.grade = step.ahead_of(lambda task, left, folders: len(task.expected))
    store.os = type("os", (), {"fsync": staticmethod(fsync)})
    Workplace.new, Workplace.clear = map(step.ahead_of, (Workplace.new, Workplace.clear))
    try:
        go_on(trial, tasks, StandIn(Clock(), says), lambda trial: None)
    finally:
        store.os = os
    return step.count


if __name__ == "__main__":
    print(play(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])))
