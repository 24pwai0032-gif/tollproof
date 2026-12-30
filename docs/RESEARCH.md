# Tollproof research notes

Last checked 29 and 30 December 2026. These are the reasons behind `docs/PLAN.md` and `docs/METHOD.md`.

How far to trust each number:
- **Read**: we found the number in the paper, page or code itself.
- **Second hand**: the original refuses automated reading, so the number comes from articles about it. Open the original in a browser before quoting it in public.

## 1. What the research says

| Finding | Source |
|---|---|
| About 18% of the tokens agents write were judged to be waste, over 6 models and 4 benchmarks. The judge was an AI model. Detours were the largest kind, and fetching the same thing twice was a small one. Claude Code was not one of the agents tested. | [How Do AI Agents Waste Your Money?](https://arxiv.org/pdf/2611.07238) (read) |
| On the same task, the most expensive run typically uses twice as many tokens as the cheapest. Early versions of the paper said "up to 30x". The current version does not. | [How Do AI Agents Spend Your Money?](https://arxiv.org/abs/2604.22750) version 4 (read) |
| In short Claude Code sessions, reading and writing the prompt cache was 87% of the cost they could explain. Tool output was 3.3%. | [Token Reduction Is Not Cost Reduction](https://arxiv.org/abs/2607.12161) (read) |
| Failed runs were 17% of tasks but 32% of spend. | [TokenEconomizer](https://arxiv.org/pdf/2610.22732) (read) |
| Removing useless and outdated context cut total cost by 21.1% to 35.9% at the same performance. | [AgentDiet](https://arxiv.org/html/2509.23586v2) (read) |

**What this means for us**
- Most waste is in what the agent decides to do. Logs cannot show a detour, so `scan` only claims what it can count.
- Old context, read again on every step, is most of the cost. Making one tool result shorter changes little.

## 2. Claims and independent results

| Tool or change | What was claimed or expected | What an independent test found |
|---|---|---|
| rtk | Up to 90% less command output | Cost 2.7% lower, range 5.6% to 0.1% lower, with v0.44.1 ([read](https://arxiv.org/abs/2607.12161)). 7.6% higher at low effort and no change at high effort, with v0.43.0 ([JetBrains](https://blog.jetbrains.com/ai/2026/07/rtk-claude-code-token-savings/), second hand) |
| rtk's stronger mode | Less tool output | Tool output fell 38.4%, cost rose 6.8% ([read](https://arxiv.org/abs/2607.12161)) |
| Headroom | 21 to 57% fewer input tokens | Cost 48.4% higher on Claude Code, 14.4% lower on Codex, with v0.27.0 ([read](https://arxiv.org/abs/2607.12161)) |
| Caveman | 65% fewer output tokens | 8.5% fewer ([JetBrains](https://blog.jetbrains.com/ai/2026/07/speak-to-ai-agents-like-cavemen-tosave-tokens/), second hand) |
| Ponytail | About 20% lower cost | 10.3% lower (JetBrains, second hand) |
| TokenEconomizer | 18.4 to 30.9% lower cost, from its own paper | We found no independent test |
| Shorter search results | Lower cost | Output fell 28%, cost rose 17%, in a small sample ([read](https://arxiv.org/pdf/2612.11850)) |
| Shorter test output | Lower cost | 19% lower on Opus and 6% on Sonnet, but the paper itself says the test was too small to be sure ([read](https://arxiv.org/pdf/2612.11850)) |

- **Fewer tokens is not the same as lower cost.** A change can cause extra steps or break the prompt cache. Only whole sessions tell the truth.
- **Old results go out of date.** On 29 December 2026 the latest versions were rtk v1.4.0, Headroom v0.46.0 and Caveman v5.1.0, all far newer than the ones tested above. This is a reason to have a test that anyone can run again.
- **Small tests cannot support small claims.** [One paper](https://arxiv.org/pdf/2612.11850) found that three sessions per side only show differences of about 15 to 25%.

## 3. What already exists

| Tool | What it does | What it does not do |
|---|---|---|
| [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals) from Anthropic, early access | Runs a plugin's test cases with and without the plugin, 3 times each, with a spending limit and an HTML report | Judges quality. It shows the cost but gives no verdict on it. No ranges. The plugin's author writes the cases. Plugins only |
| [prove-it](https://github.com/kim40404/prove-it), December 2026. **The closest one, and moving fast** | Tests skills, instruction files, MCP servers and other setup files on tasks from your git history, with hidden tests. Gives a verdict on cost, tokens and tasks solved, with ranges and an HTML report | Runs in git worktrees, where the real fix can be found. Runs on your own machine without permission checks. No proxies, no proof that the tool was on, no resume or budget cap yet. Its verdict is about the tasks tested, not about new ones |
| [agent-ab](https://github.com/h-a-forster/agent-ab), October 2026 | Careful paired tests with resume, budget and clean grading | The verdict is about tasks solved, not cost. We found no tasks from git history |
| `/usage` and `claude plugin details` in Claude Code | Show usage by skill, plugin and MCP server, and the fixed cost of a plugin | Do not say what a tool would save |
| Log reports such as [agent-waste-audit](https://github.com/Nithinfgs/agent-waste-audit), claude-crusts, CodeBurn, cc-analyzer | Show where tokens went | Crowded. We do not compete on this |
| Loop guards such as [Token Optimizer](https://github.com/alexgreensh/token-optimizer) and [claude-guardrails](https://github.com/mijevski-aleksandar/claude-guardrails) | Stop repeats | Crowded. A guard alone will not stand out |
| Tools that test themselves, such as [claude-token-saver](https://pypi.org/project/claude-token-saver/), [TokenSaver](https://github.com/VIC-E-com/tokensaver-benchmarks) and Headroom | Measure their own product | Not neutral |

**What we did not find anywhere** (two searches, not exhaustive):
1. The most each kind of token saver could save you, worked out from your own logs. Two studies did this by hand for their own setup and got about 3%.
2. A test that keeps an untrusted tool away from your key and your home folder.
3. Proof that the tested tool was really on, for every kind of tool, including proxies and tools that must be installed.
4. Control runs with the real agent: one where nothing changed, and one with a tool that must lose. prove-it and agent-ab do publish how often their rule is wrong, worked out with simulations. That is good, but a simulation cannot find a mistake in the runs themselves.

A cost verdict on your own code is no longer unique, because prove-it has one. So `scan` comes out first. Section 10 looks at whether joining prove-it or agent-ab is better than building our own engine. Both are open source under the MIT license. Anthropic could also add a cost verdict to `claude plugin eval`. Look again before every phase.

## 4. What we checked ourselves

| Question | Answer |
|---|---|
| Does our verdict rule find savings that are not there? | On real Claude Code costs from agent-ab's public data, plain against plain, it did so 0.4 to 1.4% of the time with 5, 10 and 20 tasks. In the simulation from `docs/METHOD.md` section 12 it was 1.3 to 2.9%. A bootstrap did so 6 to 11% of the time with 5 or 10 tasks |
| How much can one huge task decide? | In the same data, one of 50 tasks was 30% of all spend. It left plain trials without any range 21 to 27% of the time. A change that really halved the total was seen in 52% of trials with 10 tasks, and only 36% with 20. With a limit of 5 times the typical run it was 73% and 96%. So keep tasks similar in size, and limit every run |
| How much do runs of the same task differ? | Small Python tasks: 8 to 27%, depending on the model (same data). Larger repo tasks: about 34%, worked out from the "twice as many tokens" result in section 1. Both are standard deviations of the logarithm of the cost |
| How much does the effect of a change differ from task to task? | One real change, tested four times, had a standard deviation of 0.13 to 0.31 after taking out the noise (same data). Our simulation uses 0.20 |
| What does a run cost? | Small tasks: $0.05 on average with Haiku 5.5, $0.14 with Sonnet 5.5 (same data). Larger tasks: about $0.44 to $0.75 (JetBrains, second hand) |
| Can very few runs be trusted? | No. We simulated a rule that accepts 3 runs of one task, looks at 5 numbers and uses a simple bootstrap. It said "proven" 19% of the time for a tool that does nothing. With 5 tasks and 5 runs each it was 3% |
| Can logs show the size of a tool result? | Yes, from how much the prompt grew. Command output came to 0.42 tokens per character, file reads to 0.41. A paper measured 0.39 to 0.49 |
| Does the split in `docs/METHOD.md` section 3 add up? | Yes, exactly, on 23 real log files with 6,165 replies, in under 10 seconds |
| Is our price for a repeat right? | Yes. In 20,000 random made-up sessions with a working cache it was exactly what the session would have cost less without the repeats. Charging each avoidable reply everything it paid came out up to 8.6 times as high |
| Does Claude Code's own cost match our prices? | Yes, exactly, in one run on Haiku 5.5 |
| Can personal notes get into a trial by accident? | Yes, in three ways, even with `--setting-sources project`. See `docs/log-format.md` section 7 |
| Where is the leak? | On the first laptop we checked, coming back to a session after its cache had expired cost far more than all exact repeats together. This is one laptop. Phase 8 asks more people |
| Can an agent find the answer in a git worktree? | Yes. `git log --all` shows the real fix |
| Does prove-it's newest rule find savings that are not there? | Not for a tool that changes nothing at all: PROVEN in 1 to 2% of 2,500 made-up trials with 5 tasks and 5 runs each. [Its author's own simulation](https://github.com/kim40404/claude-skills-security-audit) says the same. But when a tool helps some tasks, hurts others and changes nothing on average, it said PROVEN in 8 to 18%, depending on how much code size and time move apart from the cost. Our rule said SAVES in about 3% of the same trials. This is not a mistake in prove-it. It answers if the tool changed these tasks, and we want to know about the next one. We rebuilt its rule from its source (commit `5c08956`) and used the small tasks of `docs/METHOD.md` section 12 |
| Do we need `numpy` and `scipy`? | No. A small function gives the same values as printed t tables. The two packages take about 150 MB |

## 5. Why the plan looks like this

| Decision | Reason |
|---|---|
| Lead with the ceiling | It is free, nobody else offers it, and it tells people if a trial is worth paying for |
| Judge cost, not tokens | See rtk's stronger mode in section 2 |
| Judge total spend, not the average change per task | A tool that halves nine small tasks and doubles one big one looks 43% cheaper on average, while the user pays 53% more |
| Every planned pair counts | A tool that fails to load on the hard tasks would otherwise throw out its own bad results |
| Add a claim check | 10 pairs can rarely prove a small saving, but they can rule out a big claim |
| One number per task, and a range across tasks | People want to know about their next task, not only about the ones tested |
| At least 5 tasks and 10 pairs | Fewer runs give false wins too easily |
| Cold restarts first, repeats last | That is the order of cost in the logs we have seen |
| The guard is optional and last | It can only fix repeats, which may be too rare to matter |
| `scan` saves nothing | Reading the logs again takes seconds, and what is not stored cannot leak |
| Export files, no worktrees | See section 4 |
| A separate config folder for trials, and work folders outside the home folder | agent-ab found that `--setting-sources project` alone still let the owner's `CLAUDE.md` in. In our own test that happened when the work folder was inside the home folder. Claude Code keeps the login in the config folder too, so the user signs in there once |
| No free models from other providers | People want to know what happens in Claude Code, and none of the 18 free models on OpenRouter is Claude. OpenRouter says that Claude Code [may not work correctly](https://openrouter.ai/docs/guides/coding-agents/claude-code-integration) with other providers. The limits are too low as well: [50 requests a day](https://openrouter.ai/docs/faq) there, and at most [8,000 tokens a minute](https://console.groq.com/docs/rate-limits) for chat models on Groq's free plan. The first request of our own test run had 25,538 |
| The key stays outside the container | A tool that never sees the key cannot steal it. [Anthropic's own guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment) suggests this |
| The relay replaces every key it sees | In a [known attack](https://embracethered.com/blog/posts/2025/claude-abusing-network-access-and-anthropic-api-for-data-exfiltration), data left a closed sandbox through the allowed Anthropic address, with the attacker's own key |
| One key per side, checked on the provider's usage page | A proxy can change the token counts in every answer, but not that page. The page can be split by key, not by run |
| One protected mode, and no switch that shows private text | A promise with exceptions is not a promise |
| Standard library only, apart from `typer` | Less to trust, faster to start, and nothing for Windows to block |

## 6. Why blocking repeated file reads is risky

Claude Code used to answer repeat reads with a short "file unchanged" note. Version 2.1.317 [removed it](https://dev.to/gabrielanhaia/claude-code-told-the-model-file-unchanged-to-save-tokens-21317-removed-the-stub-ikm). No official reason was given, but users had reported wrong notes after outside edits, branch switches, rewinds and compaction.

A safe check must prove that the file has not changed and that the model can still see the earlier result. The second is hard to know from outside. So Tollproof only counts repeat reads and never blocks them.

## 7. Why repeated errors are not proof of failure

In TokenEconomizer's data, 36 of 50 successful runs also repeated an error. Stopping on repetition alone would kill good runs. The guard nudges, it does not stop.

A trained failure predictor saved [14.6% to 20.4% of tokens](https://arxiv.org/pdf/2608.03222), with a target of stopping 5% of the runs that would have passed. That is a later research option.

## 8. Technical facts to build on

From the [hooks](https://code.claude.com/docs/en/hooks), [headless](https://code.claude.com/docs/en/headless), [prompt caching](https://code.claude.com/docs/en/prompt-caching) and [settings](https://code.claude.com/docs/en/settings-reference) docs, and `claude --help` on version 2.1.358. Check again when building.

**Running the agent**
- `claude -p --output-format json` returns `total_cost_usd`. It is worked out on your computer from list prices, includes subagents, and can differ from the bill. `usage` leaves subagents out, `modelUsage` includes them.
- Output token counts in the live stream are placeholders: 23 instead of 94 in our run. Read them from the final result.
- `/context` as the prompt lists what was loaded, without a model call.
- The first `system/init` event lists the plugins and MCP servers that loaded, and `plugin_errors` and `mcp_server_errors` for those that did not. `--include-hook-events` shows hooks as they run.
- `--bare` skips hooks and does not use a subscription login. The docs say it will become the default for `-p` in a future release, so check on every run that hooks fired.
- Useful flags: `--plugin-dir`, `--settings`, `--setting-sources`, `--strict-mcp-config`, `--mcp-config`, `--max-budget-usd`, `--max-turns`, `--permission-prompts none`, `--no-session-persistence`. Useful variables: `CLAUDE_CONFIG_DIR`, `DISABLE_AUTOUPDATER`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY`, and `CLAUDE_CODE_PROMPT_CACHE_TTL` with `5m` or `1h`.
- `-p` runs a project's hooks even in a folder that was never trusted. Only run trials on code you trust.
- The Bash sandbox does not work on native Windows. The agent also has a `PowerShell` tool there.

**Cache and prices**
- The main conversation gets a 1-hour cache on a subscription, and 5 minutes with an API key or extra usage credits. Subagents get 5 minutes.
- 5-minute writes cost 1.25x the input price and 1-hour writes 2x. Reads cost 0.1x or less, depending on the model. See `docs/log-format.md` section 4.
- Claude Code can compact a long idle session by itself, but only over 200,000 tokens, on the 1-hour cache, and if the computer stays awake for that hour.

**Hooks**
- `PreToolUse` can deny a call, change its input or add context. `PostToolUse` can add context or replace what the model sees. `PostToolUseFailure` can only add context.
- Exit code 0 with no output means "no opinion". A timeout does not block the call unless `onFailure` is `block`. The default timeout is 600 seconds, so set a short one.
- Codex also has [hooks](https://learn.chatgpt.com/docs/hooks.md), so it can come later.

**Keys and limits**
- [Spending limits](https://platform.claude.com/docs/en/manage-claude/workspaces) are monthly and belong to a workspace, not to a key. On the default workspace they might miss some usage. A [key](https://platform.claude.com/docs/en/manage-claude/api-keys) can belong to one workspace and can expire.

**Logins**
- [Anthropic's rules](https://code.claude.com/docs/en/legal-and-compliance) do not let other tools offer a Claude login, or collect, store or pass on login tokens. Tollproof only starts the user's own, unmodified Claude Code.

## 9. Public data for checking our rules

- [Labelled agent runs](https://huggingface.co/datasets/huiminz3/How_Do_AI_Agents_Waste_Your_Money) from the first paper: 5,763 runs, 88,621 turns, CC BY 4.0. You need a free Hugging Face login and must accept its terms. The labels came from an AI judge, and we found no check against human judges in the paper. Treat them as a useful reference, not the truth.
- [agent-ab](https://github.com/h-a-forster/agent-ab) publishes the cost of its own runs, which we used in section 4.

## 10. Build our own trial engine, or join one?

Compared on 30 December 2026 with Part B of `docs/METHOD.md`, by reading their code and documents. We did not run them. prove-it is at commit `5c08956`, agent-ab at `7d1bdb9`, and `claude plugin eval` is the one in Claude Code 2.1.358.

| What our method asks for | prove-it | agent-ab | `claude plugin eval` |
|---|---|---|---|
| Every kind of tool | Skills, instruction files and anything that is a file in the repo, such as an MCP setup. No proxies or tools that must be installed | Files, model, effort and prompt. Plugins, MCP servers and proxies only with options you write yourself | One plugin |
| Proof that the tool was on | No | Partly. It notes when the two sides loaded different things | Only if a test case checks for it |
| Nothing personal gets in | Partly. It relies on `--setting-sources`, which lets some notes in (section 4) | **Yes,** and it checks every run | **Yes** |
| Which side goes first is random | No. It keeps the order of the config file, where plain normally comes first and pays for the cold cache | **Yes** | Not documented |
| Both sides start warm | No | No | No |
| Every planned run counts | No. A run without a cost is left out of the cost | No. Technical failures are left out | Yes. A run that ends in an error of the provider scores 0 |
| Spending cap | No, it is on the roadmap | Yes, but parallel runs can go over it | Yes, with the same gap |
| Resume | No, it is on the roadmap | **Yes** | No |
| Clean grading | No. Hidden tests run in the agent's own folder, so a changed `package.json` or `conftest.py` counts | **Yes,** in a clean copy | No hidden tests. It uses patterns, or a second model as the judge |
| Tasks from your git history | Yes, but the agent can find the real fix, and nothing checks that the tests fail before the fix and pass after it | No | No |
| A cost verdict that also holds for new tasks | No, see section 4. Less code or less time can also give PROVEN | No verdict on cost. It shows the ratio with a bootstrap range | No, it only shows the cost |
| Claim check | No | No | No |
| How often its rule is wrong | Published, from simulations with two identical sides: 1 to 2% | Its `power` command says it for tasks solved. 3.2% in its own example | Has no such rule |
| Control runs with the real agent | We found none | We found none | We found none |
| The tool never sees your key or your home folder | No. It runs on your computer without permission checks, and its README says so | No. It suggests a container, but the key is inside it | No. The plugin's hooks run as you, and its page says so |
| Checked against the provider's own numbers | No | No | No |

**Our choice: build.** None of them has the four things that matter most to us: a cost verdict that holds for the next task, a tool that never sees the key, proof that it was on, and a claim check. Adding them to prove-it would change how it isolates, orders, grades and judges, so little of it would stay. Its author also sells a hosted version, which matters if we ever think about joining.

**But learn from agent-ab.** It is careful work in the same language, with no dependencies and an MIT license. It is not on PyPI, so our package cannot depend on it. Read these parts before writing our own, and keep its license text next to anything we copy:
- `proc.py`: stops everything that an agent left running, on Windows too.
- `workspace.py` and `checkrun.py`: grade in a clean copy, and make sure that tests really ran.
- `_instructions_hook.py`: a hook that lists every instruction file that was loaded. It can check during a run what our start-up check looks for before it.
