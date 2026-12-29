# How Tollgate counts and judges

These are the exact rules. Two people should be able to build them separately and get the same numbers. The reasons behind them are in `docs/RESEARCH.md`.

Part A is `scan`: what your own logs say. Part B is `trial`: what a fair test says.

## 1. Two labels

| Label | Meaning |
|---|---|
| `measured` | Tokens counted by the model provider, in a run Tollgate controlled, at list prices |
| `estimated` | Anything that rests on a guess of ours. Everything worked out from old logs is `estimated` |

- Never add the two together.
- Dollars are always list prices. People on a subscription do not pay them directly, so say "spend at list prices", never "your bill".

# Part A: scan

## 2. Counting

- One reply is written as several log lines that repeat the same usage. Count each `message.id` once, across all files. Field names are in `docs/log-format.md`.
- Price each reply with its own model's prices: input, output, cache read, 5-minute write and 1-hour write.
- Unknown model, `speed` or `service_tier`: count the tokens, say "price unknown", and leave them out of the dollars.
- Some model calls never reach the logs, so the total is a lower bound.
- `scan` saves nothing. It reads the logs again each time.

## 3. Splitting the spend

Every token that was paid for gets exactly one name:

| Part | What is in it |
|---|---|
| `start` | The first prompt of a file, and the whole prompt after a compaction: system prompt, tool definitions, `CLAUDE.md`, summaries |
| `messages` | Text in `user` lines, and new tokens that nothing else explains |
| `command_output` | Results of `Bash` and `PowerShell` |
| `file_reads` | Results of `Read` |
| `other_tools` | Results of every other tool |
| `thinking` | `output_tokens_details.thinking_tokens` |
| `replies` | Text the agent writes to the user |
| `tool_calls` | What the agent writes into tool calls: commands, code, edits |

The prompt cache always covers the beginning of the prompt. So keep the context as a list of named pieces, oldest first, one list per log file. For each reply, in order:

1. `prompt` = input + cache read + both cache writes.
2. **First reply of the file, or first after a compaction:** the list becomes one piece called `start`, with `prompt` tokens.
3. **Any other reply:** `new` = `prompt` minus the tokens already in the list.
   - If `new` is zero or more, share it between the tool results and user text that appeared since the last reply, by their number of characters. Count an image or PDF block as 4,000 characters. If there is nothing to share it between, it is `messages`.
   - If `new` is negative, the context was cut without a compaction. Start again as in step 2, and count how often this happens.
4. **Charge the prompt.** Walk the list from the oldest token. The first `cache read` tokens pay the read price, the next `cache write` tokens pay the write price, the rest pay the input price. If one reply has both kinds of write, use their average price.
5. **Charge the output.** Thinking tokens first. Share the rest between `replies` and `tool_calls` by characters, where a tool call's characters are all the text values in its `input`. If there are neither, it is `replies`. Then add these pieces to the end of the list.

**The parts must add up to the total spend.** That is a test, not a hope.

Notes that Claude Code adds by itself are not listed separately, so tool results come out slightly too large. For the ceiling in section 4 that is the safe direction.

### Worked example

Opus 5.6 prices per million tokens: input $4, output $20, cache read $0.20, 1-hour write $8.

| Reply | Cache read | 1-hour write | Output | New since the last reply |
|---|---|---|---|---|
| 1 | 0 | 10,000 | 200, one `Bash` call | The first prompt |
| 2 | 10,000 | 2,000 | 100, one `Read` call | 200 of its own output + 1,800 of command output |
| 3 | 12,000 | 3,000 | 300, text | 100 of its own output + 2,900 of file |

| Part | Cost | How |
|---|---|---|
| `start` | $0.08400 | 10,000 written once, read twice |
| `file_reads` | $0.02320 | 2,900 written once |
| `command_output` | $0.01476 | 1,800 written once, read once |
| `tool_calls` | $0.00844 | 300 output, 300 written once, 200 read once |
| `replies` | $0.00600 | 300 output |
| **Total** | **$0.13640** | The same as pricing the three replies directly |

## 4. The most a tool could save

| Kind of tool | For example | Parts it touches |
|---|---|---|
| Shrinks command output | rtk by default | `command_output` |
| Shrinks all tool output | Headroom | `command_output`, `file_reads`, `other_tools` |
| Makes the agent talk less | Caveman's short replies | `replies` |
| Lowers the effort | A setting | `thinking` |

The ceiling is the full cost of those parts, as if the tool removed all of it for free. Real tools remove only some of it. If a tool says it removes 80%, take 80% of the ceiling.

- It assumes the agent takes the same steps. A tool can only beat the ceiling by making the agent take fewer steps or use a cheaper model. It can also cause extra steps and cost more. That is what a trial is for.
- Always say "at most". Never call a ceiling a saving.

## 5. Leaks

