"""Reading log files: what counts as one reply, one message or one skipped line."""

import json
import math
from pathlib import Path
from typing import Any

import pytest
from logs import MadeUpLog, call, text

from tollgate_ai.logs.reader import Compaction, Message, Note, OutsideEdit, Reply, Result, read_log


@pytest.fixture
def log(tmp_path: Path) -> MadeUpLog:
    return MadeUpLog(tmp_path / "demo" / "s1.jsonl")


def kinds(log: MadeUpLog) -> list[type]:
    return [type(event) for event in read_log(log.path).events]


def replies(log: MadeUpLog) -> list[Reply]:
    return [event for event in read_log(log.path).events if isinstance(event, Reply)]


def test_a_reply_over_several_lines_counts_once(log: MadeUpLog) -> None:
    """Every line repeats the usage of the whole reply. Adding them up would give 3 times 250."""
    log.reply(1, text("I will look."), call(1), call(2), write=10_000, output=250)
    (reply,) = replies(log)
    assert reply.usage.output == 250
    assert reply.usage.prompt == 10_000
    assert [block.part for block in reply.blocks] == ["replies", "tool_calls", "tool_calls"]


def test_the_last_line_has_the_usage_that_counts(log: MadeUpLog) -> None:
    log.reply(1, text("One"), write=10_000, output=3)
    log.reply(1, text("Two"), write=10_000, output=250)
    (reply,) = replies(log)
    assert reply.usage.output == 250


def test_a_reply_sits_where_its_first_line_is(log: MadeUpLog) -> None:
    log.reply(1, call(1, command="ls"), write=10_000, output=80)
    log.result(1, "app.py")
    log.reply(1, call(2, command="pwd"), write=10_000, output=80)
    log.result(2, "/home/demo")
    first, *results = read_log(log.path).events
    assert isinstance(first, Reply)
    assert [call.id for call in first.calls] == ["toolu_1", "toolu_2"]
    assert first.time.isoformat() == "2026-01-01T10:00:01+00:00"
    assert [event.call.id for event in results] == ["toolu_1", "toolu_2"]


def test_lines_that_claude_code_wrote_itself_are_not_replies(log: MadeUpLog) -> None:
    log.reply(1, text("Request failed."), call(1), model="<synthetic>")
    log.result(1, "some text")
    (result,) = read_log(log.path).events
    assert result.call.tool == ""  # not even the call counts
    assert read_log(log.path).skipped == 0


# --- Results


@pytest.mark.parametrize(
    ("tool", "part"),
    [
        ("Bash", "command_output"),
        ("PowerShell", "command_output"),
        ("Read", "file_reads"),
        ("Grep", "other_tools"),
        ("mcp__demo__search", "other_tools"),
    ],
)
def test_a_result_belongs_to_the_tool_that_was_called(log: MadeUpLog, tool: str, part: str) -> None:
    log.reply(1, call(1, tool))
    log.result(1, "some text")
    result = read_log(log.path).events[-1]
    assert (result.part, result.characters) == (part, 9)


def test_the_result_of_an_unknown_call_is_another_tool(log: MadeUpLog) -> None:
    log.result(7, "some text")
    (result,) = read_log(log.path).events
    assert result.part == "other_tools"
    assert result.call.tool == ""


def test_images_documents_and_other_blocks(log: MadeUpLog) -> None:
    image = {"type": "image", "source": {"type": "base64", "data": "AAAA"}}
    document = {"type": "document", "source": {"type": "base64", "data": "AAAA"}}
    reference = {"type": "tool_reference", "tool_name": "WebFetch"}
    log.result(1, [text("Page 1"), document])
    log.result(2, [image, image])
    log.result(3, [reference])
    log.result(4, [])
    found = [event.characters for event in read_log(log.path).events]
    assert found == [4006, 8000, 48, 0]


def test_text_and_other_blocks_of_a_result_are_kept_apart(log: MadeUpLog) -> None:
    def image(data: str) -> dict[str, Any]:
        return {"type": "image", "source": {"type": "base64", "data": data}}

    log.result(1, [text("one"), text("two")])
    log.result(2, "one\ntwo")
    log.result(3, [image("AAAA")])
    log.result(4, [image("AAAA")])
    log.result(5, [image("BBBB")])
    one, same, first, again, another = read_log(log.path).events
    assert one.text == same.text == "one\ntwo"
    assert one.other_blocks == same.other_blocks
    assert first.text == ""
    assert first.other_blocks == again.other_blocks != another.other_blocks


def test_the_order_of_names_in_a_block_means_nothing(log: MadeUpLog) -> None:
    """The same image is the same result, however its fields are sorted."""
    source = {"type": "base64", "media_type": "image/png", "data": "AAAA"}
    turned = dict(reversed(source.items()))
    images = [
        source,
        turned,
        source | {"data": "AAAB"},
        source | {"data": 0},
        source | {"data": 0.5},
    ]
    for number, image in enumerate(images):
        log.result(number, [{"type": "image", "source": image}])
    first, same, *others = [event.other_blocks for event in read_log(log.path).events]
    assert first == same
    assert len({first, *others}) == 4


