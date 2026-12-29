# Tollgate build plan

**Status, 29 December 2026:** Phase 0 is built, except for one agent run that needs the user's OK first. It is described in `docs/log-format.md` section 7. Phase 1 has not started.

## 1. The product in one line
**Tollgate tells you if a token saver really saves you money, tested on your own code.**

Many tools promise 60 to 90% savings. Independent tests have found far less, and sometimes higher costs. Developers have no easy way to check. Tollgate gives them one.

### Three commands
| Command | Question it answers | Model usage |
|---|---|---|
| `tollgate scan` | Where are my tokens going? | None |
| `tollgate trial` | Does this tool really save me money? | Yes, it runs the agent |
| `tollgate guard` | Can you nudge my agent when it is stuck? | Tiny |

**`trial` is the heart of the product.** `scan` gets people in the door. `guard` is our own token saver, and it must pass `trial` like everyone else's.

### First users
Developers who use Claude Code often and have installed, or are thinking about installing, a token-saving plugin. Next: plugin authors who want proof, then teams choosing a standard setup.

### Not building
Another compression proxy, a hosted dashboard, accounts, or support for every agent. Claude Code first.

## 2. How a user uses it
All numbers below are examples, not results.

### Minute 1: scan
```
$ uvx --from tollgate-ai tollgate scan

Tollgate scan   last 30 days   42 sessions   nothing left your computer

Estimated spend                       $61.20
Re-run commands, nothing changed       $3.10   estimated   18 times
Same error 3+ times in a row           $7.45   estimated   6 sessions
Repeat reads of unchanged files        $1.90   estimated   55 reads

Biggest leak: the same test error came back 9 times in one session.
See the evidence:  tollgate scan --show 1
```

Some Windows PCs block the `tollgate` launcher (Smart App Control). There, use `uvx --from tollgate-ai python -m tollgate_ai scan`.

### Pick a tool to test
```
$ tollgate trial init
Found 10 usable tasks in your git history.
Review them in .tollgate/tasks.yaml

$ tollgate trial run --plugin ./some-token-saver --pairs 10
This will run Claude Code 20 times. Budget cap: $15. Continue? [y/N]
```

### Get the verdict
```
some-token-saver 1.4.0   vs   plain Claude Code
10 pairs   10 tasks   same model   random order

Cost            4% lower    likely range: 19% lower to 14% higher
Tasks solved    8/10 with it    9/10 without it

VERDICT: NOT PROVEN
The difference could be luck. Around 90 pairs may be needed to confirm a 10% saving.
```
Every run also creates `report.html`: one offline file with the verdict on top, a chart with one dot per pair, setup details and a "how to repeat this" block. No code or prompts in it, so it is safe to share.

### Leave the guard on
```
$ tollgate guard install          # starts in watch mode, changes nothing
$ tollgate guard report           # what it would have done
$ tollgate guard mode nudge       # now it may speak up
$ tollgate guard uninstall
```
When it speaks, the agent sees one short note:
> Tollgate: this test failed with the same error 3 times. Re-read the error and check your assumption before editing again.

## 3. How it works
```
~/.claude logs ----> parser ----> SQLite ----> scan report
                                    ^
your repo ---> task miner ---> trial runner ---> statistics ---> verdict + report.html
                                    |
                    plain agent  vs  agent + tool being tested
                                    ^
                                  guard (just one of the tools you can test)
```

### Folders
```
src/tollgate_ai/
  cli.py
  logs/      reader.py  models.py  pricing.py  prices.yaml
  detect/    rerun.py  error_streak.py  repeat_read.py  signature.py
  trial/     mine.py  tasks.py  workspace.py  runner.py  stats.py
  guard/     hook.py  state.py  install.py
  report/    terminal.py  html.py  template.html
starter_tasks/       10 small tasks that ship with Tollgate
tests/fixtures/      made-up logs only, never real ones
docs/
```

### Counting usage
One reply is written as several log lines that all repeat the same usage. Adding up every line gives about 3 times too much. Count each `message.id` once, across all files, and skip the lines that hold second copies of tool calls. Details are in `docs/log-format.md`.

### Scan rules
| Rule | Counts when | Must not count |
|---|---|---|
| Re-run, nothing changed | Same command, same folder, and no file change seen in the log between runs | Any edit, any command that may write files, or an unknown gap between them |
| Error streak | Same cleaned-up error 3 or more times in a row | Different errors, or a pass in between |
| Repeat read | Same file and range, same content, no edit between | Reads after compaction or in another subagent |

Clean an error by removing times, paths, line numbers, memory addresses and random IDs, then hash it.

A failed call is one marked `is_error`, or one with `hiddenRunFailure`. Newer versions write that field when a pipe hid a failed test. Older logs miss those failures.

