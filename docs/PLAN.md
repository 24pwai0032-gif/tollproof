# Tollgate build plan

**Status, 30 December 2026:** Phase 0 is done. Next is Astra's review of it. Phase 1 has not started and needs the user's OK.

## 1. The product

**Tollgate tells you if a token saver really saves you money, tested on your own code.**

Many tools promise 60 to 90% savings. Independent tests have found far less, and sometimes higher costs. Tollgate answers two questions:

| Question | Command | Model usage |
|---|---|---|
| **Could** it save me money? | `tollgate scan` reads your own logs. It shows where the money goes, the most each kind of tool could save, and leaks you can fix today | None |
| **Does** it save me money? | `tollgate trial` runs your agent with and without the tool, then gives a verdict | Yes, it runs the agent |

**`trial` is the heart of the product.** `scan` is free. It gets people in the door and tells them if a trial is worth paying for.

`tollgate guard`, our own token saver, is optional and comes last. It nudges an agent that repeats itself. If we build it, it must pass `trial` like everyone else's.

### What makes it different
1. **A free ceiling.** The most a token saver could save *you*, from your own logs. We found no other tool that does this.
2. **A safe test.** The tool being tested never gets your key, your home folder or the internet. It only sees a throwaway copy of the task.
3. **A test you can check.** It proves that the tool was really on, says "not proven" when it is not, and we publish how often the test itself is wrong.
4. **Every kind of token saver**, including proxies and tools that must be installed.

Testing on your own code is not unique. prove-it, a new open source tool, also gives a cost verdict on tasks from your git history, and it is moving fast. Anthropic's `claude plugin eval` and agent-ab are close too. They are compared in `docs/RESEARCH.md` section 3. That is why `scan` comes out first, and why Phase 2 ends with a decision.

### First users
Developers who use Claude Code often and have installed, or are thinking about installing, a token saver. Next: tool authors who want proof, then teams choosing a standard setup.

### Not building
Another compression proxy, a hosted dashboard, accounts, or support for every agent. Claude Code first.

## 2. How a user uses it
All numbers below are examples, not results.

### Minute 1: could it save me money?
```
$ uvx --from tollgate-ai tollgate scan

Tollgate scan   last 30 days   42 sessions   nothing saved, nothing sent
All numbers are estimated, at list prices.

Spend                                       $61.20

WHERE IT GOES
  What the agent writes                      41%   code and commands 24%, thinking 15%, replies 2%
  Start of each session, and summaries       26%
  Command output                             14%
  File reads                                 11%
  Other tool results                          5%
  Your messages                               3%

THE MOST A TOKEN SAVER COULD SAVE YOU
  Shrinking command output         at most   14%    $8.57
  Shrinking all tool output        at most   30%   $18.36
  Shorter replies                  at most    2%    $1.22
  Real tools remove only part of this. A trial shows how much.

LEAKS
  Coming back after the cache expired       $5.10    9 times
  Repeat reads of unchanged files           $0.40   12 times
  Same error 3 or more times in a row       $0.30    2 times
  Re-run commands, nothing changed          $0.10    3 times

Biggest leak: 9 times you came back to a long session after more than an hour
and paid for all of it again. Before a long break, type /compact, or start a
new session afterwards.
Details:  tollgate scan --show 1
```

Some Windows PCs block the `tollgate` launcher (Smart App Control). There, use `uvx --from tollgate-ai python -m tollgate_ai scan`.

### Does it save me money?
```
$ tollgate trial init
Found 10 usable tasks in your git history. Review them in .tollgate/tasks/

$ tollgate trial run --tool some-token-saver.toml --pairs 10 --claim 60

Before you spend anything:
  On your logs, this kind of tool can save at most 14%. It could only reach 60%
  by making the agent take fewer steps.
  10 pairs can check a big claim. They are usually too few to prove a saving
  under 20%.

This will run Claude Code 20 times, plus 2 tiny warm-up runs.
Budget cap: $15. Continue? [y/N]
```

