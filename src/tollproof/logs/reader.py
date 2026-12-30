"""Turn Claude Code log files into short lists of events. docs/log-format.md has the format.

Log files are only ever opened for reading. Their texts stay in memory, to be measured and
compared. Nothing here may print or save them.
"""

import json
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

SHELL_TOOLS = ("Bash", "PowerShell")
FILE_FIELDS = {
    "Read": "file_path",
    "Edit": "file_path",
    "Write": "file_path",
    "NotebookEdit": "notebook_path",
}

# Lines that Tollproof knows and does not need. Any other type counts as skipped.
IGNORED = frozenset(
    "agent-name ai-title api-request api-request-blob api-request-route api-request-shape "
    "atis-latch call-started cost-state custom-title data-flow-records derived-from "
    "file-history-delta file-history-snapshot last-prompt mode pr-link queue-operation "
    "session-owner tools-used".split()
)

IMAGE_CHARACTERS = 4000
MOST_TOKENS = 1_000_000_000  # no reply can have more, so a larger number is an error
READ_AT_ONCE = 1 << 20  # lines can hold whole images, and the default of 8 KB is slow for them


@dataclass(slots=True)
class Usage:
    """The tokens of one reply."""

    fresh: int
    cache_read: int
    write_5m: int
    write_1h: int
    output: int
    thinking: int = 0
    standard: bool = True  # normal speed and service tier, the only ones we have a price for
    us_only: bool = False
    web_searches: int = 0
    more_attempts: bool = False

    @property
    def written(self) -> int:
        return self.write_5m + self.write_1h

    @property
    def prompt(self) -> int:
        return self.fresh + self.cache_read + self.written


@dataclass(slots=True)
class Call:
    id: str
    tool: str = ""  # empty if the call itself is not in the log
    what: str | int = ""  # the command of a shell tool, or a hash of the input of another tool
    folder: str = ""
    file: str = ""


@dataclass(slots=True)
class Block:
    """Something the agent wrote: text for the user, or a tool call."""

    part: str
    characters: int


@dataclass(slots=True)
class Reply:
    id: str
    model: str
    time: datetime  # of its first line
    usage: Usage
    blocks: list[Block] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)

    @property
    def wrote_text(self) -> bool:
        return any(block.part == "replies" and block.characters for block in self.blocks)


@dataclass(slots=True)
class Result:
    """What a tool call returned."""

    call: Call
    time: datetime | None
    characters: int
    text: str
    other_blocks: int  # a hash of everything that is not text, such as images
    failed: bool

    @property
    def part(self) -> str:
        if self.call.tool in SHELL_TOOLS:
            return "command_output"
        return "file_reads" if self.call.tool == "Read" else "other_tools"


@dataclass(slots=True)
class Message:
    """Something that asks the agent for work: from the user, a background task or a session."""

    part: ClassVar[str] = "messages"
    characters: int


@dataclass(slots=True)
class Note:
    """Text that Claude Code adds by itself."""

    part: ClassVar[str] = "notes"
    characters: int


@dataclass(slots=True)
class Compaction:
    pass


@dataclass(slots=True)
class OutsideEdit:
    """A file that changed on disk without the agent."""

    file: str


Event = Reply | Result | Message | Note | Compaction | OutsideEdit


@dataclass(slots=True)
class Log:
    events: list[Event] = field(default_factory=list)
    skipped: int = 0


class _Unusable(ValueError):
    """A line without something that we need."""


def _refuse(constant: str) -> None:
    raise _Unusable


# Python would accept NaN and Infinity, which are not JSON.
_JSON = json.JSONDecoder(parse_constant=_refuse)