The log does not reliably say which files a shell command changed. Treat every command that is not clearly read-only as a file change. This is about commands between the two runs, not the repeated command itself.

Log scans cannot see every edit made outside the agent, so these results stay labelled `estimated`.

### What a wasted result costs
A repeated result is paid for when it enters the context, then again at the cheaper cached price on every later turn:

`tokens x input price x (cache write rate + cache read rate x later turns)`

The cache write rate is 1.25 for the 5-minute cache and 2 for the 1-hour cache. The log says which one was used. Read rates differ by model.

Stop counting at compaction. If the later turns are unknown, count only the first part.

### Trials
**Tasks from your own git history**
1. Find commits that changed both source and tests.
2. Export the parent commit into a clean folder and start a new git history there. The agent must never see the real fix.
3. Keep the task only if the commit's tests fail before the fix and pass after it.
4. Draft the prompt from the commit message. The user reviews it, because many messages are too vague.
5. Keep the hidden tests outside the agent's folder. Copy them in only after the agent finishes.

If a repo has too few usable commits, use the starter tasks.

**Fair runs**
- Both sides get the same task, model, effort, agent version, permissions and limits. Only the tested tool differs.
- Use one Claude Code version for the whole trial, 2.1.358 or newer. Version 2.1.175 has no `--permission-prompts`.
- Fix the number of pairs before the first run. Adding pairs until a tool wins makes false wins likely.
- Randomise which side goes first in each pair, and mix the tasks.
- Give each run a fresh copy of the folder.
- Keep the user's other plugins and MCP servers out of both sides.
- Confirm the tested tool really loaded. If not, the pair is invalid.
- Failed tasks count. Only infrastructure failures, such as rate limits, are re-run, and every one is listed.
- Save after each run so a trial can be resumed. If the user or the budget cap stops it early, show progress but no verdict.

**Verdict**
- Main number: the average cost ratio across tasks (geometric mean).
- Range: take the log cost ratio of each pair, average it within each task, then use a 95% t-interval across tasks. Runs of the same task are not independent.
- Do not use a bootstrap here. In our simulation with 5 tasks and 2 pairs each, it gave false savings about 9% of the time. The t-interval gave about 3%, close to the 2.5% target.
- More tasks beat more repeats. Aim for 10 different tasks with 1 pair each before repeating any.
- Fewer than 5 tasks or 10 pairs: always "NOT PROVEN".

| Verdict | Rule |
|---|---|
| SAVES | Whole range is below zero change, and it solved at least as many tasks |
| SAVES, BUT SOLVED FEWER | Whole range is below zero change, but it solved fewer tasks |
| COSTS MORE | Whole range is above zero change |
| NOT PROVEN | Anything else |

Always show tasks solved, cost per solved task, turns, and tokens by type. One task more or less is often luck, so also show how many tasks only one side solved, and say if that gap could be luck (exact sign test). Solving as many tasks in a small trial does not prove equal quality, so the report must say that.

**How many pairs?** If the same task varies by about 25% in cost between runs, an 80% chance of spotting a 30% saving takes roughly 10 pairs, 20% takes roughly 22, and 10% takes roughly 90. Treat these as minimums. The 25% is an assumption, and they also assume the tool helps every task equally. Replace them with our own data after Phase 3.

### Guard
Three modes: `watch` (default, only records), `nudge` (adds one short note), `off`. No blocking in version 1.

| Rule | Version 1 action |
|---|---|
| Same error 3 times in a row | Nudge once per error |
| Re-run with no file change | Nudge, only if the workspace fingerprint matches |
| Repeat read | Watch only |

The fingerprint covers tracked and untracked files in the repo, using git where possible. If it is slow or uncertain, say nothing. Skip commands that depend on the outside world, such as network calls, dates, servers and git remotes.

## 4. Build phases
Each phase ends with something that works. Stop after each one.

### Phase 0: check the ground
- Set up the project, tests, linting and GitHub Actions on Windows and Linux.
- Read a few real Claude Code logs. Write down field names only, in `docs/log-format.md`. Check if one model reply is split over several lines, so usage is not counted twice.
- Test one tiny `claude -p` run with the user's permission. Confirm the cost field, that hooks fire, that `--setting-sources` can keep personal plugins out, and that login still works.

**Done when:** tests pass, and `docs/log-format.md` answers each point with evidence.

### Phase 1: scan
- Write this test first: a reply split over several lines is counted once.
- Build the log reader, prices file, three detectors, terminal report, `--json` and `--show`.
- Give each model its own prices for input, output, cache reads, 5-minute writes and 1-hour writes. Some models also cost more for long prompts.
- Skip broken or unknown lines, and report how many were skipped.

**Done when:** every rule has tests for both columns of the scan table, totals match a hand-counted sample log, and it runs on the user's real logs without printing any private content.

