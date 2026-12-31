"""Compare every field against the hand-checked trial folders."""

import json
from pathlib import Path

import pytest
from crosscheck import results

HERE = Path(__file__).parent
CASES = sorted(p.parent for p in HERE.glob("*/plan.json"))


def check(actual, expected, path="results"):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys(), path
        for name, value in expected.items():
            check(actual[name], value, f"{path}.{name}")
    elif isinstance(expected, list):
        assert len(actual) == len(expected), path
        for index, value in enumerate(expected):
            check(actual[index], value, f"{path}[{index}]")
    elif type(expected) in (float, int):
        assert type(actual) in (float, int), path
        assert abs(actual - expected) < 0.000001, path
    else:
        assert actual == expected, path


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_expected(case):
    expected = json.loads((case / "expected.json").read_text(encoding="utf-8"))
    assert expected["why"]
    check(results(case), expected["results"])
