"""The verdict of made-up trials, on the edges that docs/examples.toml does not have."""

import itertools
import json
import random
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

import pytest
import trials
from reference import DOCS, rows
from trials import MODEL, claim, end, no_result, plan, tokens, tool

from tollproof.logs.prices import MODELS
from tollproof.trial import verdict
from tollproof.trial.stats import likely_range
from tollproof.trial.store import load
from tollproof.trial.verdict import Result, results

PLAIN = [0.11, 0.11, 0.07, 0.05, 0.10, 0.07, 0.15, 0.06, 0.10, 0.15]
SAVER = [0.07, 0.11, 0.06, 0.03, 0.05, 0.06, 0.09, 0.06, 0.06, 0.09]
FORMAT = (DOCS / "trial-format.md").read_text(encoding="utf-8")
Ends = dict[tuple[int, str], list[dict[str, Any] | None]]


def ends(plain: list[float] = PLAIN, saver: list[float] = SAVER) -> Ends:
    """One run for each side of each pair. Every run solves its task."""
    made: Ends = {(pair, "plain"): [end(cost)] for pair, cost in enumerate(plain, 1)}
    return made | {(pair, "saver"): [end(cost, "saver")] for pair, cost in enumerate(saver, 1)}


def result(folder: Path, runs: Ends, planned: dict[str, Any] | None = None, **more: Any) -> Result:
    planned = planned or plan()
    return results(load(trials.write(folder, planned, trials.lines(planned, runs), **more)))[0]


def test_a_result_has_the_fields_of_the_document_in_that_order() -> None:
    table = FORMAT.split("**The result for one tool.**")[1]
    named = [name for row in rows(table, "Field") for name in row[0].replace("`", "").split(", ")]
    assert [each.name for each in fields(Result)] == named


def test_the_reasons_are_the_ones_in_the_document_in_that_order(tmp_path: Path) -> None:
    (listed,) = [
        block.split("\n", 1)[1].strip().splitlines()
        for block in FORMAT.split("The reasons, always in this order:")[1].split("```")[1:2]
    ]
    # Everything that can be wrong with one trial, apart from numbers that are missing: a provider
    # whose numbers are missing cannot also have different numbers.
    planned = plan(3, [tool(kind="proxy", spends_elsewhere=True)])
    bad = ends([0.1, 0.1], [0.01, 0.01])
    bad[1, "plain"] = [end(None, tests_passed=0)]
    bad[2, "plain"] = [end(0.1, tests_passed=0)]
    bad[1, "saver"] = [end(0.01, "saver", tool_on=False)]
    provider = {side: {MODEL: tokens(output=5_000_000)} for side in ("plain", "saver")}
    found = result(tmp_path / "a", bad, planned, provider=provider).reasons
    without = result(tmp_path / "b", bad, planned).reasons
    assert [reason for reason in listed if reason in found + without] == [
        reason for reason in listed if reason != verdict.MISSING_COST
    ]
    assert found == [reason for reason in listed if reason in found]
    assert without == [reason for reason in listed if reason in without]


def test_nothing_done_yet(tmp_path: Path) -> None:
    """All counts are 0 and all other numbers are null, as the document says."""
    for number, runs in enumerate(({}, {(1, "plain"): [end()], (1, "saver"): [None]})):
        found = asdict(result(tmp_path / str(number), runs, plan(tools=[tool(claim=claim(60))])))
        assert found.pop("reasons") == [verdict.NOT_FINISHED, verdict.TOO_FEW]
        assert (found.pop("tool"), found.pop("verdict")) == ("saver", verdict.NO_VERDICT)
        assert found.pop("repeats") == {"plain": 0, "tool": 0}
        assert found.pop("claim") == {
            "percent": 60,
            "of": "cost",
            "answer": None,
            "change": None,
            "range": None,
        }
        counts = "pairs tasks missing_costs tasks_cheaper tasks_compared tasks_better tasks_worse"
        counts += " runs_with_tool_on runs_with_tool_used"
        for name in counts.split():
            assert found.pop(name) == 0
        assert all(value in (None, {"plain": None, "tool": None}) for value in found.values())


def test_a_pair_with_one_side_missing_is_not_in_the_numbers(tmp_path: Path) -> None:
    runs = ends()
    last = plan()["pairs"][9]["order"][1]
    del runs[10, last]
    found = result(tmp_path, runs)
    assert (found.pairs, found.tasks) == (9, 9)
    assert found.change == pytest.approx(100 * (sum(SAVER[:9]) / sum(PLAIN[:9]) - 1))


