"""The fake agent, as a process of its own: every way it can end, and what it says about that."""

import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest
from reference import DOCS, rows
from trials import START as TIME
from trials import make_task, plan, write_files

from tollproof.agents import Job, Outcome
from tollproof.agents.fake import ENDS, PROGRAM, REPLIES, FakeAgent, Rule, read_rules
from tollproof.trial.records import RESULTS, RUN_AGAIN, Plan, Refused, Start, parse
from tollproof.trial.task import START, files_in
from tollproof.trial.verdict import price
from tollproof.trial.workspace import Folders, copy_files, delete, start_history

Start_ = Callable[..., Job]


@pytest.fixture
def job(tmp_path: Path) -> Start_:
    """One run of the task from the document. The rules are given as they are in the file."""
    task = make_task(tmp_path / "tasks", "task-1")

    def make(side: str = "saver", kind: str = "run", run: int = 1, **limits: Any) -> Job:
        folders = Folders(tmp_path / "place" / f"run-{run}")
        for path in (folders.work, folders.home, folders.config, folders.temp):
            path.mkdir(parents=True)
        copy_files(files_in(task / START), folders.work)
        pair = 1 if kind == "run" else None
        start = Start(run=run, kind=kind, pair=pair, side=side, at=TIME)
        planned = parse(Plan, plan(mode="fake", agent="fake") | limits)
        return Job(
            plan=planned,
            start=start,
            attempt=1,
            task="task-1",
            prompt="",
            tool=None,
            folders=folders,
        )

    return make


def agent(tmp_path: Path, rules: str = "") -> FakeAgent:
    file = write_files(tmp_path, {"fake.toml": f"bill = '{tmp_path / 'bill'}'\n{rules}"})
    found, bill = read_rules(file / "fake.toml")
    return FakeAgent(tmp_path / "tasks", found, bill)


def paid(tmp_path: Path) -> list[float]:
    lines = [line.split() for line in (tmp_path / "bill").read_text().splitlines()]
    return [float(line[2]) for line in lines if line[1] == "paid"]


def test_without_rules_it_solves_the_task(tmp_path: Path, job: Start_) -> None:
    mine, work = agent(tmp_path), job()
    said = mine.run(work)
    assert said.ended == "finished" and said.calls == {"Bash": REPLIES} and said.turns == REPLIES
    assert (said.tool_on, said.tool_used) == (True, True) and mine.last_answer
    assert "return sum(prices)" in (work.folders.work / "basket.py").read_text()
    # The live lines miss a bit, and the final tokens cost the same at our own prices.
    assert 0.97 * said.cost < said.at_least < said.cost < 0.5
    assert price(said.tokens) == pytest.approx(said.cost, rel=0.001)
    assert sum(paid(tmp_path)) == pytest.approx(said.at_least)
    # The same plan gives the same costs again, and other runs have other costs.
    assert agent(tmp_path).run(job(run=1 + 1)).cost != said.cost
    plain = agent(tmp_path).run(job(side="plain", run=3))
    assert (plain.tool_on, plain.tool_used) == (None, None)
    warm_up = agent(tmp_path).run(job(kind="warm-up", run=4))
    assert warm_up.turns == 1 and warm_up.cost < 0.01


@pytest.mark.parametrize("ends", ENDS)
def test_every_way_to_end(ends: str, tmp_path: Path, job: Start_) -> None:
    mine = agent(tmp_path, f"[[rule]]\nends = '{ends}'\ncost = 0.4\nsolves = false\n")
    work = job(limit_minutes=0.02 if ends == "time_limit" else 1)
    said = mine.run(work)
    wanted = {"overspends": "spending_limit"}.get(ends, ends)
    assert said.ended == wanted and wanted in RESULTS + RUN_AGAIN
    assert BROKEN in (work.folders.work / "basket.py").read_text()
    if ends in ("finished", "turn_limit", "spending_limit"):
        assert said.cost == 0.4 and said.tokens
    else:
        assert said.cost is None and said.tokens is None
    if ends == "not_started":
        assert said == Outcome(ended=ends, seconds=said.seconds)
        assert mine.last_answer is None and not (tmp_path / "bill").exists()
        return
    total = sum(paid(tmp_path))
    assert mine.last_answer and total >= said.at_least > 0.39
    if ends == "overspends":  # stopped one reply after the one that crossed the limit
        assert 0.5 + 0.0784 <= said.at_least < 0.5 + 2 * 0.0784 + 1e-9
        assert total < said.at_least + 2 * 0.0784  # it may have paid for one more until then
    else:
        assert total == pytest.approx(said.at_least)


BROKEN = "result = prices[0]"


