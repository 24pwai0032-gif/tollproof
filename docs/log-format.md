# What Claude Code logs contain

Checked on 29 and 30 December 2026 by counting fields in real logs, and with one small agent run (section 7). This file holds field names and counts only, never content.

**Sample:** 19 files, 70,183 lines, no broken lines, from one Windows laptop. Claude Code 2.1.283 to 2.1.358, nearly all run from VS Code.

**Not covered:** logs written by the terminal `claude`, macOS, Linux or other versions. The reader must skip what it does not know and report how much it skipped.

## 1. Phase 0 questions

| Question | Answer | Evidence |
|---|---|---|
| Is one reply split over several lines? | Yes. Count each `message.id` once. | 5,145 of 6,124 replies took 2 to 11 lines. Every line of a reply repeated the same usage. Adding up all lines gives about 3 times too much. |
| Are the lines of a reply always together? | No. Remember every ID, not just the last one. | 414 replies had other lines in between. |
| Does `claude -p` report its cost? | Yes, `total_cost_usd` in the final result. | Our own prices gave exactly the same total. See section 7. |
| Do hooks fire with `claude -p`? | Yes. | All 6 events we listened for fired. |
| Does `--setting-sources` keep personal setup out? | Not all of it. | Personal skills and MCP servers stayed out. Personal notes, and instruction files in the folders above, got in. Section 7 says what keeps them out. |
| Does login still work with it? | Yes. | The run used a normal subscription login. |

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
- `speed` and `service_tier` were always `standard`. Report any other value as "price unknown". Fast mode costs twice as much, but we have not seen it in a log yet.
- The output count in saved logs is real. Of the replies with a lot of text, only 0.1% had a count far too small for it.
- Replies from the model `<synthetic>` (19) had no usage. Do not count them as replies.

**List prices on 29 December 2026**, in dollars per million tokens:

| Model | Input | Output | Cache read, as a share of input |
|---|---|---|---|
| Opus 5.6 and 5.5 | 4 | 20 | 0.05 |
| Sonnet 5.6 and 5.5 | 2 | 10 | 0.05 |
| Fable 5.2 | 8 | 40 | 0.025 |
| Fable 5.1 | 10 | 50 | 0.025 |
| Fable 5 | 10 | 50 | 0.1 |
| Haiku 5.5 | 0.10 | 0.50 | 0.1 |
| Haiku 4.5 | 1 | 5 | 0.1 |
| Opus 5, 4.8, 4.7, 4.6 and 4.5 | 5 | 25 | 0.1 |
| Sonnet 5 | 2 | 10 | 0.1 |
| Sonnet 4.6 | 3 | 15 | 0.1 |