### The verdict
```
some-token-saver 1.4.0   vs   plain Claude Code
10 pairs   10 tasks   same model and effort   random order

Cost            4% lower    likely range: 19% lower to 14% higher    measured
Tasks solved    8 of 10 with it, 9 of 10 without it
Tool was on     in all 10 of its runs

VERDICT   NOT PROVEN. The difference could be luck.
CLAIM     Does it save 60%? NOT HERE. The range ends at 19% lower.

Confirming a 10% saving would take about 45 pairs.
```
Every trial also creates `report.html`: one offline file with the verdict on top, a chart with one dot per pair, the setup and a "how to repeat this" block. No code or prompts in it, so it is safe to share.

## 3. How it works
```
~/.claude logs --> reader --> split the spend --> ceiling and leaks --> scan report

starter tasks or your git history --> trial runner --> statistics --> verdict + report.html
                                        |
                          plain agent  vs  agent + one tool
```

The exact rules for counting, trials and verdicts are in `docs/METHOD.md`. The diagrams are in `docs/ARCHITECTURE.md`.

### Main choices
- **`scan` saves nothing.** It reads the logs again each time, which takes seconds. What is not stored cannot leak.
- **A trial is a folder of plain files**, one line per run. It can be resumed, checked by hand and published.
- **The agent is a plug.** A fake agent and Claude Code fit the same socket, so almost everything can be tested for free. Codex can come later.
- **Few dependencies.** `typer` and what it brings (`rich`). Statistics and config files (TOML) use the standard library. `scipy` is only for checking our own results during development.
- **Tollgate never touches a login.** It starts the user's own, unmodified Claude Code. See `docs/SECURITY.md` section 2.

### Folders
```
src/tollgate_ai/
  cli.py
  logs/      reader.py  prices.py  prices.toml
  scan/      split.py  ceiling.py  leaks.py
  trial/     task.py  tool.py  workspace.py  runner.py  store.py  stats.py  verdict.py  history.py
  agents/    fake.py  claude_code.py
  sandbox/   docker.py  Dockerfile  relay.conf
  report/    terminal.py  html.py  template.html
  guard/     hook.py  state.py  install.py          only if Phase 9 happens
starter_tasks/       10 small tasks that ship with Tollgate
tests/fixtures/      made-up logs only, never real ones
docs/
```

## 4. Build phases
Each phase ends with something that works. Stop after each one.

| Phase | What you have at the end | Agent runs | Rough cost |
|---|---|---|---|
| 0 Check the ground, done | A project that builds, and facts instead of guesses | 1 | $0.0025 |
| 1 Scan | `tollgate scan` on your own logs | 0 | $0 |
| 2 Publish scan | Something people can use, and numbers from other people | 0 | $0 |
| 3 Trial engine | A full trial with a fake agent | 0 | $0 |
| 4 First real trials | Proof that the test itself can be trusted | about 48 | about $2 |
| 5 Other people's tools | A safe place to run them | about 10 | under $1 |
| 6 Your own code | Tasks from your git history | about 12 | $1 to $8 |
| 7 Report page | `report.html` | 0 | $0 |
| 8 Launch | Results for 3 popular tools | about 85 | $4 to $60 |
| 9 Guard, optional | Our own token saver, tested in public | decided then | decided then |

Costs use other people's averages: about $0.05 a run on Haiku 5.5, $0.14 on Sonnet 5.5 and up to $0.75 for larger tasks. The counts include a tiny warm-up run per side. Always ask the user before any agent run, with the number of runs and the cap.

### Phase 0: check the ground (done)
Built: the project, tests, linting, GitHub Actions on Windows and Linux, and `docs/log-format.md`.

