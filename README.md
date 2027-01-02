# Tollproof

**Could a token saver lower your Claude Code costs?**

`tollproof scan` reads your local Claude Code logs and estimates where your money goes. Before you try a tool that shortens command output, you can see how much that output costs across your sessions.

A scan is free. It makes no model calls. Nothing from your logs gets saved or sent.

## Run a scan

Until the first PyPI release, run Tollproof from a local copy of this repository. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run this command from the project root.

```sh
uv run python -m tollproof scan
```

Use the same account and environment where you run Claude Code. If you use Claude Code inside WSL, run the scan there too.

### After the first PyPI release

```sh
uvx tollproof scan
```

Without uv, use Python 3.11 or newer. Run `python -m pip install tollproof`, then `python -m tollproof scan`.

### If Windows blocks the launcher

If you see "An Application Control policy has blocked this file", Smart App Control may have blocked the `tollproof` launcher. The checkout command above skips it. For the PyPI release, use this command.

```sh
uvx --from tollproof python -m tollproof scan
```

If Windows also blocks the Python that uv downloaded, install Python from [python.org](https://www.python.org/downloads/). In the command above, write `uvx --no-managed-python` instead of `uvx`.

## What you get

An example, with made-up numbers:

```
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

### How to read the report

**"At most" is a ceiling, not a saving.** In the example, command output accounts for 14% of estimated spend. Removing all of it for free would cut the total by 14% if the agent took the same steps with the same model, prices and cache.

For a tool that shrinks all tool output, use the 30% row. It includes command output, file reads and other tool results. Adding 14% to 30% would count command output twice.

Extra steps can make a tool cost more. Fewer steps or a cheaper price tier can take savings above the ceiling. For example, Haiku 5.5 costs 5 times as much for prompts over 100,000 tokens. The report warns you if a prompt crossed that threshold.

**Leaks** show where you paid again, such as a file read twice with the same result. A repeated command can also be part of an error streak, so avoid adding leak costs together.

## Inspect a leak

A scan covers the last 30 days by default. To look at the past week, run this from the repository root.

```sh
uv run python -m tollproof scan --days 7
```

Find the number beside the leak you want to inspect. Keep `--days 7` and use that number in place of `1` below.

- `--show 1` lists the 20 most expensive times the first leak happened, with timestamps and estimated costs. Add `--json` for every event.
- `--json` without `--show` prints the summary alone.

```sh
uv run python -m tollproof scan --days 7 --show 1
uv run python -m tollproof scan --days 7 --show 1 --json
```

## What it cannot tell you

- **Whether a tool saves money.** A fair test runs the same tasks with and without the tool and compares both cost and tasks solved. The `trial` command currently runs only a simulated agent, so it cannot tell you how a tool performs with Claude Code.
- **Your actual bill.** The scan uses current list prices, even for old replies. If you pay for a subscription, those prices may differ from what you pay. Some model calls never reach the logs.
- **Anything about other agents.** A scan covers only the Claude Code logs available to the current user on this computer.

## If the report looks incomplete

- **Missing sessions?** Tollproof looks in `~/.claude/projects`. If you set `CLAUDE_CONFIG_DIR`, it looks in the `projects` folder inside that directory. Check that the scan uses the same setting as Claude Code.
- **Missing older replies?** The time window ends when the scan starts. Claude Code deletes logs after 30 days by default. A longer window can only include logs that still exist.
- **Missing prices?** A `>` before a cost means the scan could price only some of the replies. `unknown` means it could price none of them. Their tokens still count.
- **Skipped lines?** The scan reports how many log lines it could not read or recognize. [Tell us about unexpected results](https://github.com/24pwai0032-gif/tollproof/issues/new/choose) using a made-up example.

We tested the counting rules on 70 made-up logs with independent calculations. So far, our real logs come from one Windows laptop, mostly from VS Code with Claude Code 2.1.283 to 2.1.358.

## Privacy

`scan` reads session and subagent logs without changing them. It sends no telemetry and makes no network calls. A test runs it with the network switched off.

Reports omit prompts, code, commands, paths and project names. This applies to `--show`, `--json` and error messages too. See the [security rules](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/SECURITY.md).

**Never post real log lines.** Report security problems [in private](https://github.com/24pwai0032-gif/tollproof/security/advisories/new). If the form is unavailable, follow the [reporting instructions](https://github.com/24pwai0032-gif/tollproof/blob/main/.github/SECURITY.md).

### Share your numbers (optional)

To help us compare leaks across users, run the default 30-day scan without `--days` or `--show`.

```sh
uv run python -m tollproof scan --json
```

This prints counts, tokens, estimated dollars, the time of the oldest reply, and the names of Claude models that it could not price. Nothing else in it comes from your logs.

**A public GitHub issue shows your username alongside your estimated spend.** Review the output before you [submit it](https://github.com/24pwai0032-gif/tollproof/issues/new/choose). With your permission, we publish percentages without names or dollar amounts.

## How it works

- [How Tollproof counts](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/METHOD.md), with [worked examples](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/examples.toml)
- [What the logs of Claude Code contain](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/log-format.md)
- [Why it is built this way](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/RESEARCH.md), with what independent tests of token savers found
- [How the parts fit together](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/ARCHITECTURE.md) and [what comes next](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/PLAN.md)

## Run the tests

```sh
uv sync
uv run python -m pytest
```

## License

The license is [Apache 2.0](https://github.com/24pwai0032-gif/tollproof/blob/main/LICENSE). Tollproof does not belong to Anthropic, the maker of Claude Code.
