"""Installs Tollproof the way a stranger does, and checks that it works.

It builds the package and installs it in new folders outside the repository, with the packages that
people get today instead of the ones in our lock file. That needs the internet, so pytest does not
run it. CI does, on every system.

    uv run python tests/try_install.py
"""

import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parents[1]
CASE = ROOT / "tests" / "fixtures" / "worked"
UV = os.environ.get("UV", "uv")
# Smart App Control on Windows stops launchers that are not signed. The README says what to do then.
BLOCKED = "Application Control policy has blocked this file"

# Every file that the package may hold. A new one needs a line here, because the build takes along
# whatever lies in our source folder, also a log that somebody left there.
OUR_CODE = [
    "tollproof/__init__.py",
    "tollproof/__main__.py",
    "tollproof/agents/__init__.py",
    "tollproof/agents/fake.py",
    "tollproof/agents/fake_process.py",
    "tollproof/cli.py",
    "tollproof/logs/__init__.py",
    "tollproof/logs/prices.py",
    "tollproof/logs/prices.toml",
    "tollproof/logs/reader.py",
    "tollproof/names.py",
    "tollproof/report/__init__.py",
    "tollproof/report/terminal.py",
    "tollproof/report/text.py",
    "tollproof/report/trial.py",
    "tollproof/scan/__init__.py",
    "tollproof/scan/ceiling.py",
    "tollproof/scan/leaks.py",
    "tollproof/scan/split.py",
    "tollproof/trial/__init__.py",
    "tollproof/trial/commands.py",
    "tollproof/trial/grading.py",
    "tollproof/trial/keeper.py",
    "tollproof/trial/process.py",
    "tollproof/trial/records.py",
    "tollproof/trial/run_tests.py",
    "tollproof/trial/runner.py",
    "tollproof/trial/stats.py",
    "tollproof/trial/store.py",
    "tollproof/trial/task.py",
    "tollproof/trial/tool.py",
    "tollproof/trial/verdict.py",
    "tollproof/trial/workspace.py",
]
# For every starter task: a file that is fine, the one that the solution replaces, the tests that
# the agent can see, and the hidden ones.
STARTER_TASKS = [
    ("badge-roster", "badges", "roster_file", "test_badges", "test_quoted_fields"),
    ("bin-labels", "warehouse_bins", "pick_sheet", "test_pick_sheet", "test_label_order"),
    ("monthly-visits", "visit_plan", "visits", "test_visits", "test_short_months"),
    ("notice-template", "bulletin", "notice_text", "test_notices", "test_literal_text"),
    ("playlist-undo", "track_info", "music_queue", "test_playlist", "test_undo"),
    ("print-profiles", "print_presets", "print_job", "test_profiles", "test_nested_settings"),
    ("room-gaps", "time_span", "free_room", "test_room", "test_overlaps"),
    ("shared-discount", "receipt", "vouchers", "test_receipts", "test_spare_cents"),
    ("stock-pick", "pick_list", "stockroom", "test_stockroom", "test_rejected_picks"),
    ("trail-readings", "trail_chart", "elevation", "test_elevation", "test_interpolation"),
]
TASK_FILES = [
    f"starter_tasks/{task}/{file}"
    for task, fine, broken, visible, hidden in STARTER_TASKS
    for file in (
        "task.toml",
        f"start/{fine}.py",
        f"start/{broken}.py",
        f"start/tests/{visible}.py",
        f"grader/tests/{hidden}.py",
        f"solution/{broken}.py",
    )
]
# The name of each file in the wheel, and where the source has it.
OUR_FILES = {name: f"src/{name}" for name in OUR_CODE}
OUR_FILES |= {f"tollproof/{name}": name for name in TASK_FILES}
IN_THE_WHEEL = ["METADATA", "WHEEL", "RECORD", "entry_points.txt", "licenses/LICENSE"]
IN_THE_SOURCE = ["LICENSE", "README.md", "pyproject.toml", "PKG-INFO", ".gitignore"]

TOOL = """
name = "some-token-saver"
version = "1.4.0"
kind = "hook"
touches = ["command_output"]
changes = []
spends_elsewhere = false
install = []
"""


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder).resolve()
        run("build", "--quiet", "--out-dir", temp / "dist", ROOT, cwd=ROOT)
        (wheel,), (source,) = temp.glob("dist/*.whl"), temp.glob("dist/*.tar.gz")
        check_what_is_shipped(wheel, source)
        print(f"ok       {wheel.name} holds our code, our tasks, the license and nothing else")
        # From here on, nothing of our own setup may help: no settings and no earlier downloads.
        os.environ |= {"UV_NO_CONFIG": "1", "UV_CACHE_DIR": str(temp / "cache")}

        logs = temp / "claude"
        (logs / "projects" / "demo").mkdir(parents=True)
        log = (CASE / "demo" / "s1.jsonl").read_bytes()
        (logs / "projects" / "demo" / "s1.jsonl").write_bytes(log)

        ways = {
            # A trial needs pytest, and the package does not bring it along.
            "uvx": lambda here: ["tool", "run", "--with", "pytest", "--from", wheel, "tollproof"],
            "uvx, without the launcher": lambda here: (
                ["tool", "run", "--with", "pytest", "--from", wheel, "python", "-m", "tollproof"]
            ),
            "pip": lambda here: with_pip(here, wheel),
            "the oldest packages we allow": lambda here: with_oldest(here, wheel),
        }
        if os.name == "nt" and "CI" not in os.environ:  # GitHub has no Python of its own that fits
            ways["uvx, with a Python that is not from uv"] = lambda here: [
                *("tool", "run", "--no-managed-python", "--with", "pytest", "--from", wheel),
                *("python", "-m", "tollproof"),
            ]
        with ThreadPoolExecutor(max_workers=2) as pool:
            tries = {way: pool.submit(try_it, how, temp, logs) for way, how in ways.items()}
        said = {way: tried.result() for way, tried in tries.items()}
        for way, problem in said.items():
            print(f"{'BLOCKED' if problem == BLOCKED else 'FAILED' if problem else 'ok':<8} {way}")
            if problem and problem != BLOCKED:
                print(problem)

        left = [path for path in logs.rglob("*") if path.is_file()]
        assert left == [logs / "projects" / "demo" / "s1.jsonl"] and left[0].read_bytes() == log
        print("ok       no file was added to the logs or changed there")
    # Only one way may be blocked, and only on a PC where Windows does that.
    problems = {way: problem for way, problem in said.items() if problem}
    return 0 if not problems or (problems == {"uvx": BLOCKED} and "CI" not in os.environ) else 1


