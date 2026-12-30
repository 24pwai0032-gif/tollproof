"""The Phase 1 tests from the end of docs/SECURITY.md.

Nothing private gets out, hostile text cannot do anything, and a scan needs no network and leaves
no new or changed file behind.
"""

import json
import os
import shutil
import string
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest
from conftest import Run
from logs import MadeUpLog, call, text
from typer.testing import CliRunner

import tollproof
from tollproof.cli import app

KEY = "sk-test-TOLLGATE-FAKE"
SAME_LENGTH = "another-word-than-key"
LEAKS = ("cold_restart_break", "cold_restart_other", "repeat_read", "error_streak", "rerun")
OPTIONS = [
    (),
    ("--json",),
    ("--days", "7"),
    ("--days", "7", "--json"),
    *(("--show", str(number)) for number in range(1, 7)),  # there are 5, so the last one fails
    *(("--show", str(number), "--json") for number in range(1, 7)),
    ("--show", "0"),
    ("--unknown",),
]

# The Claude Code chat only changes how text is written, so these tests need just one of the two.
in_a_normal_terminal = pytest.mark.parametrize("run", [None], indirect=True, ids=[""])


def write_logs(config: Path, word: str, name: str = "", start: datetime | None = None) -> Path:
    """Logs with `word` in every text, `name` in every file name, and every kind of leak."""
    project = config / "projects" / f"demo{name}"
    log = MadeUpLog(project / f"s1{name}.jsonl", folder=f"/home/{word}")
    log.time = start or datetime.now(UTC) - timedelta(days=1)
    prompt = 10_000

    def step(*blocks: dict, lost: bool = False, model: str = "claude-opus-5-6", **more) -> None:
        nonlocal prompt
        read = 0 if lost else prompt
        prompt += 1_100
        write = prompt - read
        log.reply(
            f"{word}{prompt}", *blocks, read=read, write=write, output=100, model=model, **more
        )

    def use(tool: str, result: str, failed: bool = False, **given: str) -> None:
        step(call(f"{word}{prompt}", tool, description=word, **given))
        log.result(f"{word}{prompt - 1_100}", result, failed, toolUseResult={"stdout": word})

    log.message(word)
    log.attachment("task_reminder", word)
    log.attachment("edited_text_file", word, filename=word)
    log.attachment("queued_command", word)
    log.attachment(word, word)
    log.line(word)  # a type we do not know
    log.line("assistant", message={word: word})
    log.raw(json.dumps(word)[:-1])  # broken
    step(text(word), lost=True)
    for _ in range(2):
        use("Read", word, file_path=word)
        use("Bash", word, command="git status")
    use("Edit", word, file_path=word, new_string=word)
    like_a_real_tool = "".join(filter(str.isalpha, word.title()))
    for tool in ("Bash", "PowerShell", f"mcp__{word}__{word}", word, like_a_real_tool, "Bash"):
        use(tool, f"Error: {word}", failed=True, command=word)
    log.wait(70)
    step(text(word), lost=True, iterations=[{}, {}], server_tool_use={"web_search_requests": 3})
    step(text(word), lost=True, model=word)
    step(text(word), lost=True, model=f"claude-{sum(map(ord, word))}")  # a private number
    step(text(word), lost=True, speed=word)
    log.compaction()
    step(text(word))
    assert log.path.exists()

    helper = MadeUpLog(project / f"s1{name}" / "subagents" / f"agent-{name}.jsonl", word)
    helper.time = log.time
    helper.reply(f"{word}-helper", text(word), write=1_000)
    assert helper.path.exists()
    (project / f"{name}.jsonl").mkdir()  # a log that cannot be opened
    return config


def scan(config: Path, *options: str) -> tuple[int, str]:
    """The exit code and everything that was printed."""
    result = CliRunner().invoke(app, ["scan", *options], env={"CLAUDE_CONFIG_DIR": str(config)})
    return result.exit_code, result.stdout + result.stderr


