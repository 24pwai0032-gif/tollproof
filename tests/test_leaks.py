"""Both columns of the leak table in docs/METHOD.md: what counts, and what must not count.

Every test writes a log file and runs a whole scan over it.
"""

import time
from pathlib import Path
from typing import Any

import pytest
from logs import MadeUpLog, call, text

from tollproof.scan import Scan, scan
from tollproof.scan.leaks import cleaned_error, without_times


@pytest.fixture
def log(tmp_path: Path) -> MadeUpLog:
    return MadeUpLog(tmp_path / "demo" / "s1.jsonl")


def scanned(*logs: MadeUpLog) -> Scan:
    for log in logs:
        folder = log.path.parents[1]
    return scan(folder)


def found(log: MadeUpLog, leak: str) -> list[list[str]]:
    """The IDs of every event of this leak."""
    return [event.ids for event in scanned(log).leaks[leak]]


class Session:
    """An agent at work. Every step is one reply with one call and its result."""

    def __init__(self, log: MadeUpLog) -> None:
        self.log, self.number, self.prompt = log, 0, 10_000
        log.message("Fix the total.")

    def step(self, tool: str, result: Any, failed: bool = False, **tool_input: Any) -> None:
        self.number += 1
        self.log.reply(
            self.number, call(self.number, tool, **tool_input), read=self.prompt, output=100
        )
        self.log.result(self.number, result, failed)
        self.prompt += 1_000

    def bash(self, command: str, result: str = "ok", failed: bool = False) -> None:
        self.step("Bash", result, failed, command=command)

    def read(self, file: str, result: Any = "total = 0") -> None:
        self.step("Read", result, file_path=file)

    def end(self) -> None:
        self.log.reply(99, text("Done."), read=self.prompt, output=10)


@pytest.fixture
def session(log: MadeUpLog) -> Session:
    return Session(log)


# --- Cold restart. Opus 5.6: cache read $0.20, 5-minute write $5, 1-hour write $8 per million.


def restart(log: MadeUpLog, read: int, prompt: int = 10_000, **first: int) -> list[Any]:
    """Two replies. The second one gets `read` tokens from the cache."""
    log.reply(1, text("Hello"), **(first or {"write": prompt}))
    log.wait(61)
    log.reply(2, text("Hello again"), read=read, write=prompt - read)
    return scanned(log).leaks["cold_restart"]


def test_a_cold_restart_counts(log: MadeUpLog) -> None:
    (event,) = restart(log, read=0)
    assert (event.ids, event.reason, event.tokens) == (["msg_2"], "after a break", 10_000)
    assert event.cost == pytest.approx(10_000 * (8 - 0.2) / 1e6)


def test_only_a_part_missed(log: MadeUpLog) -> None:
    """The missed tokens come right after the cached ones, and pay what they really paid."""
    log.reply(1, text("Hello"), write=10_000)
    log.reply(2, text("Hello"), read=6_000, write=3_000, fresh=2_000)
    (event,) = scanned(log).leaks["cold_restart"]
    assert (event.reason, event.tokens) == ("other reason", 4_000)
    assert event.cost == pytest.approx((3_000 * 8 + 1_000 * 4 - 4_000 * 0.2) / 1e6)


@pytest.mark.parametrize(
    ("prompt", "read", "counts"),
    [
        (10_000, 8_000, True),  # exactly 20%
        (10_000, 8_001, False),
        (3_000, 2_000, True),  # exactly 1,000 tokens
        (3_000, 2_001, False),
    ],
)
def test_a_cold_restart_needs_20_percent_and_1000_tokens(
    log: MadeUpLog, prompt: int, read: int, counts: bool
) -> None:
    assert bool(restart(log, read, prompt)) is counts


def test_the_first_reply_of_a_file_is_no_cold_restart(tmp_path: Path) -> None:
    main = MadeUpLog(tmp_path / "demo" / "s1.jsonl")
    main.reply(1, call(1, "Agent"), write=10_000)
    helper = MadeUpLog(tmp_path / "demo" / "s1" / "subagents" / "agent-1.jsonl")
    helper.wait(61)
    helper.reply(2, text("Found it."), write=10_000)
    assert scanned(main, helper).leaks["cold_restart"] == []


