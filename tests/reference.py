"""What the tests read from the documents.

Prices, patterns and command lists are read from the documents, not repeated here. Astra must not
read this file: its own numbers are the second opinion.
"""

import json
import re
import tomllib
from pathlib import Path
from typing import Any

DOCS = Path(__file__).parents[1] / "docs"
METHOD = (DOCS / "METHOD.md").read_text(encoding="utf-8")
LOG_FORMAT = (DOCS / "log-format.md").read_text(encoding="utf-8")
EXAMPLES = tomllib.loads((DOCS / "examples.toml").read_text(encoding="utf-8"))


def blocks(document: str, language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", document, re.DOTALL)


def section(document: str, number: int) -> str:
    return re.split(r"^## ", document.split(f"\n## {number}. ", 1)[1], flags=re.M)[0]


def rows(document: str, first_cell: str) -> list[list[str]]:
    """The rows of the table whose heading starts with this cell."""
    table = document.split(f"| {first_cell} |", 1)[1].split("\n\n")[0]
    lines = [line for line in table.splitlines()[1:] if not line.startswith("|---")]
    return [[cell.strip() for cell in line.strip("| ").split(" | ")] for line in lines]


# The lists and patterns that METHOD.md section 5 gives as TOML.
SETTINGS: dict[str, Any] = {}
for block in blocks(METHOD, "toml"):
    SETTINGS |= tomllib.loads(block)

# Model ID to dollars per million tokens: input, output, cache read. From log-format.md section 4.
PRICES: dict[str, tuple[float, float, float]] = {}
for ids, *numbers in re.findall(
    r"^\| (`claude-.+?`) \| (\S+) \| (\S+) \| (\S+) \|$", LOG_FORMAT, re.M
):
    for model in re.findall(r"`(.+?)`", ids):
        PRICES[model] = (float(numbers[0]), float(numbers[1]), float(numbers[2]))


def is_test_file(path: str) -> bool:
    """METHOD.md section 8. Phase 6 replaces this with the real code."""
    return bool({"test", "tests", "spec", "specs"} & set(re.split(r"[/._-]", path.lower())))


def log_shapes() -> list[dict[str, Any]]:
    lines = (DOCS / "log-shapes.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]