### Phase 2: checkpoint
Run `scan` on the user's logs and a few volunteers'. The user has only about 6 main sessions, too few to decide the guard's future alone. Write the results in `docs/findings.md`.

**Done when:** we know which leak costs most. If error streaks and re-runs are under about 3% of spend, the guard drops to the end of the list. `trial` goes ahead either way.

### Phase 3: trial
- Build in this order: starter tasks, workspace copies, runner, statistics, verdict, then the git history miner.
- Test everything with a fake agent first, so it costs nothing.
- Build the Docker runner before testing any third-party tool. Before that, check that one container can finish a run on a laptop with 8 GB of RAM. Run one container at a time.
- First real trial: plain Claude Code against plain Claude Code. The right answer is "NOT PROVEN".
- Then simulate many fake trials with no real difference. False wins should be rare, close to 2.5% in the saving direction.

**Done when:** both sanity checks pass, a trial can resume after being stopped, and the budget cap works.

### Phase 4: report
Build `report.html`: verdict, dot chart, setup, limits and how to repeat it. One file, works offline, light and dark.

**Done when:** a developer who has never seen Tollgate can explain the verdict after 10 seconds. Ask a real person.

### Phase 5: guard
Build the hook, state storage, safe install and uninstall, and the three modes. Then run it through `trial`.

- Start the hook with `python -m`, not the `tollgate` launcher, which Windows may block.
- Notice failed tests hidden by a pipe. Claude Code marks those as successes.

**Done when:** a crash inside the hook never affects the agent, uninstall restores the settings exactly, the added delay is measured, and the trial result is written down even if it is bad.

### Phase 6: launch
- Test 3 popular token savers with pinned versions. Send authors the results before publishing.
- Compare the detectors with the public labelled data and publish the mistakes.
- Test the install on a Windows PC with Smart App Control on.
- Write the README, a 60 second demo, and choose a license (Apache 2.0 suggested).
- Post on Hacker News and Claude Code communities.

**Done when:** 10 developers have run a scan and 3 have completed a trial without help.

### Later
Codex support, a GitHub Action that tests agent setup changes, a public results board, a research paper, then paid team reports.

### Who builds what
| Phase | Claude Code | Codex |
|---|---|---|
| 0 Setup | All of it | Review |
| 1 Scan | `logs/`, `detect/`, `cli.py` | Made-up logs in `tests/fixtures/` |
| 3 Trial | `trial/` | `starter_tasks/` |
| 4 Report | Report data | `report/html.py`, `template.html` |
| 5 Guard | `guard/` | Tries to break it |
| 6 Launch | Fixes and packaging | README and demo |

Phase 2 belongs to the user. Separate branches and worktrees. Agree the data format first. Merge one branch at a time.

### Security check
Every phase must also pass the parts of `docs/SECURITY.md` that apply to it. Phase 1: sections 1, 3 and 5. Phase 3: section 2. Phase 4: section 3. Phase 5: section 4. Phase 6: section 6.

## 5. Biggest risks
| Risk | What we do |
|---|---|
| Trials cost too much | Show the run count first, set a cap, use small tasks, allow resume |
| Results are noisy | Honest ranges, "NOT PROVEN", plain-vs-plain checks |
| Log format changes | Skip unknown fields, keep test samples per version |
| A tested plugin is harmful | Run third-party tools in Docker by default. See `docs/SECURITY.md` |
| Someone copies the idea | Be the most trusted: open method, open data, publish our own failures |

## 6. Decisions still open
1. **Name.** `tollgate` is taken on PyPI and npm by similar AI agent tools. We use `tollgate-ai` for now. `tollproof` had no package on either when checked on 29 December 2026.
2. **License.** Apache 2.0 suggested.

## 7. Prompts to paste
"Astra" is Codex running `gpt-6.3-astra` on extra high. It reads `AGENTS.md` by itself, so its prompts stay short.

| Step | Claude Code | Astra |
|---|---|---|
| Phase 0 is done | Waits | A. Review the setup |
| Phase 1 | Next phase, N = 1 | B. Made-up logs, at the same time |
| Phase 1 is built | Merge Astra's work | C. Review, N = 1 |
| Phase 3 | Next phase, N = 3 | D. Starter tasks, once the task format exists. Then C, N = 3 |
| Phase 4 | Next phase, N = 4 | E. Report page, once the report data format exists |
| Phase 5 | Next phase, N = 5 | F. Break the guard, once it is built |
| Phase 6 | Next phase, N = 6 | G. README and demo |

### Claude Code

**Next phase:**
> Phase [N] is approved. Build Phase [N] only. Write the tests first. When finished, show me each "Done when" check with its real output, then stop.

