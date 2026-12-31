# How Tollproof counts and judges

These are the exact rules. Two people should be able to build them separately and get the same numbers. The reasons behind them are in `docs/RESEARCH.md`. `docs/examples.toml` has a small example for each rule that could be read in two ways.

Part A is `scan`: what your own logs say. Part B is `trial`: what a fair test says.

## 1. Two labels

| Label | Meaning |
|---|---|
| `measured` | Tokens counted by the model provider, in a run Tollproof controlled, at list prices |
| `estimated` | Anything that rests on a guess of ours. Everything worked out from old logs is `estimated` |

- Never add the two together.
- Dollars are always today's list prices, also for old replies. People on a subscription do not pay them directly, so say "spend at list prices", never "your bill".
- Round only what is shown. Every rule uses unrounded numbers.

# Part A: scan

## 2. Counting

- **One reply** is all `assistant` lines with the same `message.id` in one file. Every line repeats the usage of the whole reply, so count it once, from the last line. Field names are in `docs/log-format.md`.
- **A reply sits where its first line is**, and has the time of that line. Tool results and messages after that line belong to the next reply, even if more lines of the same reply follow them.
- If two files hold the same `message.id`, its cost counts only once: in the file with the older line, or in the first path in alphabetical order if they are equally old. Compare paths as text, with `/`. In the other file it still builds the context. A repeat that both files paid for is one repeat, with both costs. If its size differs, show the larger one: a file that ends right after a result does not show how large it was.
- Price each reply with its own model's prices: input, output, cache read, 5-minute write and 1-hour write.
- **Price unknown:** the model is not in our price table, or `speed` or `service_tier` is something other than `standard`. A missing field means `standard`. Count the reply and its tokens, keep it in the context, leave it out of the dollars, and say how many there were. If the total or the cost of a leak leaves something out that way, show it as `>$0.40`, or as `unknown` if we know nothing of it. Never show `$0.00`, because that looks free.
- Some model calls never reach the logs, so the real total is probably higher.
- **`--days N`** means the last N x 24 hours before `scan` started, both ends included. A reply counts if its first line is inside. Older lines still build the context and the history of repeats, but nothing they cost is counted. A session counts if one of its replies counts, or one of its subagents' replies. Without `--days`, the command uses 30 days. Claude Code deletes older logs [by default](https://code.claude.com/docs/en/settings-reference#cleanupperioddays).
- **A leak counts if a reply that counts paid for some of it**: the reply after a cold restart, a reply with the repeated result in its prompt, or the reply that made the repeat, if it was avoidable (section 5). So a repeat at the very end of a log may cost nothing and not count. An empty result has no tokens, so nobody pays for it. A reply without a known price counts here too, only its dollars are missing.
- `scan` saves nothing. It reads the logs again each time.

## 3. Splitting the spend

Every token that was paid for gets exactly one name:

| Part | What is in it |
|---|---|
| `start` | The first prompt of a file, and the whole prompt after a compaction or a cut: system prompt, tool definitions, `CLAUDE.md`, summaries |
| `messages` | Messages to the agent, and new tokens that nothing else explains |
| `notes` | Text that Claude Code adds by itself, such as reminders and the text of skills |
| `command_output` | Results of `Bash` and `PowerShell` |
| `file_reads` | Results of `Read` |
| `other_tools` | Results of every other tool |
| `thinking` | `output_tokens_details.thinking_tokens` |
| `replies` | Text the agent writes to the user |
| `tool_calls` | What the agent writes into tool calls: commands, code, edits |

`docs/log-format.md` section 3 says which lines are messages and which are notes.

The prompt cache always covers the beginning of the prompt. So keep the context as a list of named pieces, oldest first, one list per log file. For each reply, in order:

1. `prompt` = input + cache read + both cache writes.
2. **First reply of the file, or first after a compaction:** the list becomes one piece called `start`, with `prompt` tokens.
3. **Any other reply:** `new` = `prompt` minus the tokens already in the list, which are the last prompt plus the last output.
   - If `new` is zero or more, share it between the results, messages and notes that appeared since the last reply, by their number of characters, in log order. If there are none, or all of them are empty, it is `messages`.
   - If `new` is negative, the context was **cut** without a compaction. Start again as in step 2, and count how often this happens.
