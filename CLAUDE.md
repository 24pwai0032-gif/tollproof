# CLAUDE.md

Tollproof is an open source command line tool. It tells developers whether a token-saving tool really saves them money on their own code, without hurting the results.

Read `docs/PLAN.md` and `docs/SECURITY.md` before doing anything. Read `docs/METHOD.md` and its examples in `docs/examples.toml` before touching any number, rule or verdict. Read `docs/RESEARCH.md` when you need the reason behind a decision.

## How to work
- Start with the status line at the top of `docs/PLAN.md`, and update it when it changes.
- Build one phase at a time, in order. Do not start the next phase until the user says so.
- At the end of a phase: run the tests, run the phase's "Done when" checks, show the real output, then stop.
- If a check fails, say so plainly. Never edit a check to make it pass.
- If something in the plan turns out to be wrong, stop and explain it before changing direction.
- Commit in small steps with clear messages. Never push unless the user asks.
- Commits and pull requests are in the user's name only. No AI co-author or "generated with" lines.
- Keep the diagrams in `docs/ARCHITECTURE.md` in step with the code, and `docs/METHOD.md` in step with the rules. If code and method disagree, stop and ask which one is right.
- Astra's numbers are an independent check. Never show Astra your code for them, and never change its numbers to match yours.
- At the end of a phase, give the user the next prompts for Claude Code and Astra from `docs/PLAN.md` section 7.
- Ask before running anything that spends model usage. State how many agent runs it needs first.

## Tech
- Python 3.11+, managed with `uv`. Develop on 3.12. Tests in `pytest`, linting in `ruff`.
- On the main laptop, Windows Smart App Control blocks unsigned launchers and brand-new compiled packages. Run `uv run python -m pytest` and `uv run python -m tollproof`. Keep the `exclude-newer` date in `pyproject.toml`.
- Package, PyPI name and command are all `tollproof`. The project was called `tollgate-ai` until 30 December 2026, a name that PyPI would refuse.
- Runtime dependencies: only `typer`, which brings `rich`. Statistics: standard library. Config files: TOML with `tomllib`. `scipy` is a development tool for checking our results, never a runtime dependency.
- `scan` writes nothing to disk. A trial is a folder of plain files.
- `tollproof/guard/hook.py` runs on tool calls, so it uses the standard library only and must start fast.
- Must work on Windows, macOS and Linux. Use `pathlib`. No shell-only scripts. The main developer is on Windows.

## Rules that must never break
1. Local only. No telemetry, no network calls from Tollproof itself.
2. Agent logs are read-only. Never modify, move or delete anything under `~/.claude`, except installing the guard when the user runs that command. Back up the settings file first.
3. Never print or save prompts, code, file contents or secrets in reports. Store hashes, counts, tool names and token numbers.
4. The guard fails open. Any error or timeout means the agent carries on as if Tollproof were not there.
5. Every number is labelled `measured` or `estimated`. Never mix the two in one total.
6. "Not proven" is a valid result. Never round it up to a win.
7. Tollproof's own guard gets the same test as every other tool, and its bad results are published too.

## Never invent
- Do not guess Claude Code log fields, hook fields or flags. Check the installed version (`claude --version`, `claude --help`), real logs, or https://code.claude.com/docs. Record what you found in `docs/log-format.md`.
- Do not put made-up numbers in the README. Example output must be labelled as an example.

## Writing style
Plain, short, practical. No em dashes. No corporate language.