def test_the_first_reply_after_a_compaction_is_no_cold_restart(log: MadeUpLog) -> None:
    log.reply(1, text("Hello"), write=10_000)
    log.compaction()
    log.reply(2, text("Hello"), write=10_000)
    assert found(log, "cold_restart") == []


def test_the_first_reply_after_a_cut_is_no_cold_restart(log: MadeUpLog) -> None:
    log.reply(1, text("Hello"), write=10_000, output=1)
    log.reply(2, text("Hello"), write=10_000)
    assert scanned(log).cuts == 1
    assert found(log, "cold_restart") == []


@pytest.mark.parametrize(
    ("first", "minutes", "model", "reason"),
    [
        ({"write": 10_000}, 60, "claude-opus-5-6", "after a break"),  # and one second
        ({"write": 10_000}, 59, "claude-opus-5-6", "other reason"),
        ({"write_5m": 10_000}, 5, "claude-opus-5-6", "after a break"),
        ({"write_5m": 10_000}, 4, "claude-opus-5-6", "other reason"),
        ({"write": 10_000}, 60, "claude-sonnet-5-6", "other reason"),
        ({"write": 5_000, "write_5m": 5_000}, 90, "claude-opus-5-6", "unknown"),
        ({"fresh": 10_000}, 90, "claude-opus-5-6", "unknown"),
    ],
)
def test_the_reason_for_a_cold_restart(
    log: MadeUpLog, first: dict[str, int], minutes: float, model: str, reason: str
) -> None:
    log.reply(1, text("Hello"), **first)
    log.wait(minutes)
    log.reply(2, text("Hello"), write=10_000, model=model)
    assert [event.reason for event in scanned(log).leaks["cold_restart"]] == [reason]


def test_exactly_one_hour_is_not_too_long(log: MadeUpLog) -> None:
    log.reply(1, text("Hello"), write=10_000)
    log.wait(59 + 59 / 60)  # the next line comes one second later
    log.reply(2, text("Hello"), write=10_000)
    assert [event.reason for event in scanned(log).leaks["cold_restart"]] == ["other reason"]


# --- Re-run, same result


def test_a_rerun_counts(session: Session) -> None:
    session.bash("pytest -q", "\x1b[32m5 passed\x1b[0m in 0.31s")
    session.read("app.py")
    session.step("Grep", "app.py:1", pattern="total")
    session.bash("pytest -q", "5 passed in 1.02s")
    session.bash("pytest -q", "5 passed in 0.30s")
    session.end()
    assert found(session.log, "rerun") == [["toolu_4"], ["toolu_5"]]


@pytest.mark.parametrize(
    "between",
    [
        lambda session: session.step("Edit", "ok", file_path="app.py"),
        lambda session: session.step("Write", "ok", file_path="new.py"),
        lambda session: session.bash("npm install"),
        lambda session: session.step("PowerShell", "ok", command="Remove-Item app.py"),
        lambda session: session.step("Agent", "ok", prompt="Fix it"),
        lambda session: session.step("mcp__demo__write", "ok"),
        lambda session: session.log.message("Look again."),
        lambda session: session.log.attachment("queued_command", "Look again."),
        lambda session: session.log.attachment("edited_text_file", filename="/home/demo/app.py"),
        lambda session: session.log.result(77, "a result without its call"),
        lambda session: session.log.compaction(),
    ],
)
def test_no_rerun_if_something_could_have_changed(session: Session, between: Any) -> None:
    session.bash("git status", "clean")
    between(session)
    session.bash("git status", "clean")
    session.end()
    assert found(session.log, "rerun") == []


def test_no_rerun_with_another_result_folder_or_shell(session: Session) -> None:
    session.bash("ls", "app.py")
    session.bash("ls", "app.py new.py")
    session.step("PowerShell", "app.py", command="ls")
    session.log.folder = "/home/demo/src"
    session.bash("ls", "app.py")
    session.end()
    assert found(session.log, "rerun") == []


def test_no_rerun_of_a_command_that_is_not_on_the_list(session: Session) -> None:
    session.bash("python app.py", "3")
    session.bash("python app.py", "3")
    session.end()
    assert found(session.log, "rerun") == []


