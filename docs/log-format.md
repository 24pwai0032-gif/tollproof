# What Claude Code logs contain

Checked on 29 December 2026 by counting fields in real logs. This file holds field names and counts only, never content.

**Sample:** 19 files, 70,183 lines, no broken lines, from one Windows laptop. Claude Code 2.1.283 to 2.1.358, nearly all run from VS Code.

**Not covered:** logs written by the terminal `claude`, macOS, Linux or other versions. The reader must skip what it does not know and report how much it skipped.

## 1. Phase 0 questions

| Question | Answer | Evidence |
|---|---|---|
| Is one reply split over several lines? | Yes. Count each `message.id` once. | 5,145 of 6,124 replies took 2 to 11 lines. Every line of a reply repeated the same usage. Adding up all lines gives about 3 times too much. |
| Are the lines of a reply always together? | No. Remember every ID, not just the last one. | 414 replies had other lines in between. |
| Does `claude -p` report its cost? | **Not checked yet** | Needs one agent run, see section 7. |
| Do hooks fire with `claude -p`? | **Not checked yet** | Same run. |
| Does `--setting-sources` keep personal setup out? | **Not checked yet** | Same run. |
| Does login still work with it? | **Not checked yet** | Same run. |

## 2. Where the files are

One JSON object per line.

- Main session: `~/.claude/projects/<project>/<session>.jsonl` (6 files)
- Subagents: `~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl` (13 files), with `isSidechain: true`

One file is one session. No `message.id` appeared in two files, but remember IDs across all files anyway, in case a resumed session copies old lines.

## 3. Lines the reader uses

| Line | Fields we use | What it is |
|---|---|---|
| `assistant` | `message.id`, `message.model`, `message.usage`, `message.content[]`, `timestamp`, `cwd`, `version` | One reply, or a part of it |
| `tool_use` block inside it | `id`, `name`, `input` | A call. Shell tools use `input.command`. `Read` uses `file_path`, `offset`, `limit`, `pages` |
| `user` with a `tool_result` block | `tool_use_id`, `content`, `is_error`, and `toolUseResult` on the line | What the call returned |
| `system` with `subtype: compact_boundary` | `compactMetadata.trigger`, `preTokens`, `postTokens` | The context was compacted |
| `attachment` with `attachment.type: edited_text_file` | `attachment.filename` | A file changed on disk after the agent read it |

**Copies to ignore.** `api-request-blob` lines repeat whole messages (1,641 tool calls in this sample) and `call-started` lines repeat tool inputs. Reading them would count calls twice.

**Other known types, ignored without counting as skipped:** `agent-name`, `ai-title`, `api-request`, `api-request-route`, `api-request-shape`, `atis-latch`, `cost-state`, `custom-title`, `data-flow-records`, `derived-from`, `file-history-delta`, `file-history-snapshot`, `last-prompt`, `mode`, `pr-link`, `queue-operation`, `session-owner`, `tools-used`. Any type not named in this section counts as skipped.

## 4. Usage and prices

| Field in `message.usage` | Meaning |
|---|---|
| `input_tokens` | Input that did not come from the cache |
| `output_tokens` | Output. `output_tokens_details.thinking_tokens` was never larger than this |
| `cache_read_input_tokens` | Read from the cache |
| `cache_creation.ephemeral_5m_input_tokens` | Written to the 5-minute cache |
| `cache_creation.ephemeral_1h_input_tokens` | Written to the 1-hour cache |

