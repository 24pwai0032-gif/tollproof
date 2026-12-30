"""The answers of docs/PLAN.md Phase 2, from the numbers that people send us."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from findings import BadFile, findings, read

from tollproof.report.terminal import as_json
from tollproof.scan import scan

FIXTURES = Path(__file__).parent / "fixtures"
DAYS = 3650


def sent(case: str = "worked", **changes: Any) -> dict[str, Any]:
    """What someone with one of our made-up logs would send."""
    return json.loads(as_json(scan(FIXTURES / case, DAYS))) | changes


def save(folder: Path, *people: dict[str, Any]) -> Path:
    for number, person in enumerate(people):
        (folder / f"{number}.json").write_text(json.dumps(person), encoding="utf-8")
    return folder


def person(repeats: float, unknown: int = 0) -> dict[str, Any]:
    """Someone who spent $100, and this much of it on error streaks and re-runs."""
    numbers = sent()
    numbers["spend"] = dict.fromkeys(numbers["spend"], 0) | {"start": 90.0, "command_output": 10.0}
    ceilings = {"command_output": 10.0, "all_tool_output": 10.0}
    numbers["ceilings"] = dict.fromkeys(numbers["ceilings"], 0) | ceilings
    numbers["leaks"]["rerun"] = {"cost": repeats, "times": 1, "times_without_price": unknown}
    return numbers | {"total_spend": 100.0, "reruns_and_error_streaks_cost": repeats}


def table(text: str, name: str) -> list[str]:
    (row,) = re.findall(rf"^\| {re.escape(name)} \|(.+)\|$", text, re.M)
    return [cell.strip() for cell in row.split("|")]


def test_the_shares_are_the_ones_worked_out_by_hand(tmp_path: Path) -> None:
    text = findings(read(save(tmp_path, sent("worked"))))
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


@pytest.mark.parametrize(
    ("repeats", "drop"),
    [
        ([1, 1, 9], True),
        ([1, 9, 9], False),
        ([1, 1, 9, 9], False),  # half is not more than half
        ([2.99, 2.99, 3.0], True),
        ([2.99, 3.0, 3.0], False),  # 3% is not under 3%
    ],
)
def test_the_guard_needs_a_reason_to_exist(tmp_path: Path, repeats: list, drop: bool) -> None:
    people = [person(float(share)) | {"replies": number} for number, share in enumerate(repeats)]
    text = findings(read(save(tmp_path, *people)))
    assert ("**Drop the guard.**" in text) == drop
    assert ("**Keep the guard in the plan.**" in text) != drop
    under = sum(share < 3 for share in repeats)
    assert f"under 3% for {under} of {len(repeats)} people" in text


def test_an_unknown_price_does_not_count_as_little(tmp_path: Path) -> None:
    """We only know a part of that cost, so it can be over 3%."""
    text = findings(read(save(tmp_path, person(1.0), person(1.0, unknown=2))))
    assert "under 3% for 1 of 2 people" in text
    assert "**Keep the guard in the plan.**" in text


def test_only_percentages_and_no_way_to_tell_who_is_who(tmp_path: Path) -> None:
    people = [person(1.0), person(4.0), sent("rerun_command")]
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    text = findings(read(save(first, *people)))
    assert text == findings(read(save(second, *reversed(people))))  # not in the order of file names
    assert "$" not in text
    assert not re.search(r"\d{4}", text)  # no dates and no counts


@pytest.mark.parametrize(
    "change",
    [
        {"total_spend": "sk-test-TOLLGATE-FAKE"},
        {"total_spend": 0},
        {"total_spend": -1.0},
        {"total_spend": 5.0},  # not what the parts add up to
        {"spend": {"start": "<script>"}},
        {"ceilings": {}},
        {"leaks": []},
        {"label": "measured"},
        {"reruns_and_error_streaks_cost": True},
    ],
)
def test_numbers_that_cannot_be_right_are_refused(tmp_path: Path, change: dict[str, Any]) -> None:
    with pytest.raises(BadFile, match=r"^0\.json: ") as refused:
        read(save(tmp_path, sent(**change)))
    assert "TOLLGATE" not in str(refused.value) and "script" not in str(refused.value)


def test_broken_and_repeated_files_are_refused(tmp_path: Path) -> None:
    with pytest.raises(BadFile, match="no .json files"):
        read(tmp_path)
    save(tmp_path, sent(), sent())
    with pytest.raises(BadFile, match="the same numbers as"):
        read(tmp_path)
    (tmp_path / "1.json").write_text("$ tollproof scan --json", encoding="utf-8")
    with pytest.raises(BadFile, match=r"1\.json: not the output of tollproof scan --json"):
        read(tmp_path)


def test_numbers_copied_from_powershell_can_be_read(tmp_path: Path) -> None:
    """`tollproof scan --json > numbers.json` writes UTF-16 with a mark in Windows PowerShell 5."""
    for name, encoding in (("a", "utf-16"), ("b", "utf-8-sig")):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "0.json").write_text(json.dumps(sent()), encoding=encoding)
        assert findings(read(folder)) == findings(read(save(tmp_path, sent())))