def test_no_rerun_in_another_log_file(tmp_path: Path) -> None:
    first = Session(MadeUpLog(tmp_path / "demo" / "s1.jsonl"))
    second = Session(MadeUpLog(tmp_path / "demo" / "s2.jsonl"))
    second.number = 10
    for session in (first, second):
        session.bash("git status", "clean")
    first.end()
    second.log.reply(98, text("Done."), read=second.prompt)
    assert scanned(first.log, second.log).leaks["rerun"] == []


# --- Error streak


def test_an_error_streak_counts_from_the_third_failure(session: Session) -> None:
    errors = [
        "Exit code 1\n/home/demo/app.py:12: KeyError: 'total' at 0x7f3a2c9d, 0.31s",
        "Exit code 1\n/home/demo/src/app.py:98: KeyError: 'total' at 0x10be44f0, 1.2s",
        "Exit code 1\nC:\\demo\\app.py:7: KeyError: 'total' at 0x1, 14s",
        "Exit code 1\napp.py:7: KeyError: 'total' at 0x2, 0.02s",
    ]
    for number, error in enumerate(errors):
        session.bash(f"python app.py {number}", error, failed=True)
        session.step("Edit", "ok", file_path="app.py")
    session.end()
    assert found(session.log, "error_streak") == [["toolu_5", "toolu_7"]]


def test_a_failure_that_a_pipe_hid_counts_too(session: Session) -> None:
    for number in range(1, 4):
        session.log.reply(number, call(number, command="pytest | tail"), read=10_000 * number)
        hidden = {"toolUseResult": {"hiddenRunFailure": "tests"}}
        session.log.result(number, "1 failed in 0.3s", **hidden)
    session.log.reply(4, text("Hm."), read=40_000)
    assert found(session.log, "error_streak") == [["toolu_3"]]


def test_two_streaks(session: Session) -> None:
    for error in ("KeyError: 'a'", "KeyError: 'b'"):
        for _ in range(3):
            session.bash("python app.py", error, failed=True)
    session.end()
    assert found(session.log, "error_streak") == [["toolu_3"], ["toolu_6"]]


@pytest.mark.parametrize(
    "between",
    [
        lambda session: session.bash("python app.py", "KeyError: 'name'", failed=True),
        lambda session: session.bash("python app.py", "", failed=True),
        lambda session: session.bash("python app.py", "3"),
        lambda session: session.log.message("Try again."),
        lambda session: session.log.compaction(),
    ],
)
def test_no_error_streak_after_another_error_or_a_pass(session: Session, between: Any) -> None:
    for _ in range(2):
        session.bash("python app.py", "KeyError: 'total'", failed=True)
    between(session)
    for _ in range(2):
        session.bash("python app.py", "KeyError: 'total'", failed=True)
    session.end()
    assert found(session.log, "error_streak") == []


def test_a_search_that_found_nothing_is_no_error(session: Session) -> None:
    for number in range(1, 4):
        session.log.reply(number, call(number, command="grep x y"), read=10_000 * number)
        nothing = {"toolUseResult": {"returnCodeInterpretation": "No matches found"}}
        session.log.result(number, "", **nothing)
    session.log.reply(4, text("Hm."), read=40_000)
    assert found(session.log, "error_streak") == []


# --- Repeat read


def test_a_repeat_read_counts(session: Session) -> None:
    image = [{"type": "image", "source": {"type": "base64", "data": "AAAA"}}]
    session.read("app.py")
    session.read("plan.png", image)
    session.bash("npm install")
    session.log.message("Look again.")
    session.read("/home/demo/app.py")
    session.read("plan.png", image)
    session.end()
    assert found(session.log, "repeat_read") == [["toolu_4"], ["toolu_5"]]


@pytest.mark.parametrize(
    "between",
    [
        lambda session: session.step("Edit", "ok", file_path="/home/demo/app.py"),
        lambda session: session.step("Write", "ok", file_path="app.py"),
        lambda session: session.step("NotebookEdit", "ok", notebook_path="app.py"),
        lambda session: session.log.attachment("edited_text_file", filename="/home/demo/app.py"),
        lambda session: session.log.compaction(),
    ],
)
def test_no_repeat_read_after_a_change(session: Session, between: Any) -> None:
    session.read("app.py")
    between(session)
    session.read("app.py")
    session.end()
    assert found(session.log, "repeat_read") == []


