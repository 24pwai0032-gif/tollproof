# Reporting a security problem

Please do not open a public issue for it. Use the [private form](https://github.com/24pwai0032-gif/tollproof/security/advisories/new) instead.

Say which version you used (`tollproof --version`), on which system, and which steps show the problem. **Never send real log lines.** They can hold your code, your prompts and your keys. Made-up ones are enough.

These matter most:

- Text from a log on the screen, in `--json` or in an error message.
- A log, a file name or a tool name that runs code or controls the terminal.
- Tollproof using the network, reading files outside the log folder, or changing any file there.

Only the newest release gets fixes. What Tollproof promises, and what it cannot protect you from, is in [the security rules](https://github.com/24pwai0032-gif/tollproof/blob/main/docs/SECURITY.md).
