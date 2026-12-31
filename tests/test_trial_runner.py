"""The order of the runs, repeats, warm-ups and the budget cap, with an agent without a process."""

import random
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from trial_setup import FAKE, Clock, NoFolders, Setup, StandIn, failed, solved
from trials import tool, write_files

from tollproof.agents import Job, Outcome
from tollproof.trial import runner
from tollproof.trial.records import (
    PLAIN,
    RESULTS,
    RUN,
    RUN_AGAIN,
    WARM_UP,
    Refused,
    Tool,
    parse,
    to_json,
)
from tollproof.trial.runner import FAILURES, FINISHED, NO_MONEY, go_on, make_plan
from tollproof.trial.store import MOST_TRIES, Trial, exact, load
from tollproof.trial.task import Task, read_task
from tollproof.trial.tool import ToolFile
from tollproof.trial.workspace import Workplace, copy_files


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Everything around the agent that takes time is switched off, and tested elsewhere."""
    made = Clock()
    monkeypatch.setattr(runner, "_now", made)
    monkeypatch.setattr(runner, "grade", lambda task, left, folders: len(task.expected))
    monkeypatch.setattr(runner, "start_history", lambda folders: None)
    monkeypatch.setattr(runner, "check_pytest", lambda folders: None)
    monkeypatch.setattr(runner, "Workplace", NoFolders)
    monkeypatch.setattr(runner, "copy_files", lambda files, to: None)
    return made


@pytest.fixture
def real_folders(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    """For the few tests that look into them."""
    monkeypatch.setattr(runner, "Workplace", Workplace)
    monkeypatch.setattr(runner, "copy_files", copy_files)


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def order(trial: Trial) -> list[tuple[str, int | None, str]]:
    return [(run.start.kind, run.start.pair, run.start.side) for run in trial.runs]


# --- The plan


def a_task(name: str) -> Task:
    return Task(name, Path(), "", ["test_a.py::test_b"], frozenset(), "0" * 64)


def planned(tasks: int, pairs: int, seed: int, tools: int = 1) -> Any:
    made = [a_task(f"task-{number}") for number in range(tasks)]
    files = [ToolFile(parse(Tool, tool(f"tool-{n}")), [], b"") for n in range(tools)]
    return make_plan(made, files, pairs, seed, **FAKE)


def test_only_the_seed_decides_the_order() -> None:
    one, two = planned(4, 6, seed=1), planned(4, 6, seed=1)
    assert (one.pairs, one.tasks) == (two.pairs, two.tasks) and one.trial != two.trial
    assert planned(4, 6, seed=2).pairs != one.pairs
    # The same on every system and in every version of Python.
    # random.Random(1).random() gives 0.13, 0.85, 0.76 and 0.26 for the tasks 0 to 3, then 0.50,
    # 0.45, 0.65 and 0.79 for the second round, and then two numbers for the sides of each pair.
    found = [(pair.task[-1], pair.order[0]) for pair in one.pairs]
    assert [task for task, _ in found] == ["0", "3", "2", "1", "1", "0"]
    assert [side for _, side in found] == ["tool-0"] * 3 + ["plain"] * 2 + ["tool-0"]
    assert to_json(one)  # it follows the format


@pytest.mark.parametrize(("tasks", "pairs"), [(1, 1), (3, 10), (10, 10), (10, 25), (25, 10)])
def test_every_task_gets_the_same_number_of_pairs(tasks: int, pairs: int) -> None:
    for seed in range(20):
        plan = planned(tasks, pairs, seed)
        counts = Counter(pair.task for pair in plan.pairs)
        assert sum(counts.values()) == pairs and set(counts) == set(plan.tasks)
        assert len(counts) == min(tasks, pairs)
        assert max(counts.values()) - min(counts.values()) <= 1
        # The tasks are mixed: none comes again before all others had their turn.
        first_round = [pair.task for pair in plan.pairs[:tasks]]
        assert len(set(first_round)) == len(first_round)


def test_chance_is_fair() -> None:
    first, chosen, starts = Counter(), Counter(), Counter()
    for seed in range(1_000):
        plan = planned(8, 4, seed, tools=2)
        first.update(pair.order[0] for pair in plan.pairs)
        chosen.update(list(plan.tasks))
        starts[plan.pairs[0].task] += 1
    for counts, share in ((first, 1 / 3), (chosen, 1 / 8), (starts, 1 / 8)):
        assert len(counts) == round(1 / share)
        assert all(abs(count / counts.total() - share) < 0.03 for count in counts.values())


# --- The runs


def test_a_trial_from_start_to_end(setup: Setup, clock: Clock, real_folders: None) -> None:
    folder = setup.plan(pairs=3)
    agent = StandIn(clock, solved)
    assert setup.go_on(folder, agent) == FINISHED
    trial = load(folder)
    runs = [(RUN, number, side) for number, pair in trial.pairs for side in pair.order]
    first, second = trial.plan.pairs[0].order
    assert order(trial) == [(WARM_UP, None, first), runs[0], (WARM_UP, None, second), *runs[1:]]
    assert trial.next is None and not trial.repeats and trial.most == Fraction("0.4")
    assert all(run.solved for run in trial.done.values())

    assert [job.start for job in agent.jobs] == [run.start for run in trial.runs]
    assert len({job.folders.top for job in agent.jobs}) == 8
    assert not any(job.folders.top.exists() for job in agent.jobs)
    for job in agent.jobs:
        assert (job.tool is None) == (job.start.side == PLAIN)
        if job.start.kind == RUN:
            assert job.task == trial.plan.pairs[job.start.pair - 1].task
            assert job.prompt.startswith("`total([])` crashes.")
        else:
            assert "total" not in job.prompt


def test_the_prompt_says_which_files_do_not_count(setup: Setup, clock: Clock) -> None:
    files = {"start/tests/data/one.txt": "", "start/tests/data/two.txt": "", "start/Setup.cfg": ""}
    text = (setup.tasks[0].folder / "task.toml").read_text()
    files |= {"task.toml": text.replace("controlled = []", 'controlled = ["tests/data", "gone"]')}
    files |= {"start/tests/shared.py": "", "grader/tests/shared.py": ""}
    prompt = runner.prompt_for(read_task(write_files(setup.tasks[0].folder, files)))
    assert "hidden tests" in prompt and "conftest.py" in prompt
    assert "- tests/data\n- tests/shared.py\n- tests/test_basket.py\n" in prompt
    # The agent must not learn what the hidden tests are called.
    assert "test_empty" not in prompt and "gone" not in prompt


def test_the_work_folder_holds_the_start_of_the_task(
    setup: Setup, clock: Clock, real_folders: None
) -> None:
    def look(job: Job) -> Outcome:
        found = {
            path.relative_to(job.folders.work).as_posix()
            for path in job.folders.work.rglob("*")
            if path.is_file()
        }
        assert found == {"README.md", "basket.py", "tests/test_basket.py"}
        return solved(job)

    assert setup.go_on(setup.plan(), StandIn(clock, look)) == FINISHED


def test_the_work_of_the_agent_is_graded(
    setup: Setup, clock: Clock, real_folders: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In other folders than the ones it worked in, and also after a limit or a crash."""
    seen: list[Path] = []

    def work(job: Job) -> Outcome:
        (job.folders.work / "notes.txt").write_text(str(job.start.run))
        ends = iter(RESULTS)
        ended = {run: next(ends, "finished") for run in range(1, 9)}[job.start.run]
        return solved(job, ended=ended)

    def grade(task: Task, left: Path, folders: Any) -> int:
        assert (left / "notes.txt").exists() and folders.work != left
        assert not list(folders.work.iterdir())
        seen.append(left)
        return 2

    monkeypatch.setattr(runner, "grade", grade)
    folder = setup.plan()
    setup.go_on(folder, StandIn(clock, work))
    trial = load(folder)
    assert len(seen) == 6
    for run in trial.runs:
        wanted = (3, 2) if run.start.kind == RUN else (None, None)
        assert (run.end.tests_expected, run.end.tests_passed) == wanted and not run.solved