def test_no_repeat_read_after_a_cut(session: Session) -> None:
    session.read("app.py")
    session.prompt = 5_000
    session.bash("npm install")
    session.read("app.py")
    session.end()
    assert scanned(session.log).cuts == 1
    assert found(session.log, "repeat_read") == []


def test_no_repeat_read_with_another_result(session: Session) -> None:
    session.read("app.py", "lines 1 to 100")
    session.read("app.py", "lines 101 to 200")
    session.read("other.py", "lines 1 to 100")
    for data in ("AAAA", "BBBB"):
        session.read("plan.png", [{"type": "image", "source": {"type": "base64", "data": data}}])
    session.end()
    assert found(session.log, "repeat_read") == []


def test_no_repeat_read_in_a_subagent(tmp_path: Path) -> None:
    main = Session(MadeUpLog(tmp_path / "demo" / "s1.jsonl"))
    main.read("app.py")
    main.end()
    helper = Session(MadeUpLog(tmp_path / "demo" / "s1" / "subagents" / "agent-1.jsonl"))
    helper.number = 10
    helper.read("app.py")
    helper.log.reply(98, text("Found it."), read=helper.prompt)
    assert scanned(main.log, helper.log).leaks["repeat_read"] == []


# --- What it cost


def test_a_repeat_that_nobody_paid_for_does_not_count(session: Session) -> None:
    """The log ends right after it, and the reply also wrote text."""
    session.read("app.py")
    session.log.reply(5, text("Again."), call(5, "Read", file_path="app.py"), read=11_000)
    session.log.result(5, "total = 0")
    assert found(session.log, "repeat_read") == []


@pytest.mark.parametrize("model", ["claude-opus-5-6", "claude-opus-9"])
def test_nobody_pays_for_an_empty_result(log: MadeUpLog, model: str) -> None:
    """The second search found nothing again. The first time its reply did other work too."""
    search = {"command": "grep total app.py"}
    log.reply(1, call(1, **search), write=10_000, output=100, model=model)
    log.result(1, "")
    log.reply(2, text("Again."), call(2, **search), read=10_000, write=100, output=100, model=model)
    log.result(2, "")
    log.reply(3, text("Done."), read=10_100, write=100, output=100, model=model)
    assert found(log, "rerun") == []
    log.reply(4, call(4, **search), read=10_200, write=100, output=100, model=model)
    log.result(4, "")
    assert found(log, "rerun") == [["toolu_4"]]  # that whole reply was avoidable


def test_an_avoidable_reply_paid_for_itself(session: Session) -> None:
    session.read("app.py")
    session.read("app.py")
    (event,) = scanned(session.log).leaks["repeat_read"]
    assert event.cost == pytest.approx((11_000 * 0.2 + 100 * 20) / 1e6)


@pytest.mark.parametrize("compaction", [True, False], ids=["compaction", "cut"])
def test_a_repeat_is_gone_after_a_compaction_or_a_cut(session: Session, compaction: bool) -> None:
    session.read("app.py")
    session.read("app.py")
    session.bash("npm install")
    if compaction:
        session.log.compaction()
    session.prompt = 11_500  # the new prompt reaches past the place where the repeat was
    session.bash("npm test")
    session.end()
    (event,) = scanned(session.log).leaks["repeat_read"]
    # Its own reply, and the 1,000 tokens it added, which only the next reply still had to read.
    assert event.cost == pytest.approx((11_000 * 0.2 + 100 * 20 + 1_000 * 0.2) / 1e6)


def test_one_result_can_be_two_leaks_but_is_paid_once(session: Session) -> None:
    for _ in range(3):
        session.bash("pytest -q", "1 failed in 0.31s", failed=True)
    session.end()
    result = scanned(session.log)
    assert [event.ids for event in result.leaks["rerun"]] == [["toolu_2"], ["toolu_3"]]
    assert [event.ids for event in result.leaks["error_streak"]] == [["toolu_3"]]
    rerun = sum(event.cost for event in result.leaks["rerun"])
    assert result.all_repeats.dollars == pytest.approx(rerun)
    assert result.reruns_and_streaks.dollars == pytest.approx(rerun)


