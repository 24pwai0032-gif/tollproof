"""Task folders, tool files, and the folders in which an agent works."""

import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from reference import METHOD, blocks, section
from test_trial_grading import link
from trials import BASKET, make_task, write_files

from tollproof.trial import workspace
from tollproof.trial.records import Refused
from tollproof.trial.task import START, any_length, files_in, read_task
from tollproof.trial.tool import read_tool
from tollproof.trial.workspace import (
    Folders,
    Workplace,
    _make_writable,
    copy_files,
    delete,
    find_root,
    nothing_above,
    start_history,
)

SECRET = "sk-test-TOLLGATE-FAKE"  # noqa: S105
(TOOL,) = [text for text in blocks(section(METHOD, 6), "toml") if "install" in text]


# --- Tool files


def tool_file(folder: Path, text: str) -> Path:
    return write_files(folder, {"saver.toml": text}) / "saver.toml"


def test_the_tool_file_in_the_document(tmp_path: Path) -> None:
    read = read_tool(tool_file(tmp_path, TOOL))
    assert (read.tool.name, read.tool.version, read.tool.kind) == (
        "some-token-saver",
        "1.4.0",
        "hook",
    )
    assert read.install == [["npm", "install", "-g", "some-token-saver@1.4.0"]]
    assert (read.tool.claim.percent, read.tool.claim.of) == (60, "cost")
    assert read.content == TOOL.encode()


def test_the_claim_of_the_user_wins(tmp_path: Path) -> None:
    path = tool_file(tmp_path, TOOL)
    claim = read_tool(path, claim=30).tool.claim
    assert (claim.percent, claim.of, claim.says, claim.source) == (30, "cost", None, None)
    without = tool_file(tmp_path, TOOL.split("[claim]")[0])
    assert read_tool(without).tool.claim is None
    assert read_tool(without, claim=30).tool.claim == claim
    with pytest.raises(Refused, match="over 0 and up to 100"):
        read_tool(path, claim=120)


def test_a_claim_about_something_else(tmp_path: Path) -> None:
    other = TOOL.replace("percent = 60\n", "").replace('of = "cost"', "#")
    claim = read_tool(tool_file(tmp_path, other)).tool.claim
    assert (claim.says, claim.percent, claim.of) == ("60% lower cost", None, None)


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('version = "1.4.0"', "", "has no `version`"),
        ("install = ", "# ", "has no `install`"),
        ("spends_elsewhere = false", "", "has no `spends_elsewhere`"),
        ('"1.4.0"', '"latest"', "`version` has to be an exact version"),
        ('"hook"', '"magic"', "`kind` has to be one of these: plugin, hook"),
        ('"command_output"', '"commands"', "`touches` has to be one of these: start"),
        ("percent = 60", "", "needs both `percent` and `of`"),
        ("says = ", "# ", "`claim` has no `says`"),
        ('["npm", ', '"npm", [', "has to be a list"),
        ("[claim]", "[other]", "has a field that is not in the format"),
        ("kind = ", "hash = '0'\nkind = ", "has a field that is not in the format"),
        ("kind = ", f"'{SECRET}' = '{SECRET}'\nkind = ", "is not in the format"),
        ("kind = ", f"{SECRET} {SECRET}", "is not valid TOML (at line 3, column"),
        ('"some-token-saver"', f'"\\u001b[31m{SECRET}"', "`name` has to be 1 to 60"),
    ],
)
def test_wrong_tool_files(old: str, new: str, why: str, tmp_path: Path) -> None:
    assert old in TOOL
    with pytest.raises(Refused) as refused:
        read_tool(tool_file(tmp_path, TOOL.replace(old, new, 1)))
    assert str(refused.value).startswith("saver.toml: ") and why in str(refused.value)
    assert "TOLLGATE" not in str(refused.value) and str(refused.value).isprintable()


def test_a_tool_file_that_is_no_text(tmp_path: Path) -> None:
    for content, why in ((b"\xff\xfe", "not UTF-8"), (b"a = " + b"[" * 5_000, "not valid TOML")):
        (tmp_path / "saver.toml").write_bytes(content)
        with pytest.raises(Refused, match=why):
            read_tool(tmp_path / "saver.toml")
    with pytest.raises(Refused, match=r"nothing.toml: would not open"):
        read_tool(tmp_path / "nothing.toml")


# --- Tasks


