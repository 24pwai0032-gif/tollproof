"""Runs an agent or the tests of a task: with a time limit, and without anything left behind."""

import contextlib
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from tollproof.trial.keeper import NOT_STARTED

LONGEST_LINE = 16 << 20  # longer ones are left out, so that no output can fill the memory
LOOK_EVERY = 0.2  # seconds, so that Ctrl+C works on Windows too
KEEPER = Path(__file__).with_name("keeper.py")
# The Python that a virtual environment was made with. On Windows this saves one process.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable


@dataclass(frozen=True, slots=True)
class Ended:
    seconds: float
    started: bool = True
    time_was_up: bool = False


def run(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    stdin: str,
    seconds: float,
    on_line: Callable[[bytes], bool | None],
) -> Ended:
    """Give each line of the output to `on_line`. If that returns True, the run is over.

    When this returns, every process that the command started is gone. The output is never saved.
    """
    job = {"command": command, "cwd": str(cwd), "env": env, "stdin": stdin}
    own_group = (
        {"creationflags": subprocess.CREATE_NO_WINDOW}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    began = time.monotonic()
    keeper = subprocess.Popen(  # noqa: S603 - our own file, and never a shell
        [PYTHON, "-I", "-S", str(KEEPER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        **own_group,
    )
    lines: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
    reader = threading.Thread(target=_read, args=(keeper.stdout, lines), daemon=True)
    reader.start()
    time_was_up = False
    try:
        with contextlib.suppress(OSError):  # it is gone already, so there will be no output
            keeper.stdin.write(json.dumps(job).encode() + b"\n")
            keeper.stdin.flush()
        while True:
            left = began + seconds - time.monotonic()
            if left <= 0:
                time_was_up = True
                break
            try:
                line = lines.get(timeout=min(left, LOOK_EVERY))
            except queue.Empty:
                if keeper.poll() is not None and not reader.is_alive():
                    break
                continue
            if line is None or on_line(line):
                break
    finally:
        took = time.monotonic() - began
        _end(keeper)
        reader.join(timeout=5)
    return Ended(took, keeper.returncode != NOT_STARTED, time_was_up)


def _end(keeper: subprocess.Popen) -> None:
    """The keeper ends everything as soon as its input is closed."""
    with contextlib.suppress(OSError):
        keeper.stdin.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        keeper.wait(timeout=10)
    if sys.platform == "win32":
        keeper.kill()  # the rest is in its job, and ends with it
    else:
        # An agent can end the keeper too. Then the others in its group are still there.
        with contextlib.suppress(OSError):
            os.killpg(keeper.pid, signal.SIGKILL)
    keeper.wait()


def _read(output: BinaryIO, lines: "queue.SimpleQueue[bytes | None]") -> None:
    """In a thread of its own, because reading from a pipe cannot have a time limit."""
    whole = True
    with contextlib.suppress(OSError, ValueError):
        while part := output.readline(LONGEST_LINE):
            ends = part.endswith(b"\n")
            if whole and (ends or len(part) < LONGEST_LINE):
                lines.put(part)
            whole = ends
    lines.put(None)