def test_numbers_that_python_treats_alike_stay_apart(log: MadeUpLog) -> None:
    """Python gives -1 and -2 the same hash, and 1 and `true`, and 0 and `false`."""
    values = [-1, -2, 0, 1, True, False, None, "", "1", "-1", "None", "true", [], {}, [1], [[1]]]
    log.reply(1, *(call(number, "Grep", limit=value) for number, value in enumerate(values)))
    (reply,) = replies(log)
    assert len({call.what for call in reply.calls}) == len(values)


@pytest.mark.parametrize(
    ("fields", "failed"),
    [
        ({"failed": True}, True),
        ({"toolUseResult": {"hiddenRunFailure": "tests"}}, True),
        ({"toolUseResult": "Error: Exit code 1"}, False),  # `is_error` decides, not this text
        ({"toolUseResult": {"returnCodeInterpretation": "No matches found"}}, False),
        ({}, False),
    ],
)
def test_which_calls_failed(log: MadeUpLog, fields: dict[str, Any], failed: bool) -> None:
    log.result(1, "some text", **fields)
    (result,) = read_log(log.path).events
    assert result.failed is failed


def test_the_folder_is_the_one_on_the_line_of_the_call(log: MadeUpLog) -> None:
    """The line of the result can already have the next folder."""
    log.reply(1, call(1, command="cd src"), folder="/home/demo")
    log.folder = "/home/demo/src"
    log.result(1, "")
    assert read_log(log.path).events[-1].call.folder == "/home/demo"


@pytest.mark.parametrize(
    ("tool", "field"),
    [("Read", "file_path"), ("Edit", "file_path"), ("Write", "file_path")]
    + [("NotebookEdit", "notebook_path")],
)
def test_the_file_of_a_call(log: MadeUpLog, tool: str, field: str) -> None:
    log.reply(1, call(1, tool, **{field: "src/app.py"}))
    (reply,) = replies(log)
    assert reply.calls[0].file == "/home/demo/src/app.py"


# --- Messages and notes


def test_messages(log: MadeUpLog) -> None:
    image = {"type": "image", "source": {"type": "base64", "data": "AAAA"}}
    log.message("Fix it.")
    log.message([text("Look at this."), image])
    log.message("A background command finished.", origin={"kind": "task-notification"})
    log.attachment("queued_command", "Also this.", commandMode="prompt")
    assert kinds(log) == [Message] * 5
    assert [event.characters for event in read_log(log.path).events] == [7, 13, 4000, 30, 10]


def test_notes(log: MadeUpLog) -> None:
    log.message("Base directory for this skill", isMeta=True)
    log.message("A summary.", isCompactSummary=True)
    log.attachment("total_tokens_reminder", "A reminder.")
    log.attachment("instructions", [text("One"), text("Two")])
    assert kinds(log) == [Note] * 5
    assert [event.characters for event in read_log(log.path).events] == [29, 10, 11, 3, 3]


def test_an_attachment_that_did_not_reach_the_agent_is_nothing(log: MadeUpLog) -> None:
    log.attachment("prompt_snapshot")
    log.line("attachment", attachment={"type": "auto_mode"}, rendered=None)
    log.line("attachment", attachment={"type": "auto_mode"}, rendered=[{}])
    log.attachment("queued_command", commandMode="prompt", prompt="Never sent")
    assert read_log(log.path).events == []
    assert read_log(log.path).skipped == 0


def test_a_change_outside_the_agent(log: MadeUpLog) -> None:
    log.attachment("edited_text_file", "app.py was changed.", filename="app.py")
    log.attachment("edited_text_file", filename="/home/demo/other.py")
    assert kinds(log) == [OutsideEdit, Note, OutsideEdit]
    edits = [e for e in read_log(log.path).events if isinstance(e, OutsideEdit)]
    assert [edit.file for edit in edits] == ["/home/demo/app.py", "/home/demo/other.py"]


def test_a_compaction(log: MadeUpLog) -> None:
    log.compaction()
    log.line("system", subtype="api_error")
    assert kinds(log) == [Compaction, Note]


# --- Lines that are skipped


GOOD = {
    "type": "assistant",
    "timestamp": "2026-01-01T10:00:00.000Z",
    "message": {
        "id": "msg_1",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": "Done."}],
        "usage": {
            "input_tokens": 4,
            "output_tokens": 10,
            "cache_read_input_tokens": 0,
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 9},
        },
    },
}


def without(*path: str, instead: Any = None) -> str:
    """The good line, with one field set to something else."""
    line = json.loads(json.dumps(GOOD))
    place = line
    for step in path[:-1]:
        place = place[step]
    place[path[-1]] = instead
    return json.dumps(line)