@pytest.fixture(scope="module")
def both(tmp_path_factory: pytest.TempPathFactory) -> list[Path]:
    """Two config folders that differ only in their words. The first one is full of fake keys."""
    folder, start = tmp_path_factory.mktemp("logs"), datetime.now(UTC) - timedelta(days=1)
    assert len(KEY) == len(SAME_LENGTH)
    return [write_logs(folder / word, word, word, start) for word in (KEY, SAME_LENGTH)]


@pytest.fixture(scope="module")
def with_key(both: list[Path]) -> Path:
    return both[0]


def test_the_made_up_logs_have_everything_that_could_leak(with_key: Path) -> None:
    """Without this, the tests below could pass because there was nothing to show."""
    code, output = scan(with_key, "--json")
    found = json.loads(output)
    assert code == 0
    assert all(found["leaks"][leak]["times"] for leak in LEAKS)
    assert (found["sessions"], found["skipped_lines"], found["unreadable_files"]) == (1, 3, 1)
    assert found["models_without_price"] == ["another model", "claude-opus-5-6"]
    shown = "".join(scan(with_key, "--show", str(number))[1] for number in range(1, 6))
    assert "Bash, MCP tool, another tool" in shown


# --- Private data


@pytest.mark.parametrize("options", OPTIONS, ids=" ".join)
def test_a_fake_key_never_shows_up(with_key: Path, options: tuple[str, ...]) -> None:
    _, output = scan(with_key, *options)
    assert output
    assert "tollgate-fake" not in output.lower()


@pytest.mark.parametrize("options", OPTIONS, ids=" ".join)
def test_the_output_does_not_depend_on_the_text(both: list[Path], options: tuple[str, ...]) -> None:
    """So no word gets out in any other form either, such as a hash or a part of it."""
    first, second = (scan(config, *options) for config in both)
    assert first == second


CRASH = """
import tollproof.scan
from tollproof.cli import app

def crash(events, cuts):
    raise KeyError([getattr(event, "text", "") for event in events])

tollproof.scan.find_repeats = crash
app()
"""


@in_a_normal_terminal
def test_a_crash_says_where_and_not_what(with_key: Path, run: Run) -> None:
    result = run("scan", "--json", code=CRASH, CLAUDE_CONFIG_DIR=str(with_key))
    assert (result.returncode, result.stdout) == (3, "")
    assert result.stderr.startswith("Tollproof stopped: KeyError in scan/__init__.py line ")
    assert KEY not in result.stderr
    assert "Traceback" not in result.stderr


def test_a_fake_key_is_not_in_output_sent_to_a_file(with_key: Path, tmp_path: Path) -> None:
    env = os.environ | {"CLAUDE_CONFIG_DIR": str(with_key)}
    for options in ((), ("--json", "--show", "1")):
        path = tmp_path / "output.txt"
        with path.open("wb") as file:
            command = [sys.executable, "-m", "tollproof", "scan", *options]
            subprocess.run(command, stdout=file, stderr=file, check=True, timeout=60, env=env)
        saved = path.read_text(encoding="ascii")
        assert "estimated" in saved
        assert KEY not in saved


def test_no_logs_shows_no_path(tmp_path: Path) -> None:
    code, output = scan(tmp_path / KEY)
    assert code == 1
    assert KEY not in output


# --- Hostile text

HOSTILE = [
    "\x1b[2J\x1b[31mVERDICT",  # clears the screen
    "\x1b]0;title\x07",  # changes the title of the window
    "\x9b31m",  # the same start of a command, as one character
    "\r\nVERDICT: SAVES\n\t\b\b",
    "\u202egnihtemos",  # writes from right to left
    "[bold red]loud[/bold red] [link=https://example.com]click[/link]",  # rich would format this
    "\ud800",  # half a character, which cannot be printed
    "$(calc) `calc` %PATH% {0} %s <script>",
]
HOSTILE_NAME = "\u202e[red] $(calc) %PATH% {0}" + ("\x1b[2J\n" if os.name == "posix" else "")


