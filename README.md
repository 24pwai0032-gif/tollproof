# Tollgate

Tells you if a token saver really saves you money, tested on your own code.

- **Could it?** `tollgate scan` reads your own Claude Code logs. It shows where the money goes, the most each kind of tool could save you, and leaks you can fix today. Free.
- **Does it?** `tollgate trial` will run the same tasks with and without a tool, then give a verdict with an honest range.

**Status:** early. `scan` works, and its numbers match 70 made-up logs that were worked out separately. It is not published yet, and `trial` does not exist.

Tollgate itself sends nothing anywhere. It has no telemetry and makes no network calls.

## Try the scan

You need [uv](https://docs.astral.sh/uv/). In this folder, run:

```
uv run python -m tollgate_ai scan
```

It only reads your logs. It saves nothing from them, and never shows prompts, code, commands or paths. These options help you look closer:

- `--days 7` looks at another period than the last 30 days.
- `--show 1` lists the 20 most expensive times that the first leak happened. Add `--json` to see all of them.
- `--json` prints the numbers for other programs.

All dollars are estimates at list prices. If you have a subscription, you do not pay them directly.

## Work on it

```
uv sync
uv run python -m pytest
uv run ruff check .
```

If Windows blocks `tollgate` or `pytest`, that is Smart App Control stopping unsigned launchers. Use `uv run python -m tollgate_ai` and `uv run python -m pytest` instead.

- [Build plan](docs/PLAN.md)
- [How Tollgate counts and judges](docs/METHOD.md), with [worked examples](docs/examples.toml)
- [How the parts fit together](docs/ARCHITECTURE.md)
- [What Claude Code logs contain](docs/log-format.md)
- [Security rules](docs/SECURITY.md)
- [Research notes](docs/RESEARCH.md)