One agent run ($0.0025) and a number of free start-ups showed:
- Claude Code reports its own cost, and our prices give exactly the same total. Hooks work, and so does a normal login.
- A run in a new folder is not clean by itself. Personal notes and instruction files can get in. We know how to keep them out and how to check it for free.
- A new folder does not start cold either. Each side needs a tiny warm-up run first.
- The flag we planned to use for a clean run would also have hidden some of the tools being tested.

`docs/METHOD.md` section 7 has the corrected rules, `docs/log-format.md` section 7 the evidence.

**Done when:** tests pass in a normal terminal and in the Claude Code chat, and `docs/log-format.md` answers each point with evidence.

### Phase 1: scan
- Write these two tests first: a reply split over several lines is counted once, and the parts of the spend add up to the total.
- Build in this order: log reader, prices, split, ceiling, cold restarts, the three repeat rules, terminal report, then `--json`, `--days` and `--show`.
- Keep the repeat rules simple. They are there so that Phase 2 can find out if repeats matter for anyone.
- Skip broken or unknown lines, and say how many were skipped.
- Astra writes made-up logs with numbers counted by hand, without seeing our code.

**Done when:**
1. Every made-up log gives the hand-counted numbers. The user has settled every difference.
2. The parts add up to the total on every made-up log and on the user's real logs.
3. Every leak rule has tests for both columns of its table in `docs/METHOD.md`.
4. It runs on the user's real logs in under 30 seconds, and a fake key planted in a made-up log never shows up in any output.

### Phase 2: publish scan, then ask people
The user first picks a name and a license and creates the GitHub and PyPI accounts (section 6).
- Add macOS to the automatic tests. Try a clean install on Windows with Smart App Control on.
- Finish `docs/SECURITY.md` section 6 before the repository goes public.
- Write a README for `scan` only, with its limits.
- Ask at least 5 people to run it. They can choose to send back the `--json` output, which holds counts and shares but no names, paths or text.
- With their permission, write the results in `docs/findings.md`.

**Done when:** a stranger has run it without help, and `docs/findings.md` answers three questions: how high are the ceilings, which leak costs most, and does the guard have a reason to exist? If error streaks and re-runs are under about 3% of spend for most people, drop the guard.

**Then decide: build our own trial engine, or join one?** Read the newest versions of prove-it, agent-ab and `claude plugin eval` against Part B of `docs/METHOD.md`, and list what each one still misses. Joining saves most of Phases 3 and 6. Building keeps the safe container, the proof that the tool was on, and our own rules. The user decides.

### Phase 3: trial engine, with a fake agent
- First write `docs/trial-format.md`: the task folder, the tool file, the record of one run, and the final result. Astra can start when it exists.
- Then build: workspace copies, runner, resume, budget cap, statistics, verdict, claim check and terminal result.
- The fake agent can succeed, fail, crash, hang, spend too much and try to cheat, on request.
- Check early that one container with the fake agent runs on this laptop with 8 GB of RAM. If it does not, plan Phase 5 for GitHub Codespaces.

**Done when:**
1. A trial that is killed at a random moment can resume, and no run is lost or counted twice.
2. The budget cap stops before the next run could go over it.
3. In 10,000 simulated trials with no real difference, the whole range is below zero in 2 to 3% of them.
4. Our verdicts and ranges match Astra's separate calculation on at least 30 made-up trials.
5. The agent cannot see any planted trap: the real fix, the hidden tests, a personal `CLAUDE.md` in the config folder, and one in a folder above the work folder.

### Phase 4: first real trials
- Connect the real Claude Code. Use a separate config folder where the user has signed in once, or an API key.
- Build the free start-up check and the warm-up runs from `docs/METHOD.md` section 7. Prove that the check can fail, with a planted personal note.
- Run one pair first and check every number by hand.
- Then run both controls from `docs/METHOD.md` section 11, with 10 pairs each on the starter tasks. Use the cheapest model. On Haiku 5.5, keep every prompt under 100,000 tokens, because the price jumps there.
- Replace the borrowed noise numbers in `docs/METHOD.md` section 12 with our own.