def check_what_is_shipped(wheel: Path, source: Path) -> None:
    """Compare both files with the lists above. Never with the folder that they were built from."""
    info = wheel.name.removesuffix("-py3-none-any.whl") + ".dist-info"
    with zipfile.ZipFile(wheel) as package:
        wrong = {*OUR_FILES, *(f"{info}/{name}" for name in IN_THE_WHEEL)} ^ {*package.namelist()}
    assert not wrong, f"The wheel has too much or too little: {sorted(wrong)}"
    with tarfile.open(source) as package:
        names = {name.partition("/")[2] for name in package.getnames()}
    wrong = {*OUR_FILES.values(), *IN_THE_SOURCE} ^ names
    assert not wrong, f"The source archive has too much or too little: {sorted(wrong)}"


def try_it(how, temp: Path, logs: Path) -> str:
    """Scan the made-up log and compare the total with the one worked out by hand. Then run a trial
    with two of the starter tasks and the made-up agent, which solves them and costs nothing."""
    here = Path(tempfile.mkdtemp(dir=temp))
    try:
        command, more = how(here), {"CLAUDE_CONFIG_DIR": str(logs)}
        empty = here / "empty"
        empty.mkdir()
        run(*command, "scan", "--help", cwd=empty, **more)
        report = run(*command, "scan", "--days", "3650", cwd=empty, **more)
        numbers = json.loads(run(*command, "scan", "--days", "3650", "--json", cwd=empty, **more))
        by_hand = sum(json.loads((CASE / "expected.json").read_text("utf-8"))["spend"].values())
        assert "WHERE IT GOES" in report
        assert abs(numbers["total_spend"] - by_hand) < 1e-9, numbers["total_spend"]
        assert not list(empty.iterdir()), "it left a file behind"

        (empty / "saver.toml").write_text(TOOL, encoding="utf-8")
        options = ("--tool", "saver.toml", "--agent", "fake", "--pairs", "2", "--yes")
        report = run(*command, "trial", "run", *options, cwd=empty)
        trial = json.loads(run(*command, "trial", "show", "--json", cwd=empty))
        assert "MADE UP" in report and "VERDICT" in report
        assert (trial["tasks_from"], len(trial["tasks"])) == ("starter", 2), trial["tasks"]
        assert [each["solved"] for each in trial["results"]] == [{"plain": "1", "tool": "1"}]
        assert {each.name for each in empty.iterdir()} == {"saver.toml", ".tollproof"}
    except (AssertionError, RuntimeError) as problem:
        return BLOCKED if BLOCKED in str(problem) else f"{type(problem).__name__}: {problem}"
    return ""


def with_pip(here: Path, wheel: Path) -> list:
    # `python -m venv` gives the same, but it needs a minute on a slow PC.
    run("venv", "--quiet", "--seed", here / "env", cwd=here)
    python = python_in(here / "env")
    run(python, "-m", "pip", "install", "--quiet", wheel, "pytest", cwd=here)
    return [python, "-m", "tollproof"]


def with_oldest(here: Path, wheel: Path) -> list:
    run("venv", "--quiet", here / "env", cwd=here)
    python = python_in(here / "env")
    run("pip", "install", "--quiet", "--resolution", "lowest-direct", "-p", python, wheel, cwd=here)
    run("pip", "install", "--quiet", "-p", python, "pytest", cwd=here)
    return [python, "-m", "tollproof"]


def python_in(env: Path) -> Path:
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run(first, *command, cwd: Path, **more: str) -> str:
    """Run uv, or a Python if the first part is a path, without the environment of this project."""
    ours = ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONIOENCODING", "PIP_CONFIG_FILE")
    env = {name: value for name, value in os.environ.items() if name not in ours} | more
    path = env["PATH"].split(os.pathsep)
    env["PATH"] = os.pathsep.join(part for part in path if not Path(part).is_relative_to(ROOT))
    start = [first] if Path(first).is_absolute() else [UV, first]
    result = subprocess.run(
        [str(part) for part in [*start, *command]],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=cwd,
        timeout=300,
    )
    if result.returncode:
        raise RuntimeError(f"{first} {command[:2]}: {result.stderr[-1500:]}")
    return result.stdout


if __name__ == "__main__":
    sys.exit(main())
