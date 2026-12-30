# What Claude Code logs contain

Checked on 29 and 30 December 2026 by counting fields in real logs, and with one small agent run (section 7). This file holds field names and counts only, never content.

**Sample:** every log line written before 19:00 UTC on 29 December 2026 on one Windows laptop. That is 23 files, 71,334 lines and 6,165 replies, with no broken line. All counts below come from this one sample. Claude Code 2.1.283 to 2.1.358, nearly all run from VS Code.

**Not covered:** logs written by the terminal `claude`, macOS, Linux or other versions. The reader must skip what it does not know and report how much it skipped.

## 1. Phase 0 questions

| Question | Answer | Evidence |
|---|---|---|
| Is one reply split over several lines? | Yes. Count each `message.id` once. | 5,202 of 6,165 replies took 2 to 11 lines. Every line of a reply repeated the same usage. Adding up all lines gives 2.8 times too much. |
| Are the lines of a reply always together? | No. Remember every ID, not just the last one. | 419 replies had other lines in between. In all 419, one of those lines was the result of a call from the same reply. |
| Does `claude -p` report its cost? | Yes, `total_cost_usd` in the final result. | Our own prices gave exactly the same total. See section 7. |
| Do hooks fire with `claude -p`? | Yes. | All 6 events we listened for fired. |
| Does `--setting-sources` keep personal setup out? | Not all of it. | Personal skills and MCP servers stayed out. Personal notes, and instruction files in the folders above, got in. Section 7 says what keeps them out. |
| Does login still work with it? | Yes. | The run used a normal subscription login. |

## 2. Where the files are

One JSON object per line.

- Main session: `~/.claude/projects/<project>/<session>.jsonl` (7 files)
- Subagents: `~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl` (16 files). Their lines have `isSidechain: true`, the `sessionId` of the main session, and an `agentId` that is the ID in the file name.

