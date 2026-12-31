"""Runs a trial: one agent at a time, in the order of the plan, and never over the budget cap.

docs/METHOD.md section 7 has the rules. What is fixed before the first run is in the plan.
"""

import hashlib
import random
import secrets
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any, TypeVar

from tollproof.agents import Agent, Job, Outcome
from tollproof.trial.grading import check_pytest, grade
from tollproof.trial.records import (
    FORMAT,
    PLAIN,
    RESULTS,
    RUN,
    WARM_UP,
    Budget,
    End,
    Pair,
    Plan,
    Refused,
    Start,
    refuse_if,
)
from tollproof.trial.store import MOST_TRIES, Run, Store, Trial, exact, lost, opened
from tollproof.trial.task import START, TEST_SETTINGS, Task, files_in, read_task
from tollproof.trial.tool import ToolFile, read_tool
from tollproof.trial.workspace import Workplace, copy_files, start_history

FINISHED = "finished"
NO_MONEY = "the next run does not fit under the cap"
FAILURES = "two technical failures in a row"
SYSTEM = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
WARM_UP_PROMPT = "Reply with the word OK and nothing else."

Each = TypeVar("Each")


def make_plan(
    tasks: Sequence[Task], tools: Sequence[ToolFile], pairs: int, seed: int, **fixed: Any
) -> Plan:
    """`fixed` holds the other fields. Chance picks the order, and it only depends on the seed."""
    rng = random.Random(seed)  # noqa: S311 - nobody has to guess it, and everybody can repeat it

    def shuffled(items: Sequence[Each]) -> list[Each]:
        return sorted(items, key=lambda _: rng.random())

    names = sorted(task.name for task in tasks)
    planned: list[str] = []
    while names and len(planned) < pairs:  # each task once, before any of them comes again
        planned += shuffled(names)[: pairs - len(planned)]
    sides = [PLAIN, *(each.tool.name for each in tools)]
    created = datetime.now(UTC)
    return Plan(
        format=FORMAT,
        trial=f"{created:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}",
        created=created,
        tollproof=version("tollproof"),
        system=SYSTEM,
        seed=seed,
        tasks={task.name: task.hash for task in tasks if task.name in planned},
        tools=[each.tool for each in tools],
        pairs=[Pair(task=name, order=shuffled(sides)) for name in planned],
        **fixed,
    )


def go_on(
    folder: Path,
    tasks: Path,
    agent: Agent,
    tell: Callable[[Trial], None],
    budget: float | None = None,
) -> str:
    """Do what is left of a trial, and say why it stopped. `tell` hears before and after each run.

    Whatever ends this function, also a kill: the files know every run that was started.
    """
    with opened(folder) as store:
        trial = store.trial
        tools = _check_that_nothing_changed(folder, tasks, trial.plan, agent)
        if budget is not None:
            if exact(budget) <= exact(trial.budget):
                raise Refused(f"The cap is already ${trial.budget:,.2f}, so give a higher one")
            store.save(Budget(at=_now(), dollars=budget))
        with Workplace(trial.plan.trial) as place:
            check_pytest(place.new())
            cache, failures = _Cache(trial), 0
            while trial.next:
                if failures == 2:
                    return FAILURES
                if not trial.another_run_fits:
                    return NO_MONEY
                _, side = trial.next
                kind = WARM_UP if cache.is_cold(side) else RUN
                run = _one_run(store, place, tasks, agent, tools.get(side), kind, tell)
                cache.note(run, agent.last_answer)
                failures = 0 if run.has_result else failures + 1
            return FINISHED


def _one_run(
    store: Store,
    place: Workplace,
    tasks: Path,
    agent: Agent,
    tool: ToolFile | None,
    kind: str,
    tell: Callable[[Trial], None],
) -> Run:
    trial = store.trial
    pair, side = trial.next
    task = _same_task(tasks, trial.plan, trial.plan.pairs[pair - 1].task)
    place.clear()
    folders = place.new()
    copy_files(files_in(task.folder / START), folders.work)
    start_history(folders)

    is_run = kind == RUN
    start = Start(
        run=len(trial.runs) + 1, kind=kind, pair=pair if is_run else None, side=side, at=_now()
    )
    store.save(start)
    tell(trial)
    outcome = agent.run(
        Job(
            plan=trial.plan,
            start=start,
            attempt=trial.attempt,
            task=task.name,
            prompt=prompt_for(task) if is_run else WARM_UP_PROMPT,
            tool=tool,
            folders=folders,
        )
    )
    end = {"run": start.run, "at": _now()} | _believable(outcome)
    if is_run and outcome.ended in RESULTS:
        end["tests_expected"] = len(task.expected)
        end["tests_passed"] = grade(task, folders.work, place.new())
    store.save(End(**end))
    tell(trial)
    place.clear()
    return trial.runs[-1]


