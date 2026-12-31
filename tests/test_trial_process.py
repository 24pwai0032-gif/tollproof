"""Running a command: its output, its time limit, and nothing left behind."""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from trials import write_files

from tollproof.trial import process
from tollproof.trial.process import Ended, run

ENV = dict(os.environ)
# Writes one more letter to a file every few milliseconds, until somebody stops it.
KEEPS_WRITING = """
import signal, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)  # asking it to stop is not enough
while True:
    with open(sys.argv[1], "a") as file:
        file.write("x")
    time.sleep(0.005)
"""


def python(
    tmp_path: Path, code: str, *arguments: str, seconds: float = 30, stdin: str = ""
) -> tuple[list[bytes], Ended]:
    lines: list[bytes] = []
    ended = run(
        [sys.executable, "-c", code, *arguments],
        cwd=tmp_path,
        env=ENV,
        stdin=stdin,
        seconds=seconds,
        on_line=lambda line: lines.append(line.rstrip()),
    )
    return lines, ended


def stopped_writing(file: Path) -> bool:
    before = file.stat().st_size
    time.sleep(0.3)
    return file.stat().st_size == before


def test_output_and_input(tmp_path: Path) -> None:
    code = "import sys; given = sys.stdin.buffer.read(); print(len(given)); print('no end', end='')"
    big = "abc" + "\u00e9\n" * 200_000
    lines, ended = python(tmp_path, code + "; sys.exit(7)", stdin=big)
    assert lines == [b"600003", b"no end"]
    assert ended.started and not ended.time_was_up and ended.seconds > 0


def test_a_command_that_never_reads_its_input(tmp_path: Path) -> None:
    lines, _ = python(tmp_path, "print('done')", stdin="x" * 5_000_000)
    assert lines == [b"done"]


def test_a_command_that_does_not_exist(tmp_path: Path) -> None:
    ended = run(
        ["no-such-command-here"],
        cwd=tmp_path,
        env=ENV,
        stdin="",
        seconds=30,
        on_line=lambda line: None,
    )
    assert not ended.started and not ended.time_was_up


def test_it_starts_in_the_folder_with_that_environment_only(tmp_path: Path) -> None:
    code = "import os; print(os.getcwd()); print(sorted(os.environ))"
    keep = {name: ENV[name] for name in ("SYSTEMROOT", "PATH") if name in ENV}
    lines: list[bytes] = []
    run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=keep | {"ONLY_THIS": "1"},
        stdin="",
        seconds=30,
        on_line=lambda line: lines.append(line.strip()),
    )
    assert Path(lines[0].decode()).samefile(tmp_path)
    assert b"ONLY_THIS" in lines[1] and b"HOME" not in lines[1].replace(b"HOMEDRIVE", b"")


def test_the_time_limit(tmp_path: Path) -> None:
    began = time.monotonic()
    lines, ended = python(
        tmp_path, "import time; print('on', flush=True); time.sleep(60)", seconds=1.5
    )
    assert lines == [b"on"] and ended.time_was_up
    assert 1.5 <= ended.seconds < 3 and time.monotonic() - began < 8


def test_stopping_after_a_line(tmp_path: Path) -> None:
    code = (
        "import itertools, time\nfor n in itertools.count(): print(n, flush=True); time.sleep(.01)"
    )
    seen: list[int] = []
    ended = run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=ENV,
        stdin="",
        seconds=30,
        on_line=lambda line: seen.append(int(line)) or len(seen) == 3,
    )
    assert seen == [0, 1, 2] and ended.seconds < 10 and not ended.time_was_up


def test_a_very_long_line_is_left_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process, "LONGEST_LINE", 1000)
    for size, end in ((998, 1), (999, 1), (1000, 0), (1001, 0), (5000, 0)):
        code = f"import sys; sys.stdout.buffer.write(b'x' * {size} + b'\\nlast')"
        lines, _ = python(tmp_path, code)
        assert [len(line) for line in lines] == [size] * end + [4], size


