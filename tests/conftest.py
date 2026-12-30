"""Shared by all tests: start Tollgate the way a user does, in its own process."""

import os
import subprocess
import sys
from collections.abc import Callable

import pytest

Run = Callable[..., subprocess.CompletedProcess[str]]


@pytest.fixture(params=[None, "utf-8:surrogateescape"], ids=["normal terminal", "Claude Code chat"])
def run(request: pytest.FixtureRequest) -> Run:
    """Start Tollgate in both places where it is used, whichever one runs this test.

    The Claude Code chat sets PYTHONIOENCODING, a normal terminal does not. That changes how
    Tollgate writes, so ask Python which encoding it will use there, and read with the same one.

    These use `python -m tollgate_ai` because Windows Smart App Control blocks the unsigned
    `tollgate.exe` launcher. CI runs the plain `tollgate` command as its own step.
    """
    env = {name: value for name, value in os.environ.items() if name != "PYTHONIOENCODING"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # these files are from Python itself, not from Tollgate
    if request.param:
        env["PYTHONIOENCODING"] = request.param

    def start(*args: str, **more: str) -> subprocess.CompletedProcess[bytes]:
        command = [sys.executable, *args]
        return subprocess.run(command, capture_output=True, timeout=60, env=env | more)

    encoding = start("-c", "import sys; print(sys.stdout.encoding)").stdout.decode().strip()

    def tollgate(*args: str, code: str = "", **more: str) -> subprocess.CompletedProcess[str]:
        """`more` are environment variables. `code` replaces `python -m tollgate_ai`."""
        result = start(*(("-c", code) if code else ("-m", "tollgate_ai")), *args, **more)
        return subprocess.CompletedProcess(
            result.args,
            result.returncode,
            result.stdout.decode(encoding),
            result.stderr.decode(encoding),
        )

    return tollgate
