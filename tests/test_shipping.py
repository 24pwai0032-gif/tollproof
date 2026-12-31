"""What docs/SECURITY.md section 6 asks for: the license, the package, the workflows, the reports.

Workflows are read as plain text, because Python cannot read YAML without another package.
`tests/try_install.py` is the other half. It builds the package and installs it.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tomllib
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from try_install import IN_THE_SOURCE, IN_THE_WHEEL, OUR_FILES, TASK_FILES, check_what_is_shipped
from typer.main import get_command

from tollproof.cli import app
from tollproof.report.terminal import MOST_ROWS, as_json
from tollproof.scan import scan

ROOT = Path(__file__).parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
GITHUB = ROOT / ".github"
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
WORKFLOWS = {path.name: path.read_text(encoding="utf-8") for path in GITHUB.glob("workflows/*")}


def jobs(workflow: str) -> dict[str, str]:
    """The text of every job."""
    parts = re.split(r"^  ([\w-]+):\n", WORKFLOWS[workflow].split("\njobs:\n")[1], flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


# --- The license and the package


def test_the_license_is_the_official_text() -> None:
    text = (ROOT / "LICENSE").read_bytes()
    official = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    assert hashlib.sha256(text).hexdigest() == official
    assert (PROJECT["license"], PROJECT["license-files"]) == ("Apache-2.0", ["LICENSE"])


def test_only_typer_is_needed_to_run_it() -> None:
    """CLAUDE.md allows no other. A new one needs a decision, not only a line in a file."""
    assert [re.split(r"[<>=~! ]", name)[0] for name in PROJECT["dependencies"]] == ["typer"]


def build(folder: Path, *in_wheel: str, in_source: tuple[str, ...] = (), without: str = "") -> list:
    """An empty copy of the package that we ship, with these files added or left out."""
    name = f"tollproof-{PROJECT['version']}"
    wheel, source = folder / f"{name}-py3-none-any.whl", folder / f"{name}.tar.gz"
    with zipfile.ZipFile(wheel, "w") as archive:
        info = [f"{name}.dist-info/{file}" for file in IN_THE_WHEEL]
        for file in {*OUR_FILES, *info, *in_wheel} - {without}:
            archive.writestr(file, "")
    with tarfile.open(source, "w:gz") as archive:
        ours = {*OUR_FILES.values(), *IN_THE_SOURCE, *in_source}
        for file in ours - {OUR_FILES.get(without)}:
            archive.addfile(tarfile.TarInfo(f"{name}/{file}"))
    return [wheel, source]


def test_the_package_may_only_hold_the_files_on_the_list(tmp_path: Path) -> None:
    """Somebody can leave a log or some notes in our source folder. The build takes them along."""
    check_what_is_shipped(*build(tmp_path))
    names = ("debug.log", "logs/s1.jsonl", "notes.py", "starter_tasks/room-gaps/start/notes.md")
    for planted in (f"tollproof/{name}" for name in names):
        with pytest.raises(AssertionError, match=planted):
            check_what_is_shipped(*build(tmp_path, planted))
        with pytest.raises(AssertionError, match=f"src/{planted}"):
            check_what_is_shipped(*build(tmp_path, in_source=(f"src/{planted}",)))
    for lost in ("tollproof/logs/prices.toml", f"tollproof/{TASK_FILES[0]}"):
        with pytest.raises(AssertionError, match=lost):
            check_what_is_shipped(*build(tmp_path, without=lost))


def test_the_list_is_what_is_in_our_folders() -> None:
    """So a file that does not belong there makes a test fail before anyone builds a package."""
    paths = [*(ROOT / "src").rglob("*"), *(ROOT / "starter_tasks").rglob("*")]
    files = [path for path in paths if path.is_file() and path.suffix != ".pyc"]
    assert {path.relative_to(ROOT).as_posix() for path in files} == set(OUR_FILES.values())


# --- The workflows


def test_workflows_are_the_ones_we_know() -> None:
    assert set(WORKFLOWS) == {"ci.yml", "release.yml"}
    assert set(jobs("release.yml")) == {"test", "build", "publish"}


@pytest.mark.parametrize("name", WORKFLOWS)
def test_every_action_is_pinned_to_an_exact_commit(name: str) -> None:
    actions = re.findall(r"uses: (.+)", WORKFLOWS[name])
    assert actions
    for action in actions:
        ours = action.startswith("./.github/workflows/")
        assert ours or re.fullmatch(r"[\w-]+/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", action)


def test_all_workflows_use_the_same_version_of_an_action() -> None:
    actions = re.findall(r"uses: ([\w-]+/[\w-]+)@(.+)", "\n".join(WORKFLOWS.values()))
    assert len(dict(actions)) == len(set(actions))
    assert len(set(re.findall(r'^ +version: (".+")', "\n".join(WORKFLOWS.values()), re.M))) == 1


@pytest.mark.parametrize("name", WORKFLOWS)
def test_no_workflow_has_a_login(name: str) -> None:
    text = WORKFLOWS[name]
    assert not re.search(r"\bsecrets[.:[]|password|api-token|GITHUB_TOKEN|github\.token", text)
    checkouts = re.findall(r"uses: actions/checkout@.+\n((?: {8,}.+\n)*)", text)
    assert checkouts and all("persist-credentials: false" in options for options in checkouts)


def test_only_the_publish_job_can_sign_in_to_pypi() -> None:
    for name in WORKFLOWS:
        head = WORKFLOWS[name].split("\njobs:\n")[0]
        assert re.search(r"^permissions:(?: \{\}|\n  contents: read)$", head, re.M)
        assert ": write" not in head
        for job, text in jobs(name).items():
            rights = re.findall(r"^ +([\w-]+): write", text, re.M)
            assert rights == (["id-token"] if job == "publish" else [])


def test_no_code_of_a_package_runs_next_to_the_pypi_login() -> None:
    publish = jobs("release.yml")["publish"]
    actions = re.findall(r"uses: ([\w-]+/[\w-]+)@", publish)
    assert actions == ["actions/download-artifact", "pypa/gh-action-pypi-publish"]
    assert "run:" not in publish
    assert "name: pypi\n" in publish  # an environment, so that the user can ask for a click first


def test_a_release_needs_a_tag_and_every_check() -> None:
    triggers = re.search(r"^on:\n((?:  .*\n)+)", WORKFLOWS["release.yml"], re.M)[1]
    assert re.findall(r"^ +([\w-]+):", triggers, re.M) == ["push", "tags"]
    needed = jobs("release.yml")
    assert "uses: ./.github/workflows/ci.yml" in needed["test"]
    assert "needs: test\n" in needed["build"]
    assert "GITHUB_REF_NAME" in needed["build"]  # the tag must say the same version
    assert "needs: build\n" in needed["publish"]


def test_ci_covers_every_system_and_the_oldest_python() -> None:
    test = jobs("ci.yml")["test"]
    for system in ("ubuntu-latest", "windows-latest", "macos-latest"):
        assert system in test
    oldest = PROJECT["requires-python"].removeprefix(">=")
    assert re.search(r'python: \["([\d.]+)"', test)[1] == oldest
    for step in ("python -m pytest", "ruff check", "python tests/try_install.py"):
        assert step in test


def test_ci_looks_for_known_holes_and_for_secrets() -> None:
    scans = jobs("ci.yml")["scans"]
    assert "uv audit --locked" in scans
    assert re.search(r'gitleaks git [^#]*--log-opts="--all [^"]+" --redact ', scans)
    assert "fetch-depth: 0" in scans  # without it there is no history to look at
    assert re.search(r"SHA256: [0-9a-f]{64}\n", scans) and "sha256sum --check" in scans
    assert "schedule:" in WORKFLOWS["ci.yml"]  # new holes are found in old versions too


def test_the_search_for_secrets_looks_into_merges(tmp_path: Path) -> None:
    """A merge can add a line that none of its parents has. Without an option, git hides it."""
    options = re.search(r'--log-opts="([^"]+)"', jobs("ci.yml")["scans"])[1].split()
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": str(tmp_path / "none"), "GIT_CONFIG_NOSYSTEM": "1"}
    for who in ("AUTHOR", "COMMITTER"):
        env |= {f"GIT_{who}_NAME": "test", f"GIT_{who}_EMAIL": "test@example.invalid"}

    def git(*command: str) -> str:
        result = subprocess.run(
            [shutil.which("git"), *command], cwd=tmp_path, env=env, capture_output=True, check=True
        )
        return result.stdout.decode()

    def commit(name: str) -> None:
        (tmp_path / name).write_text(f"added by {name}", encoding="utf-8")
        git("add", name)
        git("commit", "--quiet", "--message", name)

    git("init", "--quiet", "--initial-branch=main")
    commit("first")
    git("switch", "--quiet", "--create", "side")
    commit("side")
    git("switch", "--quiet", "main")
    commit("second")
    git("merge", "--quiet", "--no-commit", "side")
    commit("merge")
    # This is how gitleaks reads a history: it adds the options to `git log -p -U0`. It only knows
    # normal changes, with one plus. The `--cc` of git shows a merge with two.
    names = ("first", "side", "second", "merge")
    assert all(f"\n+added by {name}" in git("log", "-p", "-U0", *options) for name in names)
    assert "+added by merge" not in git("log", "-p", "-U0", "--all")


# --- What strangers read


def test_the_readme_shows_the_real_report() -> None:
    """The plan's example is compared with the real report in tests/test_report.py."""
    plan = (ROOT / "docs" / "PLAN.md").read_text(encoding="utf-8")
    example = plan.split("$ uvx tollproof scan\n\n")[1].split("```")[0]
    before, after = README.split(f"```\n{example}```")
    assert before.endswith("An example, with made-up numbers:\n\n")
    assert "## What it cannot tell you" in after


