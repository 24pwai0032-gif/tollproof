# Tollproof build plan

**Status, 31 December 2026:** Phases 0 to 2 are done, and `tollproof scan` is ready to publish. We publish when the product is complete, in Phase 8. Until then the code stays in a private repository on GitHub, so nobody else has tried it yet. Phase 3, the trial engine, is built, and a whole trial works with a made-up agent. Astra's 10 starter tasks and its second calculation of every result are merged. It is not done yet: it needs Astra's review.

## 1. The product

**Tollproof tells you if a token saver really saves you money, tested on your own code.**

Many tools promise 60 to 90% savings. Independent tests have found far less, and sometimes higher costs. Tollproof answers two questions:

| Question | Command | Model usage |
|---|---|---|
| **Could** it save me money? | `tollproof scan` reads your own logs. It shows where the money goes, the most each kind of tool could save, and leaks you can fix today | None |
| **Does** it save me money? | `tollproof trial` runs your agent with and without the tool, then gives a verdict | Yes, it runs the agent |

**`trial` is the heart of the product.** `scan` is free. It gets people in the door and tells them if a trial is worth paying for.

`tollproof guard`, our own token saver, is optional and comes last. It nudges an agent that repeats itself. If we build it, it must pass `trial` like everyone else's.

### What makes it different
1. **A free ceiling.** The most a token saver could save *you*, from your own logs. We found no other tool that does this.
2. **A safe test.** In protected mode, which is the default, the tool being tested never gets your key, your home folder or the internet. It only sees a throwaway copy of the task.
3. **A test you can check.** It proves that the tool was really on, and says "not proven" when it is not. We publish control runs with the real agent: one where nothing changed, and one with a tool that must lose.
4. **Every kind of token saver**, including proxies and tools that must be installed.

Testing on your own code is not unique. prove-it, a new open source tool, also gives a cost verdict on tasks from your git history, and it is moving fast. Anthropic's `claude plugin eval` and agent-ab are close too. They are compared in `docs/RESEARCH.md` sections 3 and 10. Look at all three again before each phase.

### First users
Developers who use Claude Code often and have installed, or are thinking about installing, a token saver. Next: tool authors who want proof, then teams choosing a standard setup.

### Not building
Another compression proxy, a hosted dashboard, accounts, or support for every agent. Claude Code first.

## 2. How a user uses it
All numbers below are examples, not results.

### Minute 1: could it save me money?
```
$ uvx tollproof scan

Tollproof scan   last 30 days   42 sessions   nothing saved or sent
All numbers are estimated, at list prices. Some model calls never reach the
logs, so the real total is probably higher.

Spend since 2026-11-30                      $61.20

WHERE IT GOES
  What the agent writes                        41%
    Code and commands                          24%
    Thinking                                   15%
    Replies                                     2%
  Start of each session, and summaries         26%
  Command output                               14%
  File reads                                   11%
  Other tool results                            5%
  Notes that Claude Code adds                   2%
  Messages to the agent                         1%

THE MOST A TOKEN SAVER COULD SAVE YOU, if the agent takes the same steps
  Shrinking command output         at most     14%       $8.57
  Shrinking all tool output        at most     30%      $18.36
  Shorter replies                  at most      2%       $1.22
  Lower effort, less thinking      at most     15%       $9.18
  Real tools remove only part of this. A trial shows how much.

LEAKS
  1  Coming back after the cache expired     $5.10     9 times
  2  Same file read again, same result       $0.40    12 times
  3  Same error 3 or more times in a row     $0.30     2 times
  4  Same command again, same result         $0.10     3 times

Leaks can overlap, so do not add them up.

Biggest leak: 9 times a session went on after the cache had expired, and paid
for its old context again. Before a long break, type /compact, or start a new
session afterwards.

Add --show 1 to the command for the times and costs of the first leak.
```

Some Windows PCs block the `tollproof` launcher (Smart App Control). There, use `uvx --from tollproof python -m tollproof scan`.

### Does it save me money?
```
$ tollproof trial init
Found 10 usable tasks in your git history. Review them in .tollproof/tasks/

$ tollproof trial run --tool some-token-saver.toml --pairs 10 --claim 60

Before you spend anything:
  On your logs, this kind of tool can save at most 14%, if the agent takes the
  same steps. It could only reach 60% by making the agent take fewer steps.
  10 pairs can check a big claim. They are usually too few to prove a saving
  under 30%.

This will run Claude Code 20 times, plus tiny warm-up runs. A run that fails
for technical reasons is repeated at most twice.
Limit per run: $0.50. Budget cap: $11.00. The last reply can go a bit over it.
Continue? [y/N]
```

