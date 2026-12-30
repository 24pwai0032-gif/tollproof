"""Splitting the spend: every token gets one name, and the parts add up to the total."""

import random
from pathlib import Path

import pytest
from logs import MadeUpLog, call, text

from tollgate_ai.logs.prices import cost, prices_for
from tollgate_ai.logs.reader import read_log
from tollgate_ai.scan.split import PARTS, Bill, split

SAME = 0.000001  # dollars


@pytest.fixture
def log(tmp_path: Path) -> MadeUpLog:
    return MadeUpLog(tmp_path / "demo" / "s1.jsonl")


def bills(log: MadeUpLog) -> list[Bill]:
    return split(read_log(log.path).events)


def spend(log: MadeUpLog) -> dict[str, float]:
    """Dollars for each part that cost anything."""
    found = bills(log)
    total = {part: sum(bill.parts[part] for bill in found) for part in PARTS}
    return {part: dollars for part, dollars in total.items() if dollars}


def total(log: MadeUpLog) -> float:
    """Price every reply directly, without looking at what is in its prompt."""
    replies = [bill.reply for bill in bills(log)]
    priced = [(reply.usage, prices_for(reply.model, reply.usage)) for reply in replies]
    return sum(cost(usage, prices) for usage, prices in priced if prices)


def test_the_parts_add_up_to_the_total(log: MadeUpLog) -> None:
    """One session with everything in it. Nothing may be lost or counted twice."""
    log.message("Fix the total.")
    log.reply(1, text("I will look."), call(1, command="ls"), write=20_000, output=300, thinking=90)
    log.result(1, "app.py\n" * 40)
    log.attachment("total_tokens_reminder", "A reminder that Claude Code wrote.")
    log.message("Also check the name.")
    log.reply(2, call(2, "Read", file_path="app.py"), read=20_000, write=900, output=80)
    log.result(2, "total = 0\n" * 200)
    log.reply(3, call(3, "Grep", pattern="total"), read=20_000, write_5m=2_000, fresh=7, output=60)
    log.result(3, "app.py:1")
    log.reply(4, text("Done."), read=3_000, write=9_000, write_5m=6_000, fresh=5_100, output=20)
    log.compaction()
    log.reply(5, call(4, command="pytest"), read=9_000, write=2_000, output=40, thinking=40)
    log.result(4, "1 failed")
    log.reply(6, text("Hm."), write=5_000, output=10)  # smaller than before, so it was cut
    log.reply(7, text("No price"), read=5_000, write=100, output=10, model="claude-opus-9")
    log.reply(8, text("Haiku"), write=100_001, output=10, model="claude-haiku-5-5")
    assert sum(spend(log).values()) == pytest.approx(total(log), abs=SAME)
    assert set(spend(log)) == set(PARTS)


@pytest.mark.parametrize("seed", range(20))
def test_the_parts_add_up_in_any_session(tmp_path: Path, seed: int) -> None:
    dice = random.Random(seed)
    log = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    size = dice.randint(1, 30_000)
    for number in range(1, 60):
        prompt, output = max(0, size), dice.randint(0, 900)
        read = dice.choice([0, prompt, dice.randint(0, prompt)])
        write = dice.randint(0, prompt - read)
        write_5m = dice.choice([0, dice.randint(0, prompt - read - write)])
        blocks = [text("x" * dice.randint(0, 50)), call(number, dice.choice(["Bash", "Read"]))]
        log.reply(
            number,
            *dice.sample(blocks, dice.randint(1, 2)),
            read=read,
            write=write,
            write_5m=write_5m,
            fresh=prompt - read - write - write_5m,
            output=output,
            thinking=dice.randint(0, output),
            model=dice.choice(["claude-opus-5-6", "claude-haiku-5-5", "claude-opus-9"]),
        )
        for _ in range(dice.randint(0, 2)):
            log.result(number, "y" * dice.choice([0, 30, 400]))
        if dice.random() < 0.3:
            log.message("z" * dice.randint(0, 40))
        if dice.random() < 0.05:
            log.compaction()
        size = prompt + output + dice.choice([0, 700, 5_000, -200])
    parts = spend(log)
    assert sum(parts.values()) == pytest.approx(total(log), abs=SAME)
    assert min(parts.values()) >= 0


def test_the_worked_example_in_the_method(log: MadeUpLog) -> None:
    log.reply(1, call(1, command="ls"), write=10_000, output=200)
    log.result(1, "app.py")
    log.reply(2, call(2, "Read", file_path="app.py"), read=10_000, write=2_000, output=100)
    log.result(2, "total = 0")
    log.reply(3, text("Done."), read=12_000, write=3_000, output=300)
    expected = {"start": 0.084, "file_reads": 0.0232, "command_output": 0.01476}
    expected |= {"tool_calls": 0.00844, "replies": 0.006}
    assert spend(log) == pytest.approx(expected)
    assert sum(spend(log).values()) == pytest.approx(0.1364)


# Below, 1-hour writes cost $8 per million tokens, cache reads $0.20 and output $20.


def new_parts(log: MadeUpLog, tokens: int) -> dict[str, float]:
    """The next reply writes `tokens` more to the cache. How many of them belong to each part?"""
    log.reply(2, text("Done."), read=10_000, write=100 + tokens)
    _, bill = bills(log)
    shares = {part: dollars / 8e-6 for part, dollars in bill.parts.items() if dollars}
    shares["tool_calls"] -= 100  # the output of the first reply, now part of the prompt
    del shares["start"]
    return {part: count for part, count in shares.items() if count > 1e-6}