def test_the_readme_says_when_a_ceiling_holds() -> None:
    """It is not a strict limit: docs/METHOD.md section 4 says when a tool can save more."""
    ceiling = README.split('**"At most" is a ceiling, not a saving.**')[1].split("**Leaks**")[0]
    assert "the same steps with the same model, prices and cache" in ceiling
    assert "Haiku 5.5 costs 5 times as much for prompts over 100,000 tokens" in ceiling


def test_nobody_is_told_that_a_file_did_not_change() -> None:
    """The logs cannot show that: docs/METHOD.md section 5. A file can change and change back."""
    texts = [README, *(path.read_text("utf-8") for path in GITHUB.rglob("*.*") if path.is_file())]
    texts += [path.read_text("utf-8") for path in (ROOT / "src" / "tollproof").rglob("*.py")]
    assert not [text for text in texts if "unchanged" in text]
    (leaks,) = [line for line in README.splitlines() if line.startswith("**Leaks**")]
    assert "with the same result" in leaks


def test_the_readme_only_names_commands_and_options_that_exist() -> None:
    commands = get_command(app).commands
    assert set(re.findall(r"tollproof ([a-z]+)", README)) <= {*commands, "launcher", "python"}
    options = {name for option in commands["scan"].params for name in option.opts}
    named = set(re.findall(r"(?<![\w-])--[a-z-]+", README))
    assert {"--show", "--days", "--json"} <= named <= options | {"--from", "--no-managed-python"}
    assert f"the {MOST_ROWS} most expensive times" in README
    assert f"Python {PROJECT['requires-python'].removeprefix('>=')} or newer" in README