Read these two kinds of files and no others. If the variable `CLAUDE_CONFIG_DIR` is set, Claude Code uses that folder [instead of `~/.claude`](https://code.claude.com/docs/en/env-vars).

- **Links.** A link below `projects` can make any other file look like a log. Never read what is behind one that leads out of `projects`, and say how many log files that left out. A link to another place inside it adds nothing, because the logs there are found anyway. `projects` itself may be a link.
- **Not known:** where the log of a subagent goes that another subagent started. The [docs](https://code.claude.com/docs/en/sub-agents) only name the place above, and all logs we saw were there. If some go deeper, `scan` misses them.

One main file is one session. No `message.id` appeared in two files, but a resumed session might copy old lines. `docs/METHOD.md` section 2 has the rule for that.

## 3. Lines the reader uses

`docs/log-shapes.jsonl` has a made-up example for every shape we found, also the rare ones, and for a `NotebookEdit` call, which we have not seen in a log yet. In each row, `about` says what it shows and `line` is the log line itself.

| Line | Fields we need | Used if there | What it is |
|---|---|---|---|
| `assistant` | `timestamp`, `message.id`, `message.model`, `message.content[]`, `message.usage` with the fields in section 4 | `cwd` | One reply, or a part of it |
| `text` block inside it | `text` | none | Text for the user |
| `tool_use` block inside it | `id`, `name`, `input` | `command` for shell tools, `file_path` for `Read`, `Edit` and `Write`, `notebook_path` for `NotebookEdit` | A call |
| `user` | `message.content` | `isMeta`, `isCompactSummary` | A message or a note, see below |
| `tool_result` block inside it | `tool_use_id`, `content` | `is_error`, and `toolUseResult` on the line | What a call returned |
| `attachment` | `attachment.type` | `rendered[].content` | A note, see below |
| `attachment` with `attachment.type: queued_command` | the same | `rendered[].content` | A message that came while the agent was working |
| `attachment` with `attachment.type: edited_text_file` | `attachment.filename` | `rendered[].content`, `cwd` | A file changed on disk after the agent read it, and the note about it |
| `system` | `subtype` | none | `compact_boundary` means that the context was compacted. Ignore the others |

- The `content` of a `user` line, a result or a note is text, or a list of blocks. In a reply it is always a list. Each block counts by itself, in order. In a reply, ignore blocks that are not in the table.
- **A message** is everything in a `user` line besides `tool_result` blocks, unless the line has `isMeta` or `isCompactSummary`, and any `queued_command`. Not all of them are from the user: 77 of 245 such `user` lines and 203 of 204 `queued_command` lines came from background tasks or other sessions. They count the same, because each can give the agent a reason to look again.
- **A note** is text that Claude Code adds by itself: every other `attachment`, and `user` lines with `isMeta` or `isCompactSummary`. A note is never a message.
- An `attachment` without `rendered` did not reach the agent, so it adds nothing. An `edited_text_file` line still says that the file changed.
- **The folder of a call** is the `cwd` on the line of the call. The line of its result can already have another one, because the command changed it (1,421 of 8,655). Treat a missing `cwd` as empty text.
- **Text that Claude Code adds** was in 5,933 of 7,032 `attachment` lines. It is part of the prompt: with one shell result in between, the prompt grew by 0.41 tokens per character of the result and 0.42 per character of these notes.
- **Copies to ignore.** `api-request-blob` lines repeat whole messages (1,694 tool calls and 1,207 results) and `call-started` lines repeat tool inputs (3,372). Reading them would count calls twice.
- **Other known types, ignored without counting as skipped:** `agent-name`, `ai-title`, `api-request`, `api-request-route`, `api-request-shape`, `atis-latch`, `cost-state`, `custom-title`, `data-flow-records`, `derived-from`, `file-history-delta`, `file-history-snapshot`, `last-prompt`, `mode`, `pr-link`, `queue-operation`, `session-owner`, `tools-used`.
- Other values of `system.subtype` and `attachment.type` are normal. Do not count them as skipped.

**A line is skipped, and counted as skipped,** if it is broken JSON, if its `type` is not named in this section, or if it is a line from the table and a field we need is missing, `null` or of the wrong type. A number of tokens below 0 or over 1,000,000,000 is wrong too, because no reply can have it. `NaN` and `Infinity` are not JSON. Use nothing else from such a line. The fields in the third column may be missing. Empty lines do not count. In our sample no needed field was ever missing. The result of a call we have not seen is `other_tools`, from a tool we do not know.

**Tool names can be private.** Only show the names of the tools that come with Claude Code. Those are the ones below, from the [docs](https://code.claude.com/docs/en/tools-reference) on 30 December 2026. Say "MCP tool" for names that start with `mcp__`, and "another tool" for everything else.

```text
Agent Artifact AskUserQuestion Bash CodeHost CronCreate CronDelete CronList Edit EndConversation
EnterPlanMode EnterWorktree ExitPlanMode ExitWorktree Glob Grep ListAgents ListConnectors
ListMcpResourcesTool ListPlugins ListSkills LSP McpEvents Monitor NotebookEdit PowerShell propose_skills
PushNotification Read ReadMcpResourceTool ReadNotifications RemoteTrigger REPL ReportFindings
ScheduleWakeup SearchMcpRegistry SearchPlugins SearchSkills SendFeedback SendMessage SendUserFile
ShareOnboardingGuide Skill SubagentHandback SuggestConnectors SuggestPluginInstall SuggestSkills
TaskCreate TaskGet TaskList TaskOutput TaskStop TaskUpdate TodoWrite ToolSearch WaitForMcpServers
WebFetch WebSearch Workflow Write
```

## 4. Usage and prices

We need all of these except the thinking tokens:

| Field in `message.usage` | Meaning |
|---|---|
| `input_tokens` | Input that did not come from the cache |
| `output_tokens` | Output. `output_tokens_details.thinking_tokens` was never larger than this. If the details are missing, thinking is 0 |
| `cache_read_input_tokens` | Read from the cache |
| `cache_creation.ephemeral_5m_input_tokens` | Written to the 5-minute cache |
| `cache_creation.ephemeral_1h_input_tokens` | Written to the 1-hour cache |

- The two cache write fields added up to `cache_creation_input_tokens` on all replies.
- 6,105 replies wrote only to the **1-hour** cache, 47 only to the 5-minute cache, 13 wrote nothing. None wrote to both.
- `speed` and `service_tier` were always `standard`. A missing field or `null` means the same. For any other value say "price unknown". Fast mode costs twice as much, but we have not seen it in a log yet.
- `inference_geo` was `global` or `not_available`. Both cost the list price. `us` costs 1.1 times as much.
- `iterations` held one entry with the same numbers as the reply, or none. More than one would mean a second attempt that the numbers above leave out. Say how many replies had that.
- Web searches cost $10 per 1,000 on top of the tokens. `server_tool_use.web_search_requests` was always 0. If it is not, show the number and say that it is not in the dollars.
- Output counts look right, unlike those in the live output (section 7): only 3 of 4,385 replies with 400 or more characters had less than 0.1 tokens per character. This would not show a small error.
- The model `<synthetic>` (19 lines) means that Claude Code wrote the line itself. Do not count it as a reply. Like any other line, it counts as skipped if a field we need is missing.

**List prices on 29 December 2026**, in dollars per million tokens. The ID in `message.model` must match exactly:

| Model ID | Input | Output | Cache read |
|---|---|---|---|
| `claude-fable-5-2` | 8 | 40 | 0.20 |
| `claude-fable-5-1` | 10 | 50 | 0.25 |
| `claude-fable-5` | 10 | 50 | 1.00 |
| `claude-opus-5-6`, `claude-opus-5-5` | 4 | 20 | 0.20 |
| `claude-opus-5`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`, `claude-opus-4-5`, `claude-opus-4-5-20251101` | 5 | 25 | 0.50 |
| `claude-sonnet-5-6`, `claude-sonnet-5-5` | 2 | 10 | 0.10 |
| `claude-sonnet-5` | 2 | 10 | 0.20 |
| `claude-sonnet-4-6` | 3 | 15 | 0.30 |
| `claude-haiku-5-5` | 0.10 | 0.50 | 0.01 |
| `claude-haiku-4-5`, `claude-haiku-4-5-20251001` | 1 | 5 | 0.10 |

- Writes cost 1.25x input for the 5-minute cache and 2x for the 1-hour cache, on every model.
- **Haiku 5.5 has a step.** If the prompt of a reply (input + cache read + both cache writes) is over 100,000 tokens, every token of that reply costs 5 times as much, output too. Exactly 100,000 is not over.
- Checked again on 30 December 2026, no change. Source: [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) and [pricing](https://platform.claude.com/docs/en/about-claude/pricing).

**The size of a tool result** is not in the log, but the prompt grows by it. Tokens added = this prompt - the last prompt - the last output, where prompt = input + cache read + both cache writes.
- In 4,159 steps with exactly one tool result, the prompt grew every time.
- For results of 1,500 or more characters, with the notes from section 3 counted, command output came to 0.42 tokens per character (the middle 80%: 0.37 to 0.50, 1,326 results). Text files came to 0.41 (0.38 to 0.47, 77 results).
- In 2 of 6,088 steps this number was negative without a compaction. We call that a **cut**: the prompt was smaller than the last prompt plus the last output.
- `docs/METHOD.md` section 3 builds on this. On these 23 files its parts added up to the total. That shows that nothing is lost or counted twice, not that every share is right.

## 5. Errors and file changes

**Errors**
- A failed call has `is_error: true` (152 of 8,655 results), and `toolUseResult` is then plain text instead of an object. That text differed from `content` in 9 of them, mostly by tags around it. Always use `content`.
- A failed shell command usually starts with `Exit code N` (120 of 133).
- Shell tools write `is_error: false` when they succeed. Other tools leave the field out.
- **Some failures are marked as successes.** 70 shell results had `is_error: false` and also `hiddenRunFailure` (65 said `tests`, 5 said `other`). Every one of those commands had a pipe or `;` in it, which can hide the exit code. We only saw the field in 2.1.353, 2.1.355 and 2.1.358. Where it is missing, we cannot tell if nothing was hidden.
- A search that finds nothing is not an error. Its `toolUseResult` has `returnCodeInterpretation: "No matches found"`, and from 2.1.353 on also `exitMeaning: "no_match"` (20 of 45). All 45 had `is_error: false`.

**File changes**
- `Edit` and `Write` results name the file in `toolUseResult.filePath`.
- Shell commands are harder. `bashEditDiff` listed changed files up to 2.1.322 (244 results), but none of the 3,842 shell results from 2.1.353 on had it. So treat any shell command that is not clearly read-only as a file change.
- `edited_text_file` shows some edits made outside the agent, but only for files the agent had already read.

**What was sent to the model** is `content` in the `tool_result` block, as far as we can tell: the prompt grew in step with it. `toolUseResult` can hold more. 39 long outputs were shorter in `content`. Measure `content`.

**Reads** have `toolUseResult.type` of `text` (234), `image` (742) or `pdf` (12).

## 6. What the logs cannot tell us

- **Exact tokens per tool result.** We work them out from how much the prompt grew, so they are always `estimated`.
- **All spend.** Some model calls never appear as replies. In one small session, Claude Code's own total (`cost-state`) had 45% more cache reads than the replies added up to, in another 11% more. So the real total is probably higher than ours.
- `cost-state` cannot replace our own sum. Only 3 of 23 files had it, and in the largest one it showed about a quarter of the cache reads in the replies.
- **The folder** can change inside a session. One session used 15 different folders. "Same folder" must use `cwd` from the line itself.
- **Compaction** happened 54 times, all `auto`. The next `user` line after each one had `isCompactSummary: true`.

## 7. What `claude -p` does

From one agent run on 30 December 2026, and free start-ups that make no model call. All on Windows, with Claude Code 2.1.358 from VS Code.

**The run:** Haiku 5.5 in a new, empty folder, one `echo` command, 2 turns, $0.0025. Flags: `--output-format stream-json --verbose`, `--include-hook-events`, `--setting-sources project`, `--settings` with a test hook, `--strict-mcp-config`, `--permission-prompts none`, `--no-session-persistence`, `--max-turns` and `--max-budget-usd`.

### Cost
- The last line has `type: result`, with `total_cost_usd`, `num_turns`, `usage` and `modelUsage`.
- `modelUsage.<model>` has `inputTokens`, `outputTokens`, `thinkingTokens`, `cacheReadInputTokens`, `cacheCreationEphemeral5mInputTokens`, `cacheCreationEphemeral1hInputTokens`, `costUSD` and `costBasis`, which was `list`.
- The prices in section 4 give the same $0.00251292: 4 input tokens, 94 output, 40,952 read from the cache and 10,280 written to the 1-hour cache.
- **Take tokens from the final result only.** The live lines added up to 23 output tokens instead of 94.
- `modelUsage` adds up all prompts, so it cannot show if one Haiku 5.5 prompt was over 100,000 tokens. The live lines show the size of each prompt.
- A `rate_limit_event` line has `rate_limit_info` with `status`, `rateLimitType` and `resetsAt`. A long trial can use it to pause.

From the docs, not tested by us:
- A run stops after the reply that reaches `--max-budget-usd`, so it can [cost a little more](https://code.claude.com/docs/en/agent-sdk/agent-loop#budget-headroom) than the limit. Its final result still has the full `total_cost_usd`, but `usage` leaves the last reply out.
- After a crash there is [no final result, or one with zeros](https://code.claude.com/docs/en/agent-sdk/cost-tracking#recover-totals-after-a-session-crash). A zero is then not a cost.
- Before a retry there is a `system` line with `subtype: api_retry`, with `attempt`, `max_retries` and `error`.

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
| Skills and plugins that come with Claude Code | Yes | Nothing. See below |

- **On Windows the temporary folder is inside the home folder.** So "a new temporary folder" is not clean enough.
- **`--setting-sources project` can hide the tool being tested.** A hook that we planted in the settings of a separate config folder did not run with this flag. Without it, the hook ran.
- **This let nothing personal in, without that flag:** a separate, empty config folder, a work folder with its own `.git` and no instruction files above it, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` and `--strict-mcp-config`. Every skill left was marked as built in. We only tried this without a login.
- **The built-in parts depend on the login.** With the normal login, `/context` listed three built-in skills that the empty config folder did not have (`claude-approvals`, `eval-builder`, `schedule`) and lacked one that it did have (`workflow-authoring`). The tool definitions had 14,500 tokens instead of 13,100. So compare the two sides of a trial with each other, not with a fixed list.
- **A free way to check it:** give `claude -p` the prompt `/context`. It lists the instruction files and skills that loaded, with their size. The `system/init` line of the same output lists tools, plugins and MCP servers. It cost 0 and worked with the model address pointing nowhere. The check can fail: it did list a skill and an MCP server that we planted, until we added the two flags.
- During a run, a hook on `InstructionsLoaded` reports each file with `file_path` and `memory_type`. It does not fire for the notes that Claude Code keeps by itself.
- Do not test this under `Temp/claude`. Claude Code uses that folder for its own files and did not read instruction files there, so everything looked clean.

### Cache, tools and leftovers
- The first prompt had 25,538 tokens, and 15,416 of them (60%) came from the cache although the folder was new. We do not know which earlier session wrote them. A new folder does not mean an empty cache.
- We have not tested yet that a tiny warm-up run gives both sides the same start. Phase 4 does.
- The agent had 27 tools, with both `Bash` and `PowerShell`, and used `PowerShell` for the `echo`. A token saver that only watches `Bash` would have missed it.
- With `--no-session-persistence` this one run left no session log in the projects folder. We have not tried it with a subagent. Trials use their own config folder, so `scan` would not see them anyway.

### Versions and login
- The terminal `claude` on this laptop is 2.1.175 and has no `--permission-prompts`. VS Code uses 2.1.358, which does.
- Claude Code keeps the login inside its config folder on Windows and Linux. A new, empty `CLAUDE_CONFIG_DIR` has no login, so the user has to sign in there once. Source: [authentication](https://code.claude.com/docs/en/authentication).

**Not checked:** a separate config folder with a login in it, personal plugins, because none are installed here, and anything on macOS or Linux. Until they are checked, we do not know that those setups are clean.

## 8. Made-up logs for tests

Claude Code and Codex both build against this format. Each case is one folder that stands in for `~/.claude/projects`:

```
tests/fixtures/<case>/
  demo/s1.jsonl
  demo/s1/subagents/agent-1.jsonl     only if the case needs a subagent
  expected.json
```

Copy the `line` you need from `docs/log-shapes.jsonl` and change the values. `expected.json` is worked out by hand, never copied from Tollproof's output. This one belongs to the worked example in `docs/METHOD.md` section 3:

```json
{
  "why": "One sentence on what this case proves.",
  "sessions": 1,
  "replies": 3,
  "replies_without_price": 0,
  "tokens": {"input": 0, "output": 600, "cache_read": 22000, "cache_write_5m": 0, "cache_write_1h": 15000},
  "skipped_lines": 0,
  "cuts": 0,
  "spend": {
    "start": 0.084, "messages": 0, "notes": 0, "command_output": 0.01476, "file_reads": 0.0232,
    "other_tools": 0, "thinking": 0, "replies": 0.006, "tool_calls": 0.00844
  },
  "ceilings": {"command_output": 0.01476, "all_tool_output": 0.03796, "replies": 0.006, "thinking": 0},
  "ceiling_can_be_too_low": false,
  "leaks": {
    "cold_restart": {"cost": 0, "where": {}},
    "rerun": {"cost": 0, "where": []},
    "error_streak": {"cost": 0, "where": []},
    "repeat_read": {"cost": 0, "where": []}
  },
  "all_repeats_cost": 0
}
```

- `sessions`: sessions with at least one reply that counts, their own or a subagent's.
- `replies`: different `message.id` values, without `<synthetic>`. `replies_without_price` are the ones with an unknown price. They are in `replies` and `tokens`, not in the dollars.
- `skipped_lines` and `cuts`: as in sections 3 and 4. Skipped lines count in every file, also with `--days`. A cut counts if its reply does.
- `spend`: dollars for each part, by the rules in `docs/METHOD.md` section 3 and the prices in section 4 above. The parts must add up to the price of all replies.
- `ceilings`: by `docs/METHOD.md` section 4. `ceiling_can_be_too_low` is true if a counted Haiku 5.5 prompt was over 100,000 tokens.
- `where` says which events count, by `docs/METHOD.md` section 2, so that two mistakes cannot cancel each other out:
  - `cold_restart`: the reply and the reason, such as `{"msg_3": "after a break"}`. The reasons are `after a break`, `other reason` and `unknown`.
  - `rerun` and `repeat_read`: the `tool_use` ID of each repeat. The first run or read is not a repeat.
  - `error_streak`: one list per streak, with the `tool_use` IDs from the third failure on.
- `cost` and `all_repeats_cost`: by "What a repeat costs" in `docs/METHOD.md` section 5. `all_repeats_cost` marks re-runs, error streaks and repeat reads together.
- A case for `--days` also has `"days": 7` and `"now": "2026-01-31T12:00:00.000Z"`, the moment when `scan` starts. All other cases leave them out.
- Two dollar amounts are the same if they differ by less than $0.000001.
