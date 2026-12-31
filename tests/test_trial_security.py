"""The Phase 3 tests from the end of docs/SECURITY.md that are about private text in a trial.

The other two are in test_trial_kills.py and test_trial_runner.py (no lost run, and the cap), and
in test_trial_grading.py and test_trial_traps.py (cheating, and what one run leaves behind).
"""

import json
from pathlib import Path

import pytest
from trials import BASKET, claim, make_task, tool, tool_text, write_files
from typer.testing import CliRunner

from tollproof.cli import app
from tollproof.trial.records import from_json

KEY = "sk-test-TOLLGATE-FAKE"
PRIVATE_NAME = "my-secret-customer"  # a name that a task of the user's own can have


@pytest.fixture(scope="module")
def shown(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """A whole trial with a fake key everywhere: what is saved, and what is printed."""
    with pytest.MonkeyPatch.context() as patch:
        folder = tmp_path_factory.mktemp("trial")
        patch.chdir(folder)
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "MY_VARIABLE", KEY):
            patch.setenv(name, KEY)
        solution = f"# {KEY}\n" + BASKET["solution/basket.py"]
        make_task(
            folder / ".tollproof" / "tasks",
            PRIVATE_NAME,
            **{
                "task.toml": f"# {KEY}\n" + BASKET["task.toml"].replace("Please", KEY),
                f"start__{KEY}.md": KEY,
                f"grader__tests/test_{KEY}.py": f"# {KEY}\n",
                "solution__basket.py": f"import sys\nprint({KEY!r}, file=sys.stderr)\n" + solution,
            },
        )
        said = claim(60) | {"says": "60% lower cost", "source": "https://example.com"}
        text = tool_text(tool(claim=said), [["npm", "install", f"--key={KEY}"]])
        # The agent prints the key, writes it into files, and its tools are called like it.
        rules = f"""
            [[rule]]
            uses = ["Bash", "mcp__{KEY}__{KEY}", "{KEY}", "{KEY.title().replace("-", "")}"]
            looks_for = ["{KEY}"]
            writes = {{"{KEY}.txt" = "{KEY}", "conftest.py" = "print('{KEY}')"}}
        """
        write_files(folder, {"saver.toml": text, "mine.toml": rules})
        options = "--tool saver.toml --agent fake --fake mine.toml --pairs 1 --yes".split()

        def printed(*command: str) -> str:
            result = CliRunner().invoke(app, ["trial", *command])
            assert result.exit_code == 0, result.stderr
            return result.stdout + result.stderr

        found = {"run": printed("run", *options)}
        found |= {"show": printed("show"), "--json": printed("show", "--json")}
        (trial,) = folder.glob(".tollproof/trials/*")
        found |= {name: (trial / name).read_text() for name in ("plan.json", "runs.jsonl")}
        with (trial / "runs.jsonl").open("a") as file:
            file.write(json.dumps({"line": KEY, KEY: KEY}) + "\n")
        broken = CliRunner().invoke(app, ["trial", "show"])
        assert broken.exit_code == 1
        return found | {"an error": broken.stdout + broken.stderr}


PLACES = ("run", "show", "--json", "plan.json", "runs.jsonl", "an error")


def test_the_key_was_really_there(shown: dict[str, str]) -> None:
    """Without this, the tests below could pass because there was nothing to show."""
    assert set(shown) == set(PLACES)
    ends = [from_json(line) for line in shown["runs.jsonl"].splitlines() if '"end"' in line]
    assert len(ends) == 4 and all(each["ended"] == "finished" for each in ends)
    assert ends[1]["calls"] == {"Bash": 2, "MCP tool": 1, "another tool": 2}
    assert ends[1]["tests_passed"] == ends[1]["tests_expected"] == 3
    assert PRIVATE_NAME in shown["plan.json"]
    assert "runs.jsonl line 9: is not a start, an end or a budget." in shown["an error"]


@pytest.mark.parametrize("place", PLACES)
def test_a_fake_key_never_shows_up(place: str, shown: dict[str, str]) -> None:
    text = shown[place].lower()
    assert "tollgate-fake" not in text and "tollgatefake" not in text


@pytest.mark.parametrize("place", ["run", "show", "--json", "an error"])
def test_the_private_name_of_a_task_stays_out(place: str, shown: dict[str, str]) -> None:
    assert PRIVATE_NAME not in shown[place]


def test_no_install_command_or_path_gets_out(shown: dict[str, str]) -> None:
    for place, text in shown.items():
        assert "npm" not in text and "--key" not in text, place
        assert str(Path.home()) not in text and Path.home().as_posix() not in text, place
        assert "basket" not in text, place
