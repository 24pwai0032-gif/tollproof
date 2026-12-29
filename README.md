# Tollgate

Tells you if a token saver really saves you money, tested on your own code.

**Status:** early. The project setup exists, and `tollgate scan` comes next. There is nothing to use yet.

Tollgate itself sends nothing anywhere. It has no telemetry and makes no network calls.

## Work on it

You need [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run python -m pytest
uv run ruff check .
```

If Windows blocks `tollgate` or `pytest`, that is Smart App Control stopping unsigned launchers. Use `uv run python -m tollgate_ai` and `uv run python -m pytest` instead.

- [Build plan](docs/PLAN.md)
- [How the parts fit together](docs/ARCHITECTURE.md)
- [What Claude Code logs contain](docs/log-format.md)
- [Security rules](docs/SECURITY.md)
- [Research notes](docs/RESEARCH.md)