4. **Charge the prompt.** Walk the list from the oldest token. The first `cache read` tokens pay the read price, the next `cache write` tokens pay the write price, the rest pay the input price. If one reply has both kinds of write, each written token pays the average, weighted by tokens.
5. **Charge the output.** Thinking tokens first. Share the rest between text and tool calls by characters. If there are neither, or only empty text, it is `replies`. Then add these pieces to the end of the list: thinking, then the blocks in their order.

**Counting characters.** Count Unicode code points, Python's `len`. Text counts its own length. An image or document block counts 4,000. A tool call counts its `input` as compact JSON: `json.dumps(input, ensure_ascii=False, separators=(",", ":"))`. Any other block counts itself as compact JSON. Do not round shares of tokens.

**The parts must add up to the total spend**, to within $0.000001. That is a test, not a hope. It shows that nothing is missing or counted twice. It does not show that every share is right.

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

The ceiling is what those parts cost in full, as if the tool removed all of them for free. It is an estimate of the most a tool of this kind can save **if the agent takes the same steps**, with the same model, prices and cache. Always show that condition next to it. Never call a ceiling a saving.

- Real tools remove only some of it. A tool that removes 80% of the tokens of a part can save about 80% of its ceiling. Only about, because not every token costs the same.
- **It is not a strict limit.** A tool can beat it by making the agent take fewer steps or use a cheaper model. It can also cause extra steps and cost more. That is what a trial is for.
- Haiku 5.5 costs 5 times as much above 100,000 prompt tokens. A tool that keeps a prompt just below that line saves far more than the tokens it removes. If any counted reply was above the line, say that the ceiling can be too low.

## 5. Leaks

| Leak | Counts when | Must not count |
|---|---|---|
| Cold restart | At least 20% of the last prompt, and at least 1,000 tokens, did not come from the cache this time | The first reply of a file, or the first after a compaction or a cut |
| Re-run, same result | The same reading or checking command, in the same folder, with the same result, and nothing in between that could have changed something | Any edit, any other command, any other tool that may change files, or a message in between |
| Error streak | 3 or more failed calls in a row with the same cleaned-up error | Different errors, or a pass of the same command in between |
| Repeat read | A file read again with exactly the same result | An edit of that file, a compaction or a cut in between, or a read in another log file, such as a subagent's |

### Cold restart

The cache lasts 1 hour or 5 minutes. After a longer break, most of the conversation is written to the cache again.

- `missed` = tokens of the last prompt - cache read of this reply. They come right after the cached ones in the list.
- Cost: for each missed token, the price it paid - the cache read price. In the worked example, a long break before reply 3 would have written the 12,000 tokens of the last prompt again. That is $0.096 instead of $0.0024, so the leak is $0.0936.
- The reason, first match wins:

| Reason | When |
|---|---|
| Other reason | The model is not the one of the last reply. Each model has its own cache |
| Unknown | The last reply in this file that wrote to the cache used both kinds of write, or none wrote to it yet |
| After a break | From the first line of the last reply to the first line of this one took longer than the cache lasts: 60 minutes after a 1-hour write, 5 after a 5-minute write |
| Other reason | Anything else, such as a changed setting |

- The tip to show for breaks: type `/compact` before a long break, or start a new session afterwards.

### Repeats

Go through each log file from top to bottom and look at the results in log order. Each file has its own memory of what already happened. A compaction or a cut empties all of it. A note changes nothing.

