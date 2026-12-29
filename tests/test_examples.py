"""Work out every example in docs/examples.toml again, from the rules in the documents."""

import statistics
from datetime import datetime, timedelta
from typing import Any

import pytest
from reference import (
    EXAMPLES,
    PRICES,
    claim_answer,
    cleaned_error,
    cost_per_task,
    full_path,
    luck,
    on_the_list,
    pairs_for,
    reply_cost,
    restart_reason,
    same_result,
    shares,
    t_point,
    total_range,
    verdict,
)

DOLLARS = 0.000001  # two amounts closer than this are the same


def examples(name: str) -> pytest.MarkDecorator:
    cases = EXAMPLES[name]
    return pytest.mark.parametrize("case", cases, ids=[case.get("why", "")[:60] for case in cases])


@examples("reply")
def test_what_a_reply_costs(case: dict[str, Any]) -> None:
    cost = reply_cost(case["model"], case["usage"])
    if case["cost"] == "unknown":
        assert cost is None
    else:
        assert cost == pytest.approx(case["cost"], rel=1e-9)


def test_days_counts_both_ends() -> None:
    case = EXAMPLES["days"]
    end = datetime.fromisoformat(case["now"])
    start = end - timedelta(days=case["days"])
    assert all(start <= datetime.fromisoformat(time) <= end for time in case["counts"])
    assert not any(start <= datetime.fromisoformat(time) for time in case["does_not_count"])


@examples("cut")
def test_a_cut_compares_with_the_last_prompt_plus_the_last_output(case: dict[str, Any]) -> None:
    assert case["prompt"] - case["last_prompt"] - case["last_output"] == case["new"]
    assert case["cut"] is (case["new"] < 0)


def test_a_ceiling_is_not_a_strict_limit() -> None:
    case = EXAMPLES["price_step"]

    def cost(cache_read: int) -> float:
        usage = {"cache_read": cache_read, "write_1h": 0, "output": 0}
        return reply_cost(case["model"], usage) or 0

    before, after = cost(case["cache_read"]), cost(case["cache_read"] - case["removed"])
    assert before - after == pytest.approx(case["real_saving"])
    share = case["removed"] / case["cache_read"]
    assert before * share == pytest.approx(case["cost_of_removed"])
    assert case["real_saving"] > 40 * case["cost_of_removed"]


@examples("cold_restart")
def test_cold_restarts_compare_with_the_last_prompt(case: dict[str, Any]) -> None:
    missed = case["last_prompt"] - case["cache_read"]
    assert missed == case["missed"]
    assert case["counts"] is (missed >= 1000 and missed * 5 >= case["last_prompt"])
    if "cost" in case:
        price_in, _, price_read = PRICES["claude-opus-5-6"]
        assert missed * (2 * price_in - price_read) / 1e6 == pytest.approx(case["cost"])


@examples("restart_reason")
def test_the_reason_for_a_restart(case: dict[str, Any]) -> None:
    reason = restart_reason(case["last_write"], case["minutes"], case["same_model"])
    assert reason == case["reason"]


@pytest.mark.parametrize("command", EXAMPLES["commands"]["on_the_list"])
def test_reading_and_checking_commands_can_repeat(command: str) -> None:
    assert on_the_list(command)


@pytest.mark.parametrize("command", EXAMPLES["commands"]["not_on_the_list"])
def test_other_commands_count_as_a_change(command: str) -> None:
    assert not on_the_list(command)


@examples("same_result")
def test_the_same_result(case: dict[str, Any]) -> None:
    assert same_result(case["first"], case["second"]) is case["same"]


@examples("same_error")
def test_the_same_error(case: dict[str, Any]) -> None:
    first, second = cleaned_error(case["first"]), cleaned_error(case["second"])
    assert first == case["cleaned"]
    assert (first == second) is case["same"]


@examples("same_file")
def test_the_same_file(case: dict[str, Any]) -> None:
    first, second = (full_path(case[key], case["cwd"]) for key in ("first", "second"))
    assert (first == second) is case["same"]


def test_a_repeat_costs_what_the_session_would_have_saved_without_it() -> None:
    case = EXAMPLES["repeat"]
    model = case["model"]
    price_in, price_out, price_read = PRICES[model]
    session = case["session"]
    again, *later = session[2:]
    marked = again["output"] + later[0]["write_1h"] - again["output"]
    by_the_rule = (
        again["output"] * price_out
        + marked * 2 * price_in
        + marked * price_read
        + (again["cache_read"] + again["write_1h"]) * price_read
    ) / 1e6
    assert by_the_rule == pytest.approx(case["cost"])

    with_it = sum(reply_cost(model, reply) or 0 for reply in session)
    without_it = sum(reply_cost(model, reply) or 0 for reply in case["without_the_repeat"])
    assert with_it - without_it == pytest.approx(case["cost"])


@examples("trial")
def test_verdicts(case: dict[str, Any]) -> None:
    assert verdict(case) == (case["verdict"], case.get("reason"))
    plain, tool = (cost_per_task(case[side], "from") for side in ("plain", "tool"))
    found = total_range(plain, tool)
    if "change" in case:
        assert round(100 * (sum(tool) / sum(plain) - 1), 1) == case["change"]
    if "typical_change" in case:
        changes = [b / a - 1 for a, b in zip(plain, tool, strict=True)]
        assert 100 * statistics.median(changes) == pytest.approx(case["typical_change"])
    if case.get("range") == "none":
        assert found is None
    elif "range" in case:
        assert found is not None
        assert [round(100 * end, 1) for end in found] == case["range"]
    if "pairs_for_10_percent" in case:
        assert found is not None
        assert pairs_for(0.10, found, len(plain)) == case["pairs_for_10_percent"]


@examples("claim")
def test_claims(case: dict[str, Any]) -> None:
    found = None if case["range"] == "none" else tuple(case["range"])
    assert claim_answer(found, case["claim"]) == case["answer"]


@examples("solved")
def test_tasks_solved(case: dict[str, Any]) -> None:
    plain, tool = shares(case["plain"]), shares(case["tool"])
    averages = [str(sum(side) / len(side)) for side in (plain, tool)]
    assert averages == case["average"]
    assert luck(plain, tool) == case["luck"]


@examples("budget")
def test_may_the_next_run_start(case: dict[str, Any]) -> None:
    set_aside = (case["started_without_a_result"] + 1) * case["limit_per_run"]
    assert (case["spent"] + set_aside <= case["cap"]) is case["may_start"]


@pytest.mark.parametrize("case", EXAMPLES["t_point"])
def test_t_points(case: dict[str, Any]) -> None:
    found = t_point(1 - 0.025 / case["tools"], case["tasks"] - 1)
    assert round(found, 3) == case["t"]


def test_dead_weight() -> None:
    case = EXAMPLES["dead_weight"]
    price_in, _, price_read = PRICES[case["model"]]
    read = case["replies"] - case["replies_that_wrote_it"]
    extra = read * price_read + case["replies_that_wrote_it"] * 2 * price_in
    assert extra * case["block"] / 1e6 == pytest.approx(case["extra"], abs=DOLLARS)
    assert round(100 * case["extra"] / case["plain_total"], 1) == case["extra_percent"]


def test_every_example_is_checked() -> None:
    """A new kind of example needs a test here."""
    checked = "reply days cut price_step cold_restart restart_reason commands same_result"
    checked += " same_error same_file repeat trial claim solved budget t_point dead_weight"
    assert set(EXAMPLES) == set(checked.split())
