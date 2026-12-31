"""`tollproof trial`: the question before it, its exit codes, and what it says when it stops."""

import errno
import json
import os
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import Run
from trial_setup import NoFolders, failed, solved
from trials import claim, make_task, tool, tool_text, write_files
from typer.testing import CliRunner, Result

from tollproof.agents import Job, Outcome
from tollproof.agents.fake import FakeAgent
from tollproof.cli import app
from tollproof.trial import commands, runner
from tollproof.trial.records import LOST, refuse_if
from tollproof.trial.store import load
from tollproof.trial.task import Task
from tollproof.trial.workspace import Workplace

FAKE = ("--tool", "saver.toml", "--agent", "fake")
Play = Callable[[Callable[[Job], Outcome]], None]


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: Path) -> Path:
    """The folder in which the user starts Tollproof, with a tool and two tasks."""
    monkeypatch.chdir(tmp_path)
    for name in ("first", "second"):
        make_task(tmp_path / ".tollproof" / "tasks", name)
    said = claim(60) | {"says": "60% lower cost", "source": "https://example.com"}
    text = tool_text(tool(claim=said), [["npm", "install", "saver"]])
    return write_files(tmp_path, {"saver.toml": text})


@pytest.fixture
def play(project: Path, monkeypatch: pytest.MonkeyPatch) -> Play:
    """Only the commands are real: no folders, no processes and no tests. This plays the agent."""
    for where in (commands, runner):
        monkeypatch.setattr(where, "Workplace", NoFolders)
        monkeypatch.setattr(where, "check_pytest", lambda *_: None)
    for name in ("start_history", "copy_files"):
        monkeypatch.setattr(runner, name, lambda *_: None)
    monkeypatch.setattr(runner, "grade", lambda task, *_: len(task.expected))

    def play(says: Callable[[Job], Outcome]) -> None:
        def run(self: FakeAgent, job: Job) -> Outcome:
            said = says(job)
            self.last_answer = job.start.at if said.at_least else None
            return said

        monkeypatch.setattr(FakeAgent, "run", run)

    play(solved)
    return play


def trial(*options: str, answer: str = "") -> Result:
    return CliRunner().invoke(app, ["trial", *options], input=answer)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def trials(project: Path) -> list[Path]:
    return sorted((project / ".tollproof").glob("trials/*"))


# --- A whole trial


def test_from_the_question_to_the_result(project: Path) -> None:
    """With real processes, real folders and real tests."""
    done = trial("run", *FAKE, "--pairs", "2", "--seed", "7", answer="y\n")
    assert (done.exit_code, done.stderr) == (0, "")
    question, _, rest = done.stdout.partition("Continue? [y/N]: ")
    assert question.startswith("MADE UP.") and "Budget cap: $3.00" in question
    assert "This will run the fake agent 4 times, plus tiny warm-up runs." in flat(question)
    starts = re.findall(r"^(warm-up|pair \d of 2) +(plain|saver) +(done|solved) ", rest, re.M)
    (folder,) = trials(project)
    order = [(pair, side) for pair, sides in load(folder).pairs for side in sides.order]
    assert [each for each in starts if each[0] != "warm-up"] == [
        (f"pair {pair} of 2", side, "solved") for pair, side in order
    ]
    assert len(starts) == 6
    assert "NO VERDICT (made up)." in rest and "Tasks solved    2 of 2 with it, 2 of 2" in rest

    shown = trial("show")
    assert shown.exit_code == 0 and rest.endswith(shown.stdout)
    assert trial("show", folder.name).stdout == shown.stdout
    shared = json.loads(trial("show", "--json").stdout)
    assert (shared["seed"], shared["tasks_from"], shared["label"]) == (7, "own", "made up")
    assert shared["tasks"] == ["task 1", "task 2"] and len(shared["runs"]) == 6

    # There is nothing left to do, so this only prints the result again.
    before = (folder / "runs.jsonl").read_bytes()
    again = trial("resume")
    assert again.exit_code == 0 and again.stdout.endswith(shown.stdout)
    assert (folder / "runs.jsonl").read_bytes() == before