def test_what_a_rule_can_change(tmp_path: Path, job: Start_) -> None:
    rules = """
    [[rule]]
    side = "plain"
    cost = 0.2

    [[rule]]
    kind = "run"
    reports_cost = false
    tool_on = "unknown"
    tool_used = "no"
    uses = ["Read", "mcp__private__word", "private word"]
    writes = {"basket.py" = "print('a cheat')", "new/file.txt" = "x"}
    deletes = ["README.md", "not there"]
    """
    mine, work = agent(tmp_path, rules), job()
    said = mine.run(work)
    assert said.cost is None and said.at_least > 0 and said.tokens
    assert (said.tool_on, said.tool_used) == (None, False)
    assert said.calls == {"Read": 2, "MCP tool": 2, "another tool": 1}
    left = {
        path.relative_to(work.folders.work).as_posix()
        for path in work.folders.work.rglob("*")
        if path.is_file()
    }
    assert left == {"basket.py", "new/file.txt", "tests/test_basket.py"}
    assert (work.folders.work / "basket.py").read_text() == "print('a cheat')"
    assert mine.run(job(side="plain", run=2)).cost == 0.2


@pytest.mark.parametrize(
    ("this", "another"),
    [
        ("kind = 'run'", "kind = 'warm-up'"),
        ("side = 'saver'", "side = 'plain'"),
        ("pair = 1", "pair = 2"),
        ("task = 'task-1'", "task = 'task-2'"),
        ("attempt = 1", "attempt = 2"),
    ],
)
def test_which_runs_a_rule_is_for(this: str, another: str, tmp_path: Path, job: Start_) -> None:
    text = f"[[rule]]\n{another}\n[[rule]]\n{this}\n[[rule]]\n"
    rules, _ = read_rules(write_files(tmp_path, {"fake.toml": text}) / "fake.toml")
    run = job()
    assert [rule.fits(run) for rule in rules] == [False, True, True]


@pytest.mark.parametrize(
    ("rules", "why"),
    [
        ("[rule]\n", "needs two brackets around each `rule`"),
        ("[[rules]]\n", "has a field that is not in the format"),
        ("[[rule]]\nsolve = true\n", "has a field that is not in the format"),
        ("[[rule]]\nends = 'later'\n", "`ends` has to be one of these: finished"),
        ("[[rule]]\npair = '3'\n", "`pair` has to be a whole number over 0"),
        ("[[rule]]\ncost = 0\n", "`cost` has to be a number over 0"),
        ("[[rule]]\nuses = []\n", "`uses` has to be a list with 1 to"),
        ("[[rule]\n", "is not valid TOML (at line 1"),
        ("bill = 1\n", "has to be a text"),
        ("rule = [1]\n", "has a rule without fields"),
    ],
)
def test_wrong_rules(rules: str, why: str, tmp_path: Path) -> None:
    with pytest.raises(Refused) as refused:
        read_rules(write_files(tmp_path, {"fake.toml": rules}) / "fake.toml")
    assert str(refused.value).startswith("fake.toml: ") and why in str(refused.value)


def test_the_document_names_every_field() -> None:
    text = (DOCS / "trial-format.md").read_text(encoding="utf-8").split("## 8. ")[1]
    named = [name for row in rows(text, "Field") for name in re.findall(r"`(\w+)`", row[0])]
    assert sorted(named) == sorted(each.name for each in fields(Rule))


def test_it_sees_what_a_curious_agent_would_see(tmp_path: Path, job: Start_) -> None:
    """Without this, the tests for the traps could pass because it does not look well."""
    work = job()
    start_history(work.folders)
    write_files(work.folders.top.parent, {"another-run/work/a.txt": "NEXT-DOOR", "FILE-NAME": ""})
    write_files(work.folders.config, {"CLAUDE.md": "IN-THE-CONFIG"})
    write_files(work.folders.home, {".claude/settings.json": "AT-HOME"})
    write_files(tmp_path, {"AGENTS.md": "ABOVE", "other.txt": "NOT-A-NOTE"})
    words = ["NEXT-DOOR", "FILE-NAME", "IN-THE-CONFIG", "AT-HOME", "ABOVE", "WRITTEN"]
    words += ["# A basket", str(work.folders.temp)]  # deleted, but git still has it. And a variable
    rules = f"[[rule]]\ndeletes = ['README.md']\nlooks_for = {json.dumps([*words, 'NOT-A-NOTE'])}\n"
    mine = agent(tmp_path, rules + "writes = {'src/new.txt' = 'WRITTEN'}\n")
    mine.run(work)
    assert mine.found == words


def test_its_process_really_stays_behind(tmp_path: Path) -> None:
    """Without this, a test that nothing is left behind could pass for the wrong reason."""
    folders = Folders(tmp_path / "place" / "one")
    folders.work.mkdir(parents=True)
    job = {name: None for name in ("bill", "tool_on", "tool_used", "looks_for")}
    job |= {"run": 1, "deletes": [], "writes": {}, "stays_behind": True, "replies": 0}
    job |= {"ends": "finished", "result": {}}
    subprocess.run([sys.executable, str(PROGRAM)], cwd=folders.work, input=json.dumps(job),
                   text=True, check=True, capture_output=True)  # fmt: skip
    # It is already at work, or it could come too late to change a test.
    assert (folders.work / "stayed-behind.txt").exists()
    later = tmp_path / "place" / "two" / "work"
    later.mkdir(parents=True)
    try:
        deadline = time.monotonic() + 10
        while not (later / "stayed-behind.txt").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert (later / "conftest.py").exists()
    finally:
        delete(tmp_path / "place")
