"""The `tollproof` command: its options, its exit codes and what it says when something is wrong."""

import json
import tomllib
from datetime import UTC, datetime, timedelta
from functools import partial
from importlib.metadata import entry_points
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import Run
from logs import MadeUpLog, call, text
from typer.main import get_command
from typer.testing import CliRunner, Result

from tollproof.cli import app
from tollproof.report.terminal import MOST_ROWS

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_version_matches_pyproject(run: Run) -> None:
    expected = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
    result = run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"tollproof {expected}"


def test_help_says_what_it_is_for(run: Run) -> None:
    result = run("--help")
    assert result.returncode == 0, result.stderr
    assert "Usage: tollproof" in result.stdout
    assert "token saver" in result.stdout
    assert "scan" in result.stdout


def test_tollproof_command_starts_the_same_app() -> None:
    (command,) = entry_points(group="console_scripts", name="tollproof")
    assert command.load() is app


# --- tollproof scan


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """A config folder with a session from 20 days ago and one from today, each with a repeat."""
    now = datetime.now(UTC)
    for name, days in (("old", 20), ("new", 0.5)):
        log = MadeUpLog(tmp_path / ".claude" / "projects" / "demo" / f"{name}.jsonl")
        log.time = now - timedelta(days=days)
        for number, cached in ((1, 0), (2, 10_000)):
            read = call(f"{name}{number}", "Read", file_path="a.py")
            log.reply(f"{name}{number}", read, read=cached, write=10_000)
            log.result(f"{name}{number}", "total = 0")
        log.reply(f"{name}3", text("Done."), read=20_000, write=1_000)
        assert log.path.exists()
    return tmp_path / ".claude"


def scan(config: Path, *options: str) -> Result:
    """The command in this process, which is a lot faster than starting a new one."""
    return CliRunner().invoke(app, ["scan", *options], env={"CLAUDE_CONFIG_DIR": str(config)})


def test_scan_shows_the_last_30_days(config: Path, run: Run) -> None:
    result = run("scan", CLAUDE_CONFIG_DIR=str(config))
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.startswith("Tollproof scan   last 30 days   2 sessions   ")
    assert "Same file read again, same result" in result.stdout


def test_it_says_that_it_is_reading_only_in_a_terminal(
    config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading a gigabyte takes about ten seconds. Output sent to a file stays clean."""
    assert scan(config, "--json").stderr == ""
    terminal = SimpleNamespace(stderr=SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("tollproof.cli.sys", terminal)
    result = scan(config, "--json")
    assert result.stderr == "Reading your Claude Code logs...\n"
    assert json.loads(result.stdout)["replies"] == 6


def test_output_works_on_an_old_code_page(config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows writes to a file with one that lacks most characters. That must never be an error."""
    log = MadeUpLog(config / "projects" / "demo" / "arabic.jsonl")
    log.time = datetime.now(UTC) - timedelta(days=1)
    log.reply(1, text("Hello"), write=10_000, model="claude-opus-\u0665-\u0666")
    assert log.path.exists()
    start = partial(CliRunner(charset="cp1252").invoke, app, ["scan"])
    result = start(env={"CLAUDE_CONFIG_DIR": str(config)})
    assert (result.exit_code, result.exception) == (0, None)
    assert "1 reply without a known price (another model)" in " ".join(result.stdout.split())

    monkeypatch.setattr("tollproof.report.terminal.report", lambda found: "3 \u0665 \u20ac")
    result = start(env={"CLAUDE_CONFIG_DIR": str(config)})
    assert (result.exit_code, result.stdout) == (0, "3 \\u0665 \\u20ac\n")


def test_days(config: Path) -> None:
    assert json.loads(scan(config, "--json").stdout)["replies"] == 6
    recent = scan(config, "--json", "--days", "7")
    assert (recent.exit_code, json.loads(recent.stdout)["replies"]) == (0, 3)
    assert "last 7 days   1 session " in scan(config, "--days", "7").stdout


def test_show(config: Path) -> None:
    result = scan(config, "--show", "1")
    assert result.exit_code == 0
    assert result.stdout.startswith("Same file read again, same result   last 30 days   2 times")
    events = json.loads(scan(config, "--show", "1", "--json").stdout)["events"]
    assert [event["tools"] for event in events] == [["Read"], ["Read"]]


def test_every_place_says_that_show_has_a_limit() -> None:
    (show,) = [
        option for option in get_command(app).commands["scan"].params if option.name == "show"
    ]
    readme = PYPROJECT.with_name("README.md").read_text(encoding="utf-8")
    (line,) = [line for line in readme.splitlines() if line.startswith("- `--show 1`")]
    for place in (show.help, line):
        assert f"the {MOST_ROWS} most expensive times" in place
        assert "--json" in place


def test_show_of_a_leak_that_is_not_there(config: Path) -> None:
    result = scan(config, "--show", "2")
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == "There is no leak 2. This scan found 1.\n"
    result = scan(config, "--show", "2", "--json")
    assert result.exit_code == 1
    assert "events" not in json.loads(result.stdout)


@pytest.mark.parametrize("options", [("--days", "0"), ("--days", "3651"), ("--show", "0")])
def test_impossible_numbers_are_refused(config: Path, options: tuple[str, str]) -> None:
    result = scan(config, *options)
    assert (result.exit_code, result.stdout) == (2, "")


def test_no_logs(tmp_path: Path) -> None:
    result = scan(tmp_path / "nothing", "--days", "7")
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == (
        "No replies from the last 7 days in the Claude Code logs of CLAUDE_CONFIG_DIR.\n"
    )
    result = scan(tmp_path / "nothing", "--json")
    assert result.exit_code == 1
    assert json.loads(result.stdout)["replies"] == 0


def test_no_replies_says_what_was_skipped(tmp_path: Path) -> None:
    """Otherwise a log that nobody can read looks the same as no log."""
    log = MadeUpLog(tmp_path / "projects" / "demo" / "s1.jsonl")
    log.raw("broken")
    log.raw("[1, 2]")
    assert log.path.exists()
    (tmp_path / "projects" / "demo" / "s2.jsonl").mkdir()
    for options in ((), ("--json",), ("--show", "1")):
        result = scan(tmp_path, *options)
        assert result.exit_code == 1
        assert result.stderr.splitlines() == [
            "No replies from the last 30 days in the Claude Code logs of CLAUDE_CONFIG_DIR.",
            "Skipped: 2 lines, broken or of a kind that Tollproof does not know.",
            "Skipped: 1 log file that would not open.",
        ]


@pytest.mark.parametrize("variable", [None, ""])
def test_the_normal_folder(
    config: Path, monkeypatch: pytest.MonkeyPatch, variable: str | None
) -> None:
    """Without CLAUDE_CONFIG_DIR, or with an empty one, the logs are in `~/.claude`."""
    env = {"CLAUDE_CONFIG_DIR": variable}
    monkeypatch.setattr(Path, "home", lambda: config.parent)
    assert CliRunner().invoke(app, ["scan"], env=env).exit_code == 0
    monkeypatch.setattr(Path, "home", lambda: config)
    result = CliRunner().invoke(app, ["scan"], env=env)
    assert result.stderr == (
        "No replies from the last 30 days in the Claude Code logs of ~/.claude.\n"
    )
