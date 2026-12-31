"""The folders in which an agent works and in which its work is graded.

Every run gets new ones, outside the user's home folder, with names that say nothing. They are
gone before the next run starts, so no run can learn from another one.
"""

import contextlib
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from tollproof.trial.records import Refused
from tollproof.trial.task import TEST_SETTINGS, any_length, is_link

# What Claude Code or pytest would also read if it is in a folder above the work folder.
NOT_ABOVE = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude", *TEST_SETTINGS)
# The only variables of the user that an agent gets. None of them holds a key or a login.
PASSED_ON = frozenset(
    "PATH PATHEXT SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC OS NUMBER_OF_PROCESSORS "
    "PROCESSOR_ARCHITECTURE PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 "
    "COMMONPROGRAMFILES COMMONPROGRAMFILES(X86) COMMONPROGRAMW6432 LANG LC_ALL LC_CTYPE TZ".split()
)
FIRST_COMMIT = "2026-01-01T00:00:00Z"  # the same for every run, so that no side can differ


@dataclass(frozen=True, slots=True)
class Folders:
    """Everything one run can write to."""

    top: Path

    @property
    def work(self) -> Path:
        return self.top / "work"

    @property
    def home(self) -> Path:
        return self.top / "home"

    @property
    def config(self) -> Path:
        return self.top / "config"

    @property
    def temp(self) -> Path:
        return self.top / "temp"

    @property
    def env(self) -> dict[str, str]:
        kept = {name: value for name, value in os.environ.items() if name.upper() in PASSED_ON}
        if "PATH" in kept:
            kept["PATH"] = _without_our_own(kept["PATH"])
        home = str(self.home)
        ours = {
            "HOME": home,
            "USERPROFILE": home,
            "HOMEDRIVE": self.home.drive,
            "HOMEPATH": home.removeprefix(self.home.drive),
            "APPDATA": str(self.home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_DATA_HOME": str(self.home / ".local" / "share"),
            "XDG_STATE_HOME": str(self.home / ".local" / "state"),
            "CLAUDE_CONFIG_DIR": str(self.config),
        }
        return kept | ours | dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(self.temp))


def _without_our_own(path: str) -> str:
    """Our own environment also holds the tasks that come with Tollproof, and their solutions."""
    if sys.prefix == sys.base_prefix:
        return path  # there is none, only the Python that everybody uses
    folders = path.split(os.pathsep)
    return os.pathsep.join(each for each in folders if not Path(each).is_relative_to(sys.prefix))


class Workplace:
    """The folder that holds all runs of one trial."""

    def __init__(self, trial: str, root: Path | None = None) -> None:
        self.folder = (root or find_root()) / f"tollproof-{trial}"

    def __enter__(self) -> "Workplace":
        with contextlib.suppress(FileExistsError):
            _make_private(self.folder)
        owner = getattr(os, "getuid", lambda: 0)()
        if is_link(self.folder) or self.folder.stat().st_uid != owner:
            raise Refused("Somebody else made the folder in which the agent would work")
        self.clear()  # the last Tollproof may have been killed
        return self

    def __exit__(self, *_: object) -> None:
        delete(self.folder)

    def clear(self) -> None:
        for path in self.folder.iterdir():
            delete(path)

    def new(self) -> Folders:
        folders = Folders(self.folder / secrets.token_hex(8))
        nothing_above(folders.top)
        for path in (folders.top, folders.work, folders.home, folders.config, folders.temp):
            path.mkdir(mode=0o700)
        return folders


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Security(ctypes.Structure):
        """SECURITY_ATTRIBUTES"""

        _fields_ = [
            ("size", wintypes.DWORD),
            ("rules", wintypes.LPVOID),
            ("inherited", wintypes.BOOL),
        ]

    # Everything for the system, the administrators and the owner, also in what is made in there.
    # Nothing for anybody else. This is what mkdir(mode=0o700) does since Python 3.12.4.
    _ONLY_US = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)"

    def _make_private(folder: Path) -> None:
        rights = ctypes.WinDLL("advapi32", use_last_error=True)
        windows = ctypes.WinDLL("kernel32", use_last_error=True)
        windows.LocalFree.argtypes = [wintypes.LPVOID]
        rules = wintypes.LPVOID()
        worked = rights.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            _ONLY_US, 1, ctypes.byref(rules), None
        )
        if worked:
            security = _Security(ctypes.sizeof(_Security), rules, False)
            worked = windows.CreateDirectoryW(str(folder), ctypes.byref(security))
        problem = ctypes.get_last_error()
        windows.LocalFree(rules)
        if not worked:
            raise ctypes.WinError(problem)