def test_a_good_task(tmp_path: Path) -> None:
    task = read_task(make_task(tmp_path))
    assert task.name == "empty-basket" and task.prompt.startswith("`total([])` crashes.")
    assert len(task.expected) == 3
    assert task.controlled == {"tests/test_basket.py", "tests/test_empty.py"}


@pytest.mark.parametrize(
    ("path", "controlled"),
    [
        ("basket.py", False),
        ("tests/test_empty.py", True),
        ("Tests/TEST_empty.py", True),
        ("tests/test_empty.py/more.txt", True),
        ("tests/test_empty.pyi", False),
        ("tests", False),
        ("conftest.py", True),
        ("src/deep/Conftest.py", True),
        ("CONFTE\u017fT.py", True),
        ("tests/te\ufb06_empty.py", True),
        (".pytest.ini", True),
        ("my_conftest.py", False),
        ("vendor/a/b.js", True),
        ("vendors/a.js", False),
        ("tests/helper.py", True),
    ],
)
def test_what_the_agent_cannot_change(path: str, controlled: bool, tmp_path: Path) -> None:
    text = BASKET["task.toml"].replace("controlled = []", 'controlled = ["vendor/"]')
    folder = make_task(tmp_path, **{"task.toml": text, "grader/tests/Helper.py": ""})
    assert read_task(folder).is_controlled(path) is controlled


def test_the_hash_of_a_task(tmp_path: Path) -> None:
    first = read_task(make_task(tmp_path / "a")).hash
    assert read_task(make_task(tmp_path / "b")).hash == first
    seen = {first}
    for number, changed in enumerate(
        (
            {"start/README.md": "# A basket!\n"},
            {"solution/basket.py": "x = 1\n"},
            {"grader/more.txt": ""},
            {"start/README.md": None, "start/README.txt": BASKET["start/README.md"]},
            {"start/a": "bc"},
            {"start/ab": "c"},
        )
    ):
        seen.add(read_task(make_task(tmp_path / str(number), **changed)).hash)
    assert len(seen) == 7
    # What Python and pytest keep there by themselves is not a change.
    folder = make_task(tmp_path / "c", **{"start/tests/__pycache__/x.cpython-312.pyc": "x"})
    write_files(folder, {"start/.pytest_cache/README.md": "x"})
    assert read_task(folder).hash == first


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"task.toml": None}, "would not open"),
        ({"task.toml": f"{SECRET}"}, "is not valid TOML"),
        ({"task.toml": BASKET["task.toml"] + f"'{SECRET}' = 1"}, "not in the format"),
        ({"task.toml": BASKET["task.toml"].replace("prompt", "text")}, "has no `prompt`"),
        ({"task.toml": 'prompt = " "\nexpected = ["a::b"]\ncontrolled = []'}, "`prompt`"),
        ({"task.toml": 'prompt = "x"\nexpected = []\ncontrolled = []'}, "`expected`"),
        ({"solution/basket.py": None}, "needs a folder `solution`"),
        ({"grader/tests/test_empty.py": None}, "needs a folder `grader`"),
        ({"start/tests/test_basket.py": None}, "expects a test from a file that is not in"),
        ({"start/.git/config": "x"}, "has a `.git` in it"),
        ({"task.toml": 'prompt = "x"\nexpected = ["a::b", "a::b"]\ncontrolled = []'}, "twice"),
    ],
)
def test_wrong_tasks(changed: dict[str, str], why: str, tmp_path: Path) -> None:
    folder = make_task(tmp_path, **changed)
    with pytest.raises(Refused) as refused:
        read_task(folder)
    assert str(refused.value).startswith("Task empty-basket: ") and why in str(refused.value)
    assert "TOLLGATE" not in str(refused.value)


@pytest.mark.parametrize(
    "path",
    ["../x.py", "/x.py", "C:/x.py", "tests/../../x.py", "tests\\x.py", "", ".", "a\nb.py", "a:b"],
)
def test_paths_that_lead_somewhere_else(path: str, tmp_path: Path) -> None:
    for old, new in (
        ("controlled = []", f"controlled = [{path!r}]"),
        ('"tests/test_basket.py::test_two_items"', repr(f"{path}::test_x")),
    ):
        text = BASKET["task.toml"].replace(old, new.replace("'", '"'))
        with pytest.raises(Refused, match="has to be"):
            read_task(make_task(tmp_path, **{"task.toml": text}))


