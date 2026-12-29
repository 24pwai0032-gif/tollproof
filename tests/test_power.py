"""Simulate every number in the tables of docs/METHOD.md sections 11 and 12 again, but faster."""

import re

import pytest
from power import LARGER, SMALL, costs_more, rules_out, saves, share
from reference import METHOD

COLUMNS = [("small", SMALL), ("larger", LARGER)]


def table(pattern: str) -> list[tuple[str, ...]]:
    rows = re.findall(rf"^\| {pattern} \| (.+?) \| (.+?) \|$", METHOD, re.MULTILINE)
    assert rows, f"no table rows in METHOD.md for: {pattern}"
    return rows


@pytest.mark.parametrize(("column", "name"), [(0, "small"), (1, "larger")])
def test_pairs_needed(column: int, name: str) -> None:
    for saving, *cells in table(r"(\d+)%"):
        pairs = int(re.match(r"\d+", cells[column])[0])
        count = 3000 if pairs < 150 else 800
        chance = share(saves, count, pairs, -int(saving) / 100, dict(COLUMNS)[name])
        if "minimum" in cells[column]:
            assert chance >= 0.8
        else:
            assert chance == pytest.approx(0.8, abs=0.04), f"{pairs} pairs for {saving}%"


@pytest.mark.parametrize(("column", "name"), [(0, "small"), (1, "larger")])
def test_what_ten_pairs_can_do(column: int, name: str) -> None:
    vary = dict(COLUMNS)[name]

    def check(cells: list[str], chance: float) -> None:
        assert 100 * chance == pytest.approx(int(cells[column].rstrip("%")), abs=2.5)

    for saving, *cells in table(r"Confirm a real saving of (\d+)%"):
        check(cells, share(saves, 4000, 10, -int(saving) / 100, vary))
    for claim, *cells in table(r"Rule out a (\d+)% claim, if the tool really saves 5%"):
        check(cells, share(rules_out(int(claim) / 100), 4000, 10, -0.05, vary))
    for cells in table("Say SAVES for a tool that changes nothing"):
        check(list(cells), share(saves, 4000, 10, 0, vary))


@pytest.mark.parametrize("name", ["small", "larger"])
def test_false_wins_are_rare(name: str) -> None:
    (limit,) = re.findall(r"SAVES in at most ([\d.]+)% of them", METHOD)
    assert 100 * share(saves, 10_000, 10, 0, dict(COLUMNS)[name]) <= float(limit)


def test_dead_weight_shows() -> None:
    (extra, chance) = re.findall(r"add about (\d+)%\. Then 10 pairs show it (\d+)% of", METHOD)[0]
    found = share(costs_more, 4000, 10, int(extra) / 100, SMALL)
    assert 100 * found == pytest.approx(int(chance), abs=2)


def test_the_model_in_the_document_is_the_one_in_the_code() -> None:
    rows = {
        "Size of the tasks": "task_size",
        "Noise between two runs of the same task": "run_noise",
        "Effect of the tool, from task to task": "tool_effect",
    }
    for text, key in rows.items():
        ((small, larger),) = table(text)
        assert (float(small), float(larger)) == (SMALL[key], LARGER[key])