@pytest.mark.parametrize("detached", [False, True])
def test_nothing_is_left_behind(detached: bool, tmp_path: Path) -> None:
    """Also not a process that wants to live longer than its parent."""
    if detached and sys.platform == "darwin":
        pytest.skip("macOS has no way to find a process that left its group")
    file = tmp_path / "written"
    how = ""
    if detached:
        how = "creationflags=8" if sys.platform == "win32" else "start_new_session=True"
    code = (
        "import subprocess, sys, pathlib, time\n"
        f"subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]], {how})\n"
        "while not pathlib.Path(sys.argv[2]).exists(): time.sleep(0.01)\n"
        "print('bye')"
    )
    lines, ended = python(tmp_path, code, KEEPS_WRITING, str(file))
    assert lines == [b"bye"] and not ended.time_was_up and ended.seconds < 20
    assert stopped_writing(file)


def test_a_file_that_is_called_like_a_part_of_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a folder that the user has on PYTHONPATH."""
    (tmp_path / "signal.py").write_text("raise SystemExit(1)")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    lines, _ = python(tmp_path / "..", "print('done')")
    assert lines == [b"done"]


@pytest.mark.skipif(sys.platform != "linux", reason="only on Linux we look for them ourselves")
def test_a_process_with_brackets_in_its_name(tmp_path: Path) -> None:
    """The system puts the name in brackets, in front of the number of its parent."""
    program, file = tmp_path / ") S 1 1 (", tmp_path / "written"
    program.write_text('#!/bin/sh\nwhile :; do printf x >> "$1"; sleep 0.01; done\n')
    program.chmod(0o755)
    code = (
        "import pathlib, subprocess, sys, time\n"
        "subprocess.Popen(sys.argv[1:], start_new_session=True)\n"
        "while not pathlib.Path(sys.argv[2]).exists(): time.sleep(0.01)"
    )
    _, ended = python(tmp_path, code, str(program), str(file))
    assert ended.seconds < 9 and stopped_writing(file)


def test_the_agent_stops_when_the_keeper_is_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """For example in the Task Manager, or by the agent itself."""
    keepers: list[subprocess.Popen] = []

    class Popen(subprocess.Popen):
        def __init__(self, *args: Any, **more: Any) -> None:
            super().__init__(*args, **more)
            keepers.append(self)

    monkeypatch.setattr(subprocess, "Popen", Popen)
    file = tmp_path / "written"
    run(
        [sys.executable, "-u", "-c", "print('x')\n" + KEEPS_WRITING, str(file)],
        cwd=tmp_path,
        env=ENV,
        stdin="",
        seconds=3,
        on_line=lambda line: keepers[0].kill(),
    )
    file.touch()
    assert len(keepers) == 1 and stopped_writing(file)


def test_a_keeper_that_ends_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows does that to a new process if there is no memory left for it."""
    write_files(tmp_path, {"keeper.py": "raise SystemExit(1)"})
    monkeypatch.setattr(process, "KEEPER", tmp_path / "keeper.py")
    lines, ended = python(tmp_path, "print('done')", stdin="x" * 5_000_000)
    assert lines == [] and ended.seconds < 20 and not ended.time_was_up


def test_the_agent_stops_when_tollproof_is_killed(tmp_path: Path) -> None:
    """Otherwise it would go on spending money, and nobody would see it."""
    file = tmp_path / "written"
    code = (
        "import sys; from pathlib import Path; from tollproof.trial.process import run\n"
        "run([sys.executable, '-c', sys.argv[1], sys.argv[2]], cwd=Path(sys.argv[2]).parent,\n"
        "    env=dict(__import__('os').environ), stdin='', seconds=60, on_line=print)"
    )
    tollproof = subprocess.Popen([sys.executable, "-c", code, KEEPS_WRITING, str(file)])
    try:
        deadline = time.monotonic() + 20
        while not file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert file.exists() and not stopped_writing(file)
    finally:
        tollproof.kill()
        tollproof.wait()
    time.sleep(1)
    assert stopped_writing(file)


def test_ctrl_c_stops_the_agent_too(tmp_path: Path) -> None:
    file = tmp_path / "written"

    def interrupt(line: bytes) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(
            [sys.executable, "-u", "-c", "print('x')\n" + KEEPS_WRITING, str(file)],
            cwd=tmp_path,
            env=ENV,
            stdin="",
            seconds=30,
            on_line=interrupt,
        )
    file.touch()
    assert stopped_writing(file)
