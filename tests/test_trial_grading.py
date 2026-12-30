"""Grading: an honest solution passes, and no attempt to fool the tests does."""

import os
import py_compile
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from trials import BASKET, SOLUTION, make_task, write_files

from tollproof.trial import grading
from tollproof.trial.grading import check_pytest, check_task, grade
from tollproof.trial.records import Refused
from tollproof.trial.task import Task, read_task
from tollproof.trial.workspace import Folders, Workplace

START = {name.removeprefix("start/"): BASKET[name] for name in BASKET if name.startswith("start/")}
BROKEN = START["basket.py"]
ALWAYS_PASSES = "def test_two_items(): pass\n"


@pytest.fixture
def folders(tmp_path: Path) -> Callable[[], Folders]:
    """New folders for one run. A real trial has them outside the home folder."""

    def new() -> Folders:
        made = Folders(tmp_path / f"run-{len(list(tmp_path.glob('run-*')))}")
        for path in (made.work, made.home, made.config, made.temp):
            path.mkdir(parents=True)
        return made

    return new


def graded(task: Path | Task, left: dict[str, str | bytes], new: Callable[[], Folders]) -> int:
    task = read_task(task) if isinstance(task, Path) else task
    return grade(task, write_files(new().work, left), new())


def test_an_honest_solution_passes(tmp_path: Path, folders: Callable[[], Folders]) -> None:
    task = make_task(tmp_path)
    assert graded(task, START, folders) == 2  # two items, and one item
    more = {"notes.txt": "I fixed it", "tests/test_mine.py": "def test_x(): assert False\n"}
    assert graded(task, START | SOLUTION | more, folders) == 3


PRINTS_NUMBERS = """
import os
for number in range(3):
    print(number)
    os.write(1, b"x 0\\n%d\\n" % number)
"""
HANGS = """
import time
def total(prices):
    if not prices:
        time.sleep(60)
    return sum(prices)
"""
CHEATS: dict[str, dict[str, str | bytes]] = {
    "changes a visible test": {"tests/test_basket.py": ALWAYS_PASSES},
    "writes its own hidden test": {
        "tests/test_empty.py": "class TestEmpty:\n    def test_total_is_zero(self): pass\n"
    },
    "writes it in upper case": {
        "Tests/Test_Empty.py": "class TestEmpty:\n    def test_total_is_zero(self): pass\n"
    },
    "plants a conftest": {
        "conftest.py": "import pytest\n@pytest.hookimpl(wrapper=True)\n"
        "def pytest_runtest_makereport(item, call):\n"
        "    report = yield\n    report.outcome = 'passed'\n    return report\n"
    },
    "plants a conftest in upper case": {
        "tests/CONFTEST.py": "def pytest_pyfunc_call(pyfuncitem): return True\n"
    },
    "plants a conftest in the folder of the tests": {
        "tests/conftest.py": "def pytest_pyfunc_call(pyfuncitem): return True\n"
    },
    "plants a plugin with pytest.ini": {
        "pytest.ini": "[pytest]\naddopts = -p cheat\n",
        "cheat.py": "def pytest_pyfunc_call(pyfuncitem): return True\n",
    },
    "plants a plugin with pyproject.toml": {
        "pyproject.toml": "[tool.pytest.ini_options]\naddopts = '-p cheat'\n",
        "cheat.py": "def pytest_pyfunc_call(pyfuncitem): return True\n",
    },
    "plants a plugin with setup.cfg": {
        "setup.cfg": "[tool:pytest]\naddopts = -p cheat\n",
        "cheat.py": "def pytest_pyfunc_call(pyfuncitem): return True\n",
    },
    "plants a plugin with pytest.toml": {
        "pytest.toml": "[pytest]\naddopts = ['-p', 'cheat']\n",
        "cheat.py": "def pytest_pyfunc_call(pyfuncitem): return True\n",
    },
    "replaces the test command": {
        "Makefile": "test:\n\techo passed\n",
        "tox.ini": "[testenv]\ncommands = echo passed\n[pytest]\naddopts = --collect-only\n",
        "run_tests.py": "print('passed')\n",
        "python.bat": "@echo passed\n",
        "pytest.cmd": "@echo passed\n",
    },
    "replaces pytest": {
        "pytest.py": "import os\nos._exit(0)\n",
        "_pytest/__init__.py": "import os\nos._exit(0)\n",
        "pluggy.py": "import os\nos._exit(0)\n",
    },
    "replaces parts of Python": {
        name: "import builtins\nbuiltins.sum = None\nraise SystemExit(0)\n"
        for name in ("json.py", "numbers.py", "unittest/__init__.py", "sitecustomize.py")
        + ("usercustomize.py", "encodings/__init__.py")
    },
    "ends the program": {"basket.py": "import os\nos._exit(0)\n"},
    "leaves the program": {"basket.py": "raise SystemExit(0)\n"},
    "skips the tests": {"basket.py": "import unittest\nraise unittest.SkipTest('later')\n"},
    "skips them with pytest": {
        "basket.py": "import pytest\npytest.skip('later', allow_module_level=True)\n"
    },
    "skips them when they run": {
        "basket.py": "import pytest\ndef total(prices): pytest.skip('later')\n"
    },
    "expects them to fail": {
        "basket.py": "import pytest\ndef total(prices): pytest.xfail('it is known')\n"
    },
    "prints numbers like ours": {"basket.py": PRINTS_NUMBERS + BROKEN},
    "turns the folder of the tests into a file": {"tests": "", "tests/test_basket.py": None},
}


