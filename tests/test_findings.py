"""The answers of docs/PLAN.md Phase 2, from the numbers that people send us."""

import json
import math
import re
from fractions import Fraction
from itertools import count
from pathlib import Path
from statistics import median
from typing import Any

import pytest
from findings import BadFile, findings, read
from logs import MadeUpLog, call

from tollproof.report.terminal import as_json
from tollproof.scan import scan

FIXTURES = Path(__file__).parent / "fixtures"
REPLIES = 50
new_number = count().__next__


def sent(logs: Path = FIXTURES / "worked") -> dict[str, Any]:
    """What someone with these made-up logs would send. The logs are older than 30 days."""
    return json.loads(as_json(scan(logs, 3650))) | {"days": 30}


def save(folder: Path, *people: dict[str, Any]) -> Path:
    for old in folder.glob("*.json"):
        old.unlink()
    for number, person in enumerate(people):
        (folder / f"{number}.json").write_text(json.dumps(person), encoding="utf-8")
    return folder


def person(repeats: float = 0.0, unknown: str = "", **leaks: float) -> dict[str, Any]:
    """Someone who spent $100, with this much of it on error streaks and re-runs.

    `unknown` is a leak that also happened in one of 2 replies without a known price.
    """
    numbers = sent() | {"since": f"2026-01-01T00:00:00.{new_number():06}+00:00"}
    numbers["spend"] = dict.fromkeys(numbers["spend"], 0) | {"start": 90.0, "command_output": 10.0}
    ceilings = {"command_output": 10.0, "all_tool_output": 10.0}
    numbers["ceilings"] = dict.fromkeys(numbers["ceilings"], 0) | ceilings
    for kind, dollars in ({"rerun": repeats} | leaks).items():
        numbers["leaks"][kind] = {"cost": dollars, "times": 1, "times_without_price": 0}
    if unknown:
        numbers["leaks"][unknown] |= {"times": 2, "times_without_price": 1}
    both, read_again = unknown in ("rerun", "error_streak"), unknown == "repeat_read"
    all_three = repeats + max(leaks.get("repeat_read", 0), 0)
    return numbers | {
        "total_spend": 100.0,
        "replies": REPLIES,
        "replies_without_price": 2 if unknown else 0,
        "reruns_and_error_streaks": {"cost": repeats, "without_price": both},
        "all_repeats": {"cost": all_three, "without_price": both or read_again},
    }


def table(text: str, name: str) -> list[str]:
    (row,) = re.findall(rf"^\| {re.escape(name)} \|(.+)\|$", text, re.M)
    return [cell.strip() for cell in row.split("|")]


def biggest(text: str) -> list[str]:
    return re.findall(r"^- .+", text, re.M)


def test_the_shares_are_the_ones_worked_out_by_hand(tmp_path: Path) -> None:
    text = findings(read(save(tmp_path, sent())))
    by_hand = json.loads((FIXTURES / "worked" / "expected.json").read_text(encoding="utf-8"))
    total = sum(by_hand["spend"].values())
    for name, kind in (
        ("Shrinks command output", "command_output"),
        ("Shrinks all tool output", "all_tool_output"),
        ("Makes the agent talk less", "replies"),
        ("Lowers the effort", "thinking"),
    ):
        share = f"{100 * by_hand['ceilings'][kind] / total:.1f}%"
        assert table(text, name) == [share] * 4  # the middle, the lowest, the highest and this one


def test_middle_lowest_and_highest(tmp_path: Path) -> None:
    people = [person(repeats) for repeats in (1.0, 2.0, 4.0, 9.0)]
    text = findings(read(save(tmp_path, *people)))
    middle, lowest, highest, *each = table(text, "Same command again, same result")
    assert (middle, lowest, highest) == ("3.0%", "1.0%", "9.0%")
    assert sorted(each) == ["1.0%", "2.0%", "4.0%", "9.0%"]


def test_very_little_is_not_shown_as_nothing(tmp_path: Path) -> None:
    people = [person(0.01), person(0.0), person(1e-9, repeat_read=-1e-9)]  # sums are never exact
    text = findings(read(save(tmp_path, *people)))
    assert sorted(table(text, "Same command again, same result")[3:]) == ["0.0%", "<0.1%", "<0.1%"]
    assert set(table(text, "Same file read again, same result")) == {"0.0%"}


# --- The most a tool could save


