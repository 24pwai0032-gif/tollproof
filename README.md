# Tollproof

**Could a token saver save you money? Find out from your own Claude Code logs.**

Many tools promise to cut the cost of Claude Code by 60 to 90%. Before you install one, `tollproof scan` shows the most that each kind of tool could save you. It also shows where your money goes, and leaks that you can fix today without any tool.

It is free. It reads the logs that Claude Code already keeps on your computer. It saves nothing, changes nothing and sends nothing.

## Run it

```
uvx tollproof scan
```

This needs [uv](https://docs.astral.sh/uv/getting-started/installation/). Without uv, use Python 3.11 or newer: `pip install tollproof`, then `python -m tollproof scan`.

**Does Windows say "An Application Control policy has blocked this file"?** That is Smart App Control. It stops programs that are not signed, such as the small `tollproof` launcher. This does the same without the launcher:

```
uvx --from tollproof python -m tollproof scan
```

If Windows blocks that too, the reason is the Python that uv downloaded. Install one from [python.org](https://www.python.org/downloads/), and write `uvx --no-managed-python` instead of `uvx`.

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

**"At most" is a ceiling, not a saving.** The 14% for command output means: if all command output cost nothing, and the agent took the same steps with the same model, prices and cache, this person would pay 14% less. Real tools remove only part of it.

A tool can only beat your ceiling by changing one of those things, for example with fewer steps or a cheaper model. The price can change too: Haiku 5.5 costs 5 times as much for prompts over 100,000 tokens, so a tool that keeps them shorter can save far more. If you had such prompts, the report says so.

**Leaks** are things that you paid for more than once, such as a file that was read again with the same result.

These options help you look closer:

- `--show 1` lists the 20 most expensive times that the first leak happened. Add `--json` to see all of them.
- `--days 7` looks at another period than the last 30 days.
- `--json` prints all numbers for other programs.

## What it cannot tell you

- **If a tool works.** For that you have to run the same tasks with and without it. We are building a `trial` command that does this. So far it only runs a made-up agent, and that says nothing about any tool.
- **What you really pay.** All dollars are estimates at Anthropic's list prices. With a subscription you do not pay them directly. Some model calls never reach the logs, so the real total is probably higher.
- **What happened long ago.** Claude Code deletes its logs after 30 days, unless you changed that setting.
- **Anything about other agents.** It reads the logs of Claude Code, on this computer and for this user. If you use Claude Code inside WSL, run the scan there.

**It is new.** The counting rules are tested on 70 made-up logs, with numbers that were worked out separately. But the only real logs so far came from one Windows laptop, most of them from VS Code, with Claude Code 2.1.283 to 2.1.358. What it does not know, it skips, and it says how much that was. If a number looks wrong, [please tell us](https://github.com/24pwai0032-gif/tollproof/issues/new/choose).

## Is it safe?

- It never shows text from a log: no prompts, code, commands, paths or project names. That is also true for `--show`, `--json` and error messages. There is no switch to change it.
- It has no telemetry and makes no network calls. A test runs it with the network switched off.
- It only opens the logs in `~/.claude/projects`, or in the folder that `CLAUDE_CONFIG_DIR` names, and only to read them.

The details are in [the security rules](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/SECURITY.md). Report a security problem [in private](https://github.com/24pwai0032-gif/tollproof/security/advisories/new), please.

## Share your numbers

We want to know where the money goes for other people, and which leaks are worth fixing. `uvx tollproof scan --json` prints counts, tokens, estimated dollars, the time of the oldest reply, and the names of Claude models that it could not price. Nothing else in it comes from your logs. If you like, [send them to us](https://github.com/24pwai0032-gif/tollproof/issues/new/choose). We publish percentages, without names and without dollars.

## How it works

- [How Tollproof counts](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/METHOD.md), with [worked examples](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/examples.toml)
- [What the logs of Claude Code contain](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/log-format.md)
- [Why it is built this way](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/RESEARCH.md), with what independent tests of token savers found
- [How the parts fit together](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/ARCHITECTURE.md) and [what comes next](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/PLAN.md)

To work on it:

```
uv sync
uv run python -m pytest
uv run python -m tollproof scan
```

The license is [Apache 2.0](https://github.com/24pwai0032-gif/tollproof/blob/main/LICENSE). Tollproof does not belong to Anthropic, the maker of Claude Code.