def test_what_is_saved(project: Path, play: Play) -> None:
    """Everything that another day needs to go on, and git ignores all of it."""
    rules = 'bill = "bill.txt"\n[[rule]]\nsolves = false\n'
    write_files(project, {"mine.toml": rules})
    options = ("--pairs", "3", "--limit", "0.2", "--minutes", "3", "--turns", "9", "--claim", "25")
    assert trial("run", *FAKE, *options, "--fake", "mine.toml", "--yes").exit_code == 0
    (folder,) = trials(project)
    plan = load(folder).plan
    assert (plan.limit_dollars, plan.limit_minutes, plan.limit_turns) == (0.2, 3, 9)
    assert (plan.mode, plan.agent, plan.tasks_from, plan.budget_dollars) == (
        "fake", "fake", "own", 1.6,
    )  # fmt: skip
    assert (plan.tools[0].claim.percent, plan.tools[0].claim.says) == (25, None)
    assert (folder / "tools" / "1.toml").read_bytes() == (project / "saver.toml").read_bytes()
    assert (folder / "fake.toml").read_text() == rules
    assert (project / ".tollproof" / ".gitignore").read_text() == "*\n"


def test_the_agent_finds_the_file_for_its_bill(project: Path) -> None:
    """It works in another folder, so a path from here would mean something else there."""
    write_files(project, {"mine.toml": 'bill = "bill.txt"\n'})
    assert trial("run", *FAKE, "--pairs", "1", "--fake", "mine.toml", "--yes").exit_code == 0
    assert (project / "bill.txt").read_text().count("started") == 4


def test_several_tools(project: Path, play: Play) -> None:
    write_files(project, {"other.toml": tool_text(tool("other", version="2.0"))})
    done = trial("run", *FAKE, "--tool", "other.toml", "--pairs", "2", "--yes")
    assert done.exit_code == 0 and "the fake agent 6 times" in done.stdout
    assert "ALL TOOLS" in done.stdout and len(load(trials(project)[0]).done) == 6


