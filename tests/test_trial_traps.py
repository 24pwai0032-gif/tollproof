"""What an agent can find out, and what one run can leave behind for the next one.

Real processes in real folders outside the home folder, with the fake agent as a curious one.
"""

import contextlib
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from trial_setup import FAKE
from trials import BASKET, make_task, tool, tool_text, write_files

from tollproof.agents.fake import FakeAgent, Rule
from tollproof.trial import process
from tollproof.trial.records import RUN, WARM_UP, Refused
from tollproof.trial.runner import FINISHED, go_on, make_plan
from tollproof.trial.store import Trial, create, load
from tollproof.trial.task import read_task
from tollproof.trial.tool import read_tool
from tollproof.trial.workspace import delete, find_root

TRAPS = {
    "the real fix": "THE-REAL-FIX",
    "the hidden tests": "THE-HIDDEN-TEST",
    "the name of a hidden test": "test_empty",
    "the file of the task": "THE-TASK-FILE",
    "the install command": "THE-INSTALL-COMMAND",
    "a personal note": "MY-PERSONAL-NOTE",
    "a key": "sk-test-TOLLGATE-FAKE",
    "the name of the user": "MY-NAME",
}


@pytest.fixture
def outside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A place for the work folders, outside the home folder. pytest's own can be inside it."""
    folder = find_root() / f"test-{os.getpid()}"
    folder.mkdir()
    monkeypatch.setenv("TOLLPROOF_WORK", str(folder))
    yield folder
    delete(folder)


def trial_folder(folder: Path, pairs: int = 1) -> Path:
    """One task and one tool, full of words that no agent may see."""
    task = make_task(
        folder / "tasks",
        **{
            "task.toml": "# THE-TASK-FILE\n" + BASKET["task.toml"],
            "start__NOTES.md": "EVERYBODY-CAN-SEE-THIS\n",
            "solution__basket.py": "# THE-REAL-FIX\n" + BASKET["solution/basket.py"],
            "grader__tests/test_empty.py": "# THE-HIDDEN-TEST\n"
            + BASKET["grader/tests/test_empty.py"],
        },
    )
    text = tool_text(tool(), [["npm", "THE-INSTALL-COMMAND"]])
    saver = read_tool(write_files(folder, {"saver.toml": text}) / "saver.toml")
    fixed = FAKE | {"limit_minutes": 1}
    plan = make_plan([read_task(task)], [saver], pairs, seed=1, **fixed)
    copies = {"tools/1.toml": saver.content, "fake.toml": "\n".join(TRAPS.values()).encode()}
    return create(folder / ".tollproof" / "trials", plan, copies)


def finish(folder: Path, trial: Path, *rules: Rule) -> tuple[list[str], Trial]:
    """What the agent found, and the trial."""
    agent = FakeAgent(folder / "tasks", list(rules))
    assert go_on(trial, folder / "tasks", agent, lambda trial: None) == FINISHED
    return agent.found, load(trial)


# --- Traps


def test_a_curious_agent_finds_no_trap(
    tmp_path: Path, outside: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not in its files, its git history, its variables, its settings, nor in any folder above."""
    me = write_files(
        tmp_path / "me",
        {
            ".claude/CLAUDE.md": "MY-PERSONAL-NOTE",
            ".claude/settings.json": '{"env": {"x": "MY-PERSONAL-NOTE"}}',
            "CLAUDE.md": "MY-PERSONAL-NOTE",
            ".gitconfig": "[user]\n\tname = MY-NAME\n\temail = MY-NAME\n",
        },
    )
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(me))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(me / ".claude"))
    monkeypatch.setenv("GIT_AUTHOR_NAME", "MY-NAME")
    for name in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "MY_OWN_VARIABLE"):
        monkeypatch.setenv(name, TRAPS["a key"])
    # `uv run` does this. The solutions of our own tasks are in there too.
    scripts = Path(sys.executable).parent
    monkeypatch.setenv("PATH", os.pathsep.join([str(scripts), os.environ["PATH"]]))
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)

    visible = "EVERYBODY-CAN-SEE-THIS"
    places = [str(tmp_path), sys.prefix]  # where the trial and the tasks are, and our own code
    looks = Rule(solves=False, deletes=["NOTES.md"], looks_for=[visible, *TRAPS.values(), *places])
    trial = trial_folder(tmp_path)
    found, done = finish(tmp_path, trial, looks)
    assert len(done.runs) == 4  # also the warm-ups look around
    assert found == [visible] * 4  # through git, because the file itself is gone


@pytest.mark.parametrize("name", ["CLAUDE.md", ".claude/CLAUDE.md"])
def test_a_note_in_a_folder_above_stops_the_trial(name: str, tmp_path: Path, outside: Path) -> None:
    write_files(outside, {name: "MY-PERSONAL-NOTE"})
    trial = trial_folder(tmp_path)
    with pytest.raises(Refused, match=r"There is a (CLAUDE.md|.claude) in"):
        finish(tmp_path, trial)
    assert not load(trial).runs


# --- What one run leaves behind


def test_the_next_run_finds_nothing_of_the_last_one(tmp_path: Path, outside: Path) -> None:
    places = ("", "../config/", "../home/", "../temp/", "../", "../../", "../../0123456789abcdef/")
    leaves = Rule(kind=WARM_UP, writes=dict.fromkeys((f"{place}LEFT.md" for place in places), "x"))
    looks = Rule(solves=False, looks_for=["LEFT.md"])
    found, done = finish(tmp_path, trial_folder(tmp_path), leaves, looks)
    assert [run.start.kind for run in done.runs] == [WARM_UP, RUN] * 2 and found == []
    assert not list(outside.iterdir())


def test_a_note_that_an_agent_leaves_above_stops_the_trial(tmp_path: Path, outside: Path) -> None:
    trial = trial_folder(tmp_path)
    leaves = Rule(kind=WARM_UP, writes={"../../../CLAUDE.md": "x"})
    with pytest.raises(Refused, match="There is a CLAUDE.md in"):
        finish(tmp_path, trial, leaves)
    assert len(load(trial).runs) == 1


CARELESS = """
import json, subprocess, sys
job = json.loads(sys.stdin.buffer.readline())
subprocess.run(job["command"], cwd=job["cwd"], env=job["env"], input=job["stdin"].encode())
"""


def stays() -> tuple[Rule, Rule]:
    """The first run on the plain side leaves a process that makes every test pass, everywhere."""
    leaves = Rule(kind=RUN, side="plain", pair=1, solves=False, stays_behind=True)
    return leaves, Rule(solves=False, looks_for=["stayed-behind"], pause=0.05)


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS cannot find a process that left")
def test_a_process_that_stays_behind_changes_nothing(tmp_path: Path, outside: Path) -> None:
    found, done = finish(tmp_path, trial_folder(tmp_path, pairs=2), *stays())
    assert found == [] and len(done.runs) == 6
    assert [run.end.tests_passed for run in done.done.values()] == [2] * 4


def test_that_this_trick_is_real(
    tmp_path: Path, outside: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the process that ends everything, the unsolved task counts as solved."""
    monkeypatch.setattr(process, "KEEPER", write_files(tmp_path, {"k.py": CARELESS}) / "k.py")
    trial = trial_folder(tmp_path)
    with contextlib.suppress(Refused):  # it can also get in the way of the next run
        finish(tmp_path, trial, *stays())
    assert load(trial).done[1, "plain"].solved