- **The same folder or file:** use `/`, make a relative path absolute with the folder of the call, and ignore upper and lower case if it starts with a drive letter. A folder such as `C:\` already ends with a slash, so do not add a second one. Change nothing else.
- **The same result:** the same text and the same other blocks, such as images. The text of a list of blocks is all its `text` blocks, joined by line breaks. That is also the text of an error.
- **The same input or block:** the same JSON value. The order of the names in an object means nothing, the order of a list does, and `1`, `"1"` and `true` are three different values.

**Re-run.** Same shell tool, same command text, same folder, and the same result as an earlier run that is still in this memory, once colour codes are gone and durations such as `0.31s` count as equal. Only commands on the list below can count. Empty this memory after a message, an `edited_text_file` line, a shell command that is not on the list, and any other tool that is not in `quiet`.

The list is short on purpose. Logs do not reliably say what a command changed, so anything else counts as a change.

**Say "same result", never "unchanged".** Logs do not show every change either. A file can change and change back between two reads, and both rules would still count the second one.

```toml
reading = ["cat", "head", "tail", "ls", "dir", "wc", "grep", "rg", "find", "git status", "git log", "git diff", "git show", "Get-Content", "Get-ChildItem", "Select-String"]
checking = ["pytest", "ruff check", "ruff format --check", "mypy", "tsc --noEmit", "eslint", "jest", "npm test", "cargo test", "go test"]
ignored = ["cd", "echo", "true"]
runners = ["uv run", "python -m", "npx"]
never = [">", "&", "`", "$(", "<<", "--fix", "--output", "-delete", "-exec"]
quiet = ["Read", "Grep", "Glob", "WebFetch", "WebSearch", "ToolSearch"]    # tools that change nothing
```

Take out `2>&1`, `2>/dev/null` and `>/dev/null`. Split the rest at `&&`, `||`, `;`, `|` and line breaks, without looking at quotes, and drop empty parts. The command is on the list if every part starts with the words of an entry in `reading`, `checking` or `ignored`, after any `runners` in front of it, and no part holds anything from `never`.

**Error streak.** Count failed calls in a row, per file:
- A failed call has `is_error: true`, or `hiddenRunFailure`, which newer versions write when a pipe hid a failed command. Older logs miss those.
- Same cleaned error as the last failure: one more. Another error, or a failure without any text: a new streak starts at 1.
- A pass of a call from the streak ends it: the same shell tool with the same command text, or another tool with the same `input`. Other passes change nothing. A message ends it too.
- From the third failure on, each one counts as a repeat.

Clean an error like this: take every line of `content` that contains `error`, `exception`, `failed`, `cannot` or `not found`, in any case, or the last line that is not empty if there is none. Then replace, in this order, and trim each line:

```toml
clean = [
    ['\x1b\[[0-9;]*[A-Za-z]', ''],                        # colour codes
    ['''(?:[A-Za-z]:|(?<![^\s'"()<>|:]))[^\s'"()<>|:]*[\\/]''', ''],    # folders, but not the file name
    ['0x[0-9a-fA-F]+', '#'],                              # memory addresses
    ['\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b', '#'],
    ['\b(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,}\b', '#'],
    ['\d+(?:[.,:]\d+)*', '#'],                            # numbers, times, line numbers
    ['\s+', ' '],
]
durations = ['(?<!\d)\d+(?:\.\d+)?\s?(?:ms|s|sec|secs|seconds)\b', '#s']    # for re-runs only
```

The `(?<!` parts change no result. Without them, one very long word takes many seconds.

Comparing only the last line would be wrong: many test runners end with "1 failed in 0.31s", whatever went wrong.

**Repeat read.** A `Read` of the same file with exactly the same `content` as an earlier one. A different part of the file has different content, so it is not a repeat. An edit of that file empties the memory for it: `Edit`, `Write` or `NotebookEdit`, also if it failed, or an `edited_text_file` line.

**What a repeat costs.** Mark the result of every repeat of this kind. If a reply made nothing but these repeats and wrote no text to the user, the whole reply was avoidable, so mark everything it wrote too. The cost is:
- everything that was paid for marked pieces, in every reply that carried them,
- plus, for each avoidable reply, the rest of its prompt at the cache read price. Not at the price it paid, because the next reply would have had to write the new parts anyway.

This is what the session would have cost less without the repeats. `docs/examples.toml` has an example for one repeat, two in one reply, one next to other work, and two in a row.

**Leaks can overlap. Never add them up.** To ask what two or three kinds of repeats cost together, mark them all at once and use the same rule. Check again if that leaves out a reply without a known price. It can, even if each kind alone does not: a reply that made one re-run and one repeat read is only avoidable if both are marked.

**Call a leak the biggest only if no other leak misses a price.** That one could be bigger.

# Part B: trial

## 6. What is compared

The same agent on the same task, with and without one tool. That is one pair.

A small tool file describes any kind of token saver:

```toml
name = "some-token-saver"
version = "1.4.0"                   # exact, never "latest"
kind = "hook"                       # plugin, hook, mcp, proxy, instructions or setting
touches = ["command_output"]        # for the ceiling in section 4
changes = []                        # what it sets differently on purpose: "effort", "model" or "tools"
spends_elsewhere = false            # true if it pays for anything itself, such as its own model calls
install = [["npm", "install", "-g", "some-token-saver@1.4.0"]]

[claim]
says = "60% lower cost"             # the author's own words
percent = 60
of = "cost"                         # cost or output_tokens
source = "https://example.com"
```

**Was it really on?** Each run must prove it. Check the exact event for each kind against the installed version when building.

| Kind | Proof that it was on | Proof that it was used |
|---|---|---|
| plugin, mcp | Listed at the start of the run, without an error | One of its tools, skills or hooks ran |
| hook | It ran, or a harmless start hook that Tollproof puts in the same settings file did | It ran |
| proxy | Requests reached the provider through an address that only the proxy was given. A free start-up cannot show this | The same |
| instructions | Its file is in the list of loaded files | Cannot be shown |
| setting | The run itself reports the new value, such as the model or the effort | Cannot be shown |

- On but not used is normal. A hook that only watches `Bash` never runs when the agent uses `PowerShell`.
- If we cannot tell, the run counts as not on.
- **A pair counts in every case**, because a user would get that result too. Show "on in 9 of 10 runs, used in 3".
- If it was on in fewer than 9 of 10 of its runs, there is no verdict in either direction.

## 7. Fair runs

**Fixed before the first run, and saved:** the tasks, the number of pairs, the order with its random seed, the versions, the limits and the claim. Adding pairs until a tool wins makes false wins likely. Every task gets the same number of pairs, or one more than another. If there are more tasks than pairs, chance picks the tasks.

**Same on both sides**
- Task, exact model ID, effort, Claude Code version, list of tools, permissions, time limit and spending limit per run. Only what the tool file lists under `changes` may differ, plus the tools that the tool itself adds. Compare both sides at the start of every run and stop at any other difference.
- How long the cache lasts. An API key gets 5 minutes by default and a subscription 1 hour, and they cost different amounts. Set the one the user really has.
- Every run gets a fresh copy of the task in a new folder. Folder names are unique and equally long.
- Turn off automatic updates, `WebSearch` and `WebFetch`. The agent could find the real fix online, and web search runs at the provider, so a container does not stop it.

**Tasks of similar size.** One huge task can decide the whole result. Use tasks of similar size, and give every run a spending limit of about 5 times what a normal run costs. If you do not know that yet, do one test run first. It does not count.

**Nothing personal gets in**
- Use a separate Claude Code config folder. It is empty when the run uses an API key. Otherwise it holds only a login that the user made there through Claude Code itself.
- Give the work folder its own `.git`, and keep it outside the user's home folder. No folder above it may hold a `CLAUDE.md`, an `AGENTS.md` or a `.claude` folder. On Windows the temporary folder is inside the home folder. If there is no other place, exclude the files above it with the `claudeMdExcludes` setting.
- Turn off the notes that Claude Code keeps by itself, and pass on a short list of allowed environment variables.
- Do not use `--setting-sources project` to keep things out. It also hides a tool that installs itself in the user settings, and then the trial compares plain with plain. The clean config folder does the job.
- Check it before paying. Start each side once with `/context` as the prompt, which is free. Stop if anything shows up that does not come with Claude Code, or if the two sides differ in anything but the tool. Which built-in skills load depends on the login, so compare the sides with each other, not with a fixed list. Do this again for every way of signing in and every new version of Claude Code. `docs/log-format.md` section 7 has the flags and the evidence.

**Both sides start warm**
- A large part of the first prompt is the same in every session. It can come from the cache even in a new folder, and costs far more when it does not. So do one tiny run with a side's full setup before its first run, and again whenever its last answer from the model is older than the cache lasts. It counts toward the budget cap, not toward the result. If it fails for technical reasons, try again, at most twice, and then go on without it.
- Compare how much of the first prompt came from the cache, on average per side. If the two sides differ by more than 10 percentage points, say so in the report.

**Order.** Choose at random which side goes first in each pair. Run both sides of a pair one after the other. Mix the tasks.

**Several tools at once.** Make each task one block: plain and every tool, once each, in random order. All tools are compared with the same plain runs. More comparisons mean more lucky wins, so with `k` tools use the `1 - 0.025 / k` point of the t distribution in section 9. `k` is the number of tools planned at the start.

**What counts**
- **Every planned pair counts.** Nothing is left out after the first run has started.
- A failed task counts. So does hitting the turn, time or spending limit, and an agent that crashes by itself. A user would get that result too. All of these are graded, because the work can still be right.
- Only infrastructure failures are run again: rate limits, provider errors, an agent or container that did not start, or a run that was lost because Tollproof itself was stopped. Run it again right away, at most twice. After that the last one counts, as not solved and with the cost it had. The tool may be the cause, so list every repeat and its side.
- After two such failures in a row, stop and tell the user, who can look for the cause and go on later. Otherwise one bad hour at the provider would ruin every pair that is left.
- If the user or the budget cap stops the trial early, show progress but no verdict. With several tools, one that has all its pairs still gets its verdict.

**Money**
- Before a run starts, write down its ID and set aside its whole spending limit. It may only start if everything spent, everything set aside and its own limit fit under the cap. Warm-ups and repeats count too.
- Save the result before setting the money free again. A run that started and has no result is charged at its full limit, and run again under a new ID. A run that ended without a final cost is charged at the most that it can have cost.
- Add up dollars exactly as they are written. $0.10 and $0.20 fit under a cap of $0.30, but a computer that rounds can get a little more.
- Claude Code stops after the reply that crosses a limit. So the total can pass the cap by one reply, and the question before the trial says so.

**Cost**
- Use `total_cost_usd` from Claude Code's final result, which includes subagents. It is also there when a run hit a limit.
- Work it out again from the tokens per model and our own prices. If the two differ by more than 1%, say so. This only works if no Haiku 5.5 prompt was over 100,000 tokens, because the final result does not say how big each prompt was. The live lines do.
- **A missing cost is not zero.** A run that was killed has no final cost, and a reported cost of zero counts as missing too. Work out the verdict twice: once with the missing costs in favour of the tool, once against it. The lowest possible cost is what the live lines add up to. The highest is the run's limit, or the lowest cost if that is more. If the two verdicts differ, there is none. Check this even if there is another reason for no verdict.

**The provider's own numbers.** The tested tool runs next to Claude Code, and a proxy can even change the token counts in every answer. So with an API key, each side gets its own key in its own workspace. After the trial, the user reads the tokens of both keys from the provider's usage page. Tollproof prices them and compares each side with all its runs, warm-ups and repeats included. Both use the normal price of Haiku 5.5, because neither says how large each prompt was.
- The difference is `provider / ours - 1`. A run without final tokens makes ours a range, from the least to the most that it can have cost. Inside that range the difference is 0. Outside, it counts from the nearer end.
- More than 2% apart on one of the two sides: no verdict. Exactly 2% is not more.
- If we do not know the price of a model, the numbers cannot be compared. That counts as missing.
- A tool that requests pass through gets no verdict without this check. For every other tool, the report says if it was done.

**Grading**
- Grade in another fresh copy, without the tested tool and without a key: the original task plus the agent's changes. In the protected mode of `docs/SECURITY.md` it has no network either. Then put the grader's own files in last: the hidden tests, and the files that control how tests run, such as `conftest.py`, `pytest.ini` and `pyproject.toml`. Each task lists them. The agent's changes to those files are thrown away, and its prompt says so.
- The test command and the installed packages come from the task, never from the agent's copy.
- A task is solved only if every expected test really ran and passed. Fewer tests than expected means not solved.
- The agent never sees the hidden tests or the real fix.

## 8. Tasks from your own git history

Pick tasks by fixed rules, before any run. Choosing them by hand is an easy way to make a tool look good.

1. Start with the newest commit of the current branch and go back. Take commits that are not merges, changed both test files and other files, and have the same lock file as today. If there is no lock file, compare the file that lists the dependencies.
   - A **test file** has `test`, `tests`, `spec` or `specs` as a word in its path, in upper or lower case, once the path is split at `/`, `.`, `_` and `-`.
2. Skip commits that changed more than 10 files, or more than 300 lines, added and removed together. That keeps tasks similar in size.
3. Export the files of the parent commit into a new folder and start a new git history there. Never use a git worktree: from inside one, `git log --all` shows the real fix.
4. The hidden tests are the test files the commit changed, as they were after it. Keep them outside the agent's folder.
5. Keep the task only if the hidden tests fail before the fix and pass after it, three times in a row. The expected tests for grading are these, plus every test that passed both before and after.
6. Draft the prompt from the commit message. The user reviews every prompt, because many messages are too vague. It must not contain the fix.
7. Stop at the number of tasks wanted. Show every skipped commit with the reason. The user may drop a task before the first run, not after, and the report says how many were dropped.

If a repo has too few usable commits, use the starter tasks. Never mix the two in one verdict.

## 9. Verdict

The verdict is about **total spend**, because that is what the user pays.

1. For each task, `a` = the average cost of its runs without the tool, and `b` = the average cost with it. Runs of the same task are not independent, so each task gives one number per side. Only pairs in which both sides are done go in, here and in everything below.
2. The change is `sum of b / sum of a - 1`.
3. The likely range (95%) holds every change `c` for which the average of `b - (1 + c) x a` could be zero in a paired t test. With `n` = number of tasks, `t` = the 97.5% point of the t distribution with `n - 1` degrees of freedom, and variance and covariance divided by `n - 1`:

```
A = mean(a) x mean(a) - t x t / n x variance(a)
B = mean(a) x mean(b) - t x t / n x covariance(a, b)
C = mean(b) x mean(b) - t x t / n x variance(b)

from (B - sqrt(B x B - A x C)) / A - 1     but never below 100% lower
to   (B + sqrt(B x B - A x C)) / A - 1
```

If `A` is zero or less, one or two tasks make up most of the spend, and there is no range. With one task there is none either.

Computers round. So two percentages that differ by less than 0.0001 points count as equal, in every rule about percent. If both sides cost the same on every task, that is no change, not a tiny saving.

| Verdict, first match wins | Rule |
|---|---|
| NO VERDICT | The trial cannot answer the question, see below |
| NOT PROVEN | There is no range, or no change at all is inside it. Both ends belong to it |
| COSTS MORE | The whole range is above zero change |
| SAVES | The whole range is below zero change, and it solved at least as many tasks |
| SAVES, BUT SOLVED FEWER | The whole range is below zero change, but it solved fewer tasks |

**NO VERDICT** when any of these is true. Show the numbers and every reason that applies.
- A planned pair of plain and this tool is missing, or there are fewer than 5 tasks or 10 pairs.
- The tool was on in fewer than 9 of 10 of its runs.
- Plain Claude Code solved fewer than half of the tasks. Then they were too hard to say anything.
- A missing cost could change the answer, or the provider's own numbers are needed and missing, or do not match.
- The tool spends money elsewhere. We cannot measure that, so show the numbers as "agent cost only".

Do not use a bootstrap here. With few pairs it finds false savings two to four times too often. Do not judge the average change per task either: a tool that halves nine small tasks and doubles one big one looks good that way, while the user pays 53% more.

**Always show with it**
- The typical task: the median of `b / a - 1`, and how many tasks got cheaper. For information only. Tasks with a missing cost are left out.
- Tasks solved. For each task, take the share of its runs that were solved. A side's result is the average of these shares, compared as exact fractions. Also show how many tasks went better with the tool and how many went worse, because equal totals can hide that.
- If that gap could be luck: the exact two-sided sign test over tasks where the shares differ. If they never differ, say "no difference seen".
- Cost per solved task: the cost of all runs of a side that count, divided by its solved runs. "None solved" if there are none.
- Turns, and tokens by type, on average per run.

Solving as many tasks in a small trial does not prove equal quality, and the report must say that.

## 10. Claim check

`--claim 60` asks: does it save 60% here? It wins over the claim in the tool file.

| Answer | Rule |
|---|---|
| YES, HERE | The smallest saving in the range is at least the claim |
| NOT HERE | The largest saving in the range is less than the claim |
| CANNOT TELL | Anything else, and always when there is no range |

- No verdict means no answer either. If the tool solved fewer tasks, say so next to the answer.
- With a missing cost, answer twice, like the verdict. If the two answers differ, it is CANNOT TELL. A claim about output tokens needs the final tokens of every run that counts. If one is missing, it is CANNOT TELL as well.
- Compare like with like. Check a claim about cost against cost, and one about output tokens against output tokens, with the same steps as section 9. Any other claim, such as "90% less command output", is not checked. Show it next to the ceiling instead.
- "Up to 60%" is not an average, so a trial cannot disprove it. Answer the question that was asked, and do not say the author was wrong.

## 11. Testing the test

| Control | Right answer |
|---|---|
| Plain against plain | NOT PROVEN |
| Plain against dead weight: a test tool that adds a fixed block of useless text to every prompt | COSTS MORE, and the extra cost we work out is inside the range. With the sides swapped, a saving |
| 10,000 simulated trials with 10 tasks and no real difference, made as in section 12 | SAVES in at most 3.5% of them. The true number is about 2.7% for small tasks and 1.9% for larger ones |

**Dead weight.** The block costs its size x the cache read price in every reply, and its size x the write price in a reply that had to write it. Add that up over all runs and divide by what the plain side cost. Make the block big enough to add about 100%. Then 10 pairs show it 98% of the time on small tasks.

**If a real control gives the wrong answer,** do not repeat it until it passes. Plain against plain gives SAVES or COSTS MORE by luck in about 4 of 100 trials. Look for the cause, decide the size of one new run in advance, and publish both.

## 12. How many pairs

Pairs needed for an 80% chance of confirming a real saving, one pair per task:

| Real saving | Small tasks | Larger repo tasks |
|---|---|---|
| 40% | 10, the minimum | 17 |
| 30% | 12 | 33 |
| 20% | 27 | 82 |
| 10% | 115 | 390 |

What 10 pairs can do:

| Chance to | Small tasks | Larger repo tasks |
|---|---|---|
| Confirm a real saving of 40% | 94% | 53% |
| Confirm a real saving of 30% | 74% | 30% |
| Confirm a real saving of 20% | 39% | 14% |
| Confirm a real saving of 10% | 13% | 5% |
| Say SAVES for a tool that changes nothing | 3% | 2% |
| Rule out a 60% claim, if the tool really saves 5% | 99% | 80% |
| Rule out a 40% claim, if the tool really saves 5% | 86% | 40% |
| Rule out a 20% claim, if the tool really saves 5% | 20% | 8% |

**So 10 pairs can check a big claim. They can rarely prove a small saving.** Tell the user this before they spend anything.

**The model behind these tables.** A task costs size x noise without the tool, and size x noise x (1 - saving) x effect with it. Size, noise and effect are lognormal, new for every task, with noise drawn again for each run. The effect is 1 on average. `uv run python tests/power.py` prints the tables again.

| Standard deviation of the logarithm | Small tasks | Larger repo tasks |
|---|---|---|
| Size of the tasks | 0.5 | 0.8 |
| Noise between two runs of the same task | 0.20 | 0.34 |
| Effect of the tool, from task to task | 0.20 | 0.20 |

These numbers come from other people's data. Phase 4 replaces the size and noise of small tasks with ours, and Phase 6 those of larger tasks. The effect from task to task stays borrowed until Phase 8 has tested real tools.

**After a trial**, use its own noise instead. With `p` = the pairs of this trial, `c` = the change it saw, `w` = half the width of its range, `t` = the point of the t distribution that made this range, and `s` = the saving to confirm:

```
p x (3 x w x (1 - s) / (1 + c) / (t x s))^2
```

Round up to the next 5, and never say fewer than 10. `c`, `w` and `s` are fractions here, so 10% is 0.1. The noise of a tool grows and shrinks with its cost, which is why `1 - s` and `1 + c` are in there. This is for the same number of pairs per task, and for a trial with this tool alone. With several tools at once the ranges are wider. Then it takes about 1.3 times as many pairs with three tools, and 1.6 times with nine. If a trial has the noise of the model above, the formula gives about the first table back.

More tasks beat more repeats. Use 10 different tasks once each before repeating any.

## 13. What a result cannot tell you

- It holds for the model, effort and versions that were tested. Nothing else.
- **Rare disasters.** If a tool makes one task in ten far more expensive, 10 tasks miss that 35% of the time.
- **Uneven tools.** Section 12 assumes that a tool does about the same on every task: a standard deviation of 0.20. One real change had 0.13 to 0.31. The more the effect swings, the more often SAVES is wrong for a tool that changes nothing in total. With 10 small tasks that is about 5% of the time at 0.5, and 14% at 1.0. So look at the dots of the tasks, not only at the verdict.
- Other people's tools are tested in a Linux container. On Windows the agent also has a `PowerShell` tool, so a token saver that only watches `Bash` saves less there.
- Short tasks may not behave like long sessions, where most of the cost is old context. Show how long the user's real sessions are next to how long the trial runs were.
- Code that the hidden tests import was written by the agent, so it could in theory fake a pass. Controlling the test files makes that hard, not impossible.
- For a public repo, the model may have seen the real fix during training. Both sides have that advantage, but the tasks may be easier than real work.
