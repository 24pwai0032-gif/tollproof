# Tollgate security rules

Tollgate reads private logs and runs other people's code. No tool is 100% safe, so we say clearly what is protected and what is not.

## 1. Private logs
Risk: logs can hold code, prompts, passwords and keys.
- Read-only access. No network calls and no telemetry from Tollgate itself.
- `scan` saves nothing. It reads the logs again each time.
- Trial records hold only token counts, costs, tool names, times and task IDs.
- If anything worked out from a command or an error must be stored, as the guard needs, use a keyed hash with a random key made on the user's machine. Plain hashes of short commands can be guessed. Limit those files to the current user where the system allows it.
- `scan --show` may show private text on screen only when the user adds `--reveal`. Never save it.
- Reports and `--json` leave out paths, repo names, prompts, commands and code.

## 2. Running tools being tested
Risk: a plugin can run code, and so can the agent and the repo's own tests. This is the biggest danger.

**Logins and keys**
- Tollgate never reads, copies, stores or passes on a Claude login. It starts the user's own, unmodified Claude Code. If a separate login is needed, the user signs in through Claude Code itself.
- Third-party tools are tested with a separate API key that has a low spending limit. Never the main key, and never a subscription login.
- The key never enters the container. A small relay outside it adds the key and forwards requests to the model provider only. The relay is a standard proxy with a config file, not Tollgate code.
- Tell Docker the name of the variable that holds the key. Never put the key itself in a command line, a file or a log.
- If the relay cannot work, the only other way is that limited key inside the container, with a clear warning that a bad tool could steal it.

**The container**
- Third-party tools run in Docker by default. Running without it needs a clear warning and typed confirmation.
- Normal user, no home folder, no Docker socket, only a throwaway copy of the task, with CPU, memory, disk and time limits.
- **Never the internet and the key at the same time.** Installing a tool may use the internet, but there is no key yet. During a run, only the relay can be reached. If a tool needs another address, its tool file must list it and the user must agree.
- Never use `--dangerously-skip-permissions` outside the container.
- Outside the container, for our own controls, the agent may only read, edit and run the task's test command.
- Pin the exact version of the tested tool and record it.

**Grading**
- Grade in a fresh copy without the tested tool, so that nothing it left behind can change the result.
- The hidden tests and the real fix never enter the agent's container.

**Known limits**
- A tested tool can still waste the limited key's budget during its own run.
- Containers share the computer's kernel. They are strong protection, not perfect protection.

## 3. Hostile text
Risk: logs, commit messages, file names, tool files and plugin names can contain tricks.
- Treat them all as data, never as instructions.
- Tollgate never sends logs to a model.
- The user reviews every task prompt made from a commit message.
- Show every install command from a tool file and ask before running it.
- Guard notes use fixed sentences. Never put log or error text in them.
- Remove control characters before printing. Escape everything in the HTML report and load nothing from the internet.

## 4. The guard
Risk: it runs on the agent's tool calls.
- It never returns `allow`, because that could skip a permission prompt. Version 1 never denies either.
- It fails open and uses the standard library only.
- Set a short timeout ourselves. The default in Claude Code is 600 seconds.
- Install it as its own plugin folder, so the user's settings file stays as it is. If a settings change is ever needed, show the exact change, ask first and make a backup.

## 5. Our own code
- No `shell=True`. Pass commands as lists.
- Never `pickle` or YAML. Config files are TOML, read with `tomllib`. The linter refuses both, and every network module we know of. It only sees names in the code, so a test must also run `scan` with the network switched off.
- Block path escapes and symlinks that lead outside the work folder.
- Turn off git hooks when Tollgate runs git on a user's repo.

## 6. Shipping it
- Few dependencies, a lock file, and dependency and secret scanning in CI.
- Pin GitHub Actions to exact commits. Two-factor login on GitHub and PyPI.
- Publish with PyPI trusted publishing, so no long-lived token is stored.
- Before going public: add a private way to report security bugs and scan the full git history for secrets.

## Tests that must exist
- A fake key placed in a sample log never appears in the output, in a trial record or in a report.
- `scan` leaves no new or changed files behind.
- A hostile file name, tool file or plugin name cannot run script in the report or control the terminal.
- From inside the container, a hostile test plugin cannot read the home folder, find the model key, reach any address except the relay, or see the hidden tests.
- Something a tested tool leaves behind does not change the grading or the next run.
- A broken, slow or crashing guard never blocks the agent, and it never returns `allow` or `deny`.
- Uninstalling the guard leaves everything else as it was.