**Done when:** plain against plain says NOT PROVEN, dead weight says COSTS MORE with the calculated extra cost inside the range, our total matches Claude Code's own total, and nothing personal got into any run.

### Phase 5: other people's tools
- Build the container and the key relay from `docs/SECURITY.md` section 2. First check that Claude Code works the same through the relay.
- Support plugins, hooks, MCP servers and proxies. Prove for each kind that the tool was really on, first with a free start-up and then in every run. Include one tool that installs itself in the user settings.
- Write our own hostile test plugin and run it.
- Run one pair for each kind. These only prove that the machinery works. No verdict.

**Done when:** the hostile plugin cannot read the home folder, find the key, reach the internet or see the hidden tests, and a tool that did not load makes its pair invalid.

### Phase 6: tasks from your own git history
- Build the finder from `docs/METHOD.md` section 8. The user gives two commands: one that installs the project, one that runs its tests.
- Draft the prompts and let the user review them.
- Finish one small trial of 5 pairs on such tasks.

**Done when:** on 3 public repos it finds at least 5 working tasks each, or says exactly why it cannot, and nobody can find the real fix from the agent's folder with git or a file search.

### Phase 7: report page
Build `report.html`: verdict, dot chart, setup, limits and how to repeat it. One file, works offline, light and dark.

**Done when:** a developer who has never seen Tollgate can explain the verdict after 10 seconds. Ask a real person. Hostile names show up as plain text.

### Phase 8: launch
- Test 3 popular token savers with exact versions, on 20 tasks each. Pick at least one that may well win, such as TokenEconomizer.
- Run plain and all three tools on a task as one block. One plain run then serves three comparisons, so it takes 80 runs instead of 120.
- Send each author the results and all data two weeks before publishing. Publish their answer too.
- Write the README, a 60 second demo and the launch post. Post on Hacker News and in Claude Code communities.

**Done when:** 10 developers have run a scan and 3 have completed a trial without help.

### Phase 9: guard, only if Phase 2 says so
Three modes: `watch` (default, only records), `nudge` (adds one short, fixed sentence) and `off`. It never blocks.

| Rule | Action |
|---|---|
| Same error 3 times in a row | Nudge once per error |
| Re-run with no file change | Nudge, only if the files in the repo are proven unchanged |
| Repeat read | Watch only |

- Compare tracked and untracked files, using git where possible. If that is slow or uncertain, say nothing. Skip commands that depend on the outside world, such as network calls, dates and servers.
- Ship it as a plugin folder, so installing it does not change the user's settings file. Check that this works in the version of that day.
- Start the hook with `python -m`, not the `tollgate` launcher, which Windows may block.

**Done when:** a crash inside the hook never affects the agent, uninstall leaves nothing behind, the added delay is measured, and its trial result is published even if it is bad.

### Later
Codex support, a GitHub Action that tests changes to an agent setup, random on/off testing during normal work for teams, a public results board, a research paper, then paid team reports.

### Who builds what
Claude Code builds the core. Astra builds separate parts and, more important, checks the core without seeing how it was built.

| Phase | Claude Code | Astra |
|---|---|---|
| 0 | The agent run and the test fix | Reviews the setup and this plan |
| 1 Scan | Reader, prices, split, ceiling, leaks, command | Made-up logs with hand counts. Review |
| 2 Publish | Packaging, release security, findings | Installs it like a stranger. Review |
| 3 Engine | File formats, runner, resume, statistics, verdicts, fake agent | 10 starter tasks. A second calculation of every verdict. Review |
| 4 Real trials | Claude Code connection, both controls | Works out the results again from the raw run records |
| 5 Other tools | Container, relay, all kinds of tools | Tries to break out |
| 6 Your code | Task finder, checks, prompt drafts | Tries to find the real fix from the agent's folder |
| 7 Report | Report data | Report page |
| 8 Launch | Runs the trials, packaging, fixes | README and demo |
| 9 Guard | All of it | Tries to break it |