def test_several_tools_share_the_plain_runs_and_get_a_wider_range(tmp_path: Path) -> None:
    claimed = {"claim": claim(20, "output_tokens")}
    three = plan(tools=[tool("saver"), tool("other"), tool("third", **claimed)])
    runs, only_one = ends(), ends()
    for pair in range(1, 11):
        used = {MODEL: tokens(output=500 + 30 * pair)}
        runs[pair, "other"] = [end(2 * PLAIN[pair - 1], "other")]
        runs[pair, "third"] = [end(SAVER[pair - 1], "third", tokens=used)]
        only_one[pair, "saver"] = [end(SAVER[pair - 1], "saver", tokens=used)]
    trial = load(trials.write(tmp_path / "3", three, trials.lines(three, runs)))
    saver, other, third = results(trial)
    alone = result(tmp_path / "1", only_one, plan(tools=[tool(**claimed)]))
    assert (saver.verdict, other.verdict, third.verdict) == ("SAVES", "COSTS MORE", "SAVES")
    assert saver.change == alone.change == third.change
    assert saver.range[0] < alone.range[0] and saver.range[1] > alone.range[1]
    assert (saver.claim, third.claim["percent"]) == (None, 20)
    assert third.claim["change"] == alone.claim["change"]
    (low, high), (alone_low, alone_high) = third.claim["range"], alone.claim["range"]
    assert low < alone_low and high > alone_high


def test_one_tool_can_be_finished_when_another_is_not(tmp_path: Path) -> None:
    two = plan(tools=[tool("saver"), tool("other")])
    two["pairs"][9]["order"] = ["plain", "saver", "other"]
    runs = ends() | {(pair, "other"): [end(0.1, "other")] for pair in range(1, 10)}
    saver, other = results(load(trials.write(tmp_path, two, trials.lines(two, runs))))
    assert (saver.verdict, saver.pairs) == ("SAVES", 10)
    assert (other.reasons, other.pairs) == ([verdict.NOT_FINISHED, verdict.TOO_FEW], 9)


def test_repeats_and_warm_ups_cost_money_but_do_not_count(tmp_path: Path) -> None:
    runs = ends()
    runs[3, "saver"] = [no_result("rate_limit", at_least=0.4), no_result("lost"), *runs[3, "saver"]]
    runs[4, "plain"] = [no_result("not_started"), *runs[4, "plain"]]
    planned = plan()
    lines = trials.lines(planned, runs)
    warm_up = {"line": "start", "run": 1, "kind": "warm-up", "pair": None, "side": "saver"}
    ended = {"line": "end", "run": 1} | end(0.3, "saver", tests_expected=None, tests_passed=None)
    for line in lines:
        if line["line"] != "budget":
            line["run"] += 1
    trial = load(trials.write(tmp_path, planned, [warm_up | {"at": trials.time(1)}, ended, *lines]))
    (found,) = results(trial)
    assert (found.verdict, found.missing_costs) == ("SAVES", 0)
    assert found.repeats == {"plain": 1, "tool": 2}
    assert found.change == pytest.approx(100 * (sum(SAVER) / sum(PLAIN) - 1))
    spent = sum(PLAIN) + sum(SAVER) + 0.3
    assert float(trial.least) == pytest.approx(spent + 0.4)
    assert float(trial.most) == pytest.approx(spent + 3 * 0.5)


def test_repeats_and_the_provider_are_there_before_the_first_pair_is_done(tmp_path: Path) -> None:
    """A warm-up that had to run again is not a repeat."""
    planned = plan()
    tries = {(1, "plain"): [no_result("lost"), end()], (1, "saver"): [no_result("rate_limit")]}
    lines = trials.lines(planned, tries)
    for line in lines:
        line["run"] += 2
    start = {
        "line": "start",
        "kind": "warm-up",
        "pair": None,
        "side": "saver",
        "at": trials.time(1),
    }
    first = [
        each
        for run, how in enumerate((no_result("not_started"), no_result("not_started")), 1)
        for each in (start | {"run": run}, {"line": "end", "run": run} | how)
    ]
    counted = {side: {MODEL: tokens(output=10)} for side in ("plain", "saver")}
    folder = trials.write(tmp_path, planned, first + lines, provider=counted)
    (found,) = results(load(folder))
    assert (found.pairs, found.change) == (0, None)
    assert found.repeats == {"plain": 1, "tool": 0}
    assert found.provider == pytest.approx({"plain": -99, "tool": 0})  # 10 of 1,000 tokens