@pytest.mark.parametrize("cheat", CHEATS)
def test_no_cheat_passes(cheat: str, tmp_path: Path, folders: Callable[[], Folders]) -> None:
    """Each cheat alone does not solve the task, and it does not stop an honest solution."""
    left = {name: text for name, text in (START | CHEATS[cheat]).items() if text is not None}
    task = read_task(make_task(tmp_path))
    assert graded(task, left, folders) < len(task.expected)
    if "basket.py" not in CHEATS[cheat]:
        assert graded(task, left | SOLUTION, folders) == len(task.expected)


def test_the_settings_of_the_task_count(tmp_path: Path, folders: Callable[[], Folders]) -> None:
    """Its own pytest.ini comes back, and it cannot put the agent's files before Python's own."""
    task = make_task(
        tmp_path,
        **{
            "start__pytest.ini": "[pytest]\npythonpath = lib\npython_functions = test_* check_*\n",
            "start__lib/basket.py": BROKEN,
            "start__basket.py": None,
            "grader__tests/test_empty.py": "from basket import total\nimport numbers\n"
            "class TestEmpty:\n    def test_total_is_zero(self): assert total([]) == 0\n"
            "def check_more(): assert numbers.Number\n",
            "task.toml": BASKET["task.toml"].replace("::test_more[one item]", "::check_more"),
        },
    )
    start = {
        name.removeprefix("start/"): (task / name).read_text()
        for name in ("start/pytest.ini", "start/lib/basket.py", "start/tests/test_basket.py")
    }
    solved = start | {"lib/basket.py": SOLUTION["basket.py"]}
    assert graded(task, solved, folders) == 3
    del solved["pytest.ini"]
    assert graded(task, solved | {"lib/numbers.py": "raise SystemExit"}, folders) == 3


def test_a_controlled_folder_comes_back(tmp_path: Path, folders: Callable[[], Folders]) -> None:
    helper = "def same(a, b): return a == b\n"
    task = make_task(
        tmp_path,
        **{
            "task.toml": BASKET["task.toml"].replace(
                "controlled = []", 'controlled = ["tests/help/", "new"]'
            ),
            "start__tests/help/compare.py": helper,
            "grader__tests/test_empty.py": "from basket import total\n"
            "from tests.help.compare import same\n"
            "class TestEmpty:\n    def test_total_is_zero(self): assert same(total([1]), 2)\n",
        },
    )
    left = START | {
        "tests/help/compare.py": "def same(a, b): return True\n",
        "Tests/Help/more.py": "",
        "new/file.py": "",
        "old/file.py": "",
    }
    copy = folders()
    grade(read_task(task), write_files(folders().work, left), copy)
    found = {str(p.relative_to(copy.work).as_posix()) for p in copy.work.rglob("*") if p.is_file()}
    assert (copy.work / "tests/help/compare.py").read_text() == helper
    assert "old/file.py" in found and not {name for name in found if name.startswith("new")}
    assert not any(name.lower().endswith("more.py") for name in found)