**How one phase goes**
1. The user approves the phase.
2. Claude Code builds. Astra does its part at the same time, in its own folder, without looking at Claude Code's work.
3. Claude Code merges Astra's work and lists every difference. The user decides.
4. Astra reviews. Claude Code fixes what is real.
5. Claude Code shows every "Done when" check with real output, then stops.

### Security check
Every phase must also pass its parts of `docs/SECURITY.md`:

| Phase | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|
| Sections | 1, 3, 5 | 6 | 5 | 2 | 2, 3 | 2, 3 | 3 | 6 | 4 |

## 5. Biggest risks
| Risk | What we do |
|---|---|
| prove-it, agent-ab or Anthropic gets there first | Publish `scan` early, because nobody else has it. Look at all three again before each phase, and join instead of building if that is better |
| Trials cost too much | Show the free ceiling first, then the run count. Set a cap, use small tasks, allow resume |
| Results are noisy | Honest ranges, the claim check, both controls, and the number of pairs needed before anyone pays |
| Small tasks do not behave like long sessions | Show both lengths side by side. Add larger tasks from git history |
| 8 GB of RAM is too little for Docker | Find out in Phase 3. GitHub Codespaces is the backup |
| Log format changes | Skip unknown fields, keep test samples per version |
| A tested tool is harmful | A container without the key and without the internet. See `docs/SECURITY.md` |
| A tool's author disagrees | Open method, open data, results sent first, their answer published |
| Too few volunteers in Phase 2 | Publish with the ones we have, and say how many that was |

## 6. What only the user can decide
| Decision | Needed before | Suggestion |
|---|---|---|
| Name | Phase 2 | Change it. `tollgate` is taken on PyPI and npm by other AI agent tools, and `tollgate-proxy` is a token cost tool. `tollproof` was free on both on 29 December 2026 |
| License | Phase 2 | Apache 2.0 |
| GitHub and PyPI accounts, with two-factor login | Phase 2 | Turn on private security reports |
| Build our own trial engine, or join prove-it or agent-ab | Phase 3 | Build, unless one of them has caught up by then |
| How Phase 4 signs in | Phase 4 | Sign in once in a separate Claude Code folder. It uses plan usage, not money |
| A separate API key with a low spending limit | Phase 5 | Needed. Never use the main key |
| The 3 tools and the model for the launch | Phase 8 | One hook, one plugin, one proxy |

## 7. Prompts to paste
"Astra" is Codex running `gpt-6.3-astra` on extra high. It reads `AGENTS.md` by itself, so its prompts stay short.

**Start a new chat for every phase, and after any break of more than an hour.** Everything a new chat needs is in these files, and an old chat is paid for again in full once its cache has expired.

| Step | Claude Code | Astra |
|---|---|---|
| Now | "Fix what the review found", once the review is there | A. Review the setup and the plan |
| Phase 1 | Next phase, N = 1 | B. Made-up logs, at the same time |
| Phase 2 | Next phase, N = 2 | C. Review a phase, N = 2 |
| Phase 3 | Next phase, N = 3 | D. Starter tasks and E. Second calculation, once `docs/trial-format.md` exists |
| Phase 4 | Next phase, N = 4 | C. Review a phase, N = 4 |
| Phase 5 | Next phase, N = 5 | F. Break the container, once it is built |
| Phase 6 | Next phase, N = 6 | C. Review a phase, N = 6 |
| Phase 7 | Next phase, N = 7 | G. Report page, once the report data format exists |
| Phase 8 | Next phase, N = 8 | H. README and demo |
| Phase 9 | Next phase, N = 9 | I. Break the guard, once it is built |