### The verdict
```
some-token-saver 1.4.0   vs   plain Claude Code
10 pairs   10 tasks   claude-haiku-5-5, medium effort   protected

Total cost      4% lower    likely range: 19% lower to 14% higher    measured
Typical task    4% lower    5 of 10 tasks got cheaper
Tasks solved    8 of 10 with it, 9 of 10 without it
                1 task went worse. Luck alone does that 100% of the time
Tool was on     in 10 of 10 runs, used in 10

                                     with it    without it
Cost per solved task                  $0.115        $0.107
Turns per run                            7.0           7.0
Tokens per run: new input                  0             0
  from the cache                   1,840,000     1,920,000
  written to the cache               368,000       384,000
  output                              55,200        57,600

VERDICT   NOT PROVEN. The difference could be luck.
CLAIM     Does it save 60%? NOT HERE. The range ends at 19% lower.

- Confirming a 10% saving would take about 45 pairs like these.
- Solving as many tasks in a small trial does not prove equal quality.
- These numbers were not compared with those of the provider.

Spent in total: $1.88, with warm-ups and repeats.
```
Every trial also creates `report.html`: one offline file with the verdict on top, a chart with one dot per pair, the setup and a "how to repeat this" block. No code or prompts in it, so it is safe to share.

## 3. How it works
```
~/.claude logs --> reader --> split the spend --> ceiling and leaks --> scan report

starter tasks or your git history --> trial runner --> statistics --> verdict + report.html
                                        |
                          plain agent  vs  agent + one tool
```

The exact rules for counting, trials and verdicts are in `docs/METHOD.md`, with worked examples in `docs/examples.toml`. The diagrams are in `docs/ARCHITECTURE.md`.

### Main choices
- **`scan` saves nothing.** It reads the logs again each time, which takes seconds. What is not stored cannot leak.
- **A trial is a folder of plain files.** Each run gets one line before it starts and one when it ends, so a crash cannot hide a run that cost money. It can be resumed and checked by hand. What we publish is a separate export without anything private.
- **The agent is a plug.** A fake agent and Claude Code fit the same socket, so almost everything can be tested for free. Codex can come later.
- **Few dependencies.** `typer` and what it brings (`rich`). Statistics and config files (TOML) use the standard library. `scipy` is only for checking our own results during development.
- **Tollproof never touches a login.** It starts the user's own, unmodified Claude Code. See `docs/SECURITY.md` section 2.

### Folders
```
src/tollproof/
  cli.py     names.py
  logs/      reader.py  prices.py  prices.toml
  scan/      split.py  ceiling.py  leaks.py
  trial/     commands.py                            the question, and what the user sees
             task.py  tool.py  records.py  store.py       the files, see docs/trial-format.md
             runner.py  workspace.py  process.py  keeper.py       one run after the other
             grading.py  run_tests.py               is the task solved?
             stats.py  verdict.py
             history.py                             Phase 6
  agents/    fake.py  fake_process.py
             claude_code.py                         Phase 4
  sandbox/   docker.py  Dockerfile  relay.conf      Phase 5
  report/    text.py  terminal.py  trial.py
             html.py  template.html                 Phase 7
  guard/     hook.py  state.py  install.py          only if Phase 9 happens
starter_tasks/       10 small tasks that ship with Tollproof
tests/fixtures/      made-up logs only, never real ones
tests/crosscheck/    Astra's second calculation, and its made-up trials
docs/                the rules, worked examples, and one made-up log line of every shape
```

## 4. Build phases
Each phase ends with something that works. Stop after each one.

| Phase | What you have at the end | Agent runs | Rough cost |
|---|---|---|---|
| 0 Check the ground, done | A project that builds, and facts instead of guesses | 1 | $0.0025 |
| 1 Scan | `tollproof scan` on your own logs | 0 | $0 |
| 2 Ready to publish | `scan` as a package that a stranger can install, and a prepared release | 0 | $0 |
| 3 Trial engine | A full trial with a fake agent | 0 | $0 |
| 4 First real trials | Proof that the test itself can be trusted | about 48, or 70 if one control must be repeated | $2 to $4 |
| 5 Other people's tools | A safe place to run them | about 18 | about $1 |
| 6 Your own code | Tasks from your git history | about 12 | $1 to $8 |
| 7 Report page | `report.html` | 0 | $0 |
| 8 Launch | The first release, results for 3 popular tools, and numbers from other people | about 85 | $4 to $60 |
| 9 Guard, optional | Our own token saver, tested in public | decided then | decided then |

