# Tollgate research notes

Collected 29 December 2026. Papers were read through automated page summaries, not word for word. Open the original before quoting a number in public.

## 1. The problem is real
| Finding | Source |
|---|---|
| About 18% of agent output tokens were judged to be waste. Four types: restating, duplicate fetches, padding, detours. Detours are the largest for almost all models. | [How Do AI Agents Waste Your Money?](https://arxiv.org/pdf/2611.07238) |
| Runs of the same task can differ by up to 30x in total tokens, and more tokens do not reliably mean better results. | [How Do AI Agents Spend Your Money?](https://neurips.cc/virtual/2026/170688) |
| Failed runs were 17% of tasks but 32% of spend (60 tasks). | [TokenEconomizer](https://arxiv.org/pdf/2610.22732) |
| Removing useless and outdated context cut total cost by 21.1% to 35.9% at the same performance. | [AgentDiet](https://arxiv.org/html/2509.23586v2) |

## 2. Savings claims often do not hold up
This is the gap Tollgate goes after.

| Tool or change | Claimed or expected | Measured |
|---|---|---|
| Caveman | 65% fewer output tokens | [8.5%](https://blog.jetbrains.com/ai/2026/07/speak-to-ai-agents-like-cavemen-tosave-tokens/) |
| rtk | 60 to 90% | [7.6% more expensive at low effort, no change at high effort](https://blog.jetbrains.com/ai/2026/07/rtk-claude-code-token-savings/) |
| Shorter grep results | Lower cost | [Output fell 28%, session cost rose 17%](https://arxiv.org/pdf/2612.11850) |
| Test output digest (8k cap) | Lower cost | [Cost fell 19% on Opus, 6% on Sonnet](https://arxiv.org/pdf/2612.11850) |

Why it happens: saving tokens on one call can cause extra calls or break the prompt cache. Only whole sessions tell the truth.

The same production paper found that three sessions per side only resolves differences of roughly 15 to 25%. Small tests cannot support small claims.

## 3. What already exists
| Area | Examples | What this means for us |
|---|---|---|
| Context compression | [Headroom](https://github.com/chopratejas/headroom), Kompact, llmtrim, TokenTamer | Crowded. Do not build this. |
| Waste reports from logs | [agent-waste-audit](https://github.com/Nithinfgs/agent-waste-audit), claude-crusts, CodeBurn, cc-analyzer | Crowded. Keep `scan` small, as an entry point. |
| Loop and duplicate guards | [Token Optimizer](https://github.com/alexgreensh/token-optimizer), [claude-guardrails](https://github.com/mijevski-aleksandar/claude-guardrails), AgentGuard, anti-loop-guard, read-once | Crowded. A guard alone will not stand out. |
| Tools that test themselves | [claude-token-saver](https://pypi.org/project/claude-token-saver/), [TokenSaver benchmarks](https://github.com/VIC-E-com/tokensaver-benchmarks), Headroom's 10% holdout | Closest to us, but each measures its own product. |
| Benchmarks for others | [tsbench](https://github.com/Mibayy/tsbench), JetBrains' blog series | Fixed tasks or one-off studies, not a developer's own repo. |

**The gap:** we did not find a neutral tool that lets any developer test any token saver on their own repository. The search was not exhaustive. Look again before launch.

## 4. Why blocking repeated file reads is risky
Claude Code used to answer repeat reads with a short "file unchanged" note. Version 2.1.317 [removed it](https://dev.to/gabrielanhaia/claude-code-told-the-model-file-unchanged-to-save-tokens-21317-removed-the-stub-ikm). No official reason was given, but users had reported wrong notes after outside edits, branch switches, rewinds and compaction.

A safe check must prove two things:
1. The file has not changed.
2. The model can still see the earlier result.

The second is hard to know from outside. So Tollgate only observes repeat reads by default.

## 5. Why repeated errors are not proof of failure
In TokenEconomizer's data, 36 of 50 successful runs also repeated an error. Stopping on repetition alone would kill good runs. Tollgate nudges, it does not stop.

A trained failure predictor saved [14.6% to 20.4% of tokens](https://arxiv.org/pdf/2608.03222) while wrongly stopping 5% of runs that would have passed. That is a later research option.

## 6. Technical facts to build on
From the [hooks docs](https://code.claude.com/docs/en/hooks), [headless docs](https://code.claude.com/docs/en/headless) and `claude --help` on version 2.1.358:
- `PreToolUse` can deny a call, change its input or add context. `PostToolUse` can add context or replace what the model sees. `PostToolUseFailure` can only add context.
- Hook input includes `session_id`, `transcript_path`, `cwd`, `tool_name`, `tool_input` and `tool_use_id`.
- Exit code 0 with no output means "no opinion". Timeouts do not block the call unless `onFailure` is `block`.
- `claude -p --output-format json` returns `total_cost_usd`, which is an estimate and can differ from the bill.
- `--bare` skips hooks and does not use a subscription login. Do not use it for trials of hook-based tools.
- Useful flags: `--plugin-dir`, `--settings`, `--setting-sources`, `--strict-mcp-config`, `--max-budget-usd`, `--permission-prompts none`.
- `-p` runs a project's hooks even in a folder that was never trusted. Only run trials on code you trust.
- [Cache prices](https://platform.claude.com/docs/en/build-with-claude/prompt-caching): 5-minute writes cost 1.25x input and 1-hour writes cost 2x. Reads cost 0.1x by default and less on some newer models. Keep prices in an editable file.
- Codex also has [hooks](https://learn.chatgpt.com/docs/hooks.md) with `PreToolUse` and `PostToolUse`, so it can come later.

## 7. Public data for checking our rules
The first paper released [labelled agent runs](https://huggingface.co/datasets/huiminz3/How_Do_AI_Agents_Waste_Your_Money): 5,763 runs, 88,621 turns, CC BY 4.0. You need a free Hugging Face login and must accept its terms. Labels came from an AI judge, and the paper reports no human agreement score. Treat them as a useful reference, not the truth.
