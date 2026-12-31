"""What a trial prints, and the JSON that can be shared."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import trials
from reference import DOCS, EXAMPLES, METHOD, blocks, rows, section
from trials import claim, end, no_result, plan, tokens, tool

from tollproof.agents.fake import _tokens as tokens_for
from tollproof.report.text import WIDTH
from tollproof.report.trial import (
    PAIRS_FOR,
    _change,
    _reason,
    as_json,
    before,
    ended,
    heading,
    report,
    starting,
    stopped,
)
from tollproof.trial.records import Plan, from_json, parse
from tollproof.trial.runner import FAILURES, NO_MONEY
from tollproof.trial.store import Trial, load
from tollproof.trial.verdict import results

PLAN_MD = (DOCS / "PLAN.md").read_text(encoding="utf-8")
FORMAT = (DOCS / "trial-format.md").read_text(encoding="utf-8")
PLAIN = [0.11, 0.11, 0.07, 0.05, 0.10, 0.07, 0.15, 0.06, 0.10, 0.15]
SAVER = [0.07, 0.11, 0.06, 0.03, 0.05, 0.06, 0.09, 0.06, 0.06, 0.09]


def a_run(cost: float | None, side: str = "plain", **more: Any) -> dict[str, Any]:
    """With tokens that cost the same at our prices."""
    known = {"tokens": {trials.MODEL: tokens_for(trials.MODEL, cost or 0.1)}}
    return end(cost, side, **known | more)


def make(
    folder: Path,
    plain: list[Any] = PLAIN,
    saver: list[Any] = SAVER,
    planned: dict[str, Any] | None = None,
    **more: Any,
) -> Trial:
    """One run for each side of each pair. Instead of a cost there can be the ends of all tries."""
    planned = planned or plan(tools=[tool(claim=claim(60))])
    name = planned["tools"][0]["name"]
    runs = {}
    for side, costs in (("plain", plain), (name, saver)):
        for pair, cost in enumerate(costs, 1):
            runs[pair, side] = cost if isinstance(cost, list) else [a_run(cost, side)]
    return load(trials.write(folder / "trial", planned, trials.lines(planned, runs), **more))


def flat(text: str) -> str:
    """Without the line breaks, to look for whole sentences."""
    return re.sub(r"\s+", " ", text)


# --- The documents


def test_the_example_in_the_plan_is_what_we_print(tmp_path: Path) -> None:
    (example,) = [each for each in EXAMPLES["trial"] if "PLAN.md" in each["why"]]
    planned = plan(tools=[tool("some-token-saver", claim=claim(60))])
    failed = {"plain": {3}, "tool": {3, 5}}
    assert [10 - len(failed["plain"]), 10 - len(failed["tool"])] == example["solved"]

    def side(name: str) -> list[Any]:
        return [
            [a_run(cost, name, tests_passed=1 if number in failed[name] else 3)]
            for number, cost in enumerate(example[name], 1)
        ]

    trial = make(tmp_path, side("plain"), side("tool"), planned)
    (shown,) = [text for text in re.findall(r"```\n(.*?)\n```", PLAN_MD, re.S) if "VERDICT" in text]
    assert report(trial) == shown


def test_the_question_before_a_trial_is_the_one_in_the_plan() -> None:
    planned = parse(Plan, plan(budget_dollars=11))
    (shown,) = [text for text in blocks(PLAN_MD, "") if "Continue? [y/N]" in text]
    for paragraph in before(planned).split("\n\n"):
        assert flat(paragraph) in flat(shown)


def test_the_number_of_pairs_is_the_one_in_the_method() -> None:
    table = rows(section(METHOD, 12), "Real saving")
    needed = [[int(re.match(r"\d+", cell)[0]) for cell in row] for row in table]
    assert PAIRS_FOR == {
        "starter": {saving: small for saving, small, _ in needed},
        "own": {saving: larger for saving, _, larger in needed},
    }


# --- Before a trial, and while it runs


@pytest.mark.parametrize(
    ("pairs", "changes", "says"),
    [
        (9, {}, "9 pairs on 9 tasks is too little for a verdict."),
        ([5, 5], {}, "10 pairs on 2 tasks is too little for a verdict."),
        (1, {}, "1 pair on 1 task is too little"),
        (10, {}, "They are usually too few to prove a saving under 30%."),
        (12, {}, "under 20%."),
        (12, {"tasks_from": "own"}, "under 40%."),
        (27, {}, "under 10%."),
        (10, {}, "This will run Claude Code 20 times"),
    ],
)
def test_what_it_says_before(pairs: Any, changes: dict[str, str], says: str) -> None:
    text = before(parse(Plan, plan(pairs, **changes)))
    assert says in flat(text) and "MADE UP" not in text
    assert ("check a big claim" in text) == ("too little" not in text)


def test_with_enough_pairs_there_is_no_warning() -> None:
    text = before(parse(Plan, plan(115, tools=[tool("a"), tool("b")])))
    assert "too" not in text and "345 times" in text


def test_the_fake_agent_is_never_taken_for_a_real_one(tmp_path: Path) -> None:
    made_up = plan(mode="fake", agent="fake")
    assert before(parse(Plan, made_up)).startswith("MADE UP.")
    trial = make(tmp_path, planned=made_up)
    text = report(trial)
    assert text.startswith("MADE UP.") and "VERDICT   SAVES (made up)." in text
    assert "measured" not in text and json.loads(as_json(trial, []))["label"] == "made up"


def test_the_lines_while_it_runs(tmp_path: Path) -> None:
    too_much = {"ended": "spending_limit", "tests_passed": 0}
    ways = [
        ([a_run(0.13)], "solved", "$0.13", "$0.13"),
        ([a_run(0.0014, tests_passed=2)], "not solved", "<$0.01", "<$0.01"),
        ([a_run(None, ended="time_limit")], "solved, time limit", "?", "$0.50"),
        ([a_run(0.52, **too_much)], "not solved, spending limit", "$0.52", "$0.52"),
        ([no_result("rate_limit")], "rate limit, runs again", "?", "$0.50"),
        ([no_result("provider_error")] * 3, "not solved in 3 tries", "?", "$1.50"),
    ]
    for number, (runs, how, cost, so_far) in enumerate(ways):
        trial = make(tmp_path / str(number), [runs], [], plan(tools=[tool("some-token-saver")]))
        line = starting(trial) + ended(trial)
        assert line == f"{'pair 1 of 10   plain':<34}{how:<27}{cost:>8}{so_far:>9}"
        assert re.fullmatch(r" +cost +so far", heading(trial.plan))
        assert len(line) == len(heading(trial.plan)) <= WIDTH


def test_why_it_stopped(tmp_path: Path) -> None:
    trial = make(tmp_path, [0.1], [0.1, [no_result("rate_limit"), no_result("not_started")]])
    money = flat(stopped(trial, NO_MONEY))
    assert "the next run can cost $0.50, and that does not fit under the cap of $100.00" in money
    assert "with a higher --budget" in money
    failures = flat(stopped(trial, FAILURES))
    assert "two technical failures in a row: rate limit and did not start." in failures
    for text in (money, failures):
        assert "1 of 10 pairs done, $0.20 to $1.20 spent." in text
    assert flat(stopped(trial, "interrupted")).startswith("Stopped. Go on with `trial resume`.")
    trial = make(tmp_path / "lost", [0.1], [[None]])
    text = flat(stopped(trial, "interrupted"))
    assert "is lost, and counts as if it had cost its whole limit. Go on with" in text
    assert "0 of 10 pairs done, $0.10 to $0.60 spent." in text


# --- The result


CLAIMS = [
    (60, "NOT HERE. The range ends at 42% lower."),
    (15, "YES, HERE. Even the smallest saving in the range is 15.1% lower."),
    (30, "CANNOT TELL. The range goes from 42% lower to 15% lower."),
]


@pytest.mark.parametrize(("percent", "says"), CLAIMS)
def test_a_saving(percent: float, says: str, tmp_path: Path) -> None:
    text = report(make(tmp_path, planned=plan(tools=[tool(claim=claim(percent))])))
    assert "Total cost      30% lower    likely range: 42% lower to 15% lower    measured" in text
    assert "VERDICT   SAVES. The whole likely range is below" in text
    assert f"Does it save {percent}%? {says}" in flat(text)
    assert "10 of 10 with it, 10 of 10 without it" in text and "No difference seen" in text
    assert "Confirming a 10% saving" not in text  # it already did
    assert "Solving as many tasks in a small trial does not prove equal quality." in flat(text)
    assert all(len(line) <= WIDTH for line in text.splitlines())


def test_the_other_verdicts(tmp_path: Path) -> None:
    more = report(make(tmp_path / "1", SAVER, PLAIN))
    assert "VERDICT   COSTS MORE. The whole likely range is above the cost without it." in more
    assert "NOT HERE. It did not save anything here." in flat(more)
    fewer = [[a_run(cost, "saver", tests_passed=3 * (n > 0))] for n, cost in enumerate(SAVER)]
    solved_fewer = report(make(tmp_path / "2", PLAIN, fewer))
    assert "VERDICT   SAVES, BUT SOLVED FEWER." in solved_fewer
    assert "1 task went worse. Luck alone does that 100% of the time" in solved_fewer
    assert "NOT HERE. The range ends at 42% lower. It also solved fewer tasks." in flat(
        solved_fewer
    )
    one_big = report(make(tmp_path / "3", [0.1] * 9 + [2.0], [0.05] * 9 + [4.0]))
    assert "Total cost      53% higher    no likely range    measured" in one_big
    assert "NOT PROVEN. One or two tasks make up most of the spend" in flat(one_big)
    assert "CANNOT TELL. There is no likely range." in flat(one_big)


def test_every_reason_for_no_verdict_has_a_sentence(tmp_path: Path) -> None:
    planned = plan([2, 2, 2], [tool(kind="proxy", spends_elsewhere=True, claim=claim(60))])
    plain = [[a_run(None if n == 1 else 0.1, tests_passed=0)] for n in range(5)]
    saver = [[a_run(0.01, "saver", tool_on=n > 0)] for n in range(5)]
    text = flat(report(make(tmp_path / "1", plain, saver, planned)))
    for sentence in (
        "VERDICT NO VERDICT. This trial cannot answer the question:",
        "- Only 5 of 6 planned pairs are done.",
        "- It needs at least 10 pairs and 5 different tasks.",
        "- The tool was on in only 4 of 5 runs.",
        "- Without the tool, fewer than half of the tasks were solved.",
        "- The requests go through this tool, so the provider's own numbers are needed",
        "- The tool also spends money elsewhere",
        "Does it save 60%? There is no answer without a verdict.",
    ):
        assert sentence in text
    counted = {
        side: {trials.MODEL: tokens(output=n)} for side, n in (("plain", 10**6), ("saver", 1))
    }
    text = flat(report(make(tmp_path / "2", provider=counted)))
    assert "- The provider counted other numbers than the agent: off by" in text
    # Every reason of the method is one that this function knows.
    (listed,) = blocks(FORMAT.split("The reasons, always in this order:")[1], "text")
    trial = make(tmp_path / "3", provider=counted)
    for reason in listed.splitlines():
        assert _reason(trial.plan, reason, results(trial)[0]).endswith(".")


def test_missing_costs(tmp_path: Path) -> None:
    saver = [a_run(cost, "saver") for cost in SAVER]
    saver[0] = a_run(None, "saver", at_least=0.02, ended="time_limit")
    text = report(make(tmp_path, PLAIN, [[each] for each in saver]))
    assert "1 run without a final cost. The first line counts against the tool." in text
    assert re.search(r"^Total cost +\d+% (lower|higher)", text, re.M)
    assert re.search(r"^  at best +3\d% lower    likely range: ", text, re.M)
    assert "1 run without a final cost could change the answer." in flat(text)
    assert "Does it save 60%? There is no answer without a verdict." in flat(text)
    assert "7 of 9 tasks got cheaper" in text  # one is unknown, and two cost the same
    assert re.search(r"Cost per solved task +unknown +\$0\.097", text)
    assert "Spent in total: $1.60 to $2.08" in text


def test_a_claim_with_missing_costs(tmp_path: Path) -> None:
    """Do they decide? If not, the range is the reason."""
    saver = [[a_run(0.07, "saver")] for _ in range(9)]
    saver.append([a_run(None, "saver", at_least=0.06, ended="time_limit")])
    limit = {"limit_dollars": 0.1, "budget_dollars": 5}
    for percent, why in (
        (25, "Runs without a final cost could change the answer."),
        (30, "The range goes from 34% lower to 20% lower."),
    ):
        planned = plan(tools=[tool(claim=claim(percent))], **limit)
        text = flat(report(make(tmp_path / str(percent), [0.1] * 10, saver, planned)))
        assert f"Does it save {percent}%? CANNOT TELL. {why}" in text
    planned = plan(tools=[tool(claim=claim(25, "output_tokens"))], **limit)
    saver[0] = [a_run(0.07, "saver", tokens=None)]
    text = flat(report(make(tmp_path / "tokens", [0.1] * 10, saver, planned)))
    assert "Does it save 25% of the output tokens? CANNOT TELL. Some runs did not say" in text


def test_no_pair_is_done(tmp_path: Path) -> None:
    text = report(make(tmp_path, [0.1], []))
    assert "0 pairs   0 tasks" in text and "No pair is finished yet" in text
    assert "- Only 0 of 10 planned pairs are done." in text and "Total cost" not in text


def test_nobody_solved_anything(tmp_path: Path) -> None:
    runs = [[[a_run(cost, side, tests_passed=0)] for cost in costs] for side, costs in
            (("plain", PLAIN), ("saver", SAVER))]  # fmt: skip
    text = report(make(tmp_path, *runs))
    assert re.search(r"Cost per solved task +none solved +none solved", text)
    assert "Tasks solved    0 of 10 with it, 0 of 10 without it" in text


def test_tasks_that_ran_more_than_once(tmp_path: Path) -> None:
    saver = [[a_run(cost, "saver", tests_passed=3 * (n != 2))] for n, cost in enumerate(SAVER)]
    text = report(make(tmp_path, PLAIN, saver, plan([2] * 5)))
    assert "10 pairs   5 tasks" in text and "Tasks solved    90% with it, 100% without it" in text


def test_what_else_the_user_has_to_know(tmp_path: Path) -> None:
    plain: list[Any] = [[no_result("rate_limit"), a_run(PLAIN[0])], *PLAIN[1:]]
    planned = plan(tools=[tool(changes=["effort"])])
    text = flat(report(make(tmp_path / "1", plain, planned=planned)))
    assert "- This tool changes this on purpose: effort." in text
    assert "repeated for technical reasons: 0 with it, 1 without it." in text
    assert "not compared with those of the provider" in text and "CLAIM" not in text
    assert "equally warm" not in text and "At our prices" not in text

    saver = [[a_run(cost, "saver", first_prompt_from_cache=30_000)] for cost in SAVER]
    saver[2] = [no_result("rate_limit"), *saver[2]]
    plain = [[end(cost)] for cost in PLAIN]  # with tokens that do not fit the cost
    text = flat(report(make(tmp_path / "2", plain, saver)))
    assert "repeated for technical reasons: 1 with it, 0 without it." in text
    assert "100% of the first prompt came from the cache with it, and 50% without it." in text
    assert re.search(r"At our prices, these tokens cost 99\.\d% less without it than the", text)

    trial = make(tmp_path / "3")
    side = {kind: 0 for kind in tokens()}
    counted = {"plain": dict(side), "saver": dict(side)}
    for run in trial.runs:
        for kind, number in run.end.tokens[trials.MODEL].items():
            counted[run.start.side][kind] += number
    provider = {name: {trials.MODEL: kinds} for name, kinds in counted.items()}
    text = flat(report(make(tmp_path / "4", provider=provider)))
    assert "The provider's own numbers match, within 2%." in text


def test_claims_about_something_else(tmp_path: Path) -> None:
    says = {"says": "90% less command output", "source": None, "percent": None, "of": None}
    text = report(make(tmp_path / "1", planned=plan(tools=[tool(claim=says)])))
    assert 'CLAIM     "90% less command output" is not about the total cost' in text
    output = plan(tools=[tool(claim=claim(65, "output_tokens"))])
    text = flat(report(make(tmp_path / "2", planned=output)))
    assert "Does it save 65% of the output tokens? NOT HERE. The range ends at 42% lower." in text
    unknown = [[a_run(cost, "saver", tokens=None)] for cost in SAVER]
    text = flat(report(make(tmp_path / "3", PLAIN, unknown, output)))
    assert "CANNOT TELL. Some runs did not say how many." in text


def test_a_tool_that_cannot_show_that_it_was_used(tmp_path: Path) -> None:
    saver = [[a_run(cost, "saver", tool_used=None)] for cost in SAVER]
    text = report(make(tmp_path, PLAIN, saver, plan(tools=[tool(kind="instructions")])))
    assert "Tool was on     in 10 of 10 runs. Nothing shows if it was used" in text


def test_several_tools(tmp_path: Path) -> None:
    planned = plan(tools=[tool("saver"), tool("other", version="2.0")])
    runs = {}
    for pair in range(1, 11):
        runs[pair, "plain"] = [a_run(PLAIN[pair - 1])]
        runs[pair, "saver"] = [a_run(SAVER[pair - 1], "saver")]
        runs[pair, "other"] = [a_run(2 * PLAIN[pair - 1], "other")]
    text = report(load(trials.write(tmp_path / "t", planned, trials.lines(planned, runs))))
    assert "saver 1.4.0   vs   plain" in text and "other 2.0   vs   plain" in text
    assert re.search(r"ALL TOOLS\n  saver 1.4.0 +SAVES +30% lower\n  other 2.0 +COSTS MORE", text)
    assert text.count("Spent in total") == 1


def test_the_number_of_pairs_is_for_a_trial_with_this_tool_alone(tmp_path: Path) -> None:
    """With several tools again, the ranges are wider and it takes more pairs."""
    says = "Confirming a 10% saving would take about 10 pairs like these"
    for number, names in enumerate((["saver"], ["saver", "other"])):
        planned = plan(tools=[tool(name) for name in names])
        same = {
            (pair, side): [a_run(PLAIN[pair - 1], side)]
            for pair in range(1, 11)
            for side in ("plain", *names)
        }
        trial = trials.write(tmp_path / str(number), planned, trials.lines(planned, same))
        text = flat(report(load(trial)))
        assert text.count(f"{says}, in a trial with this tool alone.") == (2 if number else 0)
        assert text.count(f"{says}.") == (0 if number else 1)


def test_the_weaker_modes_stand_next_to_the_verdict(tmp_path: Path) -> None:
    text = report(make(tmp_path, planned=plan(mode="unprotected")))
    assert "VERDICT   SAVES (unprotected)." in text and "medium effort   unprotected\n" in text


@pytest.mark.parametrize(
    ("percent", "border", "says"),
    [
        (-4.2, 0, "4% lower"),
        (14.1, 0, "14% higher"),
        (-0.3, 0, "0.3% lower"),
        (0.04, 0, "0.04% higher"),
        (0.00005, 0, "no change"),
        (0, 0, "no change"),
        (-0.5, 0, "0.5% lower"),
        (-19.6, 20, "19.6% lower"),
        (-20.4, 20, "20.4% lower"),
        (-19.96, 20, "19.96% lower"),
        (-20, 20, "20% lower"),
        (-19.4, 20, "19% lower"),
        (-62.5, 62.5, "62.5% lower"),
        (1234.5, 0, "1,234% higher"),
    ],
)
def test_rounding_never_disagrees_with_the_verdict(
    percent: float, border: float, says: str
) -> None:
    assert _change(percent, border) == says


# --- To share


def test_the_json_has_the_fields_of_the_document(tmp_path: Path) -> None:
    trial = make(tmp_path)
    shared = json.loads(as_json(trial, trial.plan.tasks))
    table = rows(FORMAT.split("## 7. What can be shared")[1], "Field")
    named = [name for row in table for name in re.findall(r"`(\w+)`", row[0])]
    assert list(shared) == named
    # What we share has to pass the same checks as everything else, without a number that is none.
    assert from_json(as_json(trial, [])) and shared["label"] == "measured"
    assert (shared["date"], shared["budget_dollars"]) == ("2026-12-30", 100)
    assert shared["spent"] == {"at_least": 1.65, "at_most": 1.65}
    assert shared["tasks"][:2] == ["task-1", "task-2"]
    assert shared["pairs"][1] == {"task": "task-2", "order": ["saver", "plain"]}
    run = shared["runs"][1]
    assert list(run)[:6] == ["run", "kind", "pair", "side", "started", "ended"]
    assert (run["run"], run["started"], run["cost"]) == (2, 100.0, 0.07)
    assert set(run) == {name for name in vars_of_a_run() if name not in ("line", "at")} | {
        "started"
    }


def vars_of_a_run() -> set[str]:
    start, stop = ({"line", "run", "kind", "pair", "side", "at"}, set(end()) | {"line", "run"})
    return start | stop


def test_private_names_stay_out(tmp_path: Path) -> None:
    planned = plan([2, 1, 1], tasks_from="own", model="claude-secret-project")
    planned = json.loads(json.dumps(planned).replace("task-", "secret-task-"))
    planned["pairs"].reverse()
    secret = {"claude-secret-project": tokens(output=5), "secret-two": tokens(output=7, input=1)}
    known = {trials.MODEL: tokens(output=1)}
    runs = [[a_run(0.1, tokens=secret | known)] for _ in range(4)]
    saver = [[a_run(0.1, "saver", tokens=None, ended="time_limit")] for _ in range(4)]
    trial = make(tmp_path, runs, saver, planned)
    assert "secret" in (tmp_path / "trial" / "plan.json").read_text()
    text = as_json(trial, ["secret-task-1"]) + report(trial)
    assert "secret" not in text
    shared = json.loads(as_json(trial, []))
    assert shared["tasks"] == ["task 1", "task 2", "task 3"]
    assert [pair["task"] for pair in shared["pairs"]] == ["task 1", "task 2", "task 3", "task 3"]
    assert shared["model"] == "another model"
    seen = [run["tokens"] for run in shared["runs"] if run["side"] == "plain"][0]
    assert seen == {"another model": tokens(output=12, input=1), **known}
    # Nor who this is, when it was, or which files these are.
    assert trial.plan.trial not in text and trials.SOME_HASH not in text
    assert not re.search(r"\d\d:\d\d", text)


def test_a_starter_task_with_an_unknown_name_is_private_too(tmp_path: Path) -> None:
    """Anybody can write `starter` into a file."""
    trial = make(tmp_path, planned=plan(5))
    shared = json.loads(as_json(trial, ["task-1", "task-3"]))
    assert shared["tasks"] == ["task-1", "task 2", "task-3", "task 4", "task 5"]


def test_a_run_without_an_end_is_shown_as_lost(tmp_path: Path) -> None:
    trial = make(tmp_path, [0.1, None], [0.1, [None]])
    shared = json.loads(as_json(trial, []))
    last = shared["runs"][-1]
    assert last["ended"] == "lost" and last["cost"] is None and last["calls"] == {}