def test_new_tokens_are_shared_by_characters(log: MadeUpLog) -> None:
    log.reply(1, call(1, command="ls"), call(2, "Read"), write=10_000, output=100)
    log.result(1, "x" * 200)
    log.result(2, "x" * 100)
    log.message("x" * 50)
    log.attachment("total_tokens_reminder", "x" * 50)
    assert new_parts(log, 1_000) == pytest.approx(
        {"command_output": 500, "file_reads": 250, "messages": 125, "notes": 125}
    )


@pytest.mark.parametrize("results", [[], [""], ["", ""]])
def test_new_tokens_that_nothing_explains_are_messages(log: MadeUpLog, results: list[str]) -> None:
    log.reply(1, call(1), call(2), write=10_000, output=100)
    for number, result in enumerate(results, 1):
        log.result(number, result)
    assert new_parts(log, 12) == pytest.approx({"messages": 12})


def test_results_belong_to_the_next_reply(log: MadeUpLog) -> None:
    """Also when more lines of the same reply follow."""
    log.reply(1, call(1), write=10_000, output=100)
    log.result(1, "x" * 10)
    log.reply(1, call(2, "Read"), write=10_000, output=100)
    log.result(2, "x" * 30)
    assert new_parts(log, 400) == pytest.approx({"command_output": 100, "file_reads": 300})


def test_more_thinking_than_output_is_only_the_output(log: MadeUpLog) -> None:
    """We never saw this. The parts must add up anyway."""
    log.reply(1, text("Hello"), write=10_000, output=100, thinking=150)
    (bill,) = split(read_log(log.path).events)
    assert bill.parts["thinking"] == pytest.approx(100 * 20e-6)
    assert bill.parts["replies"] == 0


def test_thinking_comes_first_then_text_and_calls_by_characters(log: MadeUpLog) -> None:
    """The call has 16 characters of input: {"command":"ls"}"""
    log.reply(1, text("x" * 4), call(1, command="ls"), write=10_000, output=130, thinking=30)
    (bill,) = bills(log)
    output = {part: bill.parts[part] / 20e-6 for part in ("thinking", "replies", "tool_calls")}
    assert output == pytest.approx({"thinking": 30, "replies": 20, "tool_calls": 80})

    # The cache read ends inside the thinking, so the order matters.
    log.result(1, "")
    log.reply(2, text("Done."), read=10_010, write=120)
    paid = bills(log)[1].parts
    assert paid["thinking"] == pytest.approx(10 * 0.2e-6 + 20 * 8e-6)
    assert paid["replies"] == pytest.approx(20 * 8e-6)
    assert paid["tool_calls"] == pytest.approx(80 * 8e-6)


def test_output_without_any_text_is_a_reply(log: MadeUpLog) -> None:
    log.reply(1, text(""), write=10_000, output=50)
    assert bills(log)[0].parts["replies"] == pytest.approx(50 * 20e-6)


def test_everything_is_the_start_after_a_compaction(log: MadeUpLog) -> None:
    log.reply(1, call(1), write=10_000, output=100)
    log.result(1, "x" * 500)
    log.compaction()
    log.message("Go on.")
    log.reply(2, text("Yes."), read=4_000, write=6_000)
    second = bills(log)[1]
    assert (second.starts_over, second.cut) == (True, False)
    assert {part for part, dollars in second.parts.items() if dollars} == {"start"}
    assert second.parts["start"] == pytest.approx(4_000 * 0.2e-6 + 6_000 * 8e-6)


@pytest.mark.parametrize(("prompt", "cut"), [(10_100, False), (10_099, True)])
def test_a_prompt_that_shrank_was_cut(log: MadeUpLog, prompt: int, cut: bool) -> None:
    log.reply(1, text("Hello"), write=10_000, output=100)
    log.reply(2, text("Hello"), read=prompt)
    second = bills(log)[1]
    assert (second.cut, second.starts_over) == (cut, cut)
    assert bool(second.parts["replies"]) is not cut


def test_the_first_reply_is_no_cut(log: MadeUpLog) -> None:
    log.reply(1, text("Hello"), write=10_000, output=100)
    (bill,) = bills(log)
    assert (bill.starts_over, bill.cut) == (True, False)


def test_mixed_writes_pay_the_average(log: MadeUpLog) -> None:
    """1,000 tokens for 5 minutes at $5 and 3,000 for 1 hour at $8 per million: $7.25 each."""
    log.reply(1, text("Hello"), write_5m=1_000, write=3_000)
    (bill,) = bills(log)
    assert bill.paid(0, 1_000) == bill.paid(3_000, 4_000) == pytest.approx(1_000 * 7.25e-6)


def test_a_reply_without_a_price_stays_in_the_context(log: MadeUpLog) -> None:
    log.reply(1, call(1), write=10_000, output=100)
    log.result(1, "x" * 10)
    log.reply(2, text("?"), read=10_100, write=500, output=40, model="claude-opus-9")
    log.reply(3, text("Done."), read=10_640, write=60)
    _, unknown, last = bills(log)
    assert unknown.prices is None
    assert set(unknown.parts.values()) == {0.0}
    assert last.parts["command_output"] == pytest.approx(500 * 0.2e-6)
    assert last.parts["replies"] == pytest.approx(40 * 0.2e-6)
    assert last.parts["messages"] == pytest.approx(60 * 8e-6)