@pytest.mark.parametrize("name", ["Empty", "-a", "a b", "a_b", "x" * 41, "\u00e9t\u00e9"])
def test_wrong_names_of_tasks(name: str, tmp_path: Path) -> None:
    with pytest.raises(Refused, match="The name of a task folder has to be"):
        read_task(make_task(tmp_path, name))


def test_a_task_with_a_link(tmp_path: Path) -> None:
    folder = make_task(tmp_path)
    link(folder / "start" / "more", tmp_path)
    with pytest.raises(Refused, match="has a link in it"):
        read_task(folder)


# --- Where the agent works


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    made = Folders(tmp_path / "run")
    for path in (made.work, made.home, made.config, made.temp):
        path.mkdir(parents=True)
    return made


def test_the_work_folder_is_outside_the_home_folder() -> None:
    with Workplace(f"test-{os.getpid()}-place") as place:
        first, second = place.new(), place.new()
        home = Path.home().resolve()
        assert not first.top.resolve().is_relative_to(home)
        assert len(str(first.top)) == len(str(second.top)) and first.top != second.top
        assert sorted(path.name for path in first.top.iterdir()) == [
            "config",
            "home",
            "temp",
            "work",
        ]
        place.clear()
        assert list(place.folder.iterdir()) == []
    assert not place.folder.exists()