# --- Technical failures


@pytest.mark.parametrize("ended", RUN_AGAIN[:3])
def test_a_technical_failure_runs_again_right_away(ended: str, setup: Setup, clock: Clock) -> None:
    folder = setup.plan()

    def says(job: Job) -> Outcome:
        first_try = (job.start.kind, job.start.pair, job.attempt) == (RUN, 2, 1)
        return failed(ended, at_least=0.01) if first_try else solved(job)

    agent = StandIn(clock, says)
    assert setup.go_on(folder, agent) == FINISHED
    trial = load(folder)
    side = trial.plan.pairs[1].order
    after = [each for each in order(trial) if each[1] == 2]
    assert after == [(RUN, 2, side[0])] * 2 + [(RUN, 2, side[1])] * 2
    assert len(trial.repeats) == 2 and all(run.solved for run in trial.done.values())
    assert trial.least == 2 * exact(0.01) + 8 * exact(0.05)
    assert trial.most == 2 * exact(0.5) + 8 * exact(0.05)


def test_two_failures_in_a_row_stop_the_trial(setup: Setup, clock: Clock) -> None:
    folder = setup.plan()
    broken = [True]
    agent = StandIn(
        clock, lambda job: failed() if broken[0] and job.start.pair == 2 else solved(job)
    )
    assert setup.go_on(folder, agent) == FAILURES
    first, second = load(folder).plan.pairs[1].order
    assert order(load(folder))[-2:] == [(RUN, 2, first)] * 2
    # The third try comes when the user goes on. After that the last one counts as not solved.
    assert setup.go_on(folder, agent) == FAILURES
    assert order(load(folder))[-2:] == [(RUN, 2, first), (RUN, 2, second)]
    broken[0] = False
    assert setup.go_on(folder, agent) == FINISHED
    trial = load(folder)
    assert not trial.done[2, first].has_result and trial.done[2, second].solved
    assert [run.start.side for run in trial.repeats] == [first, first, second]