Costs use other people's averages: about $0.05 a run on Haiku 5.5, $0.14 on Sonnet 5.5 and up to $0.75 for larger tasks. The counts include one tiny warm-up run per side. Long breaks and technical failures can add a few more. Always ask the user before any agent run, with the number of runs and the cap.

### Phase 0: check the ground (done)
Built: the project, tests, linting, GitHub Actions on Windows and Linux, and `docs/log-format.md`.

One agent run ($0.0025) and a number of free start-ups showed:
- Claude Code reports its own cost, and our prices give exactly the same total. Hooks work, and so does a normal login.
- A run in a new folder is not clean by itself. Personal notes and instruction files can get in. We know how to keep them out with an empty config folder, and how to check it for free. A config folder with a login in it is not tested yet. Phase 4 does that.
- A new folder does not start cold either. So each side gets a tiny warm-up run first, and Phase 4 checks if that is enough.
- The flag we planned to use for a clean run would also have hidden some of the tools being tested.

`docs/METHOD.md` section 7 has the corrected rules, `docs/log-format.md` section 7 the evidence.

**Done when:** tests pass in a normal terminal and in the Claude Code chat, and `docs/log-format.md` answers each point with evidence.

### Phase 1: scan
- Write these two tests first: a reply split over several lines is counted once, and the parts of the spend add up to the total.
- Build in this order: log reader, prices, split, ceiling, cold restarts, the three repeat rules, terminal report, then `--json`, `--days` and `--show`. `--show` lists the 20 most expensive events of one leak with times, sizes, tool names and costs, and with `--json` all of them. No option prints commands, paths or text.
- Keep the repeat rules simple. They are there so that Phase 8 can find out if repeats matter for anyone.
- Skip broken or unknown lines, and say how many were skipped.
- Astra writes made-up logs with numbers counted by hand, without seeing our code.

**Done when:**
1. Every made-up log gives the hand-counted numbers. The user has settled every difference.
2. Every example for Part A in `docs/examples.toml` is checked against the real code, and the stand-ins for it in `tests/reference.py` are gone.
3. The parts add up to the total on every made-up log and on the user's real logs.
4. Every leak rule has tests for both columns of its table in `docs/METHOD.md`.
5. It runs on the user's real logs in under 30 seconds, with the network switched off, and leaves no new or changed file behind.
6. A fake key planted in a made-up log never shows up in any output, with any option.

### Phase 2: get `scan` ready to publish (done)
**Built:** the name and the license, automatic tests that also cover macOS, a README for `scan` with its limits, and everything in `docs/SECURITY.md` section 6 that does not need an account. `tests/try_install.py` installs the package like a stranger does. With Smart App Control on, Windows blocks the `tollproof` launcher. `python -m tollproof` works with a Python from python.org. With one that uv downloaded it depends on the version: 3.14.7 worked, 3.11.16 was blocked. The README says what to do then. On 30 December 2026, gitleaks 8.30.1 found no secrets in the full git history, merges included. It only knows common kinds of keys. CI looks again on every push and every week. `main` is in the private repository `tollproof` on GitHub.

**Done when:** all tests pass on Windows, macOS and Linux, and a freshly built package installs and works there like it would for a stranger.

**Moved to Phase 8:** the first release, and asking other people for their numbers. On 30 December 2026 the user decided to publish when the product is complete. Nothing before Phase 9 needs those numbers.

**Decided: we build our own trial engine.** We compared the newest versions of prove-it, agent-ab and `claude plugin eval` with Part B of `docs/METHOD.md`. The list of what each one misses is in `docs/RESEARCH.md` section 10. We learn from agent-ab where it is ahead.

### Phase 3: trial engine, with a fake agent (built, waits for Astra's review)
- First write `docs/trial-format.md`: the task folder, the tool file, the record of one run, the final result, and the export that is safe to share. Name every field. `docs/SECURITY.md` section 1 says what a record may hold. Astra can start when it exists.
- Then build: workspace copies, runner, resume, budget cap, statistics, verdict, claim check and terminal result. The runner takes one or more tools, so that Phase 8 can test three at once.
- The fake agent can succeed, fail, crash, hang, spend too much, report no cost, load the tool only sometimes and try to cheat, on request.
- Read the parts of agent-ab named in `docs/RESEARCH.md` section 10 before writing the runner, the grading and the process handling.
- Check early that one container with the fake agent runs on this laptop with 8 GB of RAM. **It does.** On 31 December 2026 a whole made-up trial of 22 runs took 8 seconds and 57 MB of memory in one container. But Docker itself took about 3 GB. With VS Code, Chrome and a few other programs open, that left almost nothing. So close them before a real trial.