def test_the_good_line_is_good(log: MadeUpLog) -> None:
    log.raw(json.dumps(GOOD))
    log.raw("")
    assert read_log(log.path).skipped == 0
    assert kinds(log) == [Reply]


@pytest.mark.parametrize(
    "line",
    [
        '{"type": "assistant", "mess',
        "[1, 2]",
        pytest.param("[" * 100_000, id="deeply nested"),
        '{"type": "something-new"}',
        '{"no": "type"}',
        without("timestamp"),
        without("timestamp", instead="yesterday"),
        without("message"),
        without("message", "id"),
        without("message", "model", instead=5),
        without("message", "content", instead="Done."),
        without("message", "content", instead=[{"type": "text"}]),
        without("message", "content", instead=[{"type": "tool_use", "id": "t", "name": "Bash"}]),
        without("message", "content", instead=[{"no": "type"}]),
        without("message", "content", instead=["Done."]),
        without("message", "usage"),
        without("message", "usage", "input_tokens"),
        without("message", "usage", "output_tokens", instead="10"),
        without("message", "usage", "output_tokens", instead=-1),
        without("message", "usage", "output_tokens", instead=True),
        without("message", "usage", "output_tokens", instead=1_000_000_001),
        pytest.param(without("message", "usage", "input_tokens", instead=10**400), id="huge"),
        without("message", "stop_reason", instead=math.nan),
        without("message", "stop_reason", instead=math.inf),
        without("message", "stop_reason", instead=-math.inf),
        without("message", "usage", "cache_read_input_tokens"),
        without("message", "usage", "cache_creation"),
        without("message", "usage", "cache_creation", "ephemeral_1h_input_tokens"),
        '{"type": "assistant", "message": {"model": "<synthetic>"}}',
        '{"type": "user"}',
        '{"type": "user", "message": {}}',
        '{"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}}',
        '{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t"}]}}',
        '{"type": "attachment"}',
        '{"type": "attachment", "attachment": {}}',
        '{"type": "attachment", "attachment": {"type": "edited_text_file"}}',
        '{"type": "system"}',
    ],
)
def test_a_line_we_cannot_use_is_skipped_and_counted(log: MadeUpLog, line: str) -> None:
    log.raw(line)
    found = read_log(log.path)
    assert (found.skipped, found.events) == (1, [])


def test_the_largest_number_of_tokens_that_is_not_skipped(log: MadeUpLog) -> None:
    log.raw(without("message", "usage", "output_tokens", instead=1_000_000_000))
    log.raw(
        without("message", "usage", "output_tokens_details", instead={"thinking_tokens": 10**9})
    )
    assert read_log(log.path).skipped == 0


def test_nothing_from_a_skipped_line_is_used(log: MadeUpLog) -> None:
    """The first block is fine, the second one is not."""
    log.message([text("Hello"), {"type": "tool_result", "content": "x"}])
    found = read_log(log.path)
    assert (found.skipped, found.events) == (1, [])


def test_a_line_that_is_not_text_is_skipped(log: MadeUpLog) -> None:
    log.message("Before")
    log.raw(b'{"type": "user", "message": {"content": "\xff\xfe"}}')
    log.message("After")
    found = read_log(log.path)
    assert (found.skipped, len(found.events)) == (1, 2)


def test_a_byte_order_mark_does_no_harm(log: MadeUpLog) -> None:
    """Some Windows editors put one in front of the first line."""
    log.raw(b"\xef\xbb\xbf" + json.dumps(GOOD).encode())
    assert kinds(log) == [Reply]
    assert read_log(log.path).skipped == 0


def test_known_types_that_we_do_not_need_are_not_skipped(log: MadeUpLog) -> None:
    log.line("api-request-blob", message={"role": "assistant", "content": []})
    log.line("call-started", toolUseId="toolu_1", name="Bash", input={"command": "ls"})
    log.line("cost-state")
    found = read_log(log.path)
    assert (found.skipped, found.events) == (0, [])


def test_missing_thinking_tokens_are_zero(log: MadeUpLog) -> None:
    log.raw(json.dumps(GOOD))
    log.raw(without("message", "usage", "output_tokens_details", instead={"thinking_tokens": 7}))
    (reply,) = replies(log)
    assert reply.usage.thinking == 7
    log.raw(json.dumps(GOOD))
    (reply,) = replies(log)
    assert reply.usage.thinking == 0


def test_odd_text_does_not_stop_the_reader(log: MadeUpLog) -> None:
    """Half of an emoji is valid in JSON, but not as text in a file."""
    log.raw('{"type": "user", "message": {"content": "gr\\u00f6\\u00dfe \\ud83d"}}')
    log.raw(
        '{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t",'
        ' "content": [{"type": "odd", "value": "\\ud83d"}]}]}}'
    )
    message, result = read_log(log.path).events
    assert message.characters == 7
    assert isinstance(result, Result)