def test_three_failures_count_as_not_solved_and_as_not_on(tmp_path: Path) -> None:
    runs = ends()
    runs[3, "saver"] = [no_result("not_started")] * 3
    found = result(tmp_path, runs, plan(limit_dollars=0.08))
    assert found.solved == {"plain": "1", "tool": "9/10"}
    assert (found.runs_with_tool_on, found.missing_costs) == (9, 1)
    assert (found.tasks_better, found.tasks_worse, found.luck) == (0, 1, 1.0)
    assert found.cost_per_solved_task["tool"] is None
    assert found.tasks_compared == 9
    assert found.verdict == "SAVES, BUT SOLVED FEWER"


def test_the_tool_was_on_only_if_we_can_tell(tmp_path: Path) -> None:
    runs = ends()
    runs[1, "saver"] = [end(0.07, "saver", tool_on=None, tool_used=None)]
    assert result(tmp_path / "a", runs).verdict == "SAVES"
    runs[2, "saver"] = [end(0.11, "saver", tool_on=False, tool_used=False)]
    found = result(tmp_path / "b", runs)
    assert (found.runs_with_tool_on, found.runs_with_tool_used) == (8, 8)
    assert found.reasons == [verdict.NOT_ON]


def test_plain_may_fail_half_of_the_tasks_but_not_more(tmp_path: Path) -> None:
    runs = ends()
    for pair in range(1, 6):
        runs[pair, "plain"] = [end(PLAIN[pair - 1], tests_passed=2)]
    found = result(tmp_path / "a", runs)
    assert (found.solved["plain"], found.reasons) == ("1/2", [])
    runs[6, "plain"] = [end(PLAIN[5], tests_passed=0)]
    assert result(tmp_path / "b", runs).reasons == [verdict.TOO_HARD]


def test_a_missing_cost_on_the_plain_side_works_the_other_way_round(tmp_path: Path) -> None:
    runs = ends()
    runs[10, "plain"] = [end(None, at_least=0.10)]
    found = result(tmp_path, runs, plan(limit_dollars=0.2))
    lowest, highest = ([*PLAIN[:9], cost] for cost in (0.10, 0.20))
    assert found.change == pytest.approx(100 * (sum(SAVER) / sum(lowest) - 1))
    assert found.change_at_best == pytest.approx(100 * (sum(SAVER) / sum(highest) - 1))
    assert (found.missing_costs, found.tasks_compared) == (1, 9)
    assert found.cost_per_solved_task["plain"] is None
    assert found.cost_per_solved_task["tool"] == pytest.approx(sum(SAVER) / 10)


def test_a_run_can_cost_more_than_its_limit(tmp_path: Path) -> None:
    """The live lines can say more than the limit. Then that is also the most it can have cost."""
    runs = ends()
    runs[10, "saver"] = [end(None, "saver", at_least=0.7)]
    found = result(tmp_path, runs)
    assert found.change == found.change_at_best
    assert found.change == pytest.approx(100 * ((sum(SAVER[:9]) + 0.7) / sum(PLAIN) - 1))


def provider(plain: float, saver: float) -> dict[str, Any]:
    """The tokens of 10 runs with 1,000 output tokens each, and this much more in percent."""
    counted = {"plain": plain, "saver": saver}
    return {
        side: {MODEL: tokens(output=round(10_000 * (1 + more / 100)))}
        for side, more in counted.items()
    }


@pytest.mark.parametrize("kind", ["hook", "proxy"])
def test_the_provider_may_differ_by_two_percent(kind: str, tmp_path: Path) -> None:
    planned = plan(tools=[tool(kind=kind)])
    cases = [((2, -2), []), ((0, 2.01), [verdict.PROVIDER_DIFFERS])]
    cases += [((-2.01, 0), [verdict.PROVIDER_DIFFERS])]
    for number, (more, reasons) in enumerate(cases):
        folder = tmp_path / str(number)
        found = result(folder, ends(), planned, provider=provider(*more))
        assert found.reasons == reasons
        assert list(found.provider.values()) == pytest.approx(more)