**Tested so far** on 31 December 2026: all tests on Windows with Python 3.11, 3.12 and 3.14, and on Linux in a container. After every push, GitHub runs them on Windows, Linux and a Mac.

**Astra's two parts are merged** since 31 December 2026. The 10 starter tasks are in the package, and `trial run` takes them if the user has no tasks of their own. A test compares every field of our results with Astra's second calculation, on its 57 made-up trials and on random ones. Numbers may be 0.000001 apart. At first 3 of the 57 trials differed, and our code was wrong each time. The mistakes were in the number of pairs for a next trial and in rounding. None of them could change a verdict that was not exactly on an edge.

**Done when:**
1. A trial that is killed at a random moment can resume, also between the end of a run and saving it. No run is lost, hidden or counted twice, and a lost run is charged at its limit.
2. No run starts that does not fit under the budget cap, with warm-ups, repeats and lost runs counted.
3. In 10,000 simulated trials with 10 tasks and no real difference, SAVES comes out in at most 3.5% of them. The tables in `docs/METHOD.md` section 12 come out again with the real code.
4. Our verdicts and ranges match Astra's separate calculation on at least 30 made-up trials, and every example for Part B in `docs/examples.toml`.
5. The agent cannot see any planted trap: the real fix, the hidden tests, a personal `CLAUDE.md` in the config folder, and one in a folder above the work folder.
6. None of these passes as solved: a changed hidden test, a planted `conftest.py`, a changed test command, a replaced package, and tests that never ran.

### Phase 4: first real trials
- Connect the real Claude Code. Use a separate config folder where the user has signed in once, or an API key. Stop before paying if the installed version lacks a flag we need, as the terminal version on this laptop does.
- Decide which Python with pytest the agent gets. It does not see the one that runs Tollproof, because the solutions of the starter tasks can be next to it.
- Show the ceiling for this kind of tool before the question, as in section 2.
- Build the free start-up check from `docs/METHOD.md` section 7. Prove that the check can fail, with a planted personal note, for every way of signing in that we support.
- Run one pair first and check every number by hand. Its cost sets the spending limit per run.
- Then run both controls from `docs/METHOD.md` section 11, with 10 pairs each on the starter tasks. Use the cheapest model. On Haiku 5.5, keep every prompt under 100,000 tokens, because the price jumps there. If the dead weight does not fit under that, use Sonnet.
- Replace the borrowed noise numbers for small tasks in `docs/METHOD.md` section 12 with our own.

**Done when:**
1. The start-up check found the planted note for every way of signing in, and nothing personal got into any run.
2. After the warm-up runs, both sides got about the same share of the first prompt from the cache, at most 10 percentage points apart.
3. Our total is within 1% of Claude Code's own total.
4. Plain against plain says NOT PROVEN, and dead weight says COSTS MORE with the calculated extra cost inside the range. A control can be wrong by luck, about 4 times in 100. Then `docs/METHOD.md` section 11 allows one new run, of a size fixed in advance, and both are published.

### Phase 5: other people's tools
- Find out if this laptop has enough memory for Claude Code in a container. If not, use GitHub Codespaces.
- Build the container and the key relay from `docs/SECURITY.md` section 2. First check that Claude Code works the same through the relay. If it does not, stop and tell the user. There is no second way with the key inside.
- Support plugins, hooks, MCP servers and proxies. Prove for each kind that the tool was really on, with the table in `docs/METHOD.md` section 6. Include one tool that installs itself in the user settings, and one that changes the effort on purpose.
- Write our own hostile test plugin, and a proxy that reports too few tokens, and run them.
- Compare our tokens with the provider's usage page, for the key of each side.
- Run one pair for each kind. These only prove that the machinery works. One pair never gives a verdict.

**Done when:**
1. The hostile plugin cannot read the home folder, find the key, reach the internet or see the hidden tests. While it is installed, it finds no task file either.
2. The report on the lying proxy says that its numbers do not match the provider's. The report on a tool that did not load says that it was never on. Both still show their pairs.

### Phase 6: tasks from your own git history
- Build the finder from `docs/METHOD.md` section 8. The user gives two commands: one that installs the project, one that runs its tests.
- Draft the prompts and let the user review them.
- Run 5 pairs of plain against plain on such tasks. That is too few for a verdict, and the report must say so. It gives us our own noise numbers for larger tasks.

