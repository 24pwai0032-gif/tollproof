"""Our results next to the ones that Astra worked out without seeing our code.

Everything in `tests/crosscheck` is Astra's: made-up trials with the answers, and a second
calculation of the same results. If the two differ, never change Astra's side to make them match.
"""

import json
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
import trials

from tollproof.trial.records import RUN_AGAIN
from tollproof.trial.store import load
from tollproof.trial.verdict import results

ASTRA = Path(__file__).parent / "crosscheck"
CASES = sorted(path.parent for path in ASTRA.glob("*/expected.json"))


def single_values(value: Any, name: str = "") -> dict[str, Any]:
    """Every value by its place, such as `[0].range[1]`."""
    if isinstance(value, dict):
        parts = {f"{name}.{key}": each for key, each in value.items()}
    elif isinstance(value, list):
        parts = {f"{name}[{number}]": each for number, each in enumerate(value)}
    else:
        parts = {}
    found = {key: one for part in parts for key, one in single_values(parts[part], part).items()}
    return found or {name: value}


def differences(ours: Any, theirs: Any, **tolerance: float) -> dict[str, tuple[Any, Any]]:
    """What is not the same, by its place. Numbers may be 0.000001 apart."""
    ours, theirs = single_values(ours), single_values(theirs)
    tolerance = {"rel": 0, "abs": 0.000001} | tolerance
    pairs = {place: (ours.get(place, "-"), theirs.get(place, "-")) for place in ours | theirs}
    return {
        place: (one, other)
        for place, (one, other) in pairs.items()
        if one != pytest.approx(other, **tolerance)
    }


def ours(folder: Path) -> list[dict[str, Any]]:
    return [asdict(result) for result in results(load(folder))]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_every_field_is_the_one_that_astra_expects(case: Path) -> None:
    expected = json.loads((case / "expected.json").read_text(encoding="utf-8"))
    assert not differences(ours(case), expected["results"])


def test_a_difference_is_found() -> None:
    """Otherwise the test above could pass for the wrong reason."""
    assert len(CASES) >= 30
    one = [{"range": [1.0, 2.0], "reasons": [], "claim": None, "verdict": "SAVES"}]
    assert not differences(one, [one[0] | {"range": [1.0000009, 2]}])
    for wrong in (
        {"range": [1.000002, 2.0]},
        {"range": None},
        {"range": [1.0]},
        {"reasons": None},
        {"claim": 0},
        {"verdict": "NOT PROVEN"},
        {"more": 1},
    ):
        assert differences(one, [one[0] | wrong]) and differences([one[0] | wrong], one)


# --- Random trials, for everything that nobody thought of


def random_plan(rng: random.Random) -> dict[str, Any]:
    tools = [
        trials.tool(
            f"tool-{number}",
            kind=rng.choice(["hook", "hook", "proxy"]),
            claim=trials.claim(rng.randint(1, 60), rng.choice(["cost", "output_tokens"])),
        )
        for number in range(rng.choice([1, 1, 2, 3]))
    ]
    counts = [rng.choice([1, 1, 2, 3]) for _ in range(rng.choice([1, 4, 5, 8, 12]))]
    return trials.plan(counts, tools, limit_dollars=rng.choice([0.1, 0.5]))


def random_tokens(rng: random.Random, unknown: float) -> dict[str, dict[str, int]]:
    models = [
        trials.MODEL,
        *rng.sample(["claude-opus-5-6", "claude-sonnet-5-6"], rng.randint(0, 2)),
    ]
    models += ["a-model-without-a-price"] if rng.random() < unknown else []
    kinds = trials.tokens()
    return {model: {kind: rng.randrange(5000) for kind in kinds} for model in models}


def random_ends(rng: random.Random, plan: dict[str, Any]) -> dict[tuple[int, str], list[Any]]:
    """In some trials nothing goes wrong, in others a lot."""
    trouble = rng.choice([0, 0, 0.05, 0.3])
    solves, changes = rng.choice([1, 0.8, 0.4]), rng.choice([0.5, 0.999999, 1, 1.4])
    noise = rng.choice([0, 0.05, 0.3])

    def goes_wrong() -> bool:
        return rng.random() < trouble

    def numbers(side: str) -> dict[str, Any]:
        cost = 0.1 if side == "plain" else 0.1 * changes
        known = {"at_least": rng.choice([0, 0.03, 0.2])}
        known["cost"] = None if goes_wrong() else cost * rng.lognormvariate(0, noise)
        known["tokens"] = None if goes_wrong() else random_tokens(rng, trouble / 10)
        known["turns"] = None if goes_wrong() else rng.randint(0, 30)
        known["largest_prompt"] = rng.choice([None, 100_001]) if goes_wrong() else 100_000
        if goes_wrong():
            known |= {"first_prompt": None, "first_prompt_from_cache": None}
        if side != "plain":
            known |= {"tool_on": not goes_wrong(), "tool_used": rng.choice([True, False, None])}
        return known

    ends: dict[tuple[int, str], list[Any]] = {}
    for number, pair in enumerate(plan["pairs"], 1):
        for side in pair["order"]:
            tries = ends[number, side] = []
            while len(tries) < 3 and goes_wrong():
                ended = rng.choice(RUN_AGAIN)
                more = {} if ended == "lost" else {"at_least": rng.choice([0, 0.02])}
                tries.append(trials.no_result(ended, **more))
            if len(tries) < 3:
                passed = 3 if rng.random() < solves else rng.randrange(3)
                tries.append(trials.end(side=side, **numbers(side), tests_passed=passed))
            if rng.random() < trouble / 30:  # stopped during a run, or before the next one
                ends[number, side] = [*tries[:-1], *rng.choice([[None], []])]
                if not ends[number, side]:
                    del ends[number, side]
                return ends
    return ends


def random_provider(rng: random.Random, lines: Sequence[dict[str, Any]], sides: Sequence[str]):
    """What our numbers add up to, exactly or a bit off."""
    side_of = {line["run"]: line["side"] for line in lines if line["line"] == "start"}
    total: dict[str, dict[str, Counter]] = {side: {} for side in sides}
    for line in lines:
        for model, counts in (line.get("tokens") or {}).items():
            total[side_of[line["run"]]].setdefault(model, Counter()).update(counts)
    off = rng.choice([1, 1, 1.019, 1.021])
    return {
        side: {
            model: {k: round(n * off) for k, n in counts.items()} for model, counts in each.items()
        }
        for side, each in total.items()
    }


def test_both_calculations_agree_on_random_trials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(ASTRA)
    from crosscheck import results as astra

    rng, seen = random.Random(2026), Counter()
    for number in range(250):
        plan = random_plan(rng)
        lines = trials.lines(plan, random_ends(rng, plan))
        more = {}
        if rng.random() < 0.7:
            more["provider"] = random_provider(rng, lines, plan["pairs"][0]["order"])
        folder = trials.write(tmp_path / str(number), plan, lines, **more)
        found = ours(folder)
        # A range can end at a million percent. There, 12 digits have to be enough.
        assert not differences(found, astra(folder), rel=1e-12), folder
        for each in found:
            seen.update([each["verdict"], each["claim"]["answer"], *each["reasons"]])
    # Everything has to come up, or this would not say much.
    assert len(seen) == 5 + 4 + 7 and min(seen.values()) >= 3, seen
