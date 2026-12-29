# Tollgate security rules

Tollgate reads private logs and runs other people's code. No tool is 100% safe, so we say clearly what is protected and what is not.

## 1. Private logs
Risk: logs can hold code, prompts, passwords and keys.
- Read-only access. No network calls and no telemetry from Tollgate itself.
- Store only token counts, tool names, times and hashes.
- Use a keyed hash with a random key made on the user's machine. Plain hashes of short commands can be guessed.
- Limit the database and key file to the current user where the system allows it.
- `scan --show` may show private text on screen only when the user adds `--reveal`. Never save it.
- Reports exclude paths, repo names, prompts, commands and code by default.

## 2. Running tools being tested
Risk: a plugin can run code, and so can the agent and the repo's own tests. This is the biggest danger.
- Trials of third-party tools run in Docker by default. Running without it needs a clear warning and typed confirmation.
- Container: normal user, no home folder, no Docker socket, only a throwaway copy of the repo, with CPU, memory and time limits.
- Allow network access only to what the trial needs.
- Never use `--dangerously-skip-permissions` outside the container.
- Pin the tested tool's exact version and record it.
- Known limit: the container needs a login or key to call the model, and a bad plugin could steal it. Recommend a separate key with a low spending limit, never the main one.

## 3. Hostile text
Risk: logs, commit messages, file names and plugin names can contain tricks.
- Treat them all as data, never as instructions.
- Tollgate never sends logs to a model.
- The user reviews every task prompt made from a commit message.
- Guard notes use fixed sentences. Never put log or error text in them.
- Remove control characters before printing. Escape everything in the HTML report and load nothing from the internet.

## 4. The guard
Risk: it runs on the agent's tool calls.
- It never returns `allow`, because that could skip a permission prompt. Version 1 never denies either.
- It fails open, has a short timeout and uses the standard library only.
- Install shows the exact settings change, asks first and makes a backup.

## 5. Our own code
- No `shell=True`. Pass commands as lists.
- `yaml.safe_load` only. Never `pickle`.
- Block path escapes and symlinks that lead outside the work folder.
- Turn off git hooks when Tollgate runs git on a user's repo.

## 6. Shipping it
- Few dependencies, a lock file, and dependency and secret scanning in CI.
- Pin GitHub Actions to exact commits. Two-factor login on GitHub and PyPI.
- Publish with PyPI trusted publishing, so no long-lived token is stored.
- Before going public: add a private way to report security bugs and scan the full git history for secrets.

## Tests that must exist
- A fake key placed in a sample log never appears in the database, output or report.
- A hostile file name or plugin name cannot run script in the report or control the terminal.
- A broken, slow or crashing guard never blocks the agent, and it never returns `allow` or `deny`.
- A test plugin that tries to read the user's home folder from the container fails.
- Uninstalling the guard restores the settings exactly.