**Done when:** on 3 public repos it finds at least 5 working tasks each by the fixed rules, or says exactly why it cannot, and lists every commit it skipped. Nobody can find the real fix from the agent's folder with git or a file search.

### Phase 7: report page
Build `report.html`: verdict, dot chart, setup, limits and how to repeat it. One file, works offline, light and dark.

**Done when:** a developer who has never seen Tollproof can explain the verdict after 10 seconds. Ask a real person. Hostile names show up as plain text.

### Phase 8: launch
**First test 3 popular tools:**
- Test 3 popular token savers with exact versions, on 20 tasks each. Pick at least one that may well win, such as TokenEconomizer.
- Run plain and all three tools on a task as one block, in random order. One plain run then serves three comparisons, so it takes 80 runs instead of 120. `docs/METHOD.md` section 7 has the stricter rule that this needs. On small tasks it finds a real saving of 30% about 9 times out of 10, but one of 20% only half the time.
- Use protected mode only, and compare every key with the provider's usage page.
- Send each author the results and all data two weeks before publishing. Publish their answer too.
- Write the README, a 60 second demo and the launch post.

**To publish, the user does this once:**
1. Turn on two-factor login on GitHub and PyPI.
2. Replace the short description of the repository on GitHub. It still tells about an older idea.
3. Make the repository public. That cannot really be undone. The email address in the commits becomes public with it. It already is in other repositories of the author, so we keep it. **Right after that, turn on private vulnerability reporting** in the settings. GitHub does not offer it for a private repository. Check it with `gh api repos/24pwai0032-gif/tollproof/private-vulnerability-reporting`, which must say `true`. Tell nobody about the project before that.
4. In the same settings, turn on Dependabot alerts, and secret scanning with push protection. Make an environment called `pypi` that needs your approval.
5. On PyPI, under "Publishing", add a pending publisher: project `tollproof`, your GitHub name, repository `tollproof`, workflow `release.yml`, environment `pypi`.
6. Push the tag `v0.1.0` and approve the release.

**Then ask people:**
- Send at least 5 people the message at the end of section 7. They can choose to send back the `--json` output. The message says what is in it.
- Save what each person sent as one file in `.tollproof/findings/`, which git ignores. Keep only the newest one of each person. It has to be plain `--json`, without `--days` and `--show`. `uv run python tests/findings.py .tollproof/findings` works out the answers. Its rules were fixed before the first numbers came in.
- With their permission, write the results in `docs/findings.md`.
- `docs/findings.md` answers three questions: how high are the ceilings, which leak costs most, and does the guard have a reason to exist? Mark error streaks and re-runs together, so that nothing counts twice. If they are under 3% of spend for more than half of the people who sent results, drop the guard. Exactly 3% is not under 3%. If a missing price could change someone's answer, that person does not count as under 3% either.

Then post on Hacker News and in Claude Code communities.

**Done when:** 10 developers have run a scan and 3 have completed a trial, all without help, and `docs/findings.md` has its three answers.

### Phase 9: guard, only if the findings of Phase 8 say so
Three modes: `watch` (default, only records), `nudge` (adds one short, fixed sentence) and `off`. It never blocks.

| Rule | Action |
|---|---|
| Same error 3 times in a row | Nudge once per error |
| Re-run with no file change | Nudge, only if the files in the repo are proven unchanged |
| Repeat read | Watch only |

- Compare tracked and untracked files, using git where possible. If that is slow or uncertain, say nothing. Skip commands that depend on the outside world, such as network calls, dates and servers.
- Ship it as a plugin folder, so installing it does not change the user's settings file. Check that this works in the version of that day.
- Start the hook with `python -m`, not the `tollproof` launcher, which Windows may block.

**Done when:** a crash inside the hook never affects the agent, uninstall leaves nothing behind, the added delay is measured, and its trial result is published even if it is bad.

### Later
Codex support, a GitHub Action that tests changes to an agent setup, random on/off testing during normal work for teams, a public results board, a research paper, then paid team reports.

### Who builds what
Claude Code builds the core. Astra builds separate parts and, more important, checks the core without seeing how it was built.