def log_files(projects: Path) -> tuple[list[Path], int]:
    """Main sessions and their subagents, sorted by path as text. No other file is a log.

    The number says how many were left out because a link leads out of the folder. A link to
    another place inside it is left out too, but adds nothing: that place has its own path.
    """
    top = Path(os.path.realpath(projects))
    found, outside = [], 0
    for path in (*projects.glob("*/*.jsonl"), *projects.glob("*/*/subagents/agent-*.jsonl")):
        real = Path(os.path.realpath(path))
        if real == top / path.relative_to(projects):
            found.append(path)
        elif not real.is_relative_to(top):
            outside += 1
    return sorted(found, key=lambda path: path.relative_to(projects).as_posix()), outside


def read_log(path: Path) -> Log:
    """Every event of one file, in the order of its lines."""
    log = Log()
    replies: dict[str, Reply] = {}
    calls: dict[str, Call] = {}
    with path.open("rb", buffering=READ_AT_ONCE) as lines:
        for line in lines:
            if line.isspace():
                continue
            try:
                row = _JSON.decode(line.decode("utf-8-sig"))
                kind = _need(row, "type", str)
                if kind == "assistant":
                    log.events += _reply(row, replies, calls)
                elif kind == "user":
                    log.events += _user_line(row, calls)
                elif kind == "attachment":
                    log.events += _attachment(row)
                elif kind == "system":
                    if _need(row, "subtype", str) == "compact_boundary":
                        log.events.append(Compaction())
                elif kind not in IGNORED:
                    log.skipped += 1
            except (ValueError, RecursionError):  # broken JSON or text is a ValueError too
                log.skipped += 1
    return log


def full_path(path: str, folder: str) -> str:
    """One spelling for each file, whatever slashes and drive letters the log uses."""
    path = path.replace("\\", "/")
    if not path.startswith("/") and not _has_drive(path):
        path = folder.replace("\\", "/").removesuffix("/") + "/" + path
    return path.lower() if _has_drive(path) else path


def characters(block: dict[str, Any]) -> int:
    """How much a block counts when tokens are shared: docs/METHOD.md section 3."""
    kind = _need(block, "type", str)
    if kind == "text":
        return len(_need(block, "text", str))
    if kind in ("image", "document"):
        return IMAGE_CHARACTERS
    return len(_compact(_need(block, "input", dict) if kind == "tool_use" else block))


def _reply(row: Any, replies: dict[str, Reply], calls: dict[str, Call]) -> list[Event]:
    """One line of a reply. Only its first line is a new event."""
    message = _need(row, "message", dict)
    # Read all of the line before using any of it.
    line = Reply(
        id=_need(message, "id", str),
        model=_need(message, "model", str),
        time=_time(_need(row, "timestamp", str)),
        usage=_usage(_need(message, "usage", dict)),
    )
    folder = _folder(row)
    for block in _need(message, "content", list):
        kind = _need(block, "type", str)
        if kind == "text":
            line.blocks.append(Block("replies", characters(block)))
        elif kind == "tool_use":
            line.blocks.append(Block("tool_calls", characters(block)))
            line.calls.append(_call(block, folder))
    if line.model == "<synthetic>":  # written by Claude Code itself, for example after an error
        return []
    calls |= {call.id: call for call in line.calls}

    reply = replies.setdefault(line.id, line)
    if reply is line:
        return [reply]
    reply.usage = line.usage
    reply.blocks += line.blocks
    reply.calls += line.calls
    return []


def _call(block: dict[str, Any], folder: str) -> Call:
    tool, given = _need(block, "name", str), _need(block, "input", dict)
    file = given.get(FILE_FIELDS.get(tool, ""))
    command = given.get("command")
    if tool in SHELL_TOOLS and isinstance(command, str):
        what = command
    else:
        what = _fingerprint(given)
    return Call(
        id=_need(block, "id", str),
        tool=tool,
        what=what,
        folder=full_path(folder, ""),
        file=full_path(file, folder) if isinstance(file, str) else "",
    )


