"""Starts one command and ends everything that it started, whatever happens.

This is a small process between Tollproof and an agent. The system closes our input when Tollproof
is gone, also when somebody killed it. Then the agent has to stop too, because nobody would watch
its time and its cost any more. It uses the standard library only, and knows nothing of a trial.
"""

import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

NOT_STARTED = 3  # our exit code if the command does not exist or may not run


def main() -> None:
    job = json.loads(sys.stdin.buffer.readline())
    hold = _hold()
    try:
        child = subprocess.Popen(  # noqa: S603 - a list from our own code, never a shell
            job["command"],
            cwd=job["cwd"],
            env=job["env"],
            stdin=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, ValueError):
        os._exit(NOT_STARTED)

    def when_tollproof_is_gone() -> None:
        sys.stdin.buffer.read()
        _end_everything(hold)

    def hand_over() -> None:
        with contextlib.suppress(OSError), child.stdin as given:
            given.write(job["stdin"].encode())

    for work in (when_tollproof_is_gone, hand_over):
        threading.Thread(target=work, daemon=True).start()
    child.wait()
    _end_everything(hold)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Limits(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Only the flags are used."""

        _fields_ = [
            ("times", ctypes.c_int64 * 2),
            ("flags", wintypes.DWORD),
            ("working_set", ctypes.c_size_t * 2),
            ("processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("classes", wintypes.DWORD * 2),
            ("counters", ctypes.c_uint64 * 6),
            ("memory", ctypes.c_size_t * 4),
        ]

    _KILL_WITH_THE_JOB = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    _EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation

    def _hold() -> int:
        """Put this process into a job. Everything that it starts is in there too, and cannot leave.

        Windows ends the whole job when its last handle is closed. We hold the only one.
        """
        windows = ctypes.WinDLL("kernel32", use_last_error=True)
        windows.CreateJobObjectW.restype = wintypes.HANDLE
        windows.GetCurrentProcess.restype = wintypes.HANDLE
        windows.AssignProcessToJobObject.argtypes = [wintypes.HANDLE] * 2
        windows.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        job = windows.CreateJobObjectW(None, None)
        limits = _Limits(flags=_KILL_WITH_THE_JOB)
        worked = (
            job
            and windows.SetInformationJobObject(
                job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
            )
            and windows.AssignProcessToJobObject(job, windows.GetCurrentProcess())
        )
        if not worked:
            os._exit(NOT_STARTED)
        return job

    def _end_everything(hold: int) -> None:
        windows = ctypes.WinDLL("kernel32")
        windows.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        windows.TerminateJobObject(hold, 0)  # this process is in it too
        os._exit(0)

else:

    def _hold() -> bool:
        """Tollproof gave this process a group of its own. On Linux it can also hold on to processes
        that leave the group: they become its children when their own parent ends.
        """
        if sys.platform != "linux":
            return False
        import ctypes

        set_child_subreaper = 36
        return ctypes.CDLL(None).prctl(set_child_subreaper, 1, 0, 0, 0) == 0

    def _end_everything(hold: bool) -> None:
        with contextlib.suppress(ChildProcessError):  # nothing is left
            while hold:
                for pid in _children():
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGKILL)
                while os.waitpid(-1, os.WNOHANG)[0]:
                    pass
                time.sleep(0.01)
        os.killpg(0, signal.SIGKILL)  # this process is in it too

    def _children() -> list[int]:
        found = []
        for stat in Path("/proc").glob("[0-9]*/stat"):
            with contextlib.suppress(OSError):
                # The name of the program is in brackets, and can hold any character.
                _, parent = stat.read_bytes().rpartition(b")")[2].split()[:2]
                if int(parent) == os.getpid():
                    found.append(int(stat.parent.name))
        return found


if __name__ == "__main__":
    main()
