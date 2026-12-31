"""What `tollproof trial run`, `resume`, `show` and `check` do."""

import hashlib
import secrets
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

import typer

from tollproof.agents.fake import FakeAgent, read_rules
from tollproof.report import trial as say
from tollproof.trial.grading import IN_A_ROW, check_pytest, check_task
from tollproof.trial.records import OVER_ZERO, TRIAL_ID, Refused, refuse_if, to_json
from tollproof.trial.runner import FINISHED, go_on, make_plan
from tollproof.trial.store import Trial, create, exact, load, newest
from tollproof.trial.task import read_task, starter_tasks
from tollproof.trial.tool import read_tool
from tollproof.trial.workspace import Workplace

OURS = Path(".tollproof")  # in the folder where the user started Tollproof
OWN, STARTER = "own", "starter"
INTERRUPTED = "interrupted"
FAKE_FILE = "fake.toml"
NOT_YET = (
    "This version cannot run Claude Code yet. To see how a trial works, add `--agent fake`. "
    "That costs nothing, and all its numbers are made up"
)


def run(
    *,
    tools: Sequence[Path],
    tasks_from: str | None,
    pairs: int,
    claim: float | None,
    limit_dollars: float,
    limit_minutes: float,
    limit_turns: int,
    budget: float | None,
    seed: int | None,
    agent: str,
    fake: Path | None,
    yes: bool,
) -> bool:
    """Plan a trial, ask, and run it. False if there is something left to do."""
    refuse_if(agent != "fake", NOT_YET)
    for option, number in (("limit", limit_dollars), ("minutes", limit_minutes)):
        _over_zero(option, number)
    files = [read_tool(path, claim) for path in tools]
    if fake:
        read_rules(fake)  # to find mistakes before anything starts
    tasks_from = tasks_from or (OWN if _names(OURS / "tasks") else STARTER)
    folder = _tasks(tasks_from)
    names = _names(folder)
    refuse_if(not names, f"There are no tasks in {folder}")
    if budget is None:  # enough if every run reaches its limit, with one warm-up for each side
        budget = float(exact(limit_dollars) * (pairs + 1) * (len(files) + 1))
    refuse_if(
        exact(_over_zero("budget", budget)) < exact(limit_dollars),
        "The budget cap has to be at least the limit of one run",
    )
    try:
        plan = make_plan(
            [read_task(folder / name) for name in names],
            files,
            pairs,
            secrets.randbelow(2**32) if seed is None else seed,
            mode="fake",
            agent=agent,
            agent_version=version("tollproof"),
            model="claude-haiku-5-5",
            effort=None,
            cache_minutes=5,
            limit_dollars=limit_dollars,
            limit_minutes=limit_minutes,
            limit_turns=limit_turns,
            budget_dollars=budget,
            tasks_from=tasks_from,
        )
        to_json(plan)  # this checks it
    except Refused as problem:
        raise Refused(f"The plan {problem}") from None

    echo(say.before(plan))
    if not yes:
        typer.confirm("Continue?", abort=True)
    copies = {f"tools/{number}.toml": file.content for number, file in enumerate(files, 1)}
    copies[FAKE_FILE] = fake.read_bytes() if fake else b""
    return _go(create(OURS / "trials", plan, copies))


def resume(trial: str | None, budget: float | None) -> bool:
    if budget is not None:
        _over_zero("budget", budget)
    return _go(_find(trial), budget)


def show(trial: str | None, as_json: bool) -> None:
    found = load(_find(trial))
    echo(say.as_json(found, _names(starter_tasks())) if as_json else say.report(found))


def check(folders: Sequence[Path]) -> bool:
    """Are all of these good tasks?"""
    all_good = True
    for folder in map(Path.resolve, folders):
        name = hashlib.sha256(str(folder).encode()).hexdigest()[:8]
        try:
            task = read_task(folder)
            with Workplace(f"check-{name}") as place:
                check_pytest(place.new())
                check_task(task, place)
        except Refused as problem:
            all_good = False
            echo(f"{problem}.")
        else:
            echo(
                f"Task {task.name} is good. Its {len(task.expected)} expected tests pass with the "
                f"solution and not without it, {IN_A_ROW} times in a row."
            )
    return all_good


def _go(folder: Path, budget: float | None = None) -> bool:
    trial = load(folder)
    refuse_if(trial.plan.agent != "fake", NOT_YET)
    tasks = _tasks(trial.plan.tasks_from)
    agent = FakeAgent(tasks, *read_rules(folder / FAKE_FILE))
    echo(f"\nTrial {trial.plan.trial}")
    echo(f"{say.progress(trial)}\n" if trial.runs else "")
    echo(say.heading(trial.plan))
    try:
        why = go_on(folder, tasks, agent, _tell, budget)
    except KeyboardInterrupt:
        why = INTERRUPTED
        echo("")  # the line about the run that was on its way
    trial = load(folder)
    echo("\n" + (say.report(trial) if why == FINISHED else say.stopped(trial, why)))
    return why == FINISHED


def _tell(trial: Trial) -> None:
    if trial.is_running:
        echo(say.starting(trial), nl=False)
    else:
        echo(say.ended(trial))


def _find(trial: str | None) -> Path:
    """The folder of this trial, or of the newest one."""
    if trial is None:
        folder = newest(OURS / "trials")
        if folder is None:
            raise Refused("There is no trial in this folder yet")
        return folder
    try:
        TRIAL_ID(trial)  # so that it cannot be a path to somewhere else
    except Refused as problem:
        raise Refused(f"The name of a trial {problem}") from None
    folder = OURS / "trials" / trial
    refuse_if(not (folder / "plan.json").is_file(), f"There is no trial {trial} in this folder")
    return folder


def _tasks(tasks_from: str) -> Path:
    return starter_tasks() if tasks_from == STARTER else OURS / "tasks"


def _names(folder: Path) -> list[str]:
    found = folder.iterdir() if folder.is_dir() else ()
    return sorted(each.name for each in found if each.is_dir())


def _over_zero(option: str, number: float) -> float:
    try:
        return OVER_ZERO(number)
    except Refused as problem:
        raise Refused(f"--{option} {problem}") from None


def echo(text: str, nl: bool = True) -> None:
    """Not every output can hold every character, and names can come from other people."""
    typer.echo(text.encode("ascii", "backslashreplace").decode(), nl=nl)