def test_the_last_run_can_fail_too(setup: Setup, clock: Clock) -> None:
    """There is nothing left to do, so nobody has to look for the cause first."""
    folder = setup.plan(pairs=1)
    second = load(folder).plan.pairs[0].order[1]

    def says(job: Job) -> Outcome:
        return failed() if (job.start.kind, job.start.side) == (RUN, second) else solved(job)

    assert setup.go_on(folder, StandIn(clock, says)) == FAILURES
    assert setup.go_on(folder, StandIn(clock, says)) == FINISHED
    assert setup.go_on(folder, StandIn(clock, says)) == FINISHED  # and nothing more runs
    assert len(load(folder).done) == 2 and len(load(folder).runs) == 6


# --- Warm-ups


def warm_ups(trial: Trial) -> list[int]:
    return [run.start.run for run in trial.runs if run.start.kind == WARM_UP]


@pytest.mark.parametrize(("minutes", "wanted"), [(4.9, [1, 3]), (5, [1, 3, 6])])
def test_a_side_is_warmed_up_again_after_a_break(
    minutes: float, wanted: list[int], setup: Setup, clock: Clock
) -> None:
    def says(job: Job) -> Outcome:
        if job.start.run == 5:  # the first side of pair 2 takes this long
            clock.now += timedelta(minutes=minutes)
        return solved(job)

    folder = setup.plan(pairs=3)
    assert setup.go_on(folder, StandIn(clock, says)) == FINISHED
    trial = load(folder)
    assert warm_ups(trial) == wanted and len(trial.runs) == 6 + len(wanted)
    if minutes == 5:  # then the cache of the other side is gone
        assert trial.runs[5].start.side == trial.plan.pairs[1].order[1]


@pytest.mark.parametrize(("minutes", "count"), [(0, 2), (4, 2), (6, 4)])
def test_warm_ups_after_a_stop(minutes: int, count: int, setup: Setup, clock: Clock) -> None:
    folder = setup.plan(pairs=2)
    stop = iter([False] * 3 + [True] * 2)

    def says(job: Job) -> Outcome:
        return failed() if next(stop, False) else solved(job)

    assert setup.go_on(folder, StandIn(clock, says)) == FAILURES
    assert warm_ups(load(folder)) == [1, 3]
    clock.now += timedelta(minutes=minutes)
    assert setup.go_on(folder, StandIn(clock, says)) == FINISHED
    assert len(warm_ups(load(folder))) == count


def test_a_warm_up_that_fails(setup: Setup, clock: Clock) -> None:
    folder = setup.plan(pairs=1)
    agent = StandIn(clock, lambda job: failed() if job.start.kind == WARM_UP else solved(job))
    assert setup.go_on(folder, agent) == FAILURES  # after two of them
    assert len(load(folder).runs) == 2
    # One more try, and then it goes on without. The same for the other side.
    assert setup.go_on(folder, agent) == FAILURES
    assert setup.go_on(folder, agent) == FINISHED
    kinds = [kind for kind, _, _ in order(load(folder))]
    assert kinds == [WARM_UP] * MOST_TRIES + [RUN] + [WARM_UP] * MOST_TRIES + [RUN]


