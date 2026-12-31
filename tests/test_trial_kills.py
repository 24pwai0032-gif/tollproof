"""Tollproof can be killed at any moment. No run may get lost, hidden or counted twice."""

import random
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest
import trial_killed
from trial_killed import KILLED, play
from trial_setup import Setup
from trials import make_task, tool, tool_text, write_files

from tollproof.trial import runner
from tollproof.trial.records import LOST, RUN
from tollproof.trial.store import MOST_TRIES, Trial, load, newest
from tollproof.trial.workspace import Workplace, find_root


@pytest.fixture
def unpatched(monkeypatch: pytest.MonkeyPatch) -> None:
    """`play` changes these. This puts them back after the test."""
    for where, name in (
        (runner, "start_history"),
        (runner, "check_pytest"),
        (runner, "grade"),
        (Workplace, "new"),
        (Workplace, "clear"),
    ):
        monkeypatch.setattr(where, name, getattr(where, name))


def killed_at(step: int, trial: Path, tasks: Path) -> int:
    command = [sys.executable, str(trial_killed.__file__), str(trial), str(tasks), str(step)]
    return subprocess.run(command, capture_output=True, timeout=60).returncode


def check_against_the_bill(trial: Trial, bill: Path) -> None:
    """The agent keeps a record of its own. Everything in it has to be in the trial too."""
    paid: dict[int, float] = defaultdict(float)
    for line in bill.read_text().splitlines():
        run, *cost = line.split()
        paid[int(run)] += float(cost[1]) if cost[0] == "paid" else 0
    runs = {run.start.run: run for run in trial.runs}
    assert list(runs) == list(range(1, len(runs) + 1))
    assert set(paid) <= set(runs)  # no run is hidden
    for number, run in runs.items():
        if run.end.ended == LOST:
            assert paid.get(number, 0) < run.most == trial.plan.limit_dollars
        else:
            assert 0 < paid[number] == pytest.approx(run.end.at_least) and run.least >= paid[number]
    # Every side of every pair counts exactly once, and every other real run is a repeat.
    assert trial.next is None and len(trial.done) == 2 * len(trial.plan.pairs)
    real = [run for run in trial.runs if run.start.kind == RUN]
    assert len(real) == len(trial.done) + len(trial.repeats)


PARTS = 3  # so that they can run at the same time
# Two warm-ups with 12 steps each, two real runs with 2 more for grading, and 2 at the start.
STEPS = 2 + 12 + 14 + 12 + 14
# A run is lost if the kill came after its first line was written, and before its second one was
# complete. That is at 6 steps of a warm-up, and at 8 of a real run.
LOST_AT = {*range(7, 13), *range(19, 27), *range(33, 39), *range(45, 53)}


def test_the_steps(tmp_path: Path, unpatched: None) -> None:
    setup = Setup(tmp_path, tasks=1)
    trial = setup.plan(pairs=1)
    assert play(trial, tmp_path / "tasks", dies_at=0) == STEPS
    check_against_the_bill(load(trial), trial.parent / "bill")
    assert len(load(trial).runs) == 4


@pytest.mark.parametrize("part", range(PARTS))
def test_killed_at_every_step(part: int, tmp_path: Path, unpatched: None) -> None:
    for step in range(1 + part, STEPS + 1, PARTS):
        setup = Setup(tmp_path / str(step), tasks=1)
        trial, tasks = setup.plan(pairs=1), setup.folder / "tasks"
        assert killed_at(step, trial, tasks) == KILLED
        before = load(trial)
        play(trial, tasks, dies_at=0)
        after = load(trial)
        check_against_the_bill(after, trial.parent / "bill")
        assert not (find_root() / f"tollproof-{trial.name}").exists()
        # What was saved before the kill is still the same, and in the same place.
        done = [run.end for run in before.runs if run.end.ended != LOST]
        assert [run.end for run in after.runs][: len(done)] == done
        lost = [run.start.run for run in after.runs if run.end.ended == LOST]
        assert len(lost) == (step in LOST_AT), step


@pytest.mark.parametrize("part", range(4))
def test_killed_again_and_again(part: int, tmp_path: Path, unpatched: None) -> None:
    rng = random.Random(part)
    setup = Setup(tmp_path, tasks=2)
    trial = setup.plan(pairs=2)
    kills = 0
    while killed_at(rng.randint(1, 30), trial, tmp_path / "tasks") == KILLED:
        kills += 1
    after = load(trial)
    check_against_the_bill(after, trial.parent / "bill")
    assert kills >= 3 and any(run.end.ended == LOST for run in after.runs)
    tries = [run.start.pair for run in after.runs if run.start.kind == RUN]
    assert max(tries.count(pair) for pair in tries) <= 2 * MOST_TRIES


# --- From outside


@pytest.mark.parametrize("part", range(2))
def test_the_command_is_killed_at_random_moments(part: int, tmp_path: Path, outside: Path) -> None:
    """With real processes, and an agent that has to stop when Tollproof is gone."""
    after, kills = kill_and_resume(tmp_path, random.Random(part), most_kills=3)
    check_against_the_bill(after, tmp_path / "bill")
    assert kills and not list(outside.iterdir())


def kill_and_resume(folder: Path, rng: random.Random, most_kills: int) -> tuple[Trial, int]:
    """Start a trial, kill it, go on, and so on, and then let it finish."""
    make_task(folder / ".tollproof" / "tasks")
    # The agent pauses 12 times, together for 3 seconds. So no computer is done before a first kill.
    rules = 'bill = "bill"\n[[rule]]\npause = 0.25\n'
    write_files(folder, {"saver.toml": tool_text(tool()), "fake.toml": rules})
    options = "--tool saver.toml --agent fake --fake fake.toml --pairs 1 --budget 100 --yes".split()
    trials, kills = folder / ".tollproof" / "trials", 0
    while True:
        command = ["resume"] if newest(trials) else ["run", *options]
        with (folder / "said.txt").open("w") as said:
            process = subprocess.Popen(
                [sys.executable, "-m", "tollproof", "trial", *command],
                cwd=folder,
                stdout=subprocess.DEVNULL,
                stderr=said,
            )
        try:
            code = process.wait(rng.uniform(0.5, 3) if kills < most_kills else 60)
            assert code == 0, (folder / "said.txt").read_text()
            return load(newest(trials)), kills
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            kills += 1