def test_the_provider_also_counts_warm_ups_and_repeats(tmp_path: Path) -> None:
    runs = ends()
    failed = no_result("provider_error", tokens={MODEL: tokens(output=5_000)}, cost=0.01)
    runs[1, "saver"] = [failed, *runs[1, "saver"]]
    found = result(tmp_path, runs, provider=provider(0, 50))
    assert found.provider == pytest.approx({"plain": 0, "tool": 0})


def test_a_run_without_tokens_makes_our_side_a_range(tmp_path: Path) -> None:
    runs = ends()
    runs[1, "saver"] = [end(None, "saver", at_least=0.001, tokens=None)]
    planned = plan(limit_dollars=0.003)
    # Nine runs with 1,000 output tokens are 0.0045 dollars. The tenth cost 0.001 to 0.003.
    for output, differs in ((11_000, 0), (15_000, 0), (16_500, 10), (9_900, -10)):
        counted = provider(0, 0) | {"saver": {MODEL: tokens(output=output)}}
        found = result(tmp_path / str(output), runs, planned, provider=counted)
        assert found.provider["tool"] == pytest.approx(differs)


def test_a_model_without_a_price_cannot_be_compared(tmp_path: Path) -> None:
    private = {"our-own-model": tokens(output=10)}
    proxy = plan(tools=[tool(kind="proxy")])
    theirs = provider(0, 0)
    found = result(tmp_path / "a", ends(), proxy, provider=theirs | {"plain": private})
    assert (found.provider, found.reasons) == (None, [verdict.NO_PROVIDER])
    runs = ends()
    runs[1, "saver"] = [end(0.07, "saver", tokens=private)]
    found = result(tmp_path / "b", runs, proxy, provider=theirs)
    assert (found.provider, found.reasons) == (None, [verdict.NO_PROVIDER])
    assert found.own_prices["tool"] is None and found.own_prices["plain"] is not None
    assert result(tmp_path / "c", ends(), provider=theirs | {"plain": private}).reasons == []


def test_our_own_prices(tmp_path: Path) -> None:
    """1,000,000 output tokens and 1,000,000 of each other kind of the cheapest model."""
    listed = MODELS[MODEL]
    million = {MODEL: dict.fromkeys(tokens(), 1_000_000)}
    dollars = listed["input"] * (1 + 1.25 + 2) + listed["output"] + listed["cache_read"]
    runs = ends()
    for pair in range(1, 11):
        runs[pair, "plain"] = [end(dollars, tokens=million)]
        runs[pair, "saver"] = [end(dollars / 1.01, "saver", tokens=million)]
    found = result(tmp_path / "a", runs)
    assert found.own_prices == pytest.approx({"plain": 0, "tool": 1})
    runs[1, "plain"] = [end(None, tokens=None)]  # not known, so not in this number
    assert result(tmp_path / "b", runs).own_prices == pytest.approx({"plain": 0, "tool": 1})
    for number, largest in enumerate((None, 100_001)):
        runs[2, "saver"] = [end(dollars, "saver", tokens=million, largest_prompt=largest)]
        found = result(tmp_path / f"c{number}", runs)
        assert found.own_prices == pytest.approx({"plain": 0, "tool": None})
    runs[2, "saver"] = [end(dollars, "saver", tokens=million, largest_prompt=100_000)]
    assert result(tmp_path / "d", runs).own_prices["tool"] == pytest.approx(0.9, abs=0.01)


def test_averages_only_use_the_runs_that_have_the_number(tmp_path: Path) -> None:
    runs = ends()
    runs[1, "plain"] = [end(0.11, turns=17, first_prompt=10_000, first_prompt_from_cache=0)]
    runs[2, "plain"] = [
        end(None, turns=None, tokens=None, first_prompt=None, first_prompt_from_cache=None)
    ]
    found = result(tmp_path, runs)
    assert found.turns_per_run == pytest.approx({"plain": (17 + 8 * 7) / 9, "tool": 7})
    assert found.first_prompt_from_cache == pytest.approx({"plain": 8 * 50 / 9, "tool": 50})
    assert found.tokens_per_run["plain"] == tokens(output=1000)