| Phase | Claude Code | Astra |
|---|---|---|
| 0 | The agent run and the test fix | Reviews the setup and this plan |
| 1 Scan | Reader, prices, split, ceiling, leaks, command | Made-up logs with hand counts. Review |
| 2 Ready to publish | Packaging, release security | Installs it like a stranger. Review |
| 3 Engine | File formats, runner, resume, statistics, verdicts, fake agent | 10 starter tasks. A second calculation of every verdict. Review |
| 4 Real trials | Claude Code connection, both controls | Works out the results again from the raw run records |
| 5 Other tools | Container, relay, all kinds of tools | Tries to break out |
| 6 Your code | Task finder, checks, prompt drafts | Tries to find the real fix from the agent's folder |
| 7 Report | Report data | Report page |
| 8 Launch | Runs the trials, the release, findings, fixes | README and demo |
| 9 Guard | All of it | Tries to break it |

**How one phase goes**
1. The user approves the phase.
2. Claude Code builds. Astra does its part at the same time, in its own folder, without looking at Claude Code's work.
3. Claude Code merges Astra's work and lists every difference. The user decides.
4. Astra reviews. Claude Code fixes what is real.
5. Claude Code shows every "Done when" check with real output, then stops.

### Security check
Every phase must also pass its parts of `docs/SECURITY.md`, and the tests listed for it at the end of that file:

| Phase | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|
| Sections | 1, 3, 5 | 1, 6 | 1, 2, 5 | 1, 2 | 2, 3 | 2, 3 | 1, 3 | 2, 6 | 4 |

## 5. Biggest risks
| Risk | What we do |
|---|---|
| prove-it, agent-ab or Anthropic gets there first | We publish everything at once, in Phase 8, so this can happen. Look at all three again before each phase, and join instead of building if that is better |
| Trials cost too much | Show the free ceiling first, then the run count. Set a cap, use small tasks, allow resume |
| Results are noisy | Honest ranges, the claim check, both controls, and the number of pairs needed before anyone pays |
| Small tasks do not behave like long sessions | Show both lengths side by side. Add larger tasks from git history |
| 8 GB of RAM is too little for Docker | It was enough for one container with the fake agent, see Phase 3. Try it with Claude Code first thing in Phase 5. GitHub Codespaces is the backup |
| Log format changes | Skip unknown fields, keep test samples per version |
| A tested tool is harmful | A container without the key and without the internet. See `docs/SECURITY.md` |
| A tool's author disagrees | Open method, open data, results sent first, their answer published |
| Too few people send their numbers | Publish the ones we have, and say how many that was |

## 6. What only the user can decide
| Decision | Needed before | Suggestion |
|---|---|---|
| Name | Phase 2 | **Decided: `tollproof`.** Claude Code picked the name and the license, because the user asked it to. It was called Tollgate before. PyPI would refuse `tollgate-ai`, because it looks the same as the existing `tollgateai`, and other AI agent tools use plain `tollgate`. `tollproof` was free on PyPI and npm on 30 December 2026. We did not check trademarks. The name can still change until the first release |
| License | Phase 2 | **Decided: Apache 2.0** |
| When to publish | Phase 2 | **Decided: when the product is complete,** in Phase 8 |
| Build our own trial engine, or join prove-it or agent-ab | Phase 3 | **Decided: build.** None of them has caught up, see `docs/RESEARCH.md` section 10 |
| How Phase 4 signs in | Phase 4 | Sign in once in a separate Claude Code folder. It uses plan usage, not money |
| Separate API keys, one per side, each in its own workspace with a low monthly limit | Phase 5 | Needed. Limits exist per workspace, not per key. Never use the main key |
| The 3 tools and the model for the launch | Phase 8 | One hook, one plugin, one proxy |
| GitHub and PyPI accounts, with two-factor login | Phase 8 | The steps are in section 4, Phase 8 |

## 7. Prompts to paste
"Astra" is Codex running `gpt-6.3-astra` on extra high. It reads `AGENTS.md` by itself, so its prompts stay short.

**Start a new chat for every phase, and after any break of more than an hour.** Everything a new chat needs is in these files, and most of an old chat is paid for again once its cache has expired.

| Step | Claude Code | Astra |
|---|---|---|
| Phase 1, done | Next phase, N = 1 | B. Made-up logs, at the same time |
| Phase 2, done | Next phase, N = 2 | C. Review a phase, N = 2 |
| Phase 3, now | Next phase, N = 3 | D. Starter tasks and E. Second calculation, both done. Next: C. Review a phase, N = 3 |
| Phase 4 | Next phase, N = 4 | C. Review a phase, N = 4 |
| Phase 5 | Next phase, N = 5 | F. Break the container, once it is built |
| Phase 6 | Next phase, N = 6 | C. Review a phase, N = 6 |
| Phase 7 | Next phase, N = 7 | G. Report page, once the report data format exists |
| Phase 8 | Next phase, N = 8 | H. README and demo |
| Phase 9 | Next phase, N = 9 | I. Break the guard, once it is built |

