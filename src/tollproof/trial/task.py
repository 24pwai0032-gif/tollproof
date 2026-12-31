"""A task: a small project, a prompt and hidden tests. docs/trial-format.md section 2.

The files of a task can come from strangers. So every path has to stay inside its folder.
"""

import hashlib
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from tollproof.trial.records import TASK_NAME, Refused, has, list_of, parse, refuse_if, rule
from tollproof.trial.tool import read_toml

START, GRADER, SOLUTION = "start", "grader", "solution"
# These control how the tests run, in any folder. The agent's changes to them are thrown away.
TEST_SETTINGS = (
    "conftest.py",
    "pytest.toml",
    ".pytest.toml",
    "pytest.ini",
    ".pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
)


def _stays_inside(path: Any) -> bool:
    if not isinstance(path, str) or not path.isprintable() or set(path) & set('\\:*?"<>|'):
        return False
    parts = PurePosixPath(path).parts
    return bool(parts) and ".." not in parts and not path.startswith("/")


def _is_test(name: Any) -> bool:
    if not isinstance(name, str) or not name.isprintable() or "::" not in name:
        return False
    return _stays_inside(name.split("::")[0]) and not name.endswith("::")


@dataclass(frozen=True, slots=True, kw_only=True)
class _TaskFile:
    prompt: str = has(
        rule("a text", lambda value: isinstance(value, str) and 0 < len(value.strip()) <= 100_000)
    )
    expected: list[str] = has(
        list_of(rule("names of tests such as tests/test_a.py::test_b", _is_test), 1, 1000)
    )
    controlled: list[str] = has(
        list_of(rule("paths inside the project, with /", _stays_inside), 0, 1000)
    )


@dataclass(frozen=True, slots=True)
class Task:
    name: str
    folder: Path
    prompt: str
    expected: list[str]
    controlled: frozenset[str]  # paths that the agent cannot change, after casefold()
    hash: str

    def is_controlled(self, path: str) -> bool:
        """Is this path, or a folder that it is in, one that the agent cannot change?

        Upper and lower case are the same thing here, as they are on Windows and macOS. For macOS
        that also goes for a few old letters, such as the long s.
        """
        parts = path.casefold().split("/")
        inside = {"/".join(parts[:number]) for number in range(1, len(parts) + 1)}
        return bool(inside & self.controlled) or bool(set(parts) & set(TEST_SETTINGS))


def read_task(folder: Path) -> Task:
    try:
        TASK_NAME(folder.name)
    except Refused as problem:
        raise Refused(f"The name of a task folder {problem}") from None
    try:
        data, _ = read_toml(folder / "task.toml")
        task = parse(_TaskFile, data)
        for name in (START, GRADER, SOLUTION):
            refuse_if(not (folder / name).is_dir(), f"needs a folder `{name}`")
        files = files_in(folder, strict=True)
        refuse_if(len(set(task.expected)) < len(task.expected), "names the same test twice")
        for name in task.expected:
            test = name.split("::")[0]
            refuse_if(
                f"{START}/{test}" not in files and f"{GRADER}/{test}" not in files,
                "expects a test from a file that is not in `start` or `grader`",
            )
        digest = hashlib.sha256()
        for name, path in sorted(files.items()):
            try:
                content = path.read_bytes()
            except OSError:
                raise Refused("has something in it that would not open") from None
            digest.update(f"{len(name.encode())} {len(content)} ".encode() + name.encode())
            digest.update(content)
        tests = {name.split("::")[0] for name in task.expected}
        controlled = {*task.controlled, *tests, *files_in(folder / GRADER)}
        return Task(
            folder.name,
            folder,
            task.prompt,
            task.expected,
            frozenset(str(PurePosixPath(path.casefold())) for path in controlled),
            digest.hexdigest(),
        )
    except Refused as problem:
        raise Refused(f"Task {folder.name}: {problem}") from None


def starter_tasks() -> Path:
    """The tasks that come with Tollproof: in the package, or at the top of our repository."""
    ours = Path(__file__).parents
    return next(
        (each / "starter_tasks" for each in ours[1:4] if (each / "starter_tasks").is_dir()),
        ours[1] / "starter_tasks",
    )


def files_in(folder: Path, strict: bool = False) -> dict[str, Path]:
    """Every normal file, by its path inside the folder. Never follows a link.

    Leaves out git, what Python and pytest keep by themselves, and folders that nobody can open.
    `strict` refuses links, git and such folders instead: a task must not have any.
    """
    return dict(_files(any_length(folder), "", strict))


def _files(folder: Path, inside: str, strict: bool) -> Iterator[tuple[str, Path]]:
    try:
        with os.scandir(folder) as entries:
            found = [(entry, is_link(entry)) for entry in entries]
    except OSError:
        refuse_if(strict, "has something in it that would not open")
        return
    for entry, link in sorted(found, key=lambda each: each[0].name):
        name, lower = f"{inside}{entry.name}", entry.name.lower()
        if lower in ("__pycache__", ".pytest_cache") or lower.endswith(".pyc"):
            continue
        if link:
            refuse_if(strict, "has a link in it")
        elif lower == ".git":
            refuse_if(strict, "has a `.git` in it")
        elif entry.is_dir(follow_symlinks=False):
            yield from _files(Path(entry.path), f"{name}/", strict)
        elif entry.is_file(follow_symlinks=False):
            yield name, Path(entry.path)


def any_length(path: Path) -> Path:
    """The same path in the only form in which Windows takes more than 260 characters."""
    full = os.path.abspath(path)  # noqa: PTH100 - resolve() would follow a link
    if os.name != "nt" or full.startswith("\\\\?\\"):
        return path
    return Path(f"\\\\?\\UNC{full[1:]}" if full.startswith("\\\\") else f"\\\\?\\{full}")


def is_link(path: Path | os.DirEntry) -> bool:
    """Also a junction: a link to a folder that every Windows user can make."""
    junction = 0xA0000003  # Python 3.11 has no function for it
    status = path.stat(follow_symlinks=False)
    return stat.S_ISLNK(status.st_mode) or getattr(status, "st_reparse_tag", 0) == junction
