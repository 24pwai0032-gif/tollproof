"""A tool file: what one token saver is, in TOML. docs/trial-format.md section 3 has the fields."""

import hashlib
import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from tollproof.trial.records import Claim, Refused, Tool, line_of_text, list_of, parse, refuse_if

COMMANDS = list_of(list_of(line_of_text(1000), 1, 100), 0, 100)


@dataclass(frozen=True, slots=True)
class ToolFile:
    tool: Tool
    install: list[list[str]]
    content: bytes


def read_toml(path: Path) -> tuple[dict[str, Any], bytes]:
    try:
        content = path.read_bytes()
        return tomllib.loads(content.decode()), content
    except OSError:
        raise Refused("would not open") from None
    except UnicodeDecodeError:
        raise Refused("is not UTF-8") from None
    except (ValueError, RecursionError) as error:
        where = re.search(r" \(at [\w ,]+\)$", str(error))  # such as: (at line 3, column 5)
        raise Refused(f"is not valid TOML{where[0] if where else ''}") from None


def read_tool(path: Path, claim: float | None = None) -> ToolFile:
    """`claim` is the saving in percent that the user asked about. It wins over the file's own."""
    try:
        data, content = read_toml(path)
        refuse_if("hash" in data, "has a field that is not in the format")
        refuse_if("install" not in data, "has no `install`")
        install = COMMANDS(data.pop("install"))
        said = data.get("claim")
        if isinstance(said, dict):
            data["claim"] = {"percent": None, "of": None} | said
        else:
            refuse_if(said is not None, "`claim` has to be a table")
            data["claim"] = None
        tool = parse(Tool, data | {"hash": hashlib.sha256(content).hexdigest()})
        if claim is not None:
            asked = {"says": None, "source": None, "percent": claim, "of": "cost"}
            tool = replace(tool, claim=parse(Claim, asked))
        return ToolFile(tool, install, content)
    except Refused as problem:
        raise Refused(f"{path.name}: {problem}") from None