class _Cache:
    """Is the start of a side's first prompt still in the provider's cache?"""

    def __init__(self, trial: Trial) -> None:
        self._lasts = timedelta(minutes=trial.plan.cache_minutes)
        self._answers: dict[str, datetime] = {}  # when the model last answered each side
        self._failed: Counter[str] = Counter()  # warm-ups since then
        self._warmed = ""
        for run in trial.runs:
            # The files do not say when an answer came. It was after the start, so this is careful.
            self.note(run, run.start.at if run.least else None)
        self._warmed = ""

    def note(self, run: Run, answer: datetime | None) -> None:
        side, is_warm_up = run.start.side, run.start.kind == WARM_UP
        if answer:
            self._answers[side] = answer
            self._failed[side] = 0
        elif is_warm_up:
            self._failed[side] += 1
        self._warmed = side if is_warm_up and answer else ""

    def is_cold(self, side: str) -> bool:
        """Not right after a warm-up, however long that took. And after three that failed, go on."""
        if side == self._warmed or self._failed[side] == MOST_TRIES:
            return False
        return side not in self._answers or _now() - self._answers[side] >= self._lasts


def prompt_for(task: Task) -> str:
    """The prompt of the task, and which files do not count. Never the name of a hidden test."""
    visible = set()
    for name in files_in(task.folder / START):
        for controlled in task.controlled:
            if f"{name.casefold()}/".startswith(f"{controlled}/"):
                parts = controlled.count("/") + 1
                visible.add("/".join(name.split("/")[:parts]))
    return "\n".join(
        [
            task.prompt.strip(),
            "",
            "After you are done, hidden tests check your work. They run without your changes to "
            "these files:",
            *(f"- {name}" for name in sorted(visible)),
            f"- in any folder: {', '.join(TEST_SETTINGS)}",
            "",
        ]
    )


def _believable(outcome: Outcome) -> dict[str, Any]:
    """What an agent said about its run. Numbers that cannot be true count as missing, so that no
    agent, and no tool in between, can stop a trial with them.
    """
    nothing = lost(1)
    checks = {each.name: each.metadata["check"] for each in fields(End)}
    said: dict[str, Any] = {}
    for each in fields(Outcome):
        try:
            said[each.name] = checks[each.name](getattr(outcome, each.name))
        except Refused:
            said[each.name] = getattr(nothing, each.name)
    whole, part = said["first_prompt"], said["first_prompt_from_cache"]
    if None in (whole, part) or part > whole:
        said["first_prompt"] = said["first_prompt_from_cache"] = None
    return said


# --- What has to stay the same


def _check_that_nothing_changed(
    folder: Path, tasks: Path, plan: Plan, agent: Agent
) -> dict[str, ToolFile]:
    """The tools of this trial, if everything is still like it was planned."""
    ours = version("tollproof")
    refuse_if(
        plan.tollproof != ours,
        f"This trial was started with Tollproof {plan.tollproof}, and this is {ours}",
    )
    refuse_if(plan.system != SYSTEM, "This trial was started on another system")
    refuse_if(
        plan.agent_version != agent.version,
        f"This trial was started with {plan.agent} {plan.agent_version}, "
        f"and this is {agent.version}",
    )
    for name in plan.tasks:
        _same_task(tasks, plan, name)
    tools = {}
    for number, planned in enumerate(plan.tools, 1):
        path = folder / "tools" / f"{number}.toml"
        content = path.read_bytes() if path.exists() else b""
        refuse_if(
            hashlib.sha256(content).hexdigest() != planned.hash,
            f"The tool file of {planned.name} is not the same as when the trial was planned",
        )
        tools[planned.name] = read_tool(path)
    return tools


def _same_task(tasks: Path, plan: Plan, name: str) -> Task:
    task = read_task(tasks / name)
    refuse_if(
        task.hash != plan.tasks[name],
        f"Task {name} is not the same as when the trial was planned",
    )
    return task


def _now() -> datetime:
    return datetime.now(UTC)