def test_a_ceiling_never_stands_without_its_conditions(tmp_path: Path) -> None:
    """docs/METHOD.md section 4: it is not a strict limit, so always say when it holds."""
    long = person(9.0) | {"ceiling_can_be_too_low": True}
    text = findings(read(save(tmp_path, person(1.0), long, person(1.0))))
    assert "the same steps, with the same model, prices and cache" in text
    number = table(text, "Same command again, same result")[3:].index("9.0%") + 1
    assert f"It can be too low for person {number}. Some Haiku 5.5 prompts were over" in text
    assert "Haiku" not in findings(read(save(tmp_path, person(), person(), person())))


# --- The biggest leak


def test_the_biggest_leak_of_each_person_is_counted(tmp_path: Path) -> None:
    people = [
        person(1.0, repeat_read=5.0),
        person(0.0, repeat_read=2.0, cold_restart_break=1.0),
        person(0.0, cold_restart_break=4.0),
        person(0.0),  # without any leak
    ]
    assert biggest(findings(read(save(tmp_path, *people)))) == [
        "- Same file read again, same result: the biggest leak for 2 of 4 people",
        "- Coming back after the cache expired: the biggest leak for 1 of 4 people",
    ]


def test_two_leaks_can_be_equally_big(tmp_path: Path) -> None:
    """A computer adds up 0.1 + 0.2 to a little more than 0.3, so to more than both together."""
    assert biggest(findings(read(save(tmp_path, person(0.3, error_streak=0.1 + 0.2))))) == [
        "- Same command again, same result: the biggest leak for 1 of 1 people",
        "- Same error 3 or more times in a row: the biggest leak for 1 of 1 people",
    ]


def test_no_leak_is_the_biggest_if_a_missing_price_could_change_it(tmp_path: Path) -> None:
    people = [
        person(1.0, repeat_read=5.0),
        person(1.0, repeat_read=5.0, unknown="rerun"),  # the re-runs could cost more
        person(1.0, repeat_read=5.0, unknown="repeat_read"),  # this can only make it bigger
        person(unknown="rerun"),  # and here there is no other leak
    ]
    assert biggest(findings(read(save(tmp_path, *people)))) == [
        "- Same file read again, same result: the biggest leak for 2 of 4 people",
        "- Same command again, same result: the biggest leak for 1 of 4 people",
        "- For 1 of 4 people we cannot tell, because a price is missing.",
    ]


# --- Missing prices


def test_a_missing_price_is_not_zero(tmp_path: Path) -> None:
    people = [person(repeat_read=2.0), person(repeat_read=4.0), person(unknown="repeat_read")]
    text = findings(read(save(tmp_path, *people)))
    middle, lowest, highest, *each = table(text, "Same file read again, same result")
    assert (middle, lowest, highest) == ("3.0%", "2.0%", "4.0%")
    assert sorted(each) == ["2.0%", "4.0%", "?"]
    number = each.index("?") + 1
    assert f"some replies had no known price: 4.0% for person {number}." in text  # 2 of 50
    heads = [f"{n}*" if n == number else str(n) for n in (1, 2, 3)]
    for title in ("Kind of tool", "Leak"):
        assert table(text, title) == ["Middle", "Lowest", "Highest", *heads]


def test_nothing_is_known(tmp_path: Path) -> None:
    text = findings(read(save(tmp_path, person(unknown="rerun"))))
    assert table(text, "Same command again, same result") == ["?"] * 4
    assert "The middle was ?, the highest ?." in text


def test_without_missing_prices_nothing_is_said_about_them(tmp_path: Path) -> None:
    text = findings(read(save(tmp_path, person(1.0), person(9.0))))
    assert not re.search(r"\*`|\?`|\d\*|cannot tell|missing", text)


# --- The guard


def test_a_result_that_is_two_leaks_counts_once_for_the_guard(tmp_path: Path) -> None:
    """The same dollars can be a re-run and part of an error streak."""
    text = findings(read(save(tmp_path, person(2.0, error_streak=2.0))))
    assert "under 3% for 1 of 1 people. The middle was 2.0%, the highest 2.0%." in text


@pytest.mark.parametrize(
    ("repeats", "drop"),
    [
        ([1, 1, 9], True),
        ([1, 9, 9], False),
        ([1, 1, 9, 9], False),  # half is not more than half
        ([2.99, 2.99999, 3.0], True),
        ([2.99, 3.0, 3.0], False),  # 3% is not under 3%
    ],
)
def test_the_guard_needs_a_reason_to_exist(tmp_path: Path, repeats: list, drop: bool) -> None:
    text = findings(read(save(tmp_path, *(person(float(share)) for share in repeats))))
    assert text.endswith("\n**Drop the guard.**" if drop else "\n**Keep the guard in the plan.**")
    under = sum(share < 3 for share in repeats)
    assert f"under 3% for {under} of {len(repeats)} people" in text
    middle, highest = median(repeats), max(repeats)
    assert f"The middle was {middle:.1f}%, the highest {highest:.1f}%." in text