def test_reruns_and_streaks_are_marked_together(session: Session) -> None:
    """Phase 2 asks for this number. Repeat reads are not in it."""
    for _ in range(2):
        session.bash("git status")
    for _ in range(3):
        session.bash("python app.py", "KeyError: 'total'", failed=True)
    for _ in range(2):
        session.read("app.py")
    session.end()
    result = scanned(session.log)
    # The prompts grow from 10,000 to 17,000 tokens. Each repeat adds 1,000 to the ones after it.
    rerun, streak = 11_000 * 0.2 + 100 * 20, 14_000 * 0.2 + 100 * 20
    carried = (1 + 1 + 2 + 2 + 2) * 1_000 * 0.2
    assert result.reruns_and_streaks.dollars == pytest.approx((rerun + streak + carried) / 1e6)
    read = 16_000 * 0.2 + 100 * 20
    carried = (1 + 1 + 2 + 3) * 1_000 * 0.2
    assert result.all_repeats.dollars == pytest.approx((rerun + streak + read + carried) / 1e6)


def test_only_repeats_of_the_same_kind_make_a_reply_avoidable(session: Session) -> None:
    """One reply with a re-run and a repeat read. Neither kind alone explains the whole reply."""
    session.bash("git status", "x" * 50)
    session.read("app.py", "y" * 50)
    calls = [call(3, command="git status"), call(4, "Read", file_path="app.py")]
    session.log.reply(3, *calls, read=12_000, output=100)
    session.log.result(3, "x" * 50)
    session.log.result(4, "y" * 50)
    session.log.reply(5, text("Done."), read=12_000, write=1_100)
    result = scanned(session.log)
    alone = 500 * 8 / 1e6  # half of the 1,000 new tokens, written once
    assert [event.cost for event in result.leaks["rerun"]] == [pytest.approx(alone)]
    assert [event.cost for event in result.leaks["repeat_read"]] == [pytest.approx(alone)]
    whole = (12_000 * 0.2 + 100 * 20 + 1_100 * 8) / 1e6
    assert result.all_repeats.dollars == pytest.approx(whole)


@pytest.mark.parametrize("speed", ["standard", "fast"])
def test_repeats_can_miss_a_price_that_no_kind_misses_alone(session: Session, speed: str) -> None:
    """A reply made a re-run and a third failure, and no other reply paid for their results.

    Alone, neither explains the reply. Together they do, and fast mode has no known price.
    """
    error = "File does not exist."
    failing = [call(number, "Read", file_path=f"{number}.py") for number in (2, 3, 5)]
    session.log.reply(1, call(1, command="git status"), *failing[:2], write=10_000)
    session.log.result(1, "clean")
    session.log.result(2, error, failed=True)
    session.log.result(3, error, failed=True)
    again = [call(4, command="git status"), failing[2]]
    session.log.reply(2, *again, read=10_000, output=100, speed=speed)
    session.log.result(4, "clean")
    session.log.result(5, error, failed=True)
    result = scanned(session.log)
    assert result.leaks["rerun"] == result.leaks["error_streak"] == []
    whole = (10_000 * 0.2 + 100 * 20) / 1e6 if speed == "standard" else 0
    for together in (result.reruns_and_streaks, result.all_repeats):
        assert together.dollars == pytest.approx(whole)
        assert together.without_price is (speed == "fast")


def test_one_missing_price_is_not_forgotten(session: Session) -> None:
    """Only the first of two repeats has no known price. The second one is in another file."""
    other = MadeUpLog(session.log.path.with_name("s2.jsonl"))
    for log, speed in ((session.log, "fast"), (other, "standard")):
        for number in (1, 2):
            step = f"{speed}{number}"
            prompt = 10_000 + 1_000 * number
            log.reply(step, call(step, command="ls"), read=prompt, output=100, speed=speed)
            log.result(step, "app.py")
    result = scanned(session.log, other)
    assert [event.without_price for event in result.leaks["rerun"]] == [True, False]
    whole = (12_000 * 0.2 + 100 * 20) / 1e6
    for together in (result.reruns_and_streaks, result.all_repeats):
        assert (together.dollars, together.without_price) == (pytest.approx(whole), True)


# --- Speed


@pytest.mark.parametrize("piece", ["a", "1", "a.", "/a", "1.1", "0x"])
def test_one_very_long_word_does_not_stop_the_scan(piece: str) -> None:
    """With simpler patterns this took minutes."""
    word = piece * 100_000
    start = time.perf_counter()
    cleaned_error(f"error {word}")
    without_times(word)
    assert time.perf_counter() - start < 2
