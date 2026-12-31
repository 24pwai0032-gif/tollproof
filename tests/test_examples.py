"""Work out every example in docs/examples.toml again, with the real code.

Two examples wait for theirs: which files are tests (Phase 6) and the dead weight (Phase 4).
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import trials
from logs import FOLDER, MadeUpLog, call, text
from reference import (
    EXAMPLES,
    LOG_FORMAT,
    METHOD,
    PRICES,
    SETTINGS,
    blocks,
    is_test_file,
    rows,
    section,
)

from tollproof.logs.prices import MODELS, cost, prices_for
from tollproof.logs.reader import (
    IGNORED,
    Block,
    Call,
    Event,
    Message,
    Note,
    Reply,
    Result,
    Usage,
    characters,
    full_path,
    read_log,
)
from tollproof.names import SHOWN_TOOLS
from tollproof.scan import leaks, scan
from tollproof.scan.ceiling import TOUCHES
from tollproof.scan.split import PARTS, Bill, split
from tollproof.trial.records import RESULTS
from tollproof.trial.stats import t_point
from tollproof.trial.store import Trial, load
from tollproof.trial.verdict import claim_answer, provider_differs, results

DOLLARS = 0.000001  # two amounts closer than this are the same
NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)


def examples(name: str) -> pytest.MarkDecorator:
    cases = EXAMPLES[name]
    return pytest.mark.parametrize("case", cases, ids=[case.get("why", "")[:60] for case in cases])


def usage_of(case: dict[str, Any]) -> Usage:
    return Usage(
        fresh=case.get("input", 0),
        cache_read=case.get("cache_read", 0),
        write_5m=case.get("write_5m", 0),
        write_1h=case.get("write_1h", 0),
        output=case.get("output", 0),
        standard=case.get("speed", "standard") == "standard",
        us_only=case.get("inference_geo") == "us",
    )


@examples("reply")
def test_what_a_reply_costs(case: dict[str, Any]) -> None:
    usage = usage_of(case["usage"])
    prices = prices_for(case["model"], usage)
    if case["cost"] == "unknown":
        assert prices is None
    else:
        assert cost(usage, prices) == pytest.approx(case["cost"], rel=1e-9)


def test_the_code_has_the_prices_in_the_document() -> None:
    ours = {name: (row["input"], row["output"], row["cache_read"]) for name, row in MODELS.items()}
    assert ours == PRICES


def test_days_counts_both_ends(tmp_path: Path) -> None:
    case = EXAMPLES["days"]
    counted = []
    for number, time in enumerate(case["counts"] + case["does_not_count"]):
        log = MadeUpLog(tmp_path / str(number) / "demo" / "s1.jsonl")
        log.reply(number, text("Hello"), write=1_000)
        log.lines = [json.dumps(json.loads(log.lines[0]) | {"timestamp": time}).encode()]
        now = datetime.fromisoformat(case["now"])
        counted += [time] * scan(log.path.parents[1], case["days"], now).replies
    assert counted == case["counts"]


def reply(name: str, minutes: float = 0, model: str = "claude-opus-5-6", **usage: int) -> Reply:
    return Reply(name, model, NOON + timedelta(minutes=minutes), usage_of(usage))


@examples("cut")
def test_a_cut_compares_with_the_last_prompt_plus_the_last_output(case: dict[str, Any]) -> None:
    first = reply("first", write_1h=case["last_prompt"], output=case["last_output"])
    second = split([first, reply("second", cache_read=case["prompt"])])[1]
    assert case["prompt"] - case["last_prompt"] - case["last_output"] == case["new"]
    assert second.cut is case["cut"]


def test_a_ceiling_is_not_a_strict_limit() -> None:
    case = EXAMPLES["price_step"]

    def dollars(cache_read: int) -> float:
        usage = usage_of({"cache_read": cache_read})
        return cost(usage, prices_for(case["model"], usage))

    before, after = dollars(case["cache_read"]), dollars(case["cache_read"] - case["removed"])
    assert before - after == pytest.approx(case["real_saving"])
    share = case["removed"] / case["cache_read"]
    assert before * share == pytest.approx(case["cost_of_removed"])
    assert case["real_saving"] > 40 * case["cost_of_removed"]


@examples("cold_restart")
def test_cold_restarts_compare_with_the_last_prompt(case: dict[str, Any]) -> None:
    prompt = case["last_prompt"] + case["last_output"]
    first = reply("first", write_1h=case["last_prompt"], output=case["last_output"])
    second = reply("second", cache_read=case["cache_read"], write_1h=prompt - case["cache_read"])
    found = leaks.find_restarts(split([first, second]))
    assert case["last_prompt"] - case["cache_read"] == case["missed"]
    assert [restart.missed for restart in found] == [case["missed"]] * case["counts"]
    if "cost" in case:
        assert found[0].cost.dollars == pytest.approx(case["cost"])


@examples("restart_reason")
def test_the_reason_for_a_restart(case: dict[str, Any]) -> None:
    writes = {"1h": {"write_1h": 5_000}, "5m": {"write_5m": 5_000}}
    writes["both"] = {"write_1h": 2_000, "write_5m": 3_000}
    model = "claude-opus-5-6" if case["same_model"] else "claude-sonnet-5-6"
    first = reply("first", **writes[case["last_write"]])
    second = reply("second", minutes=case["minutes"], model=model, write_1h=5_000)
    (restart,) = leaks.find_restarts(split([first, second]))
    assert restart.reason == case["reason"]


def test_the_code_has_the_parts_and_ceilings_in_the_document() -> None:
    assert [part.strip("`") for part, _ in rows(METHOD, "Part | What is in it")] == list(PARTS)
    touched = [re.findall(r"`(\w+)`", row[2]) for row in rows(METHOD, "Kind of tool")]
    assert touched == [list(parts) for parts in TOUCHES.values()]


def test_the_code_ignores_the_line_types_in_the_document() -> None:
    (others,) = re.findall(r"\*\*Other known types, .*?:\*\* (.*)", LOG_FORMAT)
    known = set(re.findall(r"`([\w-]+)`", others)) | {"api-request-blob", "call-started"}
    assert known == IGNORED


def test_the_report_only_names_the_tools_in_the_document() -> None:
    (names,) = blocks(section(LOG_FORMAT, 3), "text")
    assert set(names.split()) == SHOWN_TOOLS
    assert len(SHOWN_TOOLS) == 60


def test_the_code_has_the_lists_and_patterns_in_the_document() -> None:
    for name in "reading checking ignored runners never quiet clean durations".split():
        ours = getattr(leaks, name.upper())
        assert [list(row) if isinstance(row, tuple) else row for row in ours] == SETTINGS[name]


@pytest.mark.parametrize("command", EXAMPLES["commands"]["on_the_list"])
def test_reading_and_checking_commands_can_repeat(command: str) -> None:
    assert leaks.on_the_list(command)


@pytest.mark.parametrize("command", EXAMPLES["commands"]["not_on_the_list"])
def test_other_commands_count_as_a_change(command: str) -> None:
    assert not leaks.on_the_list(command)


@examples("same_result")
def test_the_same_result(case: dict[str, Any]) -> None:
    first, second = leaks.without_times(case["first"]), leaks.without_times(case["second"])
    assert (first == second) is case["same"]


@examples("same_error")
def test_the_same_error(case: dict[str, Any]) -> None:
    first, second = leaks.cleaned_error(case["first"]), leaks.cleaned_error(case["second"])
    assert first == case["cleaned"]
    assert (first == second) is case["same"]


@examples("same_file")
def test_the_same_file(case: dict[str, Any]) -> None:
    first, second = (full_path(case[key], case["cwd"]) for key in ("first", "second"))
    assert (first == second) is case["same"]


@examples("same_input")
def test_the_same_input(case: dict[str, Any], tmp_path: Path) -> None:
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    first, second = (json.loads(case[key]) for key in ("first", "second"))
    log.reply(1, call(1, "Edit", **first), call(2, "Edit", **second))
    ((one, two),) = (event.calls for event in read_log(log.path).events)
    assert (one.what == two.what) is case["same"]


@examples("characters")
def test_counting_characters(case: dict[str, Any]) -> None:
    assert characters(case["block"]) == case["count"]


def result(name: str, size: int, tool: str = "Bash") -> Result:
    return Result(Call(name, tool), NOON, size, "", 0, failed=False)


@examples("share")
def test_sharing_new_tokens(case: dict[str, Any]) -> None:
    new: list[Event] = [reply("first", write_1h=10_000)]
    kinds = {"command_output": lambda n: result("a", n), "messages": Message, "notes": Note}
    new += [kinds[part](count) for part, count in case["characters"].items()]
    second = split([*new, reply("second", cache_read=10_000, write_1h=case["new"])])[1]
    tokens = {part: second.parts[part] / second.prices.write for part in case["tokens"]}
    assert tokens == pytest.approx(case["tokens"])


@examples("history")
def test_what_counts_as_a_repeat(case: dict[str, Any], tmp_path: Path) -> None:
    """Every event becomes a line in a log file, and its number is the ID of the call."""
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    prompt = 0
    for number, event in enumerate(case["events"], 1):
        log.folder = event.get("cwd", FOLDER)
        prompt += 1_000
        match event.get("line"):
            case "message":
                log.message("Go on.")
            case "note":
                log.attachment("total_tokens_reminder", "A reminder.")
            case "edited_text_file":
                log.attachment("edited_text_file", "It changed.", filename=event["file"])
            case "compaction":
                log.compaction()
            case "cut":
                prompt = 0
                log.reply(number, text("Hm."))
            case None:
                tool, given = event["tool"], event["input"]
                name = "command" if tool in ("Bash", "PowerShell") else "file_path"
                log.reply(number, call(number, tool, **{name: given}), read=prompt)
                failed = "error" in event
                log.result(number, event["error" if failed else "result"], failed)
    events = read_log(log.path).events
    cuts = {bill.reply.id for bill in split(events) if bill.cut}
    assert len(cuts) == sum(event.get("line") == "cut" for event in case["events"])
    found = leaks.find_repeats(events, cuts)
    streaks = [failure for streak in found.error_streak for failure in streak]
    for kind, repeats in (
        ("rerun", found.rerun),
        ("error_streak", streaks),
        ("repeat_read", found.repeat_read),
    ):
        numbers = [int(repeat.call.id.removeprefix("toolu_")) for repeat in repeats]
        assert numbers == case.get(kind, []), kind


def session(first_prompt: int, replies: list[dict[str, Any]]) -> tuple[list[Bill], set[str]]:
    """The bills of a session with a cache that works, and the IDs of its repeats."""
    events: list[Event] = []
    repeats: set[str] = set()
    read, new = 0, first_prompt
    for number, wanted in enumerate(replies):
        this = reply(f"msg_{number}", cache_read=read, write_1h=new, output=wanted["output"])
        events.append(this)
        for kind in ("results", "repeats"):
            for size in wanted.get(kind, []):
                name = f"{kind}_{number}_{len(events)}"
                this.calls.append(Call(name, "Bash"))
                events.append(result(name, size))
                repeats |= {name} if kind == "repeats" else set()
        if not wanted.get("avoidable"):
            this.blocks.append(Block("replies", 5))
        read += new
        new = wanted["output"] + sum(wanted.get("results", [])) + sum(wanted.get("repeats", []))
    return split(events), repeats


@examples("repeat")
def test_a_repeat_costs_what_the_session_would_have_saved(case: dict[str, Any]) -> None:
    bills, repeats = session(case["first_prompt"], case["replies"])
    costs = leaks.cost_of_repeats(bills, repeats)
    assert set(costs) == (repeats if case["cost"] else set())
    assert sum(cost.dollars for cost in costs.values()) == pytest.approx(case["cost"])

    without = [
        {"output": wanted["output"], "results": wanted.get("results", [])}
        for wanted in case["replies"]
        if not wanted.get("avoidable")
    ]
    shorter, _ = session(case["first_prompt"], without)
    saved = sum(sum(bill.parts.values()) for bill in bills)
    saved -= sum(sum(bill.parts.values()) for bill in shorter)
    assert saved == pytest.approx(case["cost"])


def one_trial(folder: Path, case: dict[str, Any]) -> Trial:
    """The files of a trial with these costs, one list for each task, and read by the real code."""
    costs = {
        side: [task if isinstance(task, list) else [task] for task in case[side]]
        for side in ("plain", "tool")
    }
    counts = [len(task) for task in costs["plain"]]
    pairs = sum(counts)
    # A pair that is missing gets a task of its own.
    counts += [1] * (case.get("planned_pairs", pairs) - pairs)
    solved = dict(zip(("plain", "tool"), case.get("solved", [pairs, pairs]), strict=True))
    unknown = [each for task in costs["tool"] for each in task if isinstance(each, dict)]
    tested = trials.tool(
        "saver",
        kind=case.get("kind", "hook"),
        spends_elsewhere=case.get("spends_elsewhere", False),
        claim=trials.claim(case["claim"]) if "claim" in case else None,
    )
    # The other tools cost the same as this one.
    others = [trials.tool(f"other-{number}") for number in range(1, case.get("tools", 1))]
    limit = unknown[0]["to"] if unknown else 0.5
    plan = trials.plan(counts, [tested, *others], limit_dollars=limit)
    ends = {}
    for side, tasks in costs.items():
        runs = [(number, dollars) for number, task in enumerate(tasks) for dollars in task]
        for pair, (task, dollars) in enumerate(runs, 1):
            missing = isinstance(dollars, dict)
            end = trials.end(
                None if missing else dollars,
                side,
                at_least=dollars["from"] if missing else 0,
                tests_passed=3 if task < solved[side] else 0,
            )
            if side == "tool":
                end["tool_on"] = pair <= case.get("tool_on", pairs)
            same = ["plain"] if side == "plain" else [each["name"] for each in plan["tools"]]
            ends |= {(pair, name): [end] for name in same}
    provider = {}
    if "provider_is_higher_by" in case:
        for side, percent in zip(("plain", "saver"), case["provider_is_higher_by"], strict=True):
            output = round(1000 * pairs * (1 + percent / 100))
            provider["provider"] = provider.get("provider", {})
            provider["provider"][side] = {trials.MODEL: trials.tokens(output=output)}
    return load(trials.write(folder, plan, trials.lines(plan, ends), **provider))


def rounded(numbers: list[float] | None) -> list[float] | str:
    return "none" if numbers is None else [round(number, 1) for number in numbers]


@examples("trial")
def test_verdicts(case: dict[str, Any], tmp_path: Path) -> None:
    found = results(one_trial(tmp_path, case))[0]
    assert (found.verdict, found.reasons) == (case["verdict"], case.get("reasons", []))
    if "change" in case:
        assert round(found.change, 1) == case["change"]
    if "range" in case:
        assert rounded(found.range) == case["range"]
    if "at_best" in case:
        assert round(found.change_at_best, 1) == case["at_best"]["change"]
        assert rounded(found.range_at_best) == case["at_best"]["range"]
    if "typical_change" in case:
        assert found.typical_change == pytest.approx(case["typical_change"])
    if "pairs_for_10_percent" in case:
        assert found.pairs_for_10_percent == case["pairs_for_10_percent"]
    if "claim" in case:
        assert found.claim["answer"] == case["answer"]


@examples("claim")
def test_claims(case: dict[str, Any]) -> None:
    found = None if case["range"] == "none" else case["range"]
    assert claim_answer(found, case["claim"]) == case["answer"]


@examples("attempts")
def test_which_run_counts(case: dict[str, Any], tmp_path: Path) -> None:
    plan = trials.plan(1)
    first = plan["pairs"][0]["order"][0]
    ends = [
        trials.end(side=first) if ended in RESULTS else trials.no_result(ended)
        for ended in case["ended"]
    ]
    for end, ended in zip(ends, case["ended"], strict=True):
        end["ended"] = ended
    trial = load(trials.write(tmp_path, plan, trials.lines(plan, {(1, first): ends})))
    if case["counts"] == "run again":
        assert not trial.done and trial.next == (1, first)
    else:
        run = trial.done[1, first]
        assert run.start.run == case["counts"] == len(trial.runs)
        assert run.solved is (case["ended"][-1] in RESULTS)


@examples("provider")
def test_the_numbers_of_the_provider(case: dict[str, Any]) -> None:
    differs = provider_differs(case["ours"], case["provider"])
    assert round(differs, 1) == case["differs"]
    assert (abs(differs) < 2.0001) is case["matches"]


@examples("solved")
def test_tasks_solved(case: dict[str, Any], tmp_path: Path) -> None:
    plan = trials.plan([len(task) for task in case["plain"]])
    ends = {}
    for side, name in (("plain", "plain"), ("tool", "saver")):
        for pair, solved in enumerate([run for task in case[side] for run in task], 1):
            ends[pair, name] = [trials.end(side=name, tests_passed=3 if solved else 2)]
    (found,) = results(load(trials.write(tmp_path, plan, trials.lines(plan, ends))))
    assert list(found.solved.values()) == case["average"]
    assert found.luck == (None if case["luck"] == "no difference seen" else case["luck"])


def test_which_files_are_tests() -> None:
    case = EXAMPLES["test_files"]
    assert all(is_test_file(path) for path in case["yes"])
    assert not any(is_test_file(path) for path in case["no"])


@examples("budget")
def test_may_the_next_run_start(case: dict[str, Any], tmp_path: Path) -> None:
    limits = {"limit_dollars": case["limit_per_run"], "budget_dollars": case["cap"]}
    plan = trials.plan(2, **limits)
    first, second = plan["pairs"][0]["order"]
    ends = {
        (1, first): [trials.end(case["spent"], first)],
        (1, second): [trials.no_result()] * case["started_without_a_result"],
    }
    trial = load(trials.write(tmp_path, plan, trials.lines(plan, ends)))
    assert trial.another_run_fits is case["may_start"]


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
    checked = "reply days cut characters share price_step cold_restart restart_reason commands"
    checked += " same_result same_error same_file same_input history repeat"
    checked += " trial claim attempts solved test_files budget provider t_point dead_weight"
    assert set(EXAMPLES) == set(checked.split())