def test_a_stop_right_after_a_warm_up(setup: Setup, clock: Clock) -> None:
    """Going on right after it needs no other one. The next day does."""

    def stops(trial: Trial) -> None:
        if len(trial.runs) == 1 and not trial.is_running:
            raise KeyboardInterrupt

    for minutes, wanted in ((4, [1, 3]), (6, [1, 2, 4])):
        folder = setup.plan(pairs=1, seed=minutes)
        with pytest.raises(KeyboardInterrupt):
            go_on(folder, setup.folder / "tasks", StandIn(clock, solved), stops)
        clock.now += timedelta(minutes=minutes)
        assert setup.go_on(folder, StandIn(clock, solved)) == FINISHED
        assert warm_ups(load(folder)) == wanted


def test_warm_ups_are_tried_again_after_the_model_answered(setup: Setup, clock: Clock) -> None:
    """Three that failed at the start say nothing about the time after the next break."""

    def a_break(trial: Trial) -> None:
        if not trial.is_running:
            clock.now += timedelta(minutes=5)

    folder = setup.plan(pairs=2)
    agent = StandIn(clock, lambda job: failed() if job.start.kind == WARM_UP else solved(job))
    while go_on(folder, setup.folder / "tasks", agent, a_break) == FAILURES:
        pass
    kinds = [kind for kind, _, _ in order(load(folder))]
    assert kinds == ([WARM_UP] * MOST_TRIES + [RUN]) * 4


def test_an_agent_that_hangs_after_its_last_answer(setup: Setup, clock: Clock) -> None:
    """Its warm-up ends when the cache is already cold again. That must not go on forever."""
    folder = setup.plan(pairs=2)

    class Hangs(StandIn):
        def run(self, job: Job) -> Outcome:
            said = super().run(job)
            clock.now += timedelta(minutes=10)
            return replace(said, ended="time_limit", cost=None)

    assert setup.go_on(folder, Hangs(clock, solved)) == FINISHED
    assert [kind for kind, _, _ in order(load(folder))] == [WARM_UP, RUN] * 4


# --- Money


def test_no_run_starts_that_does_not_fit(setup: Setup, clock: Clock) -> None:
    # 8 runs: everything fits if they cost $0.05 each, until $0.35 is spent and $0.50 set aside.
    for budget, reason, runs in ((0.85, FINISHED, 8), (0.8499, NO_MONEY, 7), (0.4999, NO_MONEY, 0)):
        folder = setup.plan(budget_dollars=budget)
        agent = StandIn(clock, solved)
        assert setup.go_on(folder, agent) == reason
        assert len(agent.jobs) == runs
        if reason == NO_MONEY:
            assert setup.go_on(folder, agent) == NO_MONEY and len(agent.jobs) == runs
            assert setup.go_on(folder, agent, budget=0.85) == FINISHED
            assert len(load(folder).runs) == 8 and load(folder).budget == 0.85


def test_the_cap_can_only_go_up(setup: Setup, clock: Clock) -> None:
    folder = setup.plan(budget_dollars=1)
    for wrong in (1, 0.5):
        with pytest.raises(Refused, match=r"The cap is already \$1.00"):
            setup.go_on(folder, StandIn(clock, solved), budget=wrong)
    assert not load(folder).runs