After B, D, E, G and H: Claude Code gets "Merge Astra's work". Then Astra gets C, and Claude Code gets "Fix what the review found".

**Before B, D, E, G and H, give Astra its own folder.** Claude Code names the last commit before its new code, so that this code is not in the folder. Put that commit at the end of this command, run it in a terminal, then open the new folder in a second VS Code window and start Codex there:
```
git worktree add ../tollgate-astra -b astra/phase-1-logs <commit>
```
For the next job, use the same folder with a new branch: `git -C ../tollgate-astra switch -c astra/phase-3-tasks <commit>`. Codex protects the `.git` folder, so it may ask before each commit. Say yes if the commit is on an `astra/` branch.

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
> 3. Read `docs/log-format.md`. Find any conclusion that its own evidence does not support, and anything missing that you would need to write made-up logs in its last section's format.
> 4. Find places where `docs/PLAN.md`, `docs/METHOD.md`, `docs/log-format.md`, `docs/SECURITY.md` and `CLAUDE.md` disagree.
> 5. Look for a way to fool the trial rules: how could a bad tool get SAVES, or a good one lose?
>
> List only real problems, most serious first, each with the file, line, evidence and a suggested fix. Say what you could not check. Then stop.

**B. Made-up logs:**
> Write the made-up logs for Phase 1. Work only in this folder, on the branch `astra/phase-1-logs`, and only edit `tests/fixtures/`. Use the format in `docs/log-format.md` section 8, the lines in `docs/log-shapes.jsonl`, the rules in `docs/METHOD.md` sections 2 to 5 and the examples in `docs/examples.toml`. Do not look at the reader or scan code on any branch, nor at the test files that `AGENTS.md` tells you to skip, because your numbers are the independent check on it.
>
> Keep each log to 3 to 8 replies. Make one case for each of these:
> - the worked example in `docs/METHOD.md` section 3, and the same one with a long break before reply 3
> - every "Counts when" and every "Must not count" in the leak rules, and every reason for a cold restart
> - two tool results and a user message between two replies, an image, a PDF, a note from Claude Code and a cut
> - thinking, text and a tool call in the same reply
> - one reply over 4 lines with the same usage, and one whose lines have a tool result in between
> - 5-minute and 1-hour cache writes, also both in one reply, a `<synthetic>` reply, a subagent, a compaction, an unknown model, and a Haiku 5.5 prompt just over 100,000 tokens
> - the same `message.id` in two files, and a session that crosses the `--days` border
> - `api-request-blob` and `call-started` copies of a call, a broken line, an unknown line type, and a known line without a field we need
> - the same error with different times, paths, line numbers and memory addresses
> - a failed test hidden by a pipe, and a search that found nothing
> - two repeats in one reply, a repeat next to text for the user, and one result that is both a re-run and part of an error streak
> - Windows paths, Linux paths and non-English text
> - the fake key `sk-test-TOLLGATE-FAKE` in a command, an output and a file path
>
> Work out every number in `expected.json` by hand or with your own small script, and keep that script out of the commit. If a rule is unclear, leave that case out and list it as a question. Do not guess. Check that every line is valid JSON except the broken one. Commit on your branch, do not merge or push. Then list your cases and questions, and stop.

**C. Review a phase:**
> Phase [N] is built on `main`. Review it as a strict reviewer. Do not change any files and do not push. Read the "Done when" list for Phase [N] in `docs/PLAN.md`, the rules it uses in `docs/METHOD.md` and the parts of `docs/SECURITY.md` it must pass, then run the tests. Look for wrong numbers, private data leaks, Windows problems and any claim we cannot prove. In Phases 2 and 8, install it from scratch like a stranger. In Phase 4, work out every result again from the raw run records. In Phase 6, try to find the real fix from inside the agent's folder. Prove each problem with a small failing example in a temporary folder outside the repo. List problems most serious first, with the file, line, proof and a suggested fix. Then stop.