- Writes cost 1.25x input for the 5-minute cache and 2x for the 1-hour cache, on every model.
- Haiku 5.5 costs 5 times as much when the prompt is over 100,000 tokens.
- Prices need one entry per model, not one shared rule. Check them again when building. Source: [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) and [pricing](https://platform.claude.com/docs/en/about-claude/pricing).

**The size of a tool result** is not in the log, but the prompt grows by it. Tokens added = this prompt - the last prompt - the last output, where prompt = input + cache read + both cache writes.
- We checked 4,014 steps with exactly one tool result. The prompt never shrank.
- Command output came to 0.44 tokens per character (the middle 80%: 0.38 to 0.55). File reads came to 0.41 (0.38 to 0.47).
- Over all 6,162 replies, the prompt shrank without a compaction twice.
- `docs/METHOD.md` section 3 builds on this. On 23 files its parts added up to the total exactly.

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

- **Exact tokens per tool result.** We work them out from how much the prompt grew, so they are always `estimated`.
- **All spend.** Some model calls never appear as replies. In one small session, Claude Code's own total (`cost-state`) had 45% more cache reads than the replies added up to. So spend from logs is a lower bound, also `estimated`.
- `cost-state` cannot replace our own sum. Only 2 of 19 files had it, and in the larger one it showed less than the replies did.
- **The folder** can change inside a session. One session used 25 different folders. "Same folder" must use `cwd` from the line itself.
- **Compaction** happened 53 times, all `auto`. The next `user` line after each one had `isCompactSummary: true`.

## 7. What `claude -p` does

From one agent run on 30 December 2026, and free start-ups that make no model call. All on Windows, with Claude Code 2.1.358 from VS Code.

**The run:** Haiku 5.5 in a new, empty folder, one `echo` command, 2 turns, $0.0025. Flags: `--output-format stream-json --verbose`, `--include-hook-events`, `--setting-sources project`, `--settings` with a test hook, `--strict-mcp-config`, `--permission-prompts none`, `--no-session-persistence`, `--max-turns` and `--max-budget-usd`.

### Cost
- The last line has `type: result`, with `total_cost_usd`, `num_turns`, `usage` and `modelUsage`.
- `modelUsage.<model>` has `inputTokens`, `outputTokens`, `thinkingTokens`, `cacheReadInputTokens`, `cacheCreationEphemeral5mInputTokens`, `cacheCreationEphemeral1hInputTokens`, `costUSD` and `costBasis`, which was `list`.
- The prices in section 4 give the same $0.00251292: 4 input tokens, 94 output, 40,952 read from the cache and 10,280 written to the 1-hour cache.
- **Take tokens from the final result only.** The live lines added up to 23 output tokens instead of 94.
- A `rate_limit_event` line has `rate_limit_info` with `status`, `rateLimitType` and `resetsAt`. A long trial can use it to pause.

### Hooks
- `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop` and `SessionEnd` fired.
- In the output they are `system` lines with `subtype` `hook_started` and `hook_response`, and the fields `hook_event`, `hook_name`, `outcome` and `exit_code`. `SessionEnd` did not show up there.
- Tool hooks get `tool_name`, `tool_input`, `tool_use_id`, `session_id`, `transcript_path`, `cwd`, `permission_mode`, `model` and `effort`. `PostToolUse` also gets `tool_response` and `duration_ms`.

### What gets in from the user's own setup
With `--setting-sources project` and `--strict-mcp-config`:

| What | Got in? | What keeps it out |
|---|---|---|
| Personal skills and MCP servers | No | These two flags |
| `CLAUDE.md` in the config folder | No. Without `--setting-sources` it did | This flag |
| Notes that Claude Code keeps by itself | **Yes.** A work folder inside another git repository got that project's notes | A `.git` of its own in the work folder. Also set `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` |
| `CLAUDE.md` or `AGENTS.md` in a folder above | **Yes,** even with its own `.git` and a separate config folder | No such file in any folder above |
| `~/.claude/CLAUDE.md` and `~/.claude/rules/`, when the work folder is inside the home folder | **Yes,** as if they belonged to the project | A work folder outside the home folder, or the `claudeMdExcludes` setting |
| Skills and plugins that come with Claude Code (18 and 7) | Yes | Nothing. They are the same on both sides |

- **On Windows the temporary folder is inside the home folder.** So "a new temporary folder" is not clean enough.
- **`--setting-sources project` can hide the tool being tested.** A hook that we planted in the settings of a separate config folder did not run with this flag. Without it, the hook ran.
- **This let nothing personal in, without that flag:** a separate, empty config folder, a work folder with its own `.git` and no instruction files above it, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` and `--strict-mcp-config`. Only 17 skills that come with Claude Code were left.
- **A free way to check it:** give `claude -p` the prompt `/context`. It lists the instruction files and skills that loaded, with their size. The `system/init` line of the same output lists tools, plugins and MCP servers. It cost 0 and worked with the model address pointing nowhere. The check can fail: it did list a skill and an MCP server that we planted, until we added the two flags.
- During a run, a hook on `InstructionsLoaded` reports each file with `file_path` and `memory_type`. It does not fire for the notes that Claude Code keeps by itself.
- Do not test this under `Temp/claude`. Claude Code uses that folder for its own files and did not read instruction files there, so everything looked clean.

### Cache, tools and leftovers
- The first prompt had 25,538 tokens, and 15,416 of them (60%) came from the cache although the folder was new. We do not know which earlier session wrote them. A new folder does not mean an empty cache.
- The agent had 27 tools, with both `Bash` and `PowerShell`, and used `PowerShell` for the `echo`. A token saver that only watches `Bash` would have missed it.
- `--no-session-persistence` left no session log, so trial runs will not show up in `scan`.

### Versions and login
- The terminal `claude` on this laptop is 2.1.175 and has no `--permission-prompts`. VS Code uses 2.1.358, which does.
- Claude Code keeps the login inside its config folder on Windows and Linux. A new, empty `CLAUDE_CONFIG_DIR` has no login, so the user has to sign in there once. Source: [authentication](https://code.claude.com/docs/en/authentication).

**Not checked:** personal plugins, because none are installed here, a separate config folder with a login in it, and anything on macOS or Linux.

## 8. Made-up logs for tests

Claude Code and Codex both build against this format. Each case is one folder that stands in for `~/.claude/projects`:

```
tests/fixtures/<case>/
  demo/s1.jsonl
  demo/s1/subagents/agent-1.jsonl     only if the case needs a subagent
  expected.json
```

`expected.json` is worked out by hand, never copied from Tollgate's output. This one belongs to the worked example in `docs/METHOD.md` section 3:

```json
{
  "why": "One sentence on what this case proves.",
  "sessions": 1,
  "replies": 3,
  "tokens": {"input": 0, "output": 600, "cache_read": 22000, "cache_write_5m": 0, "cache_write_1h": 15000},
  "skipped_lines": 0,
  "cuts": 0,
  "spend": {
    "start": 0.084, "messages": 0, "command_output": 0.01476, "file_reads": 0.0232,
    "other_tools": 0, "thinking": 0, "replies": 0.006, "tool_calls": 0.00844
  },
  "leaks": {
    "cold_restart": {"count": 0, "cost": 0},
    "rerun": {"count": 0, "cost": 0},
    "error_streak": {"count": 0, "cost": 0},
    "repeat_read": {"count": 0, "cost": 0}
  }
}
```

- `sessions`: main session files with at least one reply. Subagent files add to `replies` and `tokens`, not to `sessions`.
- `replies`: different `message.id` values, without `<synthetic>`.
- `skipped_lines`: broken JSON, plus any type not named in section 3.
- `cuts`: how often the prompt shrank without a compaction.
- `spend`: dollars for each part, by the rules in `docs/METHOD.md` section 3 and the prices in section 4 above. The parts must add up to the price of all replies.
- `rerun` and `repeat_read`: how many repeats count under `docs/METHOD.md` section 5. The first run or read is not a repeat.
- `error_streak`: how many streaks of 3 or more, not how many errors. Its cost starts at the third failure.
- Compare dollars to 6 decimals.

Made-up example lines:

```json
{"type":"assistant","uuid":"a1","timestamp":"2026-01-01T10:00:00.000Z","sessionId":"s1","cwd":"C:\\demo","version":"2.1.358","isSidechain":false,"message":{"id":"msg_1","type":"message","role":"assistant","model":"claude-opus-5-6","content":[{"type":"tool_use","id":"toolu_1","name":"Bash","input":{"command":"pytest -q","description":"Run the tests"}}],"usage":{"input_tokens":4,"output_tokens":50,"cache_read_input_tokens":1000,"cache_creation_input_tokens":200,"cache_creation":{"ephemeral_5m_input_tokens":0,"ephemeral_1h_input_tokens":200},"service_tier":"standard","speed":"standard"}}}
{"type":"user","uuid":"u1","timestamp":"2026-01-01T10:00:05.000Z","sessionId":"s1","cwd":"C:\\demo","version":"2.1.358","isSidechain":false,"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"toolu_1","is_error":true,"content":"Exit code 1\nKeyError: 'total'"}]},"toolUseResult":"Error: Exit code 1\nKeyError: 'total'"}
{"type":"system","subtype":"compact_boundary","uuid":"c1","timestamp":"2026-01-01T10:01:00.000Z","sessionId":"s1","cwd":"C:\\demo","version":"2.1.358","isSidechain":false,"compactMetadata":{"trigger":"auto","preTokens":150000,"postTokens":12000}}
```

A successful shell result has `"is_error": false` and `"toolUseResult": {"stdout": "...", "stderr": "", "interrupted": false}`. A successful `Read` has no `is_error`, and `"toolUseResult": {"type": "text", "file": {"filePath": "...", "content": "...", "startLine": 1, "numLines": 3, "totalLines": 3}}`.