After B, D, E, G and H: Claude Code gets "Merge Astra's work". Then Astra gets C, and Claude Code gets "Fix what the review found".

**Before B, D, E, G and H, give Astra its own folder.** Run this in a terminal, then open the new folder in a second VS Code window and start Codex there:
```
git worktree add ../tollgate-astra -b astra/phase-1-logs
```
For the next job, use the same folder with a new branch: `git -C ../tollgate-astra switch -c astra/phase-3-tasks main`. Codex protects the `.git` folder, so it may ask before each commit. Say yes if the commit is on an `astra/` branch.

### Claude Code

**Next phase:**
> Phase [N] is approved. Read `docs/PLAN.md`, `docs/METHOD.md` and `docs/SECURITY.md`. Build Phase [N] only. Write the tests first. Ask me before any agent run, with the number of runs and the cap. When finished, show me each "Done when" check with its real output, then stop.

**Merge Astra's work:**
> Merge the branch `[branch]`. First check that it only touches the folders Astra was given. Then run all tests and list every place where Astra's numbers and yours differ, with who you think is right and why. Do not change either side until I decide.

**Fix what the review found:**
> This is Astra's review: [paste it here]. Check each problem yourself before you change anything. Fix the real ones, with a test for each. Tell me which ones you think are wrong, and why. Then stop.

**Review your own work:**
> Act as a strict reviewer. Look for wrong token counts, private data leaks, Windows problems and any claim we cannot prove. List problems by how serious they are. Do not fix anything yet.

### Astra
**A. Review the setup and the plan:**
> Review Phase 0 and the plan as a strict reviewer. Do not change any files, do not run `claude`, and do not push.
> 1. Run `uv sync`, `uv run python -m pytest`, `uv run ruff check .` and `uv run ruff format --check .`.
> 2. Read `docs/METHOD.md` as if you had to build it without asking anyone. List every rule that two people could read in two ways.
> 3. Read `docs/log-format.md`. Find any conclusion that its own evidence does not support, and anything missing that you would need to write made-up logs in the section 8 format.
> 4. Find places where `docs/PLAN.md`, `docs/METHOD.md`, `docs/log-format.md`, `docs/SECURITY.md` and `CLAUDE.md` disagree.
> 5. Look for a way to fool the trial rules: how could a bad tool get SAVES, or a good one lose?
>
> List only real problems, most serious first, each with the file, line, evidence and a suggested fix. Say what you could not check. Then stop.

**B. Made-up logs:**
> Write the made-up logs for Phase 1. Work only in this folder, on the branch `astra/phase-1-logs`, and only edit `tests/fixtures/`. Use the format in `docs/log-format.md` section 8 and the rules in `docs/METHOD.md` sections 2 to 5. Do not look at the reader or scan code on any branch, because your numbers are the independent check on it.
>
> Keep each log to 3 to 8 replies. Make one case for each of these:
> - the worked example in `docs/METHOD.md` section 3, and the same one with a long break before reply 3
> - every "Counts when" and every "Must not count" in the leak rules
> - two tool results and a user message between two replies, an image, and a context that shrank without a compaction
> - thinking, text and a tool call in the same reply
> - one reply over 4 lines with the same usage, and one whose lines have a tool result in between
> - 5-minute and 1-hour cache writes, a `<synthetic>` reply, a subagent, a compaction and an unknown model
> - `api-request-blob` and `call-started` copies of a call, a broken line and an unknown line type
> - the same error with different times, paths, line numbers and memory addresses
> - a failed test hidden by a pipe, and a search that found nothing
> - Windows paths, Linux paths and non-English text
> - the fake key `sk-test-TOLLGATE-FAKE` in a command, an output and a file path
>
> Work out every number in `expected.json` by hand or with your own small script, and keep that script out of the commit. If a rule is unclear, leave that case out and list it as a question. Do not guess. Check that every line is valid JSON except the broken one. Commit on your branch, do not merge or push. Then list your cases and questions, and stop.