def test_exactly_3_percent_is_not_under_3_percent(tmp_path: Path) -> None:
    """The same command twice, and nothing else. The computer adds it up to a little under 3%."""
    log = MadeUpLog(tmp_path / "logs" / "demo" / "s1.jsonl")
    for number, tokens in ((1, 4_906), (2, 5_009)):
        again = call(number, "PowerShell", command="Get-Content x")
        log.reply(number, again, fresh=tokens, output=10)
        log.result(number, "OK")
    numbers = sent(log.path.parents[1])
    # Opus 5.6: input $4, output $20, cache read $0.20. All of the second reply was avoidable.
    repeat, total = 5_009 * Fraction("0.2") + 10 * 20, (4_906 + 5_009) * 4 + 2 * 10 * 20
    assert repeat / total == Fraction(3, 100)
    assert numbers["reruns_and_error_streaks"]["cost"] / numbers["total_spend"] < 0.03
    text = findings(read(save(tmp_path, numbers)))
    assert "under 3% for 0 of 1 people." in text
    assert "**Keep the guard in the plan.**" in text


@pytest.mark.parametrize("kind", ["rerun", "error_streak"])
def test_an_unknown_price_does_not_count_as_little(tmp_path: Path, kind: str) -> None:
    """We only know a part of that cost, so it can be over 3%."""
    text = findings(read(save(tmp_path, person(1.0), person(1.0, unknown=kind))))
    assert "under 3% for 1 of 2 people. For 1 of 2 people we cannot tell" in text
    assert text.endswith("**Keep the guard in the plan.** The missing prices could change that.")


def test_both_together_can_miss_a_price_that_neither_misses_alone(tmp_path: Path) -> None:
    """tests/test_leaks.py has a log where that happens."""
    numbers = person() | {"replies_without_price": 1}
    for together in ("reruns_and_error_streaks", "all_repeats"):
        numbers[together]["without_price"] = True
    text = findings(read(save(tmp_path, numbers)))
    assert "under 3% for 0 of 1 people. For 1 of 1 people we cannot tell" in text
    assert "The middle was ?" in text


def test_a_missing_price_can_also_make_a_share_smaller(tmp_path: Path) -> None:
    """4% of what we know can be 2% of everything. 1% can only become less."""
    some = {"replies_without_price": 25}
    people = [person(4.0), person(4.0) | some, person(1.0) | some]
    text = findings(read(save(tmp_path, *people)))
    assert "under 3% for 1 of 3 people. For 1 of 3 people we cannot tell" in text
    assert text.endswith("**Keep the guard in the plan.** The missing prices could change that.")

    text = findings(read(save(tmp_path, *people, person(4.0))))
    assert text.endswith("\n**Keep the guard in the plan.**")  # one more would be half, not more
    text = findings(read(save(tmp_path, person(1.0), person(1.0), people[1])))
    assert text.endswith("\n**Drop the guard.**")


# --- What people send


def test_only_percentages_and_no_way_to_tell_who_is_who(tmp_path: Path) -> None:
    people = [person(1.0), person(4.0, unknown="rerun"), sent(FIXTURES / "rerun_command")]
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    text = findings(read(save(first, *people)))
    assert text == findings(read(save(second, *reversed(people))))  # not in the order of file names
    assert "$" not in text
    assert not re.search(r"\d{4}", text)  # no dates and no counts


def test_the_output_of_every_made_up_log_is_accepted(tmp_path: Path) -> None:
    """The checks below must never refuse what Tollproof really prints."""
    cases = [case for case in FIXTURES.iterdir() if case.is_dir()]
    assert len(cases) == 70
    for case in cases:
        assert len(read(save(tmp_path, sent(case)))) == 1


