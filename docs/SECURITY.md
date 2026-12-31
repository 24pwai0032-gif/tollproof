# Tollproof security rules

Tollproof reads private logs and runs other people's code. No tool is 100% safe, so we say clearly what is protected and what is not.

## 1. Private data
Risk: logs can hold code, prompts, passwords and keys.
- Read-only access to the logs. No network calls and no telemetry from Tollproof itself.
- `scan` saves nothing. It reads the logs again each time. Python itself can keep compiled copies of our code (`.pyc` files) next to that code. Nothing from a log is in them, and `python -B` turns them off.
- **No option shows or saves text from a log:** no prompts, commands, file contents, paths or repo names. That includes `scan --show`, `--json` and error messages. They show times, counts, sizes, tool names, model names and costs. A tool or a model can have a private name, also one that looks like a normal one. So only the tools that come with Claude Code and the models in our price list are named. The rest is "another tool", "MCP tool" or "another model". No switch turns this off.
- If anything worked out from a command or an error must be stored, as the guard needs, use a keyed hash with a random key made on the user's machine. Plain hashes of short commands can be guessed. Limit those files to the current user where the system allows it.

**A trial makes three kinds of files. Keep them apart:**

| Files | Where | What they may hold |
|---|---|---|
| Tasks and tool files | On this computer, in a folder that git ignores | The code, the prompts, the hidden tests, the commit IDs and the install commands |
| Run records | The same | IDs of the trial, task, pair and run. Side, order and random seed. Versions, model, effort, limits and times. Tokens, costs and turns. How the run ended, if the tool was on and used, and how many tests were expected and passed. How often the agent called each of its tools, without private names. What the tool file says about the tool. A hash of each task and tool file |
| Report, `--json` and export | Made to be shared | A shorter list of the same fields. Names can be private too, so tasks from the user's own repo are called "task 1", "task 2" and so on, and tools from MCP servers only "MCP tool" |

`docs/trial-format.md` names every allowed field. Refuse to read or write any other.

## 2. Running tools being tested
Risk: a plugin can run code, and so can the agent and the repo's own tests. This is the biggest danger.

**One protected mode.** It is the default, and the only way we test other people's tools for results we publish. All of this is true in it, for every tool:
1. The tool only ever runs in a container.
2. It never gets a key, a login, the home folder, the hidden tests or the real fix.
3. It never has the internet and a task file at the same time.
4. During a run it can reach one address: the relay described below.

If a tool cannot work under these rules, we cannot test it in this mode, and we say so. Never loosen a rule for one tool.

**Anything weaker is "unprotected",** such as no container or a second address. It needs a clear warning and typed confirmation, and every result says "unprotected" next to the verdict. Never use the main key or a subscription login there either.

**Installing the tool**
- Pin the exact version and record it.
- Install the tool in an empty container that has the internet, but no task file, key or login.
- Install what the task itself needs in another container, without the tool.
- Bring the two together only when the internet is gone.

**Logins and keys**
- Tollproof never reads, copies, stores or passes on a Claude login. It starts the user's own, unmodified Claude Code. If a separate login is needed, the user signs in through Claude Code itself.
- Other people's tools are tested with separate API keys. Never the main key, and never a subscription login. Each side has its own key, in its own workspace, with a low monthly limit and an expiry date. Limits exist per workspace, not per key. Do not use the default workspace, because a limit there may miss some usage.
- The key never enters the container. A small relay outside it adds the key. The relay is a standard proxy with a config file, not Tollproof code.
- **The relay only passes on the calls Claude Code needs to talk to the model.** It removes any key or login that a request already has, and puts in ours. Otherwise a tool could send your code to its own account at the same provider.
- Tell Docker the name of the variable that holds the key, for the relay only. Never put the key itself in a command line, a file or a log.

**The container**
- Normal user, no home folder, no Docker socket, only a throwaway copy of the task, with CPU, memory, disk and time limits.
- `WebSearch` and `WebFetch` are off. Web search runs at the provider, so a container does not stop it, and the search text could carry code out.
- Never use `--dangerously-skip-permissions` outside the container.

