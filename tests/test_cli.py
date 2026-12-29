"""Run Tollgate the way a user does, in its own process with its output piped.

These use `python -m tollgate_ai` because Windows Smart App Control blocks the unsigned
`tollgate.exe` launcher. CI runs the plain `tollgate` command as its own step.
"""

import os
import subprocess
import sys
import tomllib
from importlib.metadata import entry_points
from pathlib import Path

from tollgate_ai.cli import app

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    # The Claude Code chat sets PYTHONIOENCODING. That changes how Tollgate writes, but not how
    # this test reads. Leave it out, so the test sees the same output as in a normal terminal.
    env = {name: value for name, value in os.environ.items() if name != "PYTHONIOENCODING"}
    return subprocess.run(
        [sys.executable, "-m", "tollgate_ai", *args],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )


def test_version_matches_pyproject() -> None:
    expected = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
    result = run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"tollgate {expected}"


def test_help_says_what_it_is_for() -> None:
    result = run("--help")
    assert result.returncode == 0, result.stderr
    assert "Usage: tollgate" in result.stdout
    assert "token saver" in result.stdout


def test_tollgate_command_starts_the_same_app() -> None:
    (command,) = entry_points(group="console_scripts", name="tollgate")
    assert command.load() is app