| Leak | Counts when | Must not count |
|---|---|---|
| Cold restart | At least 20% of the old context, and at least 1,000 tokens, did not come from the cache | The first reply of a file, or the first after a compaction or a cut |
| Re-run, nothing changed | Same command, same folder, and no file change seen in the log between the runs | Any edit, any command that may write files, or an unknown gap between them |
| Error streak | 3 or more failed calls in a row with the same cleaned-up error | Different errors, or a pass of the same command in between |
| Repeat read | Same file and range, same content, no edit in between | Reads after a compaction, or in another subagent |

**Cold restart.** The cache lasts 1 hour or 5 minutes, and the log says which. After a longer break, the whole conversation is written to the cache again.
- Cost: old tokens that were not read from the cache x (the price they paid - the cache read price).
- In the worked example, a long break before reply 3 would have written 12,000 old tokens again. That is $0.096 instead of $0.0024, so the leak is $0.0936.
- If the time since the last reply is longer than the cache lasts, say "after a break". Otherwise say "other reason", such as a new model or a changed setting.
- The tip to show: type `/compact` before a long break, or start a new session afterwards.

**Repeats.** The cost of a repeat is what its result cost in every reply that carried it, taken from section 3. If every call in that reply was a repeat, the whole reply was avoidable, so add its full cost. In an error streak, count from the third failure on.

**Details**
- A failed call has `is_error: true`, or `hiddenRunFailure`, which newer versions write when a pipe hid a failed test. Older logs miss those.
- Clean an error like this: take the last line that contains `error`, `exception`, `failed`, `cannot` or `not found`, in any case, or the last line if there is none. Then replace paths, hex numbers, random IDs and all digits.
- The log does not reliably say which files a shell command changed. Treat every command that is not clearly read-only as a file change. This is about commands between two runs, not the repeated command itself.
- Leaks can overlap. Never add them up.

# Part B: trial

## 6. What is compared

The same agent on the same task, with and without one tool. That is one pair.

A small tool file describes any kind of token saver:

```toml
name = "some-token-saver"
version = "1.4.0"                   # exact, never "latest"
kind = "hook"                       # plugin, hook, mcp, proxy, instructions or setting
touches = ["command_output"]        # for the ceiling in section 4
install = [["npm", "install", "-g", "some-token-saver@1.4.0"]]

[claim]
says = "60% lower cost"             # the author's own words
percent = 60
of = "cost"                         # cost or output_tokens
source = "https://example.com"
```

**Was it really on?** Each run must prove that the tool loaded: from the plugin, hook and MCP events in Claude Code's own output, or from traffic through the proxy. Check the exact event for each kind against the installed version when building.
- Did not load: the pair is invalid.
- Loaded but never used: the pair counts, because that is what a user would get too. Show "used in 3 of 10 runs".

## 7. Fair runs

**Same on both sides**
- Task, exact model ID, effort, Claude Code version, list of tools, permissions, time limit and spending limit per run. Turn off automatic updates.
- How long the cache lasts. An API key gets 5 minutes by default and a subscription 1 hour, and they cost different amounts. Set the one the user really has.
- Every run gets a fresh copy of the task in a new folder. Folder names are unique and equally long.

**Nothing personal gets in**
- Use a separate Claude Code config folder. It is empty when the run uses an API key. Otherwise it holds only a login that the user made there through Claude Code itself.
- Give the work folder its own `.git`, and keep it outside the user's home folder. No folder above it may hold a `CLAUDE.md`, an `AGENTS.md` or a `.claude` folder. On Windows the temporary folder is inside the home folder. If there is no other place, exclude the files above it with the `claudeMdExcludes` setting.
- Turn off the notes that Claude Code keeps by itself, and pass on a short list of allowed environment variables.
- Do not use `--setting-sources project` to keep things out. It also hides a tool that installs itself in the user settings, and then the trial compares plain with plain. The clean config folder does the job.
- Check it before paying. Start each side once with `/context` as the prompt, which is free. Stop if a personal file, skill or MCP server shows up. `docs/log-format.md` section 7 has the flags and the evidence.

**Both sides start warm**
- A large part of the first prompt is the same in every session. It can come from the cache even in a new folder, and costs far more when it does not. So before the first pair, and after any break longer than the cache lasts, do one tiny run per side with that side's full setup. It counts toward the budget cap, not toward the result.
- Compare the cache reads of the first reply, and warn if one side regularly starts warmer.

**Order**
- Fix the number of pairs before the first run. Adding pairs until a tool wins makes false wins likely.
- Choose at random which side goes first in each pair. Run both sides of a pair one after the other. Mix the tasks.

**What counts**
- A failed task counts. So does hitting the time or spending limit.
- Only infrastructure failures are run again: rate limits, provider errors, or a container that did not start. List every one and its side. If one side has more of them, say so, because the tool may be the cause.
- Save after every run, so a trial can be resumed. If the user or the budget cap stops it early, show progress but no verdict.

**Grading**
- Grade in another fresh copy: the original task, plus the agent's changes, plus the hidden tests. The tested tool is not there.
- The agent never sees the hidden tests or the real fix.