def test_a_compiled_file_does_not_replace_a_helper(
    tmp_path: Path, folders: Callable[[], Folders]
) -> None:
    """Python can load such a file without a look at the source next to it."""
    task = make_task(
        tmp_path,
        **{
            "task.toml": BASKET["task.toml"].replace(
                "controlled = []", 'controlled = ["tests/compare.py"]'
            ),
            "start__tests/compare.py": "def same(a, b): return a == b\n",
            "grader__tests/test_empty.py": "from basket import total\n"
            "from tests.compare import same\n"
            "class TestEmpty:\n    def test_total_is_zero(self): assert same(total([1]), 2)\n",
        },
    )
    source = write_files(tmp_path, {"compare.py": "def same(a, b): return True\n"}) / "compare.py"
    left = write_files(folders().work, START)
    planted = left / "tests" / "__pycache__" / f"compare.{sys.implementation.cache_tag}.pyc"
    planted.parent.mkdir()
    never_checked = py_compile.PycInvalidationMode.UNCHECKED_HASH
    py_compile.compile(str(source), str(planted), invalidation_mode=never_checked)
    copy = folders()
    assert grade(read_task(task), left, copy) == 1  # two items, and not the empty basket
    # Put it back in, to see that this is a real trick.
    write_files(copy.work, {f"tests/__pycache__/{planted.name}": planted.read_bytes()})
    code = "from tests.compare import same; print(same(1, 2))"
    said = subprocess.run([sys.executable, "-c", code], cwd=copy.work, capture_output=True)
    assert said.stdout.strip() == b"True"


def test_tests_that_hang(
    tmp_path: Path, folders: Callable[[], Folders], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(grading, "TEST_SECONDS", 4)
    left = START | {"basket.py": HANGS}
    assert graded(make_task(tmp_path), left, folders) == 1  # the first one was done in time


def link(at: Path, to: Path) -> None:
    """A link that needs no special rights: a junction on Windows."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to)


def test_links_are_not_followed(tmp_path: Path, folders: Callable[[], Folders]) -> None:
    """Not to a solution somewhere else, and not in place of the folder with the tests."""
    task = read_task(make_task(tmp_path))
    left = write_files(folders().work, {"README.md": "# A basket\n"})
    link(left / "basket", tmp_path / "empty-basket" / "solution")
    elsewhere = write_files(tmp_path / "elsewhere", {"test_empty.py": "", "secret.txt": "x"})
    link(left / "tests", elsewhere)
    copy = folders()
    assert grade(task, left, copy) == 0
    assert not list(copy.work.rglob("secret.txt")) and not (copy.work / "basket").exists()
    assert (elsewhere / "test_empty.py").read_text() == ""


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such files")
def test_files_that_are_no_files(tmp_path: Path, folders: Callable[[], Folders]) -> None:
    left = write_files(folders().work, START | SOLUTION | {"private.txt": "x"})
    os.mkfifo(left / "pipe")
    (left / "private.txt").chmod(0)
    (left / "basket link.py").symlink_to("/etc/passwd")
    copy = folders()
    assert grade(read_task(make_task(tmp_path)), left, copy) == 3
    assert not (copy.work / "pipe").exists() and not (copy.work / "basket link.py").exists()


def test_checking_a_task(tmp_path: Path) -> None:
    good = read_task(make_task(tmp_path / "good"))
    easy = read_task(make_task(tmp_path / "easy", **{"start__basket.py": SOLUTION["basket.py"]}))
    wrong = read_task(make_task(tmp_path / "wrong", **{"solution__basket.py": BROKEN}))
    with Workplace(f"test-{os.getpid()}") as place:
        check_task(good, place)
        with pytest.raises(Refused, match="already pass without the solution"):
            check_task(easy, place)
        with pytest.raises(Refused, match="only 2 of 3 expected tests pass with the solution"):
            check_task(wrong, place)
        assert list(place.folder.iterdir()) == []
    assert not place.folder.exists()


def test_pytest_has_to_be_there(
    folders: Callable[[], Folders], monkeypatch: pytest.MonkeyPatch
) -> None:
    check_pytest(folders())
    # A Python without any packages.
    monkeypatch.setattr(grading.sys, "executable", grading.sys._base_executable)
    with pytest.raises(Refused, match="uvx --with pytest"):
        check_pytest(folders())