@pytest.mark.parametrize("part", range(4))
def test_the_cap_holds_whatever_happens(
    part: int, tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Random trials with every way to end, also with costs over the limit and lost runs."""
    setup = Setup(tmp_path, tasks=2, tools=2)
    known = {task.name: task for task in setup.tasks}
    monkeypatch.setattr(runner, "_same_task", lambda tasks, plan, name: known[name])
    monkeypatch.setattr(runner, "prompt_for", lambda task: task.prompt)
    rng = random.Random(part)
    stops: Counter[str] = Counter()

    class Killed(BaseException):
        pass

    def says(job: Job) -> Outcome:
        trial = load(folder)  # with this run in it, as a lost one
        assert trial.most <= exact(trial.budget)
        clock.now += timedelta(minutes=rng.choice([0, 0, 0, 6]))
        limit = job.plan.limit_dollars
        cost = round(rng.uniform(0.001, limit), 6)
        match rng.randrange(8):
            case 0:
                raise Killed
            case 1 | 2:
                return failed(rng.choice(RUN_AGAIN[:3]), at_least=round(rng.random() * cost, 6))
            case 3:  # one reply too many
                return solved(job, ended="spending_limit", cost=round(limit + 0.02, 6))
            case 4:
                return solved(job, ended="time_limit", cost=None, at_least=cost)
        return solved(job, cost=cost)

    for _ in range(20):
        limit = rng.choice([0.1, 0.3, 0.07])
        fits = rng.randint(3, 45)
        budget = float(fits * exact(limit))
        folder = setup.plan(4, rng.randrange(1000), limit_dollars=limit, budget_dollars=budget)
        agent = StandIn(clock, says)
        for _ in range(40):
            try:
                reason = setup.go_on(folder, agent)
            except Killed:
                stops["killed"] += 1
                continue
            stops[reason] += 1
            if reason != FAILURES:
                break
        trial = load(folder)
        # It can only be over the cap by what one reply was over its limit.
        assert trial.most <= exact(budget) + exact(0.02)
        assert reason == FINISHED or not trial.another_run_fits
        assert len(agent.jobs) == len(trial.runs)  # every run that started is in the files
    assert min(stops[each] for each in ("killed", FAILURES, FINISHED, NO_MONEY)) >= 3, stops


# --- What has to stay the same


def test_a_trial_only_goes_on_with_the_same_files(setup: Setup, clock: Clock) -> None:
    agent = StandIn(clock, solved)
    name = setup.tasks[0].name
    folder = setup.plan()
    write_files(setup.tasks[0].folder, {"solution/basket.py": "x = 1\n"})
    with pytest.raises(Refused, match=f"Task {name} is not the same as when the trial was planned"):
        setup.go_on(folder, agent)
    folder = Setup(setup.folder / "more").plan()
    write_files(folder, {"tools/1.toml": "name = 'other'\n"})
    with pytest.raises(Refused, match="The tool file of saver is not the same as"):
        go_on(folder, setup.folder / "more" / "tasks", agent, lambda trial: None)
    assert not agent.jobs


def test_a_task_that_changes_while_the_trial_runs(setup: Setup, clock: Clock) -> None:
    folder = setup.plan(pairs=3)
    last = {task.name: task for task in setup.tasks}[load(folder).plan.pairs[2].task]

    def says(job: Job) -> Outcome:
        write_files(last.folder, {"start/more.py": ""})
        return solved(job)

    with pytest.raises(Refused, match=f"Task {last.name} is not the same"):
        setup.go_on(folder, StandIn(clock, says))
    assert len(load(folder).done) == 4  # the first two pairs


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"tollproof": "0.0.9"}, "Tollproof 0.0.9"),
        ({"system": "somewhere else"}, "on another system"),
        ({"agent_version": "0.0.9"}, "with fake 0.0.9"),
    ],
)
def test_a_trial_only_goes_on_in_the_same_place(
    changed: dict[str, str], why: str, setup: Setup, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = setup.plan()
    agent = StandIn(clock, solved)
    if "tollproof" in changed:
        monkeypatch.setattr(runner, "version", lambda name: "0.0.9")
        folder = setup.plan()
        monkeypatch.undo()
    elif "system" in changed:
        monkeypatch.setattr(runner, "SYSTEM", "another")
    else:
        folder = setup.plan(agent_version="0.0.9")
    with pytest.raises(Refused, match=why):
        setup.go_on(folder, agent)
    assert not agent.jobs


# --- What an agent says about itself


def test_numbers_that_cannot_be_true_count_as_missing(setup: Setup, clock: Clock) -> None:
    """An agent, or a tool in between, must not be able to stop a trial with them."""
    good = {"input": 1, "output": 2, "cache_read": 3, "cache_write_5m": 4, "cache_write_1h": 5}
    wrong: list[dict[str, Any]] = [
        {"cost": 0},
        {"cost": -1.0},
        {"cost": float("nan")},
        {"cost": float("inf")},
        {"turns": -1},
        {"tokens": {"m": good | {"input": -1}}},
        {"tokens": {"m\x1b[31m": good}},
        {"largest_prompt": 1.5},
        {"calls": {"a private name": 1}},
        {"first_prompt": 0, "first_prompt_from_cache": 0},
        {"first_prompt": 5, "first_prompt_from_cache": 6},
        {"first_prompt": 5, "first_prompt_from_cache": None},
    ]
    said = iter(wrong)
    numbers = {"turns": 3, "tokens": {"m": good}, "first_prompt": 9, "first_prompt_from_cache": 8}
    folder = setup.plan(pairs=6)
    agent = StandIn(
        clock,
        lambda job: solved(job, **numbers | (next(said) if job.start.kind == RUN else {})),
    )
    assert setup.go_on(folder, agent) == FINISHED
    ends = [run.end for run in load(folder).runs if run.start.kind == RUN]
    for end, given in zip(ends, wrong, strict=True):
        nothing: dict[str, Any] = {name: None for name in given}
        nothing |= {"calls": {}} if "calls" in given else {}
        assert {name: getattr(end, name) for name in given} == nothing, given
        assert given.keys() & numbers.keys() or end.tokens == {"m": good}