else:

    def _make_private(folder: Path) -> None:
        folder.mkdir(mode=0o700)


def find_root() -> Path:
    """A folder outside the home folder. On Windows the one for temporary files is inside it."""
    chosen = os.environ.get("TOLLPROOF_WORK")
    places = [chosen] if chosen else [tempfile.gettempdir(), os.environ.get("PROGRAMDATA")]
    home = Path.home().resolve()
    for place in places:
        path = Path(place).resolve() if place else home
        if path.is_dir() and not path.is_relative_to(home):
            return path
    raise Refused(
        "The agent has to work outside your home folder. "
        "Set TOLLPROOF_WORK to an existing folder that is somewhere else"
    )


def nothing_above(folder: Path) -> None:
    """An agent also reads the notes in the folders above its own."""
    for above in folder.parents:
        for name in NOT_ABOVE:
            if os.path.lexists(above / name):
                raise Refused(
                    f"There is a {name} in {above}, above the folder where the agent would work. "
                    "Move it, or set TOLLPROOF_WORK to a folder without one"
                )


def copy_files(files: dict[str, Path], to: Path) -> None:
    for name, source in files.items():
        target = any_length(to) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target, follow_symlinks=False)
        if os.name != "nt" and source.stat().st_mode & 0o100:
            target.chmod(0o755)


def start_history(folders: Folders) -> None:
    """A new git repository with one commit, and nothing of the user's own git settings."""
    env = folders.env | {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_DATE": FIRST_COMMIT,
        "GIT_COMMITTER_DATE": FIRST_COMMIT,
    }

    def git(*arguments: str) -> None:
        command = ["git", "-c", f"core.hooksPath={os.devnull}", *arguments]
        try:
            subprocess.run(  # noqa: S603 - fixed commands, never a shell
                command, cwd=folders.work, env=env, check=True, capture_output=True, timeout=60
            )
        except FileNotFoundError:
            raise Refused("Tollproof needs git, and cannot find it") from None
        except subprocess.SubprocessError:
            raise Refused(f"git {arguments[0]} did not work in the folder of the task") from None

    git("init", "--quiet", "--template=", "--initial-branch=main")
    with (folders.work / ".git" / "config").open("a", encoding="utf-8", newline="\n") as config:
        config.write("[core]\n\tautocrlf = false\n")
        config.write("[user]\n\tname = Developer\n\temail = developer@example.invalid\n")
    git("add", "--all")
    git("commit", "--quiet", "--allow-empty", "--message=Start")


def delete(folder: Path) -> None:
    """Also files that are read-only, or that a process still holds open for a moment.

    After a kill that can be a git of the last Tollproof. It goes on until it is done, and for a
    task with 5,000 files that took 14 seconds.
    """
    path = any_length(folder)
    for attempt in range(40):  # 16 seconds in all
        try:
            if is_link(path) or not path.is_dir():
                path.unlink()  # only the link, never what is behind it
            else:
                shutil.rmtree(path)
        except OSError:
            _make_writable(path)
        if not os.path.lexists(path):
            return
        time.sleep(0.02 * attempt)
    raise Refused(f"Could not delete {folder}. The next run could see what is in it")


def _make_writable(folder: Path) -> None:
    def is_ours(path: Path) -> bool:
        """What is behind a link is not. And what was here a moment ago can be gone."""
        try:
            return not is_link(path)
        except OSError:
            return False

    def change(path: Path) -> None:
        with contextlib.suppress(OSError):
            path.chmod(0o700)

    if not is_ours(folder):
        return
    change(folder)
    for path, folders, files in os.walk(folder):
        folders[:] = [name for name in folders if is_ours(Path(path, name))]
        for name in (*folders, *files):
            if is_ours(Path(path, name)):
                change(Path(path, name))
