# Reporting a security problem

Please do not describe it in a public issue. Use the [private form](https://github.com/24pwai0032-gif/tollproof/security/advisories/new) instead. If that form does not open, open a normal issue that only says that you found a security problem, without any details. Then we agree on a private way.

Say which version you used, on which system, and which steps show the problem. For the version, run your command with `--version` instead of `scan`, for example `uvx tollproof --version`. **Never send real log lines.** They can hold your code, your prompts and your keys. Made-up ones are enough.

These matter most:

- Text from a log on the screen, in `--json` or in an error message.
- A log, a file name or a tool name that runs code or controls the terminal.
- Tollproof using the network, reading files outside the log folder, or changing any file there.

Only the newest release gets fixes. What Tollproof promises, and what it cannot protect you from, is in [the security rules](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/SECURITY.md).