def _usage(usage: dict[str, Any]) -> Usage:
    writes = _need(usage, "cache_creation", dict)
    output = _need(usage, "output_tokens", int)
    details, server = usage.get("output_tokens_details"), usage.get("server_tool_use")
    attempts = usage.get("iterations")
    return Usage(
        fresh=_need(usage, "input_tokens", int),
        cache_read=_need(usage, "cache_read_input_tokens", int),
        write_5m=_need(writes, "ephemeral_5m_input_tokens", int),
        write_1h=_need(writes, "ephemeral_1h_input_tokens", int),
        output=output,
        thinking=min(output, _count(details, "thinking_tokens")),
        standard=all(usage.get(name) in (None, "standard") for name in ("speed", "service_tier")),
        us_only=usage.get("inference_geo") == "us",
        web_searches=_count(server, "web_search_requests"),
        more_attempts=isinstance(attempts, list) and len(attempts) > 1,
    )


def _user_line(row: Any, calls: dict[str, Call]) -> list[Event]:
    events: list[Event] = []
    by_claude_code = row.get("isMeta") is True or row.get("isCompactSummary") is True
    extra = row.get("toolUseResult")
    hidden_failure = isinstance(extra, dict) and bool(extra.get("hiddenRunFailure"))
    for block in _blocks(_need(row, "message", dict)):
        if block["type"] != "tool_result":
            events.append((Note if by_claude_code else Message)(characters(block)))
            continue
        call = _need(block, "tool_use_id", str)
        content = _blocks(block)
        other = [inner for inner in content if inner["type"] != "text"]
        events.append(
            Result(
                call=calls.get(call) or Call(call, what=call),
                time=_time_or_none(row),
                characters=sum(characters(inner) for inner in content),
                text="\n".join(inner["text"] for inner in content if inner["type"] == "text"),
                other_blocks=_fingerprint(other),
                failed=block.get("is_error") is True or hidden_failure,
            )
        )
    return events


def _attachment(row: Any) -> list[Event]:
    events: list[Event] = []
    attachment = _need(row, "attachment", dict)
    kind = _need(attachment, "type", str)
    if kind == "edited_text_file":
        events.append(OutsideEdit(full_path(_need(attachment, "filename", str), _folder(row))))
    rendered = row.get("rendered")
    for item in rendered if isinstance(rendered, list) else []:
        if isinstance(item, dict) and item.get("content") is not None:
            added = Message if kind == "queued_command" else Note
            events += [added(characters(block)) for block in _blocks(item)]
    return events


def _blocks(place: Any) -> list[dict[str, Any]]:
    """The `content` of something, always as a list of blocks."""
    content = _need(place, "content", (str, list))
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    for block in content:
        _need(block, "type", str)
    return content


def _need(place: Any, name: str, kind: Any) -> Any:
    """A field that must be there, have the right type and, if it is a number, make sense."""
    value = place.get(name) if isinstance(place, dict) else None
    if not isinstance(value, kind) or isinstance(value, bool):
        raise _Unusable
    if kind is int and not 0 <= value <= MOST_TOKENS:
        raise _Unusable
    return value


def _count(place: Any, name: str) -> int:
    """A number that may be missing."""
    try:
        return _need(place, name, int)
    except _Unusable:
        return 0


def _folder(row: Any) -> str:
    folder = row.get("cwd")
    return folder if isinstance(folder, str) else ""


def _time(stamp: str) -> datetime:
    time = datetime.fromisoformat(stamp)
    return time if time.tzinfo else time.replace(tzinfo=UTC)


def _time_or_none(row: Any) -> datetime | None:
    try:
        return _time(_need(row, "timestamp", str))
    except ValueError:
        return None


def _has_drive(path: str) -> bool:
    return bool(re.match("[A-Za-z]:", path))


def _fingerprint(value: Any) -> int:
    """The same number for the same JSON value. Much faster than comparing it as text."""
    if isinstance(value, dict):  # the order of the names means nothing
        return hash(frozenset((name, _fingerprint(inner)) for name, inner in value.items()))
    if isinstance(value, list):
        return hash(tuple(_fingerprint(inner) for inner in value))
    # Python itself gives 1 and `true` the same hash, and also -1 and -2.
    return hash(value if isinstance(value, str) else (repr(value),))


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