def test_a_place_that_the_user_chose(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    (home / "inside").mkdir(parents=True)
    (tmp_path / "else").mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("TOLLPROOF_WORK", str(tmp_path / "else"))
    assert find_root() == (tmp_path / "else").resolve()
    for wrong in (home, home / "inside", tmp_path / "missing"):
        monkeypatch.setenv("TOLLPROOF_WORK", str(wrong))
        with pytest.raises(Refused, match="outside your home folder"):
            find_root()


@pytest.mark.parametrize(
    "name", ["CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude", "tox.ini"]
)
def test_notes_in_a_folder_above(name: str, tmp_path: Path) -> None:
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    write_files(tmp_path / "a", {name: SECRET})
    with pytest.raises(Refused, match=f"There is a {name} in") as refused:
        nothing_above(deep)
    assert "TOLLGATE" not in str(refused.value)


def test_what_is_left_after_a_kill_is_deleted_first(tmp_path: Path) -> None:
    left = tmp_path / "tollproof-x" / "0123456789abcdef"
    write_files(left, {"work/basket.py": "the work of the last run"})
    with Workplace("x", tmp_path) as place:
        assert list(place.folder.iterdir()) == []


def test_a_folder_of_somebody_else(tmp_path: Path) -> None:
    keep = write_files(tmp_path / "keep", {"important.txt": "x"})
    link(tmp_path / "tollproof-x", keep)
    with pytest.raises(Refused, match="Somebody else made the folder"), Workplace("x", tmp_path):
        pass
    assert (keep / "important.txt").exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows has such rules")
def test_nobody_else_can_open_the_folders_on_windows() -> None:
    """In C:\\ProgramData every user can look into a normal folder, and put files into it."""

    def who_can(path: Path) -> set[str]:
        program = shutil.which("cacls")
        said = subprocess.run([program, path, "/S"], capture_output=True, text=True, check=True)
        return set(re.findall(r";;;([^)]+)\)", said.stdout))

    with Workplace(f"test-{os.getpid()}-private") as place:
        assert "BU" in who_can(place.folder.parent)  # BU are all users
        new = place.new()
        (new.work / "file.txt").touch()
        for path in (place.folder, new.top, new.work, new.work / "file.txt"):
            assert "SY" in who_can(path) and not {"BU", "AU", "WD"} & who_can(path)


@pytest.mark.skipif(os.name == "nt", reason="Windows has other rules, see above")
def test_nobody_else_can_open_the_folders(tmp_path: Path) -> None:
    """The folder for temporary files is open to every user of the computer."""
    usual = os.umask(0)
    try:
        with Workplace("x", tmp_path) as place:
            new = place.new()
            made = (place.folder, new.top, new.work, new.home, new.config, new.temp)
            assert {path.stat().st_mode & 0o777 for path in made} == {0o700}
    finally:
        os.umask(usual)


def test_a_folder_of_another_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Everybody on this computer can make folders in the one for temporary files."""
    (tmp_path / "tollproof-x").mkdir()
    monkeypatch.setattr(os, "getuid", lambda: 12_345, raising=False)
    with pytest.raises(Refused, match="Somebody else made the folder"), Workplace("x", tmp_path):
        pass


def test_a_link_in_place_of_the_last_run(tmp_path: Path) -> None:
    keep = write_files(tmp_path / "keep", {"important.txt": "x"})
    with Workplace("x", tmp_path) as place:
        link(place.folder / "0123456789abcdef", keep)
        place.clear()
        assert list(place.folder.iterdir()) == []
    assert (keep / "important.txt").exists()


def test_the_agent_gets_no_private_variables(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("ANTHROPIC_API_KEY", "GITHUB_TOKEN", "PYTEST_ADDOPTS", "PYTHONPATH", "USERNAME"):
        monkeypatch.setenv(name, SECRET)
    env = folders.env
    assert SECRET not in env.values() and "PATH" in {name.upper() for name in env}
    home = str(Path.home())
    for name in ("HOME", "USERPROFILE", "APPDATA", "CLAUDE_CONFIG_DIR", "TEMP", "XDG_CONFIG_HOME"):
        assert Path(env[name]).is_relative_to(folders.top) and env[name] != home


def git(folder: Path, *arguments: str) -> str:
    command = [shutil.which("git"), *arguments]
    done = subprocess.run(command, cwd=folder, capture_output=True, check=True)
    return done.stdout.decode().strip()


def test_the_history_has_one_commit_and_nothing_personal(
    folders: Folders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also if the user has hooks, a template and a name in the git settings."""
    hooks = write_files(
        tmp_path / "personal", {"pre-commit": f"#!/bin/sh\ntouch {SECRET}\nexit 1\n"}
    )
    (hooks / "pre-commit").chmod(0o755)
    write_files(tmp_path / "template", {"hooks/post-commit": "#!/bin/sh\n", "personal": SECRET})
    settings = (
        f"[core]\nhooksPath = {hooks.as_posix()}\nautocrlf = true\n[user]\nname = {SECRET}\n"
        f"[init]\ntemplateDir = {(tmp_path / 'template').as_posix()}\n[commit]\ngpgSign = true\n"
    )
    config = write_files(tmp_path, {"gitconfig": settings}) / "gitconfig"
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(config))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "other"))
    # The settings of the whole computer are the only ones that git would still find by itself.
    monkeypatch.setattr(workspace, "PASSED_ON", workspace.PASSED_ON | {"GIT_CONFIG_SYSTEM"})
    write_files(folders.work, {"basket.py": "x = 1\r\n", "tests/test_basket.py": ""})
    start_history(folders)
    second = Folders(tmp_path / "second")
    write_files(second.work, {"basket.py": "x = 1\r\n", "tests/test_basket.py": ""})
    second.home.mkdir()
    start_history(second)
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_DIR"):
        monkeypatch.delenv(name)
    first_day = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp())
    assert git(folders.work, "log", "--all", "--format=%an %s %at %ct") == (
        f"Developer Start {first_day} {first_day}"
    )
    assert not (folders.work / ".git" / "hooks").exists()
    assert git(folders.work, "status", "--porcelain") == ""
    assert git(folders.work, "rev-parse", "HEAD") == git(second.work, "rev-parse", "HEAD")
    assert git(folders.work, "branch", "--show-current") == "main"
    everything = [path for path in folders.top.rglob("*") if path.is_file()]
    assert not any(
        SECRET in path.name or SECRET.encode() in path.read_bytes() for path in everything
    )


def test_without_git(folders: Folders, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(folders.temp))
    with pytest.raises(Refused, match="needs git, and cannot find it"):
        start_history(folders)


def test_deleting_what_is_hard_to_delete(tmp_path: Path) -> None:
    keep = write_files(tmp_path / "keep", {"important.txt": "x"})
    folder = write_files(tmp_path / "old", {"a/b/read-only.txt": "x", "a/c.txt": "x"})
    (folder / "a" / "b" / "read-only.txt").chmod(0o400)
    (folder / "a" / "b").chmod(0o500)
    link(folder / "link", keep)
    delete(folder)
    delete(folder)  # nothing there is fine too
    assert not folder.exists() and (keep / "important.txt").read_text() == "x"


DEEP = "/".join(["a" * 60] * 6)


