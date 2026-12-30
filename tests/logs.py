"""Write small made-up logs for the tests, one line per call.

The shapes are the ones in docs/log-shapes.jsonl. There are no rules and no expected numbers here.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

START = datetime(2026, 1, 1, 10, tzinfo=UTC)
FOLDER = "/home/demo"


def text(words: str) -> dict[str, Any]:
    return {"type": "text", "text": words}


def call(number: int, tool: str = "Bash", **tool_input: Any) -> dict[str, Any]:
    """A tool call. `number` makes its ID, and the result uses the same one."""
    return {"type": "tool_use", "id": f"toolu_{number}", "name": tool, "input": tool_input}


class MadeUpLog:
    """One log file. Every line comes a second after the last one, unless `wait` says otherwise."""

    def __init__(self, path: Path, folder: str = FOLDER) -> None:
        self._path, self.folder, self.time = path, folder, START
        self.lines: list[bytes] = []

    @property
    def path(self) -> Path:
        """Where the file is. This also writes it, so ask again after adding lines."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_bytes(b"".join(line + b"\n" for line in self.lines))
        return self._path

    def raw(self, line: str | bytes) -> None:
        self.lines.append(line.encode() if isinstance(line, str) else line)

    def line(self, kind: str, folder: str | None = None, **fields: Any) -> None:
        self.time += timedelta(seconds=1)
        stamp = self.time.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        common = {"type": kind, "timestamp": stamp, "cwd": folder or self.folder}
        self.raw(json.dumps(common | fields))

    def wait(self, minutes: float) -> None:
        self.time += timedelta(minutes=minutes)

    def reply(
        self,
        number: int,
        *blocks: dict[str, Any],
        read: int = 0,
        write: int = 0,
        write_5m: int = 0,
        fresh: int = 0,
        output: int = 0,
        thinking: int = 0,
        model: str = "claude-opus-5-6",
        folder: str | None = None,
        **usage: Any,
    ) -> None:
        """A reply with one line for each block, or the next lines of the same reply."""
        counts = {
            "input_tokens": fresh,
            "output_tokens": output,
            "cache_read_input_tokens": read,
            "cache_creation_input_tokens": write + write_5m,
            "cache_creation": {
                "ephemeral_5m_input_tokens": write_5m,
                "ephemeral_1h_input_tokens": write,
            },
            "output_tokens_details": {"thinking_tokens": thinking},
            "service_tier": "standard",
            "speed": "standard",
        }
        for block in blocks or (text(""),):
            message = {"id": f"msg_{number}", "role": "assistant", "model": model}
            message |= {"content": [block], "usage": counts | usage}
            self.line("assistant", folder, message=message)

    def result(self, number: int, content: Any, failed: bool = False, **fields: Any) -> None:
        block = {"type": "tool_result", "tool_use_id": f"toolu_{number}", "content": content}
        if failed:
            block["is_error"] = True
        self.line("user", message={"role": "user", "content": [block]}, **fields)

    def message(self, words: Any, **fields: Any) -> None:
        self.line("user", message={"role": "user", "content": words}, **fields)

    def attachment(self, kind: str, words: Any = None, **fields: Any) -> None:
        rendered = {} if words is None else {"rendered": [{"content": words}]}
        self.line("attachment", attachment={"type": kind, **fields}, **rendered)

    def compaction(self) -> None:
        self.line("system", subtype="compact_boundary", content="Conversation compacted")
        self.message("A summary of the session so far.", isCompactSummary=True)