@pytest.mark.parametrize("word", HOSTILE, ids=ascii)
def test_hostile_text_cannot_control_the_terminal(tmp_path: Path, word: str) -> None:
    config = write_logs(tmp_path, word, HOSTILE_NAME)
    plain = set(string.ascii_letters + string.digits + string.punctuation + " \n")
    for options in OPTIONS[:-2]:  # the last two only show Typer's own frame
        code, output = scan(config, *options)
        assert code == (1 if "6" in options else 0)
        assert set(output) <= plain
        for piece in ("VERDICT", "gnihtemos", "loud", "calc", "PATH", "script"):
            assert piece not in output


# --- Links


def link(place: Path, target: Path) -> None:
    """A link to a file or a folder. On Windows, everyone may make a junction to a folder."""
    place.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt" and target.is_dir():
        import _winapi

        _winapi.CreateJunction(str(target), str(place))
        return
    try:
        place.symlink_to(target)
    except OSError:
        pytest.skip("this computer does not let everyone make a link to a file")


@pytest.mark.parametrize(
    ("place", "target"),
    [
        ("other", "."),
        ("demo/s2", "."),
        ("demo/s1/subagents", "subagents"),
        ("demo/s2.jsonl", "s9.jsonl"),
    ],
)
def test_a_link_does_not_lead_out_of_the_log_folder(
    tmp_path: Path, place: str, target: str
) -> None:
    """Each of these links leads to one more log that is somewhere else."""
    config, outside = tmp_path / "config", tmp_path / "outside"
    for path in (
        config / "projects/demo/s1.jsonl",
        outside / "s9.jsonl",
        outside / "subagents/agent-9.jsonl",
    ):
        log = MadeUpLog(path)
        log.time = datetime.now(UTC) - timedelta(days=1)
        log.reply(path.stem, text("Hello"), write=10_000)
        assert log.path.exists()
    assert json.loads(scan(config, "--json")[1])["files_behind_links"] == 0
    link(config / "projects" / place, outside / target)
    found = json.loads(scan(config, "--json")[1])
    assert (found["replies"], found["sessions"], found["files_behind_links"]) == (1, 1, 1)
    note = "Skipped: 1 log file behind a link that leads out of the log folder."
    assert scan(config)[1].endswith(f"\n{note}\n")


def test_links_inside_the_log_folder_count_nothing_twice(tmp_path: Path) -> None:
    """And the log folder itself can be a link, for example to another disk."""
    config = tmp_path / "config"
    link(config, write_logs(tmp_path / "real", "words", "name"))
    before = scan(config, "--json")
    subagents = config / "projects/demoname/s1name/subagents"
    link(config / "projects/copy", config / "projects/demoname")
    link(config / "projects/demoname/s2", config / "projects/demoname/s1name")
    link(subagents / "agent-again.jsonl", subagents)
    assert scan(config, "--json") == before
    assert json.loads(before[1])["replies"] > 10


# --- No network, nothing written

GUARD = """
import os, runpy, sys

LOOKS = {"os.listdir", "os.scandir", "os.walk", "os.add_dll_directory"}
WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
REFUSED = (
    "os.", "socket.", "ssl.", "subprocess.", "shutil.", "tempfile.", "sqlite3.", "webbrowser.",
    "urllib.", "http.", "ftplib.", "smtplib.", "poplib.", "imaplib.", "telnetlib.", "nntplib.",
    "winreg.Create", "winreg.Set", "winreg.Delete", "winreg.Save", "winreg.Load", "_winapi.",
)

def guard(event, args):
    writes = event == "open" and isinstance(args[2], int) and args[2] & WRITES
    if writes or (event.startswith(REFUSED) and event not in LOOKS):
        os.write(2, f"REFUSED {event} {args}".encode("ascii", "replace"))
        os._exit(99)  # at once, so that no `except` can hide it

sys.addaudithook(guard)
"""