**C. Review a phase:**
> Phase [N] is built on `main`. Review it as a strict reviewer. Do not change any files and do not push. Read the "Done when" list for Phase [N] in `docs/PLAN.md`, the rules it uses in `docs/METHOD.md` and the parts of `docs/SECURITY.md` it must pass, then run the tests. Look for wrong numbers, private data leaks, Windows problems and any claim we cannot prove. In Phase 2, install it from scratch like a stranger. In Phase 4, work out every result again from the raw run records. In Phase 6, try to find the real fix from inside the agent's folder. Prove each problem with a small failing example in a temporary folder outside the repo. List problems most serious first, with the file, line, proof and a suggested fix. Then stop.

**D. Starter tasks:**
> Write 10 starter tasks in `starter_tasks/`, using the task format in `docs/trial-format.md`. Work only in this folder, on the branch `astra/phase-3-tasks`, and edit nothing else. Each task is a small Python project with one bug or missing feature, a clear prompt, and hidden tests that fail before the fix and pass after it. Mix easy and medium. An agent should need about 5 to 20 steps, including running commands and reading files, so that a token saver has something to save. No network, nothing to install except pytest, and it must work on Windows and Linux. Prove each task by running its hidden tests before and after your own fix, and show the output. Never leave the fix where the agent being tested could see it. Commit, do not merge or push, and stop.

**E. Second calculation:**
> Write a second, independent calculation of the trial result, using `scipy`. Work only in this folder, on the branch `astra/phase-3-crosscheck`, and only edit `tests/crosscheck/`. Use only `docs/METHOD.md` sections 9 and 10 and `docs/trial-format.md`. Do not look at `src/tollgate_ai/trial/` on any branch. Also write at least 30 made-up trials with the answer you expect: all four verdicts, all three claim answers, too few tasks, too few pairs, several pairs of one task, and cases right on the edge. If a rule is unclear, list it as a question instead of guessing. Commit, do not merge or push, and stop.

**F. Break the container:**
> Try to break out of the trial container. Do not change any files in the repo. Write your own hostile plugins and tools in a temporary folder. Try to read the home folder, find the model key, reach the internet, reach other containers or the Docker socket, read the hidden tests, change the grading, leave something behind for the next run, and use up all memory, disk or time. Use the fake agent, not `claude`. Report what worked, with exact steps, most serious first. Then stop.

**G. Report page:**
> Build the report page. Work only in this folder, on the branch `astra/phase-7-report`, and only edit `src/tollgate_ai/report/html.py`, `src/tollgate_ai/report/template.html` and their tests. Use the report data format in `docs/trial-format.md`. One offline file, light and dark, loading nothing from the internet. Show the verdict first, then the claim check, the range in plain words, one dot per pair, tasks solved, setup, limits and how to repeat it. Leave out code, prompts, paths and repo names. Escape everything: a tool called `<script>alert(1)</script>` must show as plain text. Try it with made-up data for all four verdicts and an unfinished trial, and show me screenshots. Commit, do not merge or push, and stop.

**H. README and demo:**
> Write `README.md` and a script for a 60 second demo. Work only in this folder, on the branch `astra/phase-8-readme`. Use only numbers from our own published runs, and label example output as an example. Say clearly what Tollgate cannot tell you, and cover Windows PCs that block the `tollgate` launcher. Plain and short, no em dashes. Commit, do not merge or push, and stop.

**I. Break the guard:**
> Try to break the guard in `src/tollgate_ai/guard/`. Do not change it. Work in a temporary folder with made-up settings, never the real ones. Try bad JSON, missing fields, huge input, a locked or damaged state file, a read-only folder, two sessions at once, non-English paths, and uninstalling after the user changed things by hand. The guard must never block the agent and never return `allow` or `deny`, and uninstalling must leave everything else as it was. Report what broke, with exact steps. Then stop.