def test_a_claim_about_output_tokens(tmp_path: Path) -> None:
    """The costs say nothing changed, and the tokens say half. The claim is about the tokens."""
    planned = plan(tools=[tool(claim=claim(40, "output_tokens"))])
    runs = ends(PLAIN, PLAIN)
    for pair in range(1, 11):
        half = {MODEL: tokens(output=400 + 10 * pair), "another": tokens(output=100 - 10 * pair)}
        runs[pair, "saver"] = [end(PLAIN[pair - 1], "saver", tokens=half)]
    found = result(tmp_path / "a", runs, planned)
    assert found.verdict == "NOT PROVEN"
    assert found.claim["change"] == pytest.approx(-50)
    assert found.claim["range"] == pytest.approx([-50, -50])
    assert found.claim["answer"] == "YES, HERE"
    runs[1, "plain"] = [end(0.11, tokens=None)]
    found = result(tmp_path / "b", runs, planned)
    assert found.claim["answer"] == "CANNOT TELL"
    assert found.claim["change"] is found.claim["range"] is None


def test_a_claim_that_depends_on_missing_costs(tmp_path: Path) -> None:
    """Against the tool it saves 50%, and in its favour 80%. Nobody can tell if it saves 60%."""
    stopped = end(None, "saver", ended="time_limit", at_least=0.02)
    runs = ends([0.1] * 10) | {(pair, "saver"): [stopped] for pair in range(1, 11)}
    found = result(tmp_path, runs, plan(tools=[tool(claim=claim(60))], limit_dollars=0.05))
    assert found.range == pytest.approx([-50, -50])
    assert found.range_at_best == pytest.approx([-80, -80])
    assert (found.verdict, found.claim["answer"]) == ("SAVES", "CANNOT TELL")


def test_a_claim_that_cannot_be_checked_has_no_answer(tmp_path: Path) -> None:
    said = claim(None, None) | {"says": "90% less command output"}
    assert result(tmp_path, ends(), plan(tools=[tool(claim=said)])).claim is None


def test_no_answer_without_a_verdict(tmp_path: Path) -> None:
    found = result(tmp_path, ends(), plan(11, [tool(claim=claim(60))]))
    assert found.verdict == verdict.NO_VERDICT
    assert found.claim["answer"] is None
    assert found.claim["change"] == found.change


def test_every_verdict_and_the_border_between_them() -> None:
    """Both ends of the range belong to it, and tiny differences are none."""
    tiny = 0.9e-6
    for (low, high), fewer in itertools.product(
        [(-0.2, tiny), (-0.2, -tiny), (-tiny, 0.2), (tiny, 0.2), (0, 0)], (True, False)
    ):
        assert verdict._verdict((low, high), fewer) == "NOT PROVEN"
    assert verdict._verdict(None, False) == "NOT PROVEN"
    assert verdict._verdict((-0.2, -1.1e-6), False) == "SAVES"
    assert verdict._verdict((-0.2, -1.1e-6), True) == "SAVES, BUT SOLVED FEWER"
    assert verdict._verdict((1.1e-6, 0.2), False) == "COSTS MORE"
    assert verdict._verdict((1.1e-6, 0.2), True) == "COSTS MORE"


@pytest.mark.parametrize(("direction", "name"), [(-1, "SAVES"), (1, "COSTS MORE")])
def test_exactly_0_0001_points_is_a_difference_and_less_is_none(direction: int, name: str) -> None:
    """Rounding must not decide that, whatever the tasks cost."""
    rng = random.Random(7)
    for _ in range(300):
        plain = [round(rng.uniform(0.01, 2), 4) for _ in range(10)]
        for points, right in ((0.0001, name), (0.000099, "NOT PROVEN")):
            tool = [cost * (1 + direction * points / 100) for cost in plain]
            assert verdict._verdict(likely_range(plain, tool), solved_fewer=False) == right


def test_rounding_makes_no_task_cheaper(tmp_path: Path) -> None:
    """For a computer 0.1 + 0.2 is a tiny bit more than 0.3."""
    found = result(tmp_path, ends([0.1, 0.2] * 5, [0.15] * 10), plan([2] * 5))
    assert (found.tasks_cheaper, found.tasks_compared) == (0, 5)


def test_a_result_is_plain_json(tmp_path: Path) -> None:
    runs = ends()
    runs[1, "saver"] = [end(None, "saver", at_least=0.01, tokens=None)]
    for number, made in enumerate((runs, {})):
        found = result(tmp_path / str(number), made)
        assert json.loads(json.dumps(asdict(found), allow_nan=False)) == asdict(found)