**Our own controls** hold no code from other people, so they may run without a container. The agent may then only read, edit and run the task's test command.

**Without a container** an agent has the same rights as the user. That goes for the fake agent, our own controls and unprotected trials:
- Every run gets new folders outside the user's home folder, which other users of the computer cannot open. It also gets only a short list of environment variables. `TOLLPROOF_WORK` names another place for these folders, if the usual one does not work.
- Nothing stops an agent that really looks from reading the rest of the computer. That includes the solutions of the starter tasks, which are part of Tollproof. We take our own environment off its `PATH`, but that does not work if Tollproof is installed in the main Python of the computer.
- When a run ends, everything that it started ends too. There are two gaps. On macOS a process can go on if it detached itself. On Linux it also has to end the small process of ours that watches the run.

**Grading**
- Grade in a fresh copy without the tested tool and without a key. In protected mode that is its own container, with no network at all.
- The hidden tests and the other files of the grader go in last. The test command and the installed packages come from the task, never from the agent. `docs/METHOD.md` section 7 has the full rule.

**Known limits**
- A tested tool can still waste the budget of its key, by sending its own requests through the relay. The provider's own numbers show that afterwards.
- The code of the task goes to the model provider, as in normal use.
- Containers share the computer's kernel. They are strong protection, not perfect protection.

## 3. Hostile text
Risk: logs, commit messages, file names, tool files and plugin names can contain tricks.
- Treat them all as data, never as instructions.
- Tollproof never sends logs to a model.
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
- Block path escapes, symlinks and Windows junctions that lead outside the work folder, or for `scan` outside the log folder.
- Turn off git hooks when Tollproof runs git on a user's repo.

## 6. Shipping it
- Few dependencies, a lock file, and dependency and secret scanning in CI.
- Pin GitHub Actions to exact commits. Two-factor login on GitHub and PyPI.
- Publish with PyPI trusted publishing, so no long-lived token is stored. The job that can sign in to PyPI only uploads. It runs none of our code and nobody's packages.
- A release starts only from a version tag, and only after every test has passed.
- The package holds our code and the license. Nothing from `docs/`, `tests/` or a log gets in. So the check compares it with a list of files, never with the folder that it was built from.
- Before going public: scan the full git history for secrets, merges included.
- Before anyone hears of the project, and before the first release: a private way to report security bugs that works. GitHub has [its private form](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository) only for public repositories, so turn it on right after the switch. `.github/SECURITY.md` says what to do if the form does not open.

## Tests that must exist

| Phase | Test |
|---|---|
| 1 | A fake key in a made-up log never shows up: not on screen, in `--json`, in output sent to a file or in an error message, with any option |
| 1 | `scan` works with the network switched off, and leaves no new or changed file behind |
| 1 | A link in the log folder never makes `scan` read a file outside it |
| 1, 7 | A hostile file name, tool name or plugin name cannot control the terminal or run a script in the report |
| 2 | Every GitHub Action is pinned to an exact commit, no workflow has a stored login, and only the upload job can sign in to PyPI |
| 2 | A file that is not on the list keeps the package from being accepted. The package works when a stranger installs it |
| 2 | The search for secrets also sees what a merge changed |
| 3 | The fake key never shows up in a run record, a report or an export. A field that is not on the list is refused. A task or MCP tool with a private name keeps it out of the export |
| 3 | Killed at any moment, a trial loses no run and hides no cost. No run starts that does not fit under the cap |
| 3, 5 | No attempt to fool the grader counts as solved. Nothing that one run leaves behind changes the grading or the next run |
| 4 | The free start-up check finds a planted personal note, for every way of signing in that we support |
| 5 | While a hostile tool is being installed, it finds no task file, key or login |
| 5 | From inside the container, a hostile tool cannot read the home folder, find the key, reach any address except the relay, or see the hidden tests |
| 5 | The relay refuses every other path, and replaces a key that the tool brings itself |
| 5 | A proxy that reports too few tokens gets no verdict. Every result of an unprotected trial says so |
| 9 | A broken, slow or crashing guard never blocks the agent, and it never returns `allow` or `deny` |
| 9 | Uninstalling the guard leaves everything else as it was |