def test_people_with_smart_app_control_get_two_ways_around_it() -> None:
    """Windows can also block the Python that uv downloads. tests/try_install.py tries both ways."""
    help_for_them = README.split("An Application Control policy has blocked this file")[1]
    help_for_them = help_for_them.split("\n## ")[0]
    assert "\nuvx --from tollproof python -m tollproof scan\n" in help_for_them
    assert "write `uvx --no-managed-python` instead of `uvx`" in help_for_them
    assert "https://www.python.org/downloads/" in help_for_them


def shape(value: Any) -> Any:
    """The same names, with only the kind of every value."""
    if isinstance(value, dict):
        return {name: shape(part) for name, part in value.items()}
    return "number" if isinstance(value, int | float) else value


def test_people_are_told_exactly_what_they_send() -> None:
    said = (
        "counts, tokens, estimated dollars, the time of the oldest reply, and the names of "
        "Claude models that it could not price. Nothing else in it comes from your logs."
    )
    for name in ("README.md", "docs/PLAN.md", ".github/ISSUE_TEMPLATE/scan-numbers.yml"):
        assert said in (ROOT / name).read_text(encoding="utf-8"), name

    shapes, models = [], set()
    for case in (ROOT / "tests" / "fixtures").iterdir():
        if case.is_dir():
            numbers = json.loads(as_json(scan(case, 3650)))
            if since := numbers.pop("since"):
                datetime.fromisoformat(since)
            models.update(numbers.pop("models_without_price"))
            shapes.append(shape(numbers))
    assert models == {"another model", "claude-opus-5-6"}  # not in our table, and in fast mode
    assert len(shapes) == 70 and all(each == shapes[0] for each in shapes)
    ours = {"tollproof": PROJECT["version"], "label": "estimated"}
    assert {name: shapes[0][name] for name in ours} == ours
    assert set(re.findall(r": '([^']+)'", str(shapes[0]))) == {"number", *ours.values()}