- The two cache write fields added up to `cache_creation_input_tokens` on all 6,124 replies.
- 98.7% of cache write tokens went to the **1-hour** cache. That costs 2x the input price, not 1.25x.
- Cache reads cost 0.1x input by default, 0.05x on Opus 5.5 and 5.6, and 0.025x on Fable 5.2. Haiku 5.5 costs more when the prompt is over 100,000 tokens. So prices need one entry per model, not one shared rule. Source: [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) and [pricing](https://platform.claude.com/docs/en/about-claude/pricing).
- `speed` and `service_tier` were always `standard`. Report any other value as "price unknown".
- Replies from the model `<synthetic>` (19) had no usage. Do not count them as replies.

## 5. Errors and file changes

**Errors**
- A failed call has `is_error: true` (150 of 8,523 results), and `toolUseResult` is then plain text instead of an object.
- A failed shell command usually starts with `Exit code N` (119 of 132).
- Shell tools write `is_error: false` when they succeed. Other tools leave the field out.
- **Some failures are marked as successes.** 69 shell results had `is_error: false` and also `hiddenRunFailure` (64 said `tests`, 5 said `other`). Every one of those commands had a pipe or `;` in it, which can hide the exit code. The field was only seen in 2.1.353 and 2.1.355, so in older logs these failures stay hidden.
- A search that finds nothing is not an error. It has `returnCodeInterpretation: "No matches found"` or `exitMeaning: "no_match"`.

**File changes**
- `Edit` and `Write` results name the file in `toolUseResult.filePath`.
- Shell commands are harder. `bashEditDiff` listed changed files up to 2.1.322 (244 results), but none of the 3,662 shell results from 2.1.353 on had it. So treat any shell command that is not clearly read-only as a file change.
- `edited_text_file` shows some edits made outside the agent, but only for files the agent had already read.

**What the model really saw** is `content` in the `tool_result` block. `toolUseResult` can hold more: 39 long outputs were cut down before the model saw them. Measure `content`.

**Reads** have `toolUseResult.type` of `text`, `image` or `pdf`.

## 6. What the logs cannot tell us

- **Tokens per tool result.** They are not logged, so waste is always `estimated`.
- **All spend.** Some model calls never appear as replies. In one small session, Claude Code's own total (`cost-state`) had 45% more cache reads than the replies added up to. So spend from logs is a lower bound, also `estimated`.
- `cost-state` cannot replace our own sum. Only 2 of 19 files had it, and in the larger one it showed less than the replies did.
- **The folder** can change inside a session. One session used 25 different folders. "Same folder" must use `cwd` from the line itself.
- **Compaction** happened 53 times, all `auto`. The next `user` line after each one had `isCompactSummary: true`.

## 7. Still to check, with one agent run

| Fact so far | Evidence |
|---|---|
| The terminal `claude` on this laptop is 2.1.175. VS Code uses 2.1.358. | `--version` on both |
| `--permission-prompts` is in 2.1.358 and missing from 2.1.175. The other flags we need are in both. | `--help` on both |
| No personal plugins are installed here, so the run can only prove that personal skills and MCP servers stay out. | Settings file, counts only |

The run uses an empty temporary folder, the cheapest model, a small budget cap and one harmless `echo` command, with a test hook that records which events fired. What the user was asked to allow: one run, Haiku, capped at $0.10, with the 2.1.358 copy that comes with VS Code. Flags: `--output-format stream-json --verbose`, `--setting-sources project`, `--settings` for the test hook, `--strict-mcp-config`, `--permission-prompts none` and `--no-session-persistence`.

## 8. Made-up logs for tests

Claude Code and Codex both build against this format. Each case is one folder that stands in for `~/.claude/projects`:

```
tests/fixtures/<case>/
  demo/s1.jsonl
  demo/s1/subagents/agent-1.jsonl     only if the case needs a subagent
  expected.json
```

`expected.json` is counted by hand, never copied from the parser's output:

```json
{
  "why": "One sentence on what this case proves.",
  "sessions": 1,
  "replies": 1,
  "tokens": {"input": 4, "output": 50, "cache_read": 1000, "cache_write_5m": 0, "cache_write_1h": 200},
  "skipped_lines": 0,
  "rerun": 0,
  "error_streak": 0,
  "repeat_read": 0
}
```

- `sessions`: main session files with at least one reply. Subagent files add to `replies` and `tokens`, not to `sessions`.
- `replies`: different `message.id` values, without `<synthetic>`.
- `skipped_lines`: broken JSON, plus any type not named in section 3.
- `rerun` and `repeat_read`: how many repeats count under the scan rules in `docs/PLAN.md`. The first run or read is not a repeat.
- `error_streak`: how many streaks of 3 or more, not how many errors.

Made-up example lines:

```json
{"type":"assistant","uuid":"a1","timestamp":"2026-01-01T10:00:00.000Z","sessionId":"s1","cwd":"C:\\demo","version":"2.1.358","isSidechain":false,"message":{"id":"msg_1","type":"message","role":"assistant","model":"claude-opus-5-6","content":[{"type":"tool_use","id":"toolu_1","name":"Bash","input":{"command":"pytest -q","description":"Run the tests"}}],"usage":{"input_tokens":4,"output_tokens":50,"cache_read_input_tokens":1000,"cache_creation_input_tokens":200,"cache_creation":{"ephemeral_5m_input_tokens":0,"ephemeral_1h_input_tokens":200},"service_tier":"standard","speed":"standard"}}}
{"type":"user","uuid":"u1","timestamp":"2026-01-01T10:00:05.000Z","sessionId":"s1","cwd":"C:\\demo","version":"2.1.358","isSidechain":false,"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"toolu_1","is_error":true,"content":"Exit code 1\nKeyError: 'total'"}]},"toolUseResult":"Error: Exit code 1\nKeyError: 'total'"}
{"type":"system","subtype":"compact_boundary","uuid":"c1","timestamp":"2026-01-01T10:01:00.000Z","sessionId":"s1","cwd":"C:\\demo","version":"2.1.358","isSidechain":false,"compactMetadata":{"trigger":"auto","preTokens":150000,"postTokens":12000}}
```

A successful shell result has `"is_error": false` and `"toolUseResult": {"stdout": "...", "stderr": "", "interrupted": false}`. A successful `Read` has no `is_error`, and `"toolUseResult": {"type": "text", "file": {"filePath": "...", "content": "...", "startLine": 1, "numLines": 3, "totalLines": 3}}`.