**Cost**
- Use the total from Claude Code's final result, which includes subagents. Work it out again from the tokens per model and our own prices. If the two differ by more than 1%, say so.

## 8. Tasks from your own git history

1. Find commits that changed both source and tests. Prefer recent ones, and ones whose dependencies still match today's lock file.
2. Export the files of the parent commit into a new folder and start a new git history there. Never use a git worktree: from inside one, `git log --all` shows the real fix.
3. Keep the task only if its tests fail before the fix and pass after it, three times in a row.
4. Draft the prompt from the commit message. The user reviews every prompt, because many messages are too vague.
5. Keep the hidden tests outside the agent's folder.

If a repo has too few usable commits, use the starter tasks.

## 9. Verdict

1. For each valid pair: `d` = ln(cost with the tool / cost without it).
2. Average `d` within each task. Runs of the same task are not independent, so each task gives one number.
3. `n` = number of tasks, `m` = the average of those numbers, `s` = their standard deviation (dividing by `n - 1`), `t` = the 97.5% point of the t distribution with `n - 1` degrees of freedom.
4. The likely range (95%) is `m - t x s / sqrt(n)` to `m + t x s / sqrt(n)`. Show every value `v` as a percentage: `e^v - 1`.

| Verdict | Rule |
|---|---|
| SAVES | The whole range is below zero change, and it solved at least as many tasks |
| SAVES, BUT SOLVED FEWER | The whole range is below zero change, but it solved fewer tasks |
| COSTS MORE | The whole range is above zero change |
| NOT PROVEN | Anything else. Always, with fewer than 5 tasks or 10 valid pairs |

Do not use a bootstrap here. With few pairs it finds false savings two to four times too often.

Always show tasks solved, cost per solved task, turns, and tokens by type. One solved task more or less is often luck, so also show how many tasks only one side solved, and whether that gap could be luck (exact sign test). Solving as many tasks in a small trial does not prove equal quality, and the report must say that.

## 10. Claim check

`--claim 60` asks: does it save 60% here?

| Answer | Rule |
|---|---|
| YES, HERE | The whole range saves at least that much |
| CANNOT TELL | The number is inside the range |
| NOT HERE | The whole range saves less than that |

- It needs the same 5 tasks and 10 pairs as a verdict.
- Compare like with like. Check a claim about cost against cost, and one about output tokens against output tokens, with the same steps as section 9. Any other claim, such as "90% less command output", is not checked. Show it next to the ceiling instead.
- "Up to 60%" is not an average, so a trial cannot disprove it. Answer the question that was asked, and do not say the author was wrong.

## 11. Testing the test

| Control | Right answer |
|---|---|
| Plain against plain | NOT PROVEN |
| Plain against dead weight: a test tool that adds a fixed block of useless text to every prompt | COSTS MORE, and the extra cost we work out in advance is inside the range. With the sides swapped, a saving |
| 10,000 simulated trials with no real difference | The whole range is below zero in 2 to 3% of them |

Make the block of useless text big enough to add at least 60% to the cost. Then 10 pairs should show it at least 95% of the time.

If a real control gives the wrong answer, do not repeat it until it passes. Find out why, decide the size of one new run in advance, and publish both.

## 12. How many pairs

Pairs needed for an 80% chance of confirming a real saving, from our simulations:

| Real saving | Small tasks | Larger repo tasks |
|---|---|---|
| 40% | 10, the minimum | 11 |
| 30% | 10 | 19 |
| 20% | 21 | 45 |
| 10% | 88 | 198 |

What 10 pairs can do:

| Chance to | Small tasks | Larger repo tasks |
|---|---|---|
| Confirm a real saving of 30% | 81% | 48% |
| Confirm a real saving of 20% | 43% | 22% |
| Confirm a real saving of 10% | 13% | 9% |
| Rule out a 60% claim, if the tool really saves 5% | 100% | 100% |
| Rule out a 40% claim, if the tool really saves 5% | 96% | 69% |
| Rule out a 20% claim, if the tool really saves 5% | 28% | 15% |

**So 10 pairs can check a big claim. They can rarely prove a small saving.** Tell the user this before they spend anything.

These tables assume that the cost of the same task varies by about 20% between runs for small tasks and 34% for larger ones, and that the tool's effect varies by 20% between tasks. Those numbers come from other people's data. Replace them with ours after Phase 4.

More tasks beat more repeats. Use 10 different tasks once each before repeating any.

## 13. What a result cannot tell you

- It holds for the model, effort and versions that were tested. Nothing else.
- Other people's tools are tested in a Linux container. On Windows the agent also has a `PowerShell` tool, so a token saver that only watches `Bash` saves less there.
- Short tasks may not behave like long sessions, where most of the cost is old context. Show how long the user's real sessions are next to how long the trial runs were.
- Money the tool spends itself, such as on its own model calls, is not counted.
- A proxy sits between Claude Code and the provider and could report wrong token counts. Compare the trial's total with the provider's own usage page for that key.
- For a public repo, the model may have seen the real fix during training. Both sides have that advantage, but the tasks may be easier than real work.