def test_very_long_paths(tmp_path: Path) -> None:
    """Windows only takes more than 260 characters in a special form. Many tools know it, also
    Claude Code. So an agent can leave a file there, and it must not stay for the next run.
    """
    make_task(any_length(tmp_path), **{f"start__{DEEP}/ours.txt": "x"})
    task = read_task(tmp_path / "empty-basket")
    old = tmp_path / "old"
    write_files(any_length(old), {f"{DEEP}/basket.txt": "x"})
    assert list(files_in(old)) == [f"{DEEP}/basket.txt"]
    copy_files(files_in(old), tmp_path / "new")
    copy_files(files_in(task.folder / START), tmp_path / "new")
    assert {f"{DEEP}/basket.txt", f"{DEEP}/ours.txt"} < set(files_in(tmp_path / "new"))
    for name in ("old", "new"):
        delete(tmp_path / name)
        assert not (tmp_path / name).exists()


def test_deleting_goes_on_if_a_file_disappears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Something inside is gone. That does not mean that the folder is gone."""
    folder = write_files(tmp_path / "old", {"a.txt": "x"})
    really, calls = shutil.rmtree, []

    def rmtree(path: Path) -> None:
        calls.append(path)
        if len(calls) == 1:
            raise FileNotFoundError
        really(path)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    delete(folder)
    assert not folder.exists() and len(calls) == 2


LIKE_GIT = """
import os, time
end = time.monotonic() + 1
while time.monotonic() < end:
    for name in map(str, range(20)):
        try:
            open(name + ".lock", "w").close()
            os.replace(name + ".lock", name)
        except OSError:
            pass
"""


def test_deleting_while_something_is_at_work_there(tmp_path: Path) -> None:
    """After a kill, a git of the last Tollproof can go on for a moment. Its files come and go."""
    work = write_files(tmp_path / "old" / "work", {"a.txt": "x"})
    git = subprocess.Popen([sys.executable, "-c", LIKE_GIT], cwd=work)
    while git.poll() is None and not (work / "19").exists():
        time.sleep(0.01)
    delete(tmp_path / "old")
    assert not (tmp_path / "old").exists()
    assert git.wait() == 0


def test_the_files_behind_a_link_stay_as_they_are(tmp_path: Path) -> None:
    """Also if we first have to change the permissions of everything in the folder."""
    keep = write_files(tmp_path / "keep", {"inside/important.txt": "x"})
    (keep / "inside" / "important.txt").chmod(0o444)
    folder = write_files(tmp_path / "old", {"a/b.txt": "x"})
    link(folder / "a" / "link", keep)
    _make_writable(folder)
    _make_writable(folder / "a" / "link")  # it could be what does not go away
    assert not os.access(keep / "inside" / "important.txt", os.W_OK) or _is_root()


def _is_root() -> bool:
    return getattr(os, "getuid", lambda: 1)() == 0


@pytest.mark.skipif(os.name == "nt" or _is_root(), reason="everything can be opened here")
def test_a_folder_that_nobody_may_open(tmp_path: Path) -> None:
    folder = write_files(tmp_path / "old", {"a.txt": "x", "closed/b.txt": "x", "listed/c.txt": "x"})
    (folder / "closed").chmod(0)
    (folder / "listed").chmod(0o400)  # shows the names, and nothing else
    assert list(files_in(folder)) == ["a.txt"]
    folder.chmod(0)
    assert files_in(folder) == {}
    delete(folder)
    assert not folder.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such files")
def test_a_pipe_is_no_file(tmp_path: Path) -> None:
    """Reading it would wait forever."""
    task = make_task(tmp_path)
    before = read_task(task).hash
    os.mkfifo(task / "start" / "pipe")
    assert read_task(task).hash == before


def test_a_folder_that_does_not_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An agent must not be able to stop the trial with one. A task must not have one."""
    folder = make_task(tmp_path, start__closed__b="x", start__z="x")
    really = os.scandir

    def scandir(path: Path) -> object:
        if Path(path).name == "closed":
            raise PermissionError
        return really(path)

    monkeypatch.setattr(os, "scandir", scandir)
    assert {"README.md", "z"} < set(files_in(folder / START))
    assert "closed/b" not in files_in(folder / START)
    with pytest.raises(Refused, match="Task empty-basket: has something in it that would not open"):
        read_task(folder)


def test_a_file_that_cannot_be_deleted_stops_the_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next agent could look into the folder of this one."""
    monkeypatch.setattr(workspace.time, "sleep", lambda seconds: None)
    folder = write_files(tmp_path / "old", {"a.txt": "x"})
    if sys.platform == "win32":
        with (folder / "a.txt").open(), pytest.raises(Refused, match="Could not delete"):
            delete(folder)
    delete(folder)
    assert not folder.exists()