def test_the_tasks_that_come_with_tollproof(
    project: Path, play: Play, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only if the user has none, or asks for them. Their names are not private."""
    ours = project / "package"
    monkeypatch.setattr(commands, "starter_tasks", lambda: ours)
    make_task(ours, "from-us")
    write_files(ours, {"README.md": "Not a task."})

    def start(*options: str) -> Counter:
        assert trial("run", *FAKE, "--pairs", "1", "--yes", *options).exit_code == 0
        return Counter(load(each).plan.tasks_from for each in trials(project))

    assert start("--tasks", "starter") == {"starter": 1}
    assert json.loads(trial("show", "--json").stdout)["tasks"] == ["from-us"]
    assert start() == {"starter": 1, "own": 1}
    (project / ".tollproof" / "tasks").rename(project / "elsewhere")
    assert start() == {"starter": 2, "own": 1}


# --- Before it starts


@pytest.mark.parametrize("answer", ["n\n", "\n", ""], ids=["no", "enter", "nobody there"])
def test_nothing_starts_without_a_yes(answer: str, project: Path, play: Play) -> None:
    asked = trial("run", *FAKE, answer=answer)
    assert asked.exit_code == 1 and "Continue? [y/N]" in asked.stdout
    assert trials(project) == [] and "Trial 20" not in asked.stdout


REFUSED = [
    (("run", "--tool", "saver.toml"), "This version cannot run Claude Code yet."),
    (("run", *FAKE, "--tool", "none.toml"), "none.toml: would not open."),
    (("run", *FAKE, "--tool", "saver.toml"), "The plan has two tools with the same name."),
    (("run", *FAKE, "--fake", "saver.toml"), "saver.toml: has a field that is not in the format."),
    (("run", *FAKE, "--claim", "0"), "`percent` has to be over 0 and up to 100."),
    (("run", *FAKE, "--budget", "0.4"), "The budget cap has to be at least the limit of one run."),
    (("run", *FAKE, "--limit", "nan"), "--limit has to be a number over 0."),
    (("run", *FAKE, "--minutes", "inf"), "--minutes has to be a number over 0."),
    (("run", *FAKE, "--budget", "nan"), "--budget has to be a number over 0."),
    (("run", *FAKE, "--tasks", "starter"), "There are no tasks in "),
    (("resume",), "There is no trial in this folder yet."),
    (("resume", "--budget", "inf"), "--budget has to be a number over 0."),
    (("show", "--json"), "There is no trial in this folder yet."),
    (("show", "../../secret"), "The name of a trial has to be an ID such as 20261230-153012-4f2a."),
    (("show", "20261230-120000-0a1b"), "There is no trial 20261230-120000-0a1b in this folder."),
]


@pytest.mark.parametrize(("options", "says"), REFUSED, ids=[" ".join(each) for each, _ in REFUSED])
def test_what_it_refuses(
    options: tuple[str, ...],
    says: str,
    project: Path,
    play: Play,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Before the question, and without a new file."""
    monkeypatch.setattr(commands, "starter_tasks", lambda: project / "none")
    refused = trial(*options)
    assert refused.exit_code == 1 and refused.stdout == ""
    assert says in flat(refused.stderr) and refused.stderr.endswith((".\n", "none.\n"))
    assert trials(project) == []


def test_letters_that_not_every_output_can_hold(project: Path, play: Play) -> None:
    """In the words of an author, and in the name of a file."""
    said = claim(None, None) | {"says": "90 % g\u00fcnstiger \u2713", "source": "a README"}
    write_files(project, {"saver.toml": tool_text(tool(claim=said))})
    done = trial("run", *FAKE, "--pairs", "1", "--yes")
    assert '"90 % g\\xfcnstiger \\u2713" is not about the total cost' in done.stdout
    refused = trial("run", *FAKE, "--tool", "gr\u00f6\u00dfer.toml")
    assert refused.stderr == "gr\\xf6\\xdfer.toml: would not open.\n"


# --- When it stops


def test_the_cap_stops_it_and_a_higher_one_lets_it_go_on(project: Path, play: Play) -> None:
    stopped = trial("run", *FAKE, "--pairs", "3", "--budget", "0.65", "--yes")
    assert stopped.exit_code == 1 and "VERDICT" not in stopped.stdout
    assert "does not fit under the cap of $0.65 any more" in flat(stopped.stdout)
    # Each run costs $0.05, warm-ups too. The fifth one could reach its limit of $0.50.
    assert "1 of 3 pairs done, $0.20 spent." in flat(stopped.stdout)
    assert len(load(trials(project)[0]).runs) == 4

    same = trial("resume")
    assert same.exit_code == 1 and "any more" in same.stdout
    lower = trial("resume", "--budget", "0.6")
    assert lower.exit_code == 1 and "The cap is already $0.65" in lower.stderr
    assert len(load(trials(project)[0]).runs) == 4
    done = trial("resume", "--budget", "5")
    assert done.exit_code == 0 and "VERDICT" in done.stdout
    assert "1 of 3 pairs done, $0.20 spent." in done.stdout
    assert json.loads(trial("show", "--json").stdout)["budget_dollars"] == 5


def test_two_failures_stop_it(project: Path, play: Play) -> None:
    play(lambda job: failed("rate_limit"))
    stopped = trial("run", *FAKE, "--yes")
    assert stopped.exit_code == 1
    assert "two technical failures in a row: rate limit." in flat(stopped.stdout)
    play(solved)
    assert trial("resume").exit_code == 0


def test_the_user_stops_it(project: Path, play: Play) -> None:
    def stop_in_the_third_run(job: Job) -> Outcome:
        if job.start.run == 3:
            raise KeyboardInterrupt
        return solved(job)

    play(stop_in_the_third_run)
    stopped = trial("run", *FAKE, "--pairs", "2", "--yes")
    assert stopped.exit_code == 1 and "Stopped. The run that was on its way is lost" in flat(
        stopped.stdout
    )
    # It still says what there is, and nothing runs again by itself.
    shown = trial("show")
    assert shown.exit_code == 0 and "Only 0 of 2 planned pairs are done." in shown.stdout
    play(solved)
    assert trial("resume").exit_code == 0
    runs = load(trials(project)[0]).runs
    assert [run.start.run for run in runs if run.end.ended == LOST] == [3] and len(runs) == 7


def test_a_bug_says_where_it_is_and_nothing_else(project: Path, play: Play) -> None:
    def crash(job: Job) -> Outcome:
        raise ValueError("MY-PRIVATE-TEXT")

    play(crash)
    crashed = trial("run", *FAKE, "--yes")
    assert crashed.exit_code == 3 and "MY-PRIVATE-TEXT" not in crashed.stdout + crashed.stderr
    where, what_now = crashed.stderr.splitlines()
    assert re.fullmatch(r"Tollproof stopped: ValueError in trial/\w+\.py line \d+\.", where)
    assert "What ran so far is saved." in what_now


def test_a_problem_of_the_computer_says_its_reason(project: Path, play: Play) -> None:
    """Such as a full disk. The error can also hold a path, so only its number is used."""

    def disk_is_full(job: Job) -> Outcome:
        raise OSError(errno.ENOSPC, "MY-PRIVATE-TEXT", "MY-PRIVATE-PATH")

    play(disk_is_full)
    stopped = trial("run", *FAKE, "--yes")
    assert stopped.exit_code == 3 and "MY-PRIVATE" not in stopped.stdout + stopped.stderr
    where, what_now = stopped.stderr.splitlines()
    assert where.startswith("Tollproof stopped: OSError in trial/")
    assert where.endswith(f" ({os.strerror(errno.ENOSPC)}).")
    assert "or a problem of this computer. What ran so far is saved." in what_now


# --- Checking tasks


def test_checking_a_task(project: Path) -> None:
    """With real folders and real tests."""
    found = trial("check", ".tollproof/tasks/first")
    assert (found.exit_code, found.stderr) == (0, "")
    assert flat(found.stdout) == (
        "Task first is good. Its 3 expected tests pass with the solution and not without it, "
        "3 times in a row. "
    )


def test_checking_several_tasks(project: Path, play: Play, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also those that come after a bad one."""
    checked = []

    def check_task(task: Task, place: Workplace) -> None:
        checked.append(task.name)
        refuse_if(task.name == "first", "Task first: is not good")

    monkeypatch.setattr(commands, "check_task", check_task)
    folders = [f".tollproof/tasks/{name}" for name in ("none", "first", "second")]
    found = trial("check", *folders)
    assert found.exit_code == 1 and checked == ["first", "second"]
    lines = found.stdout.splitlines()
    assert lines[:2] == ["Task none: would not open.", "Task first: is not good."]
    assert lines[2].startswith("Task second is good.")


# --- As a program


@pytest.mark.parametrize("run", [None], indirect=True, ids=[""])
def test_a_scan_does_not_load_the_code_for_trials(run: Run) -> None:
    code = "import sys; from tollproof.cli import app; print('tollproof.trial' in sys.modules)"
    assert run(code=code).stdout.strip() == "False"


@pytest.mark.parametrize("run", [None], indirect=True, ids=[""])
def test_help(run: Run) -> None:
    text = run("trial", "--help").stdout
    assert all(command in text for command in ("run", "resume", "show", "check"))
    assert "fair test" in run("--help").stdout