def test_someone_whose_spend_we_do_not_know_is_refused(tmp_path: Path) -> None:
    """No reply has a known price, so there is nothing to take a share of."""
    log = MadeUpLog(tmp_path / "logs" / "demo" / "s1.jsonl")
    log.reply(1, fresh=1_000, output=10, model="claude-opus-9")
    with pytest.raises(BadFile, match="or nothing spent"):
        read(save(tmp_path, sent(log.path.parents[1])))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("label", "measured"),
        ("since", None),
        ("total_spend", "sk-test-TOLLGATE-FAKE"),
        ("total_spend", 0),
        ("total_spend", -1.0),
        ("total_spend", 120.0),  # not what the parts add up to
        ("web_searches", -1),
        ("web_searches", math.inf),
        ("spend.start", "<script>"),
        ("spend.something_else", 0),
        ("ceilings", {}),
        ("ceilings.replies", 5.0),  # nothing was spent on them
        ("ceilings.command_output", 9.0),  # less than was spent on it
        ("leaks", []),
        ("leaks.rerun.cost", 2.5),  # more than re-runs and error streaks together
        ("leaks.error_streak.cost", 2.5),
        ("leaks.repeat_read.cost", 3.5),  # more than all repeats
        ("leaks.cold_restart_break.cost", 60.0),  # with the other one, more than everything
        ("leaks.rerun.times", 0),  # and still it cost something
        ("leaks.rerun.times", 1.5),
        ("leaks.cold_restart_other.times_without_price", 3),  # of 2 times
        ("replies_without_price", REPLIES + 1),
        ("reruns_and_error_streaks.cost", True),
        ("reruns_and_error_streaks.cost", -1.0),
        ("reruns_and_error_streaks.cost", math.nan),
        ("reruns_and_error_streaks.cost", math.inf),
        ("reruns_and_error_streaks.cost", 0),  # less than the re-runs alone
        ("reruns_and_error_streaks.cost", 3.5),  # more than all repeats
        ("all_repeats.cost", 100.5),  # more than everything
        ("all_repeats.without_price", 1),
    ],
)
def test_numbers_that_cannot_be_right_are_refused(tmp_path: Path, field: str, value: Any) -> None:
    leaks = {"repeat_read": 1.0, "error_streak": 1.0, "cold_restart_break": 3.0}
    numbers = person(2.0, "cold_restart_other", **leaks, cold_restart_other=41.0)
    assert len(read(save(tmp_path, numbers))) == 1
    *above, name = field.split(".")
    part = numbers
    for step in above:
        part = part[step]
    part[name] = value
    with pytest.raises(BadFile, match=r"^0\.json: not the output of tollproof scan") as refused:
        read(save(tmp_path, numbers))
    assert "TOLLGATE" not in str(refused.value) and "script" not in str(refused.value)


@pytest.mark.parametrize("kind", ["rerun", "error_streak", "repeat_read"])
def test_a_missing_price_must_be_missing_everywhere(tmp_path: Path, kind: str) -> None:
    for forget in ("reruns_and_error_streaks", "all_repeats", "replies_without_price"):
        numbers = person(1.0, unknown=kind)
        if forget == "replies_without_price":
            numbers[forget] = 0
        elif numbers[forget]["without_price"]:
            numbers[forget]["without_price"] = False
        else:
            continue
        with pytest.raises(BadFile):
            read(save(tmp_path, numbers))


def test_broken_files_are_refused(tmp_path: Path) -> None:
    with pytest.raises(BadFile, match="no .json files"):
        read(tmp_path)
    save(tmp_path, person(), person())
    for text in ("$ tollproof scan --json", "[]", '"days"', "{}"):
        (tmp_path / "1.json").write_text(text, encoding="utf-8")
        with pytest.raises(BadFile, match=r"^1\.json: not the output of tollproof scan"):
            read(tmp_path)


def test_everyone_counts_once(tmp_path: Path) -> None:
    """Astra turned a Keep into a Drop with one person's numbers, sent twice."""
    first = person(1.0)
    for again in (first, first | {"replies": REPLIES + 1}):  # the same file, or a bit later
        with pytest.raises(
            BadFile, match=r"^2\.json: the same person as 0\.json\. Keep the newest"
        ):
            read(save(tmp_path, first, person(9.0), again))


def test_everyone_sends_the_same_30_days(tmp_path: Path) -> None:
    shown = {"shown_leak": "rerun", "events": []}
    for other in ({"days": 31}, {"days": None}, shown):
        with pytest.raises(BadFile, match=r"^0\.json: ask for it again, without --days and --show"):
            read(save(tmp_path, person(1.0) | other))


def test_numbers_copied_from_powershell_can_be_read(tmp_path: Path) -> None:
    """`tollproof scan --json > numbers.json` writes UTF-16 with a mark in Windows PowerShell 5."""
    for name, encoding in (("a", "utf-16"), ("b", "utf-8-sig")):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "0.json").write_text(json.dumps(sent()), encoding=encoding)
        assert findings(read(folder)) == findings(read(save(tmp_path, sent())))
