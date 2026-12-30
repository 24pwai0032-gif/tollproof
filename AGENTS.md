# AGENTS.md

Read CLAUDE.md, docs/PLAN.md, docs/METHOD.md and docs/SECURITY.md first, and follow the same rules.
Only edit the folders assigned to you. If you need a change anywhere else, ask the user.
When reviewing, do not change any files.
Never open anything under `~/.claude`. Real logs are private. Use `docs/log-format.md` instead.
When building, work in the worktree and branch the user gave you. If you are on `main`, stop and ask for one. Do not merge or push.
Committing may need the user's approval, because the sandbox protects `.git`. Ask once, when the work is done.
Your numbers are an independent check. Work them out from the documents, never from Claude Code's code or output.
So do not open `tests/reference.py`, `tests/power.py`, `tests/test_examples.py`, `tests/test_power.py` or any file in `tests/` whose name starts with `trial` or `test_trial`. You may run them. `docs/examples.toml` and `docs/log-shapes.jsonl` are for you too.
Never run `claude`. It spends the user's model usage.
Windows blocks `tollproof.exe` and `pytest.exe` on the main laptop. Use `uv run python -m tollproof` and `uv run python -m pytest`.
Stop when your task is done.