**Review before moving on:**
> Act as a strict reviewer. Look for wrong token counts, private data leaks, Windows problems and any claim we cannot prove. List problems by how serious they are. Do not fix anything yet.

**Merge Astra's work:**
> Merge the branch `[branch]`. First check that it only touches the folders Astra was given. Then run all tests and list every place where Astra's numbers and yours differ, with who you think is right and why. Do not change either side until I decide.

### Astra
**A. Review the setup:**
> Review Phase 0 as a strict reviewer. Do not change any files, do not run `claude`, and do not push.
> 1. Run `uv sync`, `uv run python -m pytest`, `uv run ruff check .` and `uv run ruff format --check .`.
> 2. Read `docs/log-format.md`. Find any conclusion that its own evidence does not support, and anything missing that you would need to write made-up logs in the section 8 format.
> 3. Find places where `docs/PLAN.md`, `docs/log-format.md`, `docs/SECURITY.md` and `CLAUDE.md` disagree.
> 4. Check `.github/workflows/ci.yml` for mistakes on Windows and Linux.
>
> List only real problems, most serious first, each with the file, line, evidence and a suggested fix. Say what you could not check. Then stop.

**B. Made-up logs:**
> Write the made-up logs for Phase 1. First run `git worktree add ../tollgate-astra -b astra/phase-1-fixtures` and work only in that folder. Only edit `tests/fixtures/`. Use the format in `docs/log-format.md` section 8. Do not look at the reader or detector code on any branch, because your numbers are the independent check on it.
>
> Make one small case for each of these:
> - every "Counts when" and every "Must not count" in the scan rules in `docs/PLAN.md`
> - one reply over 4 lines with the same usage, and one whose lines have a tool result in between
> - 5-minute and 1-hour cache writes, a `<synthetic>` reply, a subagent and a compaction
> - `api-request-blob` and `call-started` copies of a call, a broken line and an unknown line type
> - the same error with different times, paths, line numbers and memory addresses
> - a failed test hidden by a pipe, and a search that found nothing
> - Windows paths, Linux paths and non-English text
> - the fake key `sk-test-TOLLGATE-FAKE` in a command, an output and a file path
>
> Count every number in `expected.json` by hand. If a rule is unclear, leave that case out and list it as a question. Do not guess. Check that every line is valid JSON except the broken one. Commit on your branch, do not merge or push. Then list your cases and questions, and stop.

**C. Review a phase:**
> Phase [N] is built on `main`. Review it as a strict reviewer. Do not change any files and do not push. Read the "Done when" line for Phase [N] in `docs/PLAN.md` and the parts of `docs/SECURITY.md` it must pass, then run the tests. Look for wrong token counts, private data leaks, Windows problems and any claim we cannot prove. Prove each problem with a small failing example in a temporary folder outside the repo. List problems most serious first, with the file, line, proof and a suggested fix. Then stop.

**D. Starter tasks:**
> Write 10 starter tasks in `starter_tasks/`, using the task format in [file]. Work in a new worktree on the branch `astra/phase-3-tasks` and edit nothing else. Each task is a tiny Python project with one bug or missing feature, a clear prompt, and hidden tests that fail before the fix and pass after it. Mix easy and medium. No network, nothing to install except pytest, and it must work on Windows and Linux. Prove each task by running its hidden tests before and after your own fix, and show the output. Never leave the fix where the agent being tested could see it. Commit, do not merge or push, and stop.

**E. Report page:**
> Build the report page. Only edit `src/tollgate_ai/report/html.py`, `src/tollgate_ai/report/template.html` and their tests, in a new worktree on the branch `astra/phase-4-report`. Use the report data format in [file]. One offline file, light and dark, loading nothing from the internet. Show the verdict first, then the range in plain words, one dot per pair, tasks solved, setup, limits and how to repeat it. Leave out code, prompts, paths and repo names. Escape everything: a plugin called `<script>alert(1)</script>` must show as plain text. Try it with made-up data for all four verdicts and an unfinished trial, and show me screenshots. Commit, do not merge or push, and stop.

**F. Break the guard:**
> Try to break the guard in `src/tollgate_ai/guard/`. Do not change it. Work in a temporary folder with a made-up settings file, never the real one. Try bad JSON, missing fields, huge input, a locked or damaged database, a read-only folder, two sessions at once, non-English paths, and uninstalling after the user edited the settings by hand. The guard must never block the agent and never return `allow` or `deny`, and uninstall must restore the settings exactly. Report what broke, with exact steps. Then stop.

**G. README and demo:**
> Write `README.md` and a script for a 60 second demo, in a new worktree on the branch `astra/phase-6-readme`. Use only numbers from our own published runs, and label example output as an example. Say clearly what Tollgate cannot tell you, and cover Windows PCs that block the `tollgate` launcher. Plain and short, no em dashes. Commit, do not merge or push, and stop.