def test_security_problems_can_be_reported_in_private() -> None:
    policy = (GITHUB / "SECURITY.md").read_text(encoding="utf-8")
    assert f"({PROJECT['urls']['Source']}/security/advisories/new)" in policy
    assert "Never send real log lines" in policy
    # GitHub has that form only for public repositories, and only once it is turned on.
    assert "If that form does not open, open a normal issue" in policy


def test_nobody_hears_of_the_project_before_they_can_report_in_private() -> None:
    plan = (ROOT / "docs" / "PLAN.md").read_text(encoding="utf-8")
    steps = plan.split("the user does this once:**\n")[1].split("\n\n")[0].splitlines()
    (public,) = [n for n, step in enumerate(steps) if "ake the repository public" in step]
    (release,) = [n for n, step in enumerate(steps) if "Push the tag" in step]
    assert "Right after that, turn on private vulnerability reporting" in steps[public]
    assert public < release
    assert plan.index("Push the tag") < plan.index("Send at least 5 people the message")


def test_nobody_is_asked_for_a_command_that_they_do_not_have() -> None:
    """`uvx tollproof scan` does not install a `tollproof` command."""
    for path in (GITHUB / "SECURITY.md", *GITHUB.glob("ISSUE_TEMPLATE/*.yml")):
        text = path.read_text(encoding="utf-8")
        assert "`uvx tollproof " in text, path.name
        assert not re.search(r"`(python -m )?tollproof ", text), path.name


def test_links_to_our_own_repository_lead_somewhere() -> None:
    home = PROJECT["urls"]["Source"]
    files = [ROOT / "README.md", ROOT / "pyproject.toml", *GITHUB.rglob("*.*")]
    links = [
        link
        for path in files
        if path.is_file()
        for link in re.findall(r"https://[\w./#-]*tollproof[\w./#-]*", path.read_text("utf-8"))
    ]
    assert len(links) > 5
    known = {home, f"{home}/issues", f"{home}/issues/new/choose", f"{home}/security/advisories/new"}
    known.add("https://pypi.org/p/tollproof")
    for link in links:
        path = link.removeprefix(f"{home}/blob/main/")
        assert link in known or (path != link and (ROOT / path).is_file()), link


def test_nobody_is_asked_for_real_log_lines() -> None:
    forms = {path.name: path.read_text("utf-8") for path in GITHUB.glob("ISSUE_TEMPLATE/*.yml")}
    assert set(forms) == {"problem.yml", "scan-numbers.yml"}
    assert "Never paste lines from a log" in forms["problem.yml"]
    numbers = forms["scan-numbers.yml"]
    assert "tollproof scan --json" in numbers
    assert "public" in numbers and "required: true" in numbers.split("id: permission")[1]
    assert "Without `--days` and `--show`" in numbers and "only once" in numbers
