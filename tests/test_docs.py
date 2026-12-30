"""Keep the documents in step with each other. Nothing here tests Tollgate's own code.

Astra builds from the documents alone, so a wrong number or a dead reference costs real work.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from reference import DOCS, EXAMPLES, LOG_FORMAT, METHOD, PRICES, blocks, log_shapes

ROOT = DOCS.parent
PLAN = (DOCS / "PLAN.md").read_text(encoding="utf-8")
SECURITY = (DOCS / "SECURITY.md").read_text(encoding="utf-8")
DOCUMENTS = sorted([*ROOT.glob("*.md"), *DOCS.iterdir()])
CODE = sorted([*ROOT.glob("src/**/*.py"), *ROOT.glob("tests/*.py"), ROOT / "pyproject.toml"])
# The plan names these files, and a later phase writes them.
LATER = {"docs/findings.md": 2, "docs/trial-format.md": 3}


def names(paths: list[Path]) -> list[str]:
    return [path.relative_to(ROOT).as_posix() for path in paths]


def rows(document: str, first_cell: str) -> list[list[str]]:
    """The rows of the table whose heading starts with this cell."""
    table = document.split(f"| {first_cell} |", 1)[1].split("\n\n")[0]
    return [[cell.strip() for cell in line.strip("| ").split(" | ")] for line in lines_of(table)]


def lines_of(table: str) -> list[str]:
    return [line for line in table.splitlines()[1:] if not line.startswith("|---")]


def section(document: str, number: int) -> str:
    return re.split(r"^## ", document.split(f"\n## {number}. ", 1)[1], flags=re.M)[0]


# --- Every document


@pytest.mark.parametrize("path", DOCUMENTS, ids=names(DOCUMENTS))
def test_plain_text_only(path: Path) -> None:
    """No em dashes, curly quotes or odd spaces."""
    odd = {char for char in path.read_text(encoding="utf-8") if ord(char) > 126}
    assert not odd


@pytest.mark.parametrize("path", DOCUMENTS + CODE, ids=names(DOCUMENTS + CODE))
def test_every_reference_leads_somewhere(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    folders = "docs|tests" if path.suffix == ".md" else "docs"  # elsewhere tests/ can be made up
    for name in re.findall(rf"(?<![\w/.])(?:{folders})/[\w-]+\.\w+", text):
        assert (ROOT / name).exists() or name in LATER, name

    pattern = r"(?:([\w-]+\.md)`? )?\bsections? (\d+(?:(?:, | and | to )\d+)*)"
    for name, numbers in re.findall(pattern, text):
        if not name and path.suffix != ".md":
            continue  # code only names a section together with its document
        target = DOCS / name if name else path
        headings = re.findall(r"^## (\d+)\. ", target.read_text(encoding="utf-8"), re.M)
        for number in re.findall(r"\d+", numbers):
            assert number in headings, f"{target.name} has no section {number}"


def test_later_files_are_really_later() -> None:
    assert not [name for name in LATER if (ROOT / name).exists()]


def test_nothing_offers_what_we_dropped() -> None:
    """A switch that shows private text, and a key inside the container."""
    for path in DOCUMENTS:
        text = path.read_text(encoding="utf-8")
        assert "--reveal" not in text
        assert "key inside the container" not in text


# --- METHOD.md and log-format.md


def test_worked_example_adds_up() -> None:
    price_in, price_out, read = PRICES["claude-opus-5-6"]
    write = 2 * price_in
    by_hand = {
        "start": 10_000 * (write + 2 * read),
        "file_reads": 2_900 * write,
        "command_output": 1_800 * (write + read),
        "tool_calls": 300 * price_out + 300 * write + 200 * read,
        "replies": 300 * price_out,
    }
    found = dict(re.findall(r"^\| `(\w+)` \| \$([\d.]+) \|", section(METHOD, 3), re.M))
    assert {part: float(cost) for part, cost in found.items()} == pytest.approx(
        {part: cost / 1e6 for part, cost in by_hand.items()}
    )
    assert "**$0.13640**" in METHOD
    assert sum(by_hand.values()) / 1e6 == pytest.approx(0.1364)


def test_expected_json_follows_the_rules() -> None:
    (block,) = blocks(section(LOG_FORMAT, 8), "json")
    case = json.loads(block)
    parts = [part.strip("`") for part, _ in rows(METHOD, "Part | What is in it")]
    assert list(case["spend"]) == parts
    price_in, price_out, read = PRICES["claude-opus-5-6"]
    each = {"input": price_in, "output": price_out, "cache_read": read}
    each |= {"cache_write_5m": 1.25 * price_in, "cache_write_1h": 2 * price_in}
    total = sum(count * each[kind] for kind, count in case["tokens"].items()) / 1e6
    assert sum(case["spend"].values()) == pytest.approx(total)

    ceilings = [re.findall(r"`(\w+)`", row[2]) for row in rows(METHOD, "Kind of tool")]
    assert list(case["ceilings"].values()) == pytest.approx(
        [sum(case["spend"][part] for part in touched) for touched in ceilings]
    )
    # Every field is explained, or explains itself.
    explained = section(LOG_FORMAT, 8).split("```")[-1]
    for name in set(case) - {"why", "tokens", "leaks"}:
        assert f"`{name}`" in explained, name
    for leak in case["leaks"]:
        assert f"`{leak}`" in explained, leak


def test_all_counts_come_from_one_sample() -> None:
    def number(text: str) -> int:
        return int(text.replace(",", ""))

    found = re.search(r"That is (\d+) files, [\d,]+ lines and ([\d,]+) replies", LOG_FORMAT)
    files, replies = number(found[1]), number(found[2])
    assert sum(int(count) for count in re.findall(r"\((\d+) files\)", LOG_FORMAT)) == files
    caches = r"([\d,]+) replies wrote only .*?, (\d+) only to .*?, (\d+) wrote nothing"
    assert sum(number(count) for count in re.search(caches, LOG_FORMAT).groups()) == replies
    research = (DOCS / "RESEARCH.md").read_text(encoding="utf-8")
    assert f"on {files} real log files with {found[2]} replies" in research


def fields(value: Any) -> set[str]:
    """Every field name in a log line, at any depth."""
    if isinstance(value, dict):
        return set(value).union(*(fields(inner) for inner in value.values()))
    return set().union(*(fields(inner) for inner in value)) if isinstance(value, list) else set()


def test_log_shapes_cover_every_line_we_use() -> None:
    shapes = log_shapes()
    assert all(set(shape) == {"about", "line"} for shape in shapes)
    shown = set().union(*(fields(shape["line"]) for shape in shapes))
    columns = [" ".join(row[1:3]) for row in rows(LOG_FORMAT, "Line")]
    needed = [name for text in columns for name in re.findall(r"`([a-z_][\w.\[\]]+)`", text)]
    needed += re.findall(r"^\| `([\w.]+)` \|", section(LOG_FORMAT, 4), re.M)
    needed += "hiddenRunFailure returnCodeInterpretation exitMeaning filePath".split()
    assert len(needed) > 25
    for name in needed:
        for step in name.replace("[]", "").split("."):
            assert step in shown, f"no made-up line shows {name}"

    types = {shape["line"]["type"] for shape in shapes}
    types |= {shape["line"].get("attachment", {}).get("type") for shape in shapes}
    for name in "api-request-blob call-started queued_command edited_text_file".split():
        assert name in types


def test_log_shapes_are_made_up() -> None:
    """Only this one log file may be committed outside tests/fixtures/, see .gitignore."""
    text = (DOCS / "log-shapes.jsonl").read_text(encoding="utf-8")
    for shape in log_shapes():
        line = shape["line"]
        assert line["sessionId"] == "s1"
        assert line.get("cwd", "C:\\demo") == "C:\\demo"
        assert line.get("timestamp", "2026-01-01").startswith("2026-01-01")
    assert set(re.findall(r'"id": "(\w+)"', text)) <= {
        *(f"msg_{number}" for number in range(1, 20)),
        *(f"toolu_{number}" for number in range(1, 20)),
    }
    assert not re.search(r"Users|/home/|@|\bsk-|https?:", text)


# --- PLAN.md


def test_the_scan_example_adds_up() -> None:
    report = PLAN.split("tollgate scan\n", 1)[1].split("```")[0]
    spend = float(re.search(r"Spend +\$([\d.]+)", report)[1])
    where, ceilings = report.split("THE MOST A TOKEN SAVER COULD SAVE YOU")
    shares = {name: int(share) for name, share in re.findall(r"^  (\S.+?) +(\d+)%", where, re.M)}
    assert sum(shares.values()) == 100
    assert shares["What the agent writes"] == 24 + 15 + 2
    for share, dollars in re.findall(r"at most +(\d+)% +\$([\d.]+)", ceilings):
        assert float(dollars) == pytest.approx(spend * int(share) / 100, abs=0.005)
    results = ("Command output", "File reads", "Other tool results")
    assert f"at most   {sum(shares[name] for name in results)}%" in ceilings


def test_the_question_before_a_trial_fits_the_cap() -> None:
    question = PLAN.split("Before you spend anything:")[1].split("```")[0]
    runs = int(re.search(r"run Claude Code (\d+) times", question)[1])
    limit, cap = (float(dollars) for dollars in re.findall(r"\$(\d+\.\d\d)", question))
    warm_ups = 2
    assert (runs + warm_ups) * limit <= cap


def test_the_verdict_example_is_worked_out() -> None:
    case = EXAMPLES["trial"][0]
    text = " ".join(PLAN.split("### The verdict")[1].split("```")[1].split())
    low, high = case["range"]
    plain, tool = case["solved"]
    cheaper = sum(b < a for a, b in zip(case["plain"], case["tool"], strict=True))
    for part in (
        f"Total cost {-case['change']:.0f}% lower",
        f"likely range: {-low:.0f}% lower to {high:.0f}% higher",
        f"{cheaper} of 10 tasks got cheaper",
        f"{tool} of 10 with it, {plain} of 10 without it",
        f"VERDICT {case['verdict']}.",
        f"Does it save 60%? {EXAMPLES['claim'][0]['answer']}. The range ends at {-low:.0f}% lower",
        f"about {case['pairs_for_10_percent']} pairs",
    ):
        assert part in text


def test_every_place_knows_all_verdicts() -> None:
    verdicts = [row[0] for row in rows(METHOD, "Verdict, first match wins")]
    assert set(verdicts) == {case["verdict"] for case in EXAMPLES["trial"]}
    assert len(verdicts) == 5
    assert "all five verdicts" in PLAN and "all four verdicts" not in PLAN


# --- SECURITY.md and AGENTS.md


def test_every_security_test_belongs_to_a_phase() -> None:
    phases = set(re.findall(r"^### Phase (\d):", PLAN, re.M))
    tests = rows(SECURITY, "Phase | Test")
    assert len(tests) > 10
    for phase, _ in tests:
        assert set(phase.split(", ")) <= phases
    for cell in rows(PLAN, "Phase | 1 | 2")[0][1:]:
        for number in cell.split(", "):
            assert f"\n## {number}. " in SECURITY


def test_astra_is_told_which_files_to_skip() -> None:
    """These files hold our own version of the rules. Its numbers must not come from them."""
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    ours = {"reference.py", "power.py"}
    for path in (ROOT / "tests").glob("test_*.py"):
        if path.name != Path(__file__).name and re.search(
            r"^from (reference|power) import", path.read_text(encoding="utf-8"), re.M
        ):
            ours.add(path.name)
    assert set(re.findall(r"`tests/(\w+\.py)`", agents)) == ours
