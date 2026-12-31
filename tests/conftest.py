"""Shared by all tests: start Tollproof the way a user does, in its own process."""

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tollproof.trial.workspace import delete, find_root

Run = Callable[..., subprocess.CompletedProcess[str]]


@pytest.fixture(params=[None, "utf-8:surrogateescape"], ids=["normal terminal", "Claude Code chat"])
def run(request: pytest.FixtureRequest) -> Run:
    """Start Tollproof in both places where it is used, whichever one runs this test.

    The Claude Code chat sets PYTHONIOENCODING, a normal terminal does not. That changes how
    Tollproof writes, so ask Python which encoding it will use there, and read with the same one.

    These use `python -m tollproof` because Windows Smart App Control blocks the unsigned
    `tollproof.exe` launcher. CI runs the plain `tollproof` command as its own step.
    """
    # typer adds color codes when one of the last three is set, as it is on GitHub.
    not_ours = ("PYTHONIOENCODING", "GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS")
    env = {name: value for name, value in os.environ.items() if name not in not_ours}
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # these files are from Python itself, not from Tollproof
    if request.param:
        env["PYTHONIOENCODING"] = request.param

    def start(*args: str, **more: str) -> subprocess.CompletedProcess[bytes]:
        command = [sys.executable, *args]
        return subprocess.run(command, capture_output=True, timeout=60, env=env | more)

    encoding = start("-c", "import sys; print(sys.stdout.encoding)").stdout.decode().strip()

    def tollproof(*args: str, code: str = "", **more: str) -> subprocess.CompletedProcess[str]:
        """`more` are environment variables. `code` replaces `python -m tollproof`."""
        result = start(*(("-c", code) if code else ("-m", "tollproof")), *args, **more)
        return subprocess.CompletedProcess(
            result.args,
            result.returncode,
            result.stdout.decode(encoding),
            result.stderr.decode(encoding),
        )

    return tollproof


@pytest.fixture
def outside(monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A place for the work folders, outside the home folder. pytest's own can be inside it."""
    folder = find_root() / f"test-{os.getpid()}"
    folder.mkdir()
    monkeypatch.setenv("TOLLPROOF_WORK", str(folder))
    yield folder
    delete(folder)