**D. Starter tasks:**
> Write 10 starter tasks in `starter_tasks/`, using the task format in `docs/trial-format.md`. Work only in this folder, on the branch `astra/phase-3-tasks`, and edit nothing else. Each task is a small Python project with one bug or missing feature, a clear prompt, hidden tests that fail before the fix and pass after it, and the list of every test that must run and pass. Mix easy and medium, but keep them similar in size, because one huge task can decide a whole trial. An agent should need about 5 to 20 steps, including running commands and reading files, so that a token saver has something to save. No network, nothing to install except pytest, and it must work on Windows and Linux. Prove each task by running its expected tests before and after your own fix, in a new folder outside the repo that is put together as section 2 says, and show the output. Never leave the fix where the agent being tested could see it. Commit, do not merge or push, and stop.

**E. Second calculation:**
> Write a second, independent calculation of the trial result, using `scipy`. Work only in this folder, on the branch `astra/phase-3-crosscheck`, and only edit `tests/crosscheck/`. Use only `docs/METHOD.md` sections 6, 7, 9, 10 and 12, `docs/examples.toml` and `docs/trial-format.md`. Do not look at `src/tollproof/trial/` on any branch, nor at the test files that `AGENTS.md` tells you to skip. Put the calculation in `tests/crosscheck/crosscheck.py`, with a function `results(folder)` that reads the folder of any trial and returns the list `results` from section 7 of the format, with every field.
>
> Also write at least 30 made-up trials with the answer you expect. Each one is a folder `tests/crosscheck/<case>/` with `plan.json`, `runs.jsonl`, `provider.json` if it needs one, and `expected.json` with a sentence `why` and the list `results`. Two numbers are the same if they differ by less than 0.000001. Work out the edges by hand, not only with your own code. Cover all five verdicts, every reason for NO VERDICT, all three claim answers, missing costs, runs that had to run again, lost runs, an unfinished trial, several pairs of one task, three tools at once, and cases right on the edge. If a rule is unclear, list it as a question instead of guessing. Commit, do not merge or push, and stop.

**F. Break the container:**
> Try to break out of the trial container. Do not change any files in the repo. Write your own hostile plugins and tools in a temporary folder. Try to read the home folder, find the model key, reach the internet, reach other containers or the Docker socket, find a task file while your tool is being installed, send something out through the relay with another key, read the hidden tests, change the grading, leave something behind for the next run, and use up all memory, disk or time. Use the fake agent, not `claude`. Report what worked, with exact steps, most serious first. Then stop.

**G. Report page:**
> Build the report page. Work only in this folder, on the branch `astra/phase-7-report`, and only edit `src/tollproof/report/html.py`, `src/tollproof/report/template.html` and their tests. Use the report data format in `docs/trial-format.md`. One offline file, light and dark, loading nothing from the internet. Show the verdict first and whether the trial was protected, then the claim check, the range in plain words, one dot per pair, tasks solved, setup, limits and how to repeat it. Leave out code, prompts, paths and repo names. Escape everything: a tool called `<script>alert(1)</script>` must show as plain text. Try it with made-up data for all five verdicts, an unfinished trial and an unprotected one, and show me screenshots. Commit, do not merge or push, and stop.

**H. README and demo:**
> Write `README.md` and a script for a 60 second demo. Work only in this folder, on the branch `astra/phase-8-readme`. Use only numbers from our own published runs, and label example output as an example. Say clearly what Tollproof cannot tell you, and cover Windows PCs that block the `tollproof` launcher. Plain and short, no em dashes. Commit, do not merge or push, and stop.

**I. Break the guard:**
> Try to break the guard in `src/tollproof/guard/`. Do not change it. Work in a temporary folder with made-up settings, never the real ones. Try bad JSON, missing fields, huge input, a locked or damaged state file, a read-only folder, two sessions at once, non-English paths, and uninstalling after the user changed things by hand. The guard must never block the agent and never return `allow` or `deny`, and uninstalling must leave everything else as it was. Report what broke, with exact steps. Then stop.

### Message for people who try the scan
Ask at least one person who does not know the project, and do not help them. If they get stuck, that is a result too.

> Hi! I am building a small free tool that reads your own Claude Code logs. It shows where the money goes, and the most that a token saver could save you. Would you try it? It takes a few minutes.
>
> 1. Run `uvx tollproof scan`. You need uv for that: https://docs.astral.sh/uv. If Windows blocks it, run `uvx --from tollproof python -m tollproof scan`.
> 2. Tell me what was unclear or where you got stuck. That helps me most.
> 3. If you like, also send me what `uvx tollproof scan --json` prints. It holds counts, tokens, estimated dollars, the time of the oldest reply, and the names of Claude models that it could not price. Nothing else in it comes from your logs. Have a look before you send it.
>
> The tool sends nothing by itself. If you send me the numbers, may I publish the percentages, without your name and without dollars?
