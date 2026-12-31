"""Did the agent solve the task? The hidden tests decide, in a fresh copy of the project."""

import contextlib
import json
import secrets
import sys
from pathlib import Path, PurePosixPath

from tollproof.trial.process import run
from tollproof.trial.records import Refused, refuse_if
from tollproof.trial.task import GRADER, SOLUTION, START, Task, files_in
from tollproof.trial.workspace import Folders, Workplace, copy_files

TEST_SECONDS = 300
RUN_TESTS = Path(__file__).with_name("run_tests.py")
IN_A_ROW = 3  # a good task gives the same answer this often


def grade(task: Task, left: Path, folders: Folders) -> int:
    """How many of the expected tests ran and passed, with the files that the agent left."""
    put_together(task, left, folders.work)
    word = secrets.token_hex(16)
    passed: set[int] = set()

    def count(line: bytes) -> None:
        said, _, number = line.decode("ascii", "replace").strip().partition(" ")
        if said == word and number.isdecimal() and int(number) < len(task.expected):
            passed.add(int(number))

    run(
        [sys.executable, "-I", "-B", str(RUN_TESTS)],
        cwd=folders.work,
        # Other people's pytest plugins stay out, also if they are installed next to ours.
        env=folders.env | {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        stdin=json.dumps({"word": word, "expected": task.expected}),
        seconds=TEST_SECONDS,
        on_line=count,
    )
    return len(passed)


def put_together(task: Task, left: Path, to: Path) -> None:
    """The agent's files, then everything that it cannot change, then the hidden tests."""
    ours = {
        name: path
        for name, path in files_in(task.folder / START).items()
        if task.is_controlled(name)
    }
    ours |= files_in(task.folder / GRADER)
    # The agent can turn a folder that we need into a file.
    needed = {str(path).casefold() for name in ours for path in PurePosixPath(name).parents}
    for name, path in files_in(left).items():
        if not task.is_controlled(name) and name.casefold() not in needed:
            with contextlib.suppress(OSError):  # a file that nobody can read is not a solution
                copy_files({name: path}, to)
    copy_files(ours, to)


def check_task(task: Task, workplace: Workplace) -> None:
    """A good task fails before the fix and passes after it, every time."""
    start = files_in(task.folder / START)
    solved = start | files_in(task.folder / SOLUTION)
    total = len(task.expected)
    for _ in range(IN_A_ROW):
        for files, is_solved in ((start, False), (solved, True)):
            left = workplace.new()
            copy_files(files, left.work)
            passed = grade(task, left.work, workplace.new())
            workplace.clear()
            refuse_if(
                is_solved and passed < total,
                f"Task {task.name}: only {passed} of {total} expected tests pass with the solution",
            )
            refuse_if(
                not is_solved and passed == total,
                f"Task {task.name}: all expected tests already pass without the solution",
            )


def check_pytest(folders: Folders) -> None:
    ended: list[bytes] = []
    run(
        [sys.executable, "-I", "-c", "import pytest; print('ok')"],
        cwd=folders.work,
        env=folders.env,
        stdin="",
        seconds=60,
        on_line=lambda line: ended.append(line.strip()),
    )
    if ended != [b"ok"]:
        raise Refused(
            "The tests of a task need pytest, and this Python has none. "
            "Start Tollproof with: uvx --with pytest tollproof"
        )