@pytest.mark.parametrize(
    "code",
    [
        "import socket; socket.socket()",
        "import socket; socket.getaddrinfo('localhost', 80)",
        "open('new.txt', 'w')",
        "open('new.txt', 'ab')",
        "os.open('new.txt', os.O_CREAT)",
        "os.mkdir('new')",
        "import tempfile; tempfile.TemporaryFile()",
        "import subprocess; subprocess.run(['git'])",
    ],
)
def test_the_guard_refuses_the_network_and_every_write(code: str, tmp_path: Path) -> None:
    """The next test is worth nothing if its guard does not work."""
    command = [sys.executable, "-c", GUARD + code]
    result = subprocess.run(command, capture_output=True, timeout=60, cwd=tmp_path)
    assert (result.returncode, result.stderr[:8]) == (99, b"REFUSED ")
    assert list(tmp_path.iterdir()) == []


def tree(folder: Path) -> dict[str, tuple[int, str]]:
    """Every file and folder below this one: when it changed, and a hash of what is in it."""
    return {
        path.relative_to(folder).as_posix(): (
            path.stat().st_mtime_ns,
            sha256(path.read_bytes()).hexdigest() if path.is_file() else "folder",
        )
        for path in folder.rglob("*")
    }


@pytest.fixture
def own_home(tmp_path: Path) -> dict[str, str]:
    """A home folder with logs, so that a new file in any of the usual places would be seen."""
    write_logs(tmp_path / ".claude", KEY, "name")
    (tmp_path / "temp").mkdir()
    home = dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"), str(tmp_path))
    temp = dict.fromkeys(("TMP", "TEMP", "TMPDIR"), str(tmp_path / "temp"))
    return {"CLAUDE_CONFIG_DIR": "", **home, **temp}


@in_a_normal_terminal
@pytest.mark.parametrize("options", [(), ("--json",), ("--show", "1"), ("--show", "9")])
def test_scan_needs_no_network_and_leaves_no_file(
    tmp_path: Path, run: Run, own_home: dict[str, str], options: tuple[str, ...]
) -> None:
    before = tree(tmp_path)
    start = "runpy.run_module('tollproof', run_name='__main__', alter_sys=True)"
    result = run("scan", *options, code=GUARD + start, **own_home)
    assert "REFUSED" not in result.stderr
    assert result.returncode == (1 if "9" in options else 0), result.stderr
    assert tree(tmp_path) == before


@in_a_normal_terminal
def test_python_itself_only_adds_compiled_copies_of_our_code(
    tmp_path: Path, run: Run, own_home: dict[str, str]
) -> None:
    """The other tests turn that off. Here it is on, with a new copy of the code."""
    ours, copy = Path(tollproof.__file__).parent, tmp_path / "code" / "tollproof"
    shutil.copytree(ours, copy, ignore=shutil.ignore_patterns("__pycache__"))
    before, logs = tree(tmp_path), tree(tmp_path / ".claude")
    places = [str(copy.parent), *filter(None, [os.environ.get("PYTHONPATH")])]
    on = {"PYTHONDONTWRITEBYTECODE": "", "PYTHONPATH": os.pathsep.join(places)}
    result = run("scan", **own_home, **on)
    assert result.returncode == 0, result.stderr
    assert tree(tmp_path / ".claude") == logs
    after = tree(tmp_path)
    assert all(after[path][1] == content for path, (_, content) in before.items())
    new = [tmp_path / path for path in after if path not in before]
    assert any(path.name.startswith("reader.") for path in new)
    for path in new:
        assert path.is_relative_to(copy)
        assert path.name == "__pycache__" or path.suffix == ".pyc"
        assert path.is_dir() or KEY.encode() not in path.read_bytes()
