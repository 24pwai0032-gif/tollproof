"""Run Tollgate the way a user does, in its own process with its output piped.

These use `python -m tollgate_ai` because Windows Smart App Control blocks the unsigned
`tollgate.exe` launcher. CI runs the plain `tollgate` command as its own step.
"""

import os
import subprocess
import sys
import tomllib
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from tollgate_ai.cli import app

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"

Run = Callable[..., subprocess.CompletedProcess[str]]


@pytest.fixture(params=[None, "utf-8:surrogateescape"], ids=["normal terminal", "Claude Code chat"])
def run(request: pytest.FixtureRequest) -> Run:
    """Start Tollgate in both places where it is used, whichever one runs this test.

    The Claude Code chat sets PYTHONIOENCODING, a normal terminal does not. That changes how
    Tollgate writes, so ask Python which encoding it will use there, and read with the same one.
    """
    env = {name: value for name, value in os.environ.items() if name != "PYTHONIOENCODING"}
    if request.param:
        env["PYTHONIOENCODING"] = request.param

    def start(*args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run([sys.executable, *args], capture_output=True, timeout=60, env=env)

    encoding = start("-c", "import sys; print(sys.stdout.encoding)").stdout.decode().strip()

    def tollgate(*args: str) -> subprocess.CompletedProcess[str]:
        result = start("-m", "tollgate_ai", *args)
        return subprocess.CompletedProcess(
            result.args,
            result.returncode,
            result.stdout.decode(encoding),
            result.stderr.decode(encoding),
        )

    return tollgate


def test_version_matches_pyproject(run: Run) -> None:
    expected = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
    result = run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"tollgate {expected}"


def test_help_says_what_it_is_for(run: Run) -> None:
    result = run("--help")
    assert result.returncode == 0, result.stderr
    assert "Usage: tollgate" in result.stdout
    assert "token saver" in result.stdout


def test_tollgate_command_starts_the_same_app() -> None:
    (command,) = entry_points(group="console_scripts", name="tollgate")
    assert command.load() is app
